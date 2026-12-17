"""Render STEP color and face-boundary views and report geometry. Requires OCP, VTK, Pillow, numpy."""
import argparse
import os
import sys
import sysconfig
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

# Use only this process's ABI-compatible cache, never a prior task or a global Python setting.
if os.name == 'nt' and os.environ.get('LOCALAPPDATA'):
    abi = 'cp%d%d-' % sys.version_info[:2] + sysconfig.get_platform().replace('-', '_')
    cache = Path(os.environ['LOCALAPPDATA'])/'lcsc-ad-library'/'cad'/abi
    if cache.is_dir():
        sys.path.insert(0, str(cache))

from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Tool
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.GProp import GProp_GProps
from OCP.Quantity import Quantity_Color, Quantity_TOC_sRGB
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDocStd import TDocStd_Document
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED, TopAbs_SOLID, TopAbs_WIRE
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ColorSurf, XCAFDoc_ColorGen, XCAFDoc_DocumentTool
from PIL import Image, ImageDraw
import vtk
from vtk.util.numpy_support import vtk_to_numpy


def explore(shape, kind):
    it = TopExp_Explorer(shape, kind)
    while it.More():
        yield it.Current()
        it.Next()


def box(shape):
    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, b, False, False)
    return b.Get()


def rgb(colors, face):
    color = Quantity_Color()
    for kind in (XCAFDoc_ColorSurf, XCAFDoc_ColorGen):
        if colors.GetColor(face, kind, color):
            return tuple(round(v, 5) for v in color.Values(Quantity_TOC_sRGB))
    return None


def actor(poly, color):
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(poly)
    obj = vtk.vtkActor()
    obj.SetMapper(mapper)
    obj.GetProperty().SetColor(color)
    obj.GetProperty().SetAmbient(.35)
    obj.GetProperty().SetDiffuse(.65)
    return obj


def render(source, folder):
    if not source.is_file() or not source.stat().st_size:
        raise ValueError('Missing or empty STEP')
    doc = TDocStd_Document(TCollection_ExtendedString('MDTV-XCAF'))
    reader = STEPCAFControl_Reader()
    reader.SetColorMode(True)
    if not reader.Perform(str(source.resolve()), doc):
        raise ValueError('STEP import failed')
    shape = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main()).GetOneShape()
    colors = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    if shape.IsNull():
        raise ValueError('Empty model')
    bounds = box(shape)
    span = max(b-a for a,b in zip(bounds, bounds[3:]))
    center = [(a+b)/2 for a,b in zip(bounds, bounds[3:])]
    volume = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, volume)
    info = dict(sha256=sha256(source.read_bytes()).hexdigest(), bbox_mm=bounds,
                solids=sum(1 for _ in explore(shape, TopAbs_SOLID)), volume_mm3=volume.Mass(),
                valid=BRepCheck_Analyzer(shape).IsValid(), inner_loops=[], faces=0, colored_faces=0,
                missing_mesh=0, status='review_required')
    BRepMesh_IncrementalMesh(shape, max(span/10000, 1e-6), False, .12, True)
    groups = defaultdict(lambda: (vtk.vtkPoints(), vtk.vtkCellArray()))
    for f in explore(shape, TopAbs_FACE):
        info['faces'] += 1
        face = TopoDS.Face_s(f)
        tint = rgb(colors, face)
        if tint is not None:
            info['colored_faces'] += 1
        wires = sum(1 for _ in explore(face, TopAbs_WIRE))
        if wires > 1:
            info['inner_loops'].append(dict(face_index=info['faces'], bbox_mm=box(face), count=wires-1))
        loc = TopLoc_Location()
        mesh = BRep_Tool.Triangulation_s(face, loc)
        if not mesh or not mesh.NbTriangles():
            info['missing_mesh'] += 1
            continue
        pts, cells = groups[tint]
        start = pts.GetNumberOfPoints()-1
        for i in range(1,mesh.NbNodes()+1):
            pts.InsertNextPoint(mesh.Node(i).Transformed(loc.Transformation()).Coord())
        for i in range(1,mesh.NbTriangles()+1):
            a,b,c = mesh.Triangle(i).Get()
            if face.Orientation() == TopAbs_REVERSED:
                b,c = c,b
            cells.InsertNextCell(3, [start+a, start+b, start+c])
    if not groups:
        raise ValueError('No renderable faces')
    folder.mkdir(parents=True, exist_ok=False)
    renderer = vtk.vtkRenderer()
    renderer.SetBackground(.97,.98,.99)
    window = vtk.vtkRenderWindow()
    window.SetOffScreenRendering(1)
    window.SetSize(1280,960)
    window.AddRenderer(renderer)
    surfaces, edges = [], []
    for tint, (pts, cells) in groups.items():
        poly = vtk.vtkPolyData()
        poly.SetPoints(pts)
        poly.SetPolys(cells)
        obj = actor(poly, tint or (.72,.76,.8))
        renderer.AddActor(obj)
        surfaces.append(obj)
        # Keep face nodes separate. This exposes shallow engravings and coplanar splits.
        boundary = vtk.vtkFeatureEdges()
        boundary.SetInputData(poly)
        boundary.BoundaryEdgesOn()
        boundary.FeatureEdgesOff()
        boundary.NonManifoldEdgesOff()
        boundary.ManifoldEdgesOff()
        boundary.ColoringOff()
        boundary.Update()
        lines = actor(boundary.GetOutput(), (.04,.1,.18))
        lines.GetMapper().SetResolveCoincidentTopologyToPolygonOffset()
        lines.GetMapper().SetRelativeCoincidentTopologyLineOffsetParameters(-1,-2)
        lines.GetProperty().SetLineWidth(1.7)
        lines.VisibilityOff()
        renderer.AddActor(lines)
        edges.append(lines)
    views = dict(top=(0,0,1), bottom=(0,0,-1), front=(0,-1,0), back=(0,1,0),
                 left=(-1,0,0), right=(1,0,0), iso=(1,-1,1), underside=(-1,1,-1))
    cam = renderer.GetActiveCamera()
    cam.ParallelProjectionOn()
    for mode in ['color','contours']:
        if mode == 'contours':
            for obj in surfaces:
                obj.GetProperty().SetColor(.86,.88,.91)
            for line in edges:
                line.VisibilityOn()
        sheet = Image.new('RGB',(1280,1920),'white')
        for i,(name,direction) in enumerate(views.items()):
            cam.SetFocalPoint(*center)
            cam.SetPosition(*(a+span*3*b for a,b in zip(center,direction)))
            cam.SetViewUp(*((0,1,0) if i < 2 else (0,0,1)))
            renderer.ResetCamera()
            cam.Zoom(1.04)
            renderer.ResetCameraClippingRange()
            window.Render()
            capture = vtk.vtkWindowToImageFilter()
            capture.SetInput(window)
            capture.ReadFrontBufferOff()
            capture.Update()
            arr = vtk_to_numpy(capture.GetOutput().GetPointData().GetScalars()).reshape(960,1280,3)
            im = Image.fromarray(arr[::-1])
            im.save(folder/f'{mode}-{name}.png')
            small = im.resize((640,480), Image.Resampling.LANCZOS)
            ImageDraw.Draw(small).text((10,8), name, fill='black')
            sheet.paste(small, (i%2*640,i//2*480))
        sheet.save(folder/f'{mode}.png')
    window.Finalize()
    (folder/'geometry.json').write_text(json.dumps(info,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in info.items() if k != 'inner_loops'}))
    return info


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('work', type=Path, help='New directory for geometry.json and renders')
    args = parser.parse_args()
    result = render(args.source,args.work)
    if not result['valid'] or not result['solids'] or result['missing_mesh']:
        raise SystemExit('Incomplete or invalid model. Review in CAD before use.')
