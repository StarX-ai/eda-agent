"""Stage conservative STEP repairs. Never approve a model based on template matching alone."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import re

# Geometry fingerprints of verified complete groups, independent of STEP entity IDs.
# Match vertex sets, relative placement and topology, not material or face count alone.
RECESSED = 'e0297578352056f1b4d66a1df5252b57275d00d77ce1e7cf0dd4da511065c5bc'
RAISED = 'd6d76bd8ab7ab2ad3d077dc2be5299173cf3d98ccca8fbb23a9af8be49e963f5'


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


class Model:
    """Limited to simple flat, solid AP214 records. Other encodings need CAD review."""
    def __init__(self, data):
        self.header, _, body = data.partition(b'DATA;')
        body, _, trailer = body.partition(b'ENDSEC;')
        require(trailer.strip() == b'END-ISO-10303-21;', 'Unsupported STEP sections')
        self.rows = {}
        self.links = {}
        self.kind = {}
        for record in body.split(b';'):
            if not record.strip():
                continue
            m = re.fullmatch(rb'\s*#(\d+)\s*=\s*(.+?)\s*', record, re.S)
            require(m, 'Unsupported STEP record')
            k, v = int(m[1]), m[2]
            require(k not in self.rows and b'/*' not in v, 'Duplicate or commented record')
            self.rows[k] = v
            self.kind[k] = v.split(b'(', 1)[0].strip()
            self.links[k] = [int(n) for n in re.findall(rb'#(\d+)', re.sub(rb"'(?:[^']|'')*'", b'', v))]
        children = {n for ns in self.links.values() for n in ns}
        require(children <= self.rows.keys(), 'Dangling STEP reference')
        self.roots = self.rows.keys() - children
        self.vertices = {}
        for k in self.select(b'VERTEX_POINT'):
            p, = self.links[k]
            values = self.rows[p].rsplit(b'(', 1)[-1].split(b')')[0]
            xyz = tuple(float(x) for x in values.split(b','))
            require(len(xyz) == 3 and all(map(math.isfinite, xyz)), 'Invalid vertex')
            self.vertices[k] = xyz

    def select(self, kind, keys=None):
        return [k for k in (self.rows if keys is None else keys) if self.kind[k] == kind]

    def walk(self, starts):
        seen, stack = set(), list(starts)
        while stack:
            k = stack.pop()
            if k not in seen:
                seen.add(k)
                stack.extend(self.links[k])
        return seen

    def signature(self, groups):
        # Sorted radii about the group centre permit translations, rotations and uniform scaling.
        parts = []
        for group in groups:
            ids = self.walk(group)
            pts = [self.vertices[v] for v in self.select(b'VERTEX_POINT', ids)]
            counts = [len(self.select(t, ids)) for t in (b'ADVANCED_FACE', b'EDGE_CURVE', b'B_SPLINE_CURVE_WITH_KNOTS')]
            parts.append((counts, pts))
        all_pts = [p for _, pts in parts for p in pts]
        if not all_pts:
            return ''
        center = tuple(math.fsum(axis)/len(axis) for axis in zip(*all_pts))
        scale = max(math.dist(center, p) for p in all_pts) or 1
        sig = sorted((cnt, sorted(round(math.dist(center, p)/scale*10000) for p in pts)) for cnt, pts in parts)
        return sha256(repr(sig).encode()).hexdigest()

    def patches(self, shell, base, holes):
        def edges(ids):
            return self.select(b'EDGE_CURVE', self.walk(ids))
        adjacent = defaultdict(set)
        for face in self.links[shell]:
            if face != base:
                for edge in edges([face]):
                    adjacent[edge].add(face)
        groups = []
        for hole in holes:
            patch, stack = set(), edges([hole])
            while stack:
                for face in adjacent[stack.pop()] - patch:
                    patch.add(face)
                    if len(patch) > 32:
                        return []
                    stack.extend(edges([face]))
            if not patch or any(patch & other for other in groups):
                return []
            groups.append(patch)
        return groups

    def detect(self):
        marks, review = [], []
        for shell in self.select(b'CLOSED_SHELL'):
            for face in self.links[shell]:
                holes = self.select(b'FACE_BOUND', self.links[face])
                if not holes or not self.select(b'PLANE', self.links[face]):
                    continue
                review.append(dict(face=face, inner_loops=len(holes)))
                if len(holes) != 5:
                    continue
                groups = self.patches(shell, face, holes)
                if self.signature(groups) == RECESSED:
                    marks.append(dict(mark='LCEDA', form='recess', base=face, shell=shell,
                                      holes=holes, remove=sorted(set().union(*groups))))
        for rep in self.select(b'ADVANCED_BREP_SHAPE_REPRESENTATION'):
            solids = self.select(b'MANIFOLD_SOLID_BREP', self.links[rep])
            # Keep only the thin lettering candidates. Verify the entire cloud and both rows together.
            thin = []
            for solid in solids:
                ids = self.walk([solid])
                pts = [self.vertices[v] for v in self.select(b'VERTEX_POINT', ids)]
                spans = [max(a)-min(a) for a in zip(*pts)]
                if spans and 0 < min(spans) < max(spans)*0.03:
                    thin.append(solid)
            if len(thin) == 13 and len(solids) > 13 and self.signature([[k] for k in thin]) == RAISED:
                marks.append(dict(mark='LCEDA/EasyEDA + cloud', form='raised', rep=rep, remove=thin))
        return marks, review

    def candidate(self, marks):
        removed = set()
        for mark in marks:
            removed.update(mark['remove'])
            if mark['form'] == 'recess':
                base = mark['base']
                outer, = self.select(b'FACE_OUTER_BOUND', self.links[base])
                self.restrict(base, set(mark['holes']))
                require(self.links[base][0] == outer and len(self.links[base]) == 2, 'Unexpected base boundaries')
                self.restrict(mark['shell'], removed)
            else:
                self.restrict(mark['rep'], removed)
        # Drop obsolete styles and their unused descendants without touching surviving faces or geometry.
        dropped = self.walk(self.select(b'MANIFOLD_SOLID_BREP', removed))
        removed.update(self.select(b'ADVANCED_FACE', dropped))
        removed.update(self.select(b'CLOSED_SHELL', dropped))
        obsolete = set(removed)
        parents = defaultdict(set)
        for k, links in self.links.items():
            for x in links:
                parents[x].add(k)
        todo = list(obsolete)
        while todo:
            for k in parents[todo.pop()] - obsolete:
                require(self.kind[k] in (b'STYLED_ITEM', b'PRESENTATION_LAYER_ASSIGNMENT',
                        b'MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION'), 'Shared reference needs CAD review')
                require(len(self.select(b'STYLED_ITEM', self.links[k])) <= 1, 'Shared presentation')
                obsolete.add(k)
                todo.append(k)
        keep = self.walk(self.roots - obsolete)
        require(not keep & removed, 'Removal incomplete')
        content = self.header + b'DATA;\r\n' + b''.join(b'#%d = '%k + v + b';\r\n' for k,v in self.rows.items() if k in keep) + b'ENDSEC;\r\nEND-ISO-10303-21;\r\n'
        check = Model(content)
        require(not check.detect()[0], 'Known mark remains')
        for kind in (b'MANIFOLD_SOLID_BREP', b'ADVANCED_FACE'):
            allowed = self.walk(self.select(b'MANIFOLD_SOLID_BREP', removed)) | removed
            require(set(check.select(kind)) == set(self.select(kind)) - allowed, 'Unexpected topology change')
        return content

    def restrict(self, k, remove):
        v = self.rows[k]
        m = re.search(rb'\(\s*#\d+(?:\s*,\s*#\d+)*\s*\)', v)
        require(m, 'Unsupported list')
        ids = [int(n) for n in re.findall(rb'#(\d+)', m[0]) if int(n) not in remove]
        require(ids, 'Empty representation')
        self.rows[k] = v[:m.start()] + b'( ' + b', '.join(b'#%d'%n for n in ids) + b' )' + v[m.end():]
        self.links[k] = [x for x in self.links[k] if x not in remove]


def stage(source, folder):
    data = source.read_bytes()
    folder.mkdir(parents=True, exist_ok=False)
    info = dict(status='review_required', source=source.name, source_sha256=sha256(data).hexdigest(),
                candidate=None, note='Inspect all six sides with CAD colors and edge contours before embedding.')
    try:
        model = Model(data)
        marks, review = model.detect()
        info.update(matches=marks, planar_faces_with_inner_loops=review)
        if marks:
            repaired = model.candidate(marks)
            target = folder/source.name
            target.write_bytes(repaired)
            info.update(candidate=target.name, candidate_sha256=sha256(repaired).hexdigest())
    except (ValueError, KeyError, IndexError, OverflowError) as exc:
        info.update(reason=str(exc), status='manual_cad_required')
    (folder/'logo-preflight.json').write_text(json.dumps(info, indent=2), encoding='utf-8')
    return info


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('work', type=Path, help='New, separate review directory')
    args = parser.parse_args()
    print(json.dumps(stage(args.source, args.work), indent=2))
