# SPDX-License-Identifier: Apache-2.0
"""Audit and persist pad aperture rules through the registered library tools."""
import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from eda_agent.tools import library
from eda_agent.tools.registry import ToolRegistry


class Bridge:
    def __init__(self, path):
        self.path = path
        self.path.write_bytes(b"original")
        self.focus = str(path)
        self.modified = False
        self.pad = dict(name="1", layer="top", hole_mm=0, x_mm=1)
        self.fills = []
        self.fixed = set()
        self.calls = []
        self.paste = {"enabled": True}
        self.failure = None

    async def send_command_async(self, command, params, timeout=None):
        self.calls.append(command)
        if command == "application.get_active_document":
            return dict(file_path=self.focus, modified=self.modified)
        if command.startswith("library."):
            assert params["library_path"] == self.focus
            assert params["footprint_name"] == "F"
            target = dict(name="F", library_path=self.focus)
            if command == "library.get_pad_geometry":
                return dict(**target, pad_count=1, pads=[self.pad.copy()])
            if command == "library.get_footprint_primitives":
                assert params["mask"] == "true"
                return dict(**target, tracks=[], fills=self.fills, arcs=[], texts=[], regions=[])
            assert command in ("library.pad_mask_shape", "library.pad_top_paste_shape")
            key = (command, params["side"])

            def state():
                fixed = key in self.fixed
                data = dict(stack_shape=0 if fixed else 1, expansion_source="rule",
                            shape="rule_expansion" if fixed else "round")
                if command == "library.pad_top_paste_shape":
                    data.update(self.paste)
                return data

            before = state()
            write = "shape" in params
            if write:
                assert params["shape"] == "rule_expansion"
                assert "application.save_document_copy" in self.calls
                self.modified = True
                if self.failure != "write":
                    self.fixed.add(key)
            return dict(success=True, modified=write, footprint="F", pad=params["pad_name"],
                        library_path=self.focus, side=params["side"], before=before, after=state())
        assert params["file_path"] == str(self.path)
        if command == "application.save_document_copy":
            if self.failure == "backup":
                return {"written": False}
            Path(params["copy_path"]).write_bytes(b"backup")
            return {"written": True}
        if command == "application.save_document":
            self.modified = False
            if self.failure != "save":
                self.path.write_bytes(b"saved")
            return {"saved": True}
        if command == "application.close_document":
            assert not self.modified
            return {"closed": True, "discarded": False}
        if command == "application.run_process":
            assert params["parameters"] == "ObjectKind=Document|FileName=" + self.focus
            if self.failure == "persist":
                self.fixed.clear()
            if self.failure == "copper":
                self.pad["x_mm"] += 1
            return {}
        assert command == "application.set_active_document"
        return {}


@pytest.fixture
def session(tmp_path, monkeypatch):
    bridge = Bridge(tmp_path / "sample.PcbLib")
    monkeypatch.setattr(library, "get_bridge", lambda: bridge)
    monkeypatch.setattr(library, "get_config", lambda: SimpleNamespace(workspace_dir=tmp_path))
    tools = ToolRegistry()
    library.register_library_tools(tools)

    def run(**overrides):
        args = dict(footprint_name="F", library_path=str(bridge.path), paste_pads=["1"])
        args.update(overrides)
        return asyncio.run(tools.call_tool("lib_apply_pad_rules", args))

    return bridge, run


def test_audit_then_apply_then_repeat(session):
    bridge, run = session
    audit = run()
    assert audit["success"] and not audit["verified"] and audit["needs_change"] == 3
    assert not bridge.fixed and "application.save_document_copy" not in bridge.calls
    result = run(apply=True)
    assert result["success"] and result["verified"] and result["reopened"]
    assert result["passed"] == len(result["writes"]) == 3
    assert Path(result["backup"]).read_bytes() == b"backup"
    assert result["original_sha256"] != result["pcblib_sha256"]
    again = run(apply=True)
    assert again["verified"] and not again["writes"] and not again["applied"]
    assert bridge.calls.count("application.save_document_copy") == 1
    assert bridge.calls.count("application.save_document") == 1


@pytest.mark.parametrize("issue", ["wrong", "dirty", "duplicate", "unknown", "hole",
                                   "paste_layer", "fill", "manual", "disabled", "custom"])
def test_refuses_unsafe_batch_before_writing(session, issue):
    bridge, run = session
    if issue == "wrong":
        bridge.focus += ".other"
    if issue == "dirty":
        bridge.modified = True
    if issue == "hole":
        bridge.pad["hole_mm"] = 0.3
    if issue == "paste_layer":
        bridge.fills.append({"layer_id": 35})
    if issue == "fill":
        bridge.fills.append({"paste_enabled": True})
    if issue == "manual":
        bridge.paste.update(expansion_source="manual")
    if issue == "disabled":
        bridge.paste.update(enabled=False)
    if issue == "custom":
        bridge.paste.update(stack_shape=7)
    names = {"unknown": ["9"], "duplicate": ["1", "1"]}.get(issue, ["1"])
    result = run(apply=True, paste_pads=names)
    assert not result["success"] and not bridge.fixed
    assert "application.save_document_copy" not in bridge.calls


@pytest.mark.parametrize("failure", ["backup", "write", "save", "persist", "copper"])
def test_does_not_confirm_a_failed_repair(session, failure):
    bridge, run = session
    bridge.failure = failure
    result = run(apply=True)
    assert not result["success"] and not result["verified"] and result["error"]
    if failure in ("backup", "write"):
        assert "application.save_document" not in bridge.calls
    if failure in ("backup", "write", "save"):
        assert "application.close_document" not in bridge.calls
    else:
        assert result["reopened"] and result["applied"]


def test_mask_only_skips_paste_and_paste_only_skips_mask(session):
    bridge, run = session
    assert run(paste_pads=[])["total"] == 2
    assert "library.pad_top_paste_shape" not in bridge.calls
    bridge.calls.clear()
    assert run(mask_pads=[])["total"] == 1
    assert "library.pad_mask_shape" not in bridge.calls
