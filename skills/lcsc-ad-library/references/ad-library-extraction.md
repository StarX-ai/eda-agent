# AD 原生提取、STEP 内嵌、机械层清理、阻焊与锡膏规则

默认下载器件/封装后生成 AD 库时读取；用户明确仅要原始数据或文档时跳过。已在 Altium Designer 24.0.1、eda-agent 脚本 2026.11.16.1 上验证；实际工具参数仍通过工具描述或 `tool_catalog(with_schema=true)` 获取。此流程由代理在 `export_part.py` 完成后继续调用 eda-agent 执行，不是该脚本的自动功能。

## 原生提取库

1. `app_context` 检查连接、活动文档和未保存内容。`app_attach` 后脚本不响应时，可使用 `app_recover_script` 恢复；不为本任务擅自升级工具。
2. 在独立工作目录复制官方 SchDoc/PcbDoc，保留文件名和原件。用 `proj_create` 建临时 PrjPcb，`proj_add_document` 加入副本，`proj_load_sheets` 加载原理图。始终显式传入临时 `project_path`，避免操作其他工程。
3. `proj_make_schematic_library(project_path, out_path, add_to_project=false)` 提取 SchLib。`pcb_make_library(board_path, out_path, add_to_project=false)` 提取 PcbLib。保存库到交付目录，以原型号、原封装名命名，不用 C 编号替换原名。
4. `pcb_make_library` 保存后会关闭库，重开后读取才是封装自身坐标。用 `lib_get_pad_geometry(library_path, footprint_name)` 读回；用 `lib_get_pin_list` 核对符号，引脚/焊盘编号与源文档对应。这是提取一致性检查，不代表已按厂商手册复核设计。
5. 生成库的默认交付还需执行 [封装与数据手册校验](datasheet-footprint-validation.md)。先保留原始官方导出文件，再对保存重开后的最终库核对；报告区分来源一致性、库规则检查和原厂参数校验。

## 嵌入下载的 STEP

默认先按 [三维标识清理](lceda-logo-cleanup.md) 删除 LCEDA／EasyEDA 标识，以下步骤的嵌入源文件指通过校验的清理 STEP；仅在六面与斜视的面色及轮廓复核均未发现标识时使用原 STEP。

1. 明确激活目标 PcbLib 并选定实际封装；不要将 `pcb_` 的板级 3D 放置工具用于库。
2. `lib_link_3d_model(component_name, model_path, offset_x/y/z, rotation_x/y/z)` 在当前库导入复核通过的交付 STEP，先核对 `model_path` 的 SHA256，避免按同名文件选中来源目录中的原件。依据模型与封装的实际几何检查位置，不根据标题猜偏移。工具默认零偏移/旋转可作为初始导入，再检查模型包围盒、焊盘和装配面是否对齐。
3. `lib_get_footprint_primitives` 检查模型实体和包围盒；`obj_switch_view` 查看 2D、3D，检查顶底及侧面。可用 CAD 视图补充标识检查。没有实际观察，不声称已视觉验证。
4. `app_save_document` 保存。用 `lib_extract_embedded_models` 从保存并重开的 PcbLib 反向提取 STEP，核对交付 STEP 与提取文件的字节数、SHA256，再按清理参考检查提取件。仅有 `model_file` 路径、`has_model=true` 或同目录 STEP，不能证明已经内嵌。

## 默认清理机械层二维图形

默认删除最终 PcbLib 所有机械层上的二维图形，保留电气焊盘、丝印及内嵌 STEP 的 3D body。用户明确要求原样或保留装配/庭院等图形时以其要求为准。3D body 即使在 Mechanical1 上也不属于本次二维清理范围。

1. 备份目标 PcbLib 到任务 `work/`，用 `lib_get_footprint_primitives(library_path, footprint_name)` 读取实际图元。根据返回的层与类型枚举机械层二维对象（track、arc、region、fill、text 等），不假定每个器件都在相同层上。
2. 通过 `tool_catalog(query="lib_delete_footprint_primitives", with_schema=true)` 发现参数。对实际读到的每个机械层/二维类型组合调用 `lib_delete_footprint_primitives`，显式传 `library_path`、`footprint_name`、`layer`、`object_type`、`confirm=true`、`include_pads=false`；可用 `items` 批量处理。不要用仅按机械层、不限定类型的删除，避免误删同层 STEP body。不要使用板级 `obj_delete` 或 `pcb_delete_object`，它们可能操作另一份打开的 PCB。
3. 检查各项 `removed`、`leftover` 与错误；保存 → 关闭 → 重开同一库后再读图元，确认机械层二维图形为零、焊盘几何和丝印未变、STEP body 仍在。将删除数量和重开回读保存为 `mechanical-cleanup.json`，最终图元保存为 `footprint-primitives.json`。
4. 从最终库反向提取 STEP 并核对实际嵌入的清理模型 SHA256（未发现标识时为原下载文件），运行 `lib_check_pcblib`，继续逐焊盘逐面阻焊验证。重新绑定报告中的最终库哈希，更新截图及 ZIP。

已验证示例：C9006 删除 Mechanical6 的 4 条 track、Mechanical2 的 1 个 arc、Mechanical8 的 1 个 region、Mechanical9 的 4 个 region，共 10 个二维图元；保存重开后保留 4 个焊盘、6 条 TopOverlay 丝印及 Mechanical1 上的 STEP body，模型提取哈希不变。该示例仅用于说明边界，不能将层号或图元数量硬编码给其他器件。

## 使用常用桥接处理阻焊和锡膏

本地桥接 2026.12.17.1 已在 AD 24.0.1.36 核验。使用已注册的 `Altium_API.PrjScr`，不另建脚本工程。`app_ping` 检查版本、脚本路径与 `stale_units`。旧 MCP 进程可能需要刷新工具目录。

1. 完成前面的编辑并保存。激活已保存的目标 PcbLib，明确绝对路径、封装名和焊盘名。用 `lib_get_pad_geometry` 与 `lib_get_footprint_primitives` 核对顶层 SMD 焊盘和独立锡膏图元。结合源数据与手册识别特殊工艺。分窗散热焊盘、刻意禁用锡膏的端子、测试点、金手指、通孔及底层焊盘不自动纳入顶层锡膏修改。
2. 首先调用 `lib_apply_pad_rules(footprint_name=..., library_path=..., paste_pads=[...], apply=false)` 只读预检。传入实际普通回流焊端子名称的字符串数组。没有适用的顶层端子时传 `[]`。`mask_pads` 省略时检查所有焊盘的 Top Solder 和 Bottom Solder，可传明确子集，传 `[]` 跳过阻焊。用户要求保留时只读检查。`success` 表示操作完成，`verified` 才表示核验通过。
3. 检查 `before`，普通焊盘默认 Rule Expansion，Top Paste 启用。实际扩展量跟随板级规则。不要将库缓存 0 mm 或阻焊 4 mil 固定为手动值。单看 `expansion_source=rule` 可能遗漏固定 Round。需要修复时对同样的目标调用 `apply=true`。工具自动备份、按差异写入、保存、关闭、重开并回读。已有独立锡膏图元、禁用、手动或特殊开窗时先核实用途。失败时检查 `error`、`backup`、`writes` 和实际保存状态，避免覆盖用户改动。
4. 有写入时核对 `applied`、`reopened`、`verified` 均为 true。若无需改动，工具不重写文件。刚完成其他编辑且尚未重开时，用 `app_close_document` 和 `app_set_active_document` 重开后再只读验证。按 `readback[].kind` 拆分 mask 和 paste 报告，保留 `before`、`writes`、`readback`、最终库 SHA256 和例外。检查每项 `after.stack_shape=0`、`shape=rule_expansion`、`expansion_source=rule`，Top Paste 另需 `enabled=true`。板级钢网尺寸需另用 Gerber 核验。
5. 单项读写可用 `lib_pad_mask_shape`（`side=top` 或 `bottom`）与 `lib_pad_top_paste_shape`。两者均需 `footprint_name`、`pad_name`、`library_path`。省略 `shape` 为只读，`shape=rule_expansion` 清除固定开窗，后者同时启用锡膏。单项工具不保存。手动阻焊可用 `shape=manual_expansion`，另按用户要求设置扩展量。单项写入也须保存、重开和回读。
6. 从最终 PcbLib 再提取 STEP 核对哈希、检查铜焊盘和丝印，按需执行 `lib_check_pcblib`。更新验证报告和 ZIP。完成后按契约 `app_detach`。结构化回读与界面、Gerber 检查分开说明。

## 工具已部署但 MCP 目录尚未刷新

`tool_catalog` 返回 0 且 `tool_invoke` 返回 unknown tool，可能是已运行的 MCP Python 进程未重载，并不代表磁盘上没有工具。检查当前 EDA-AGENT 安装中的 `tools/library.py`、对应参数说明和桥接部署状态；不要因此安装新版本或改用板级工具。

已确认安装含 `lib_apply_pad_rules` 时，可用该安装所属的 Python 调用其真实注册函数，仍通过 EDA-AGENT bridge 执行。显式设置 `EDA_AGENT_WORKSPACE` 为当前 `app_get_report`/`app_ping` 报告的桥接工作目录；Python 路径和工作目录从本机当前配置发现，不复制其他聊天的固定路径。保持目标 PcbLib 为当前活动文档，读写串行执行，库切换和保存仍使用 EDA-AGENT 原生工具。

以下为临时脚本中的调用方式；先核对已安装源码接口，保存脚本和日志到任务 `work/`：

```python
import asyncio
import json
import os

# 由当前环境提供实际桥接目录；在导入 eda_agent 前设置。
os.environ["EDA_AGENT_WORKSPACE"] = bridge_workspace
import eda_agent.tools.library as library

registered = {}

class Registry:
    def tool(self):
        def register(fn):
            registered[fn.__name__] = fn
            return fn
        return register

library.register_library_tools(Registry())
result = asyncio.run(registered["lib_apply_pad_rules"](
    footprint_name=footprint_name, library_path=library_path,
    paste_pads=ordinary_top_smd_names, apply=False,
))
print(json.dumps(result, ensure_ascii=False))
```

若安装中没有对应函数或桥接不认识命令，检查常用桥接版本和安装路径。无法验证时保留失败证据并明确报告。
