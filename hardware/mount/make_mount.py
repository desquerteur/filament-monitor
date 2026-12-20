"""Parametric slide-in cradle for the FreeTec / inFactory NC-7004-675 USB temperature/humidity logger.

Purpose: hold the logger of the Filament-Monitor project (desquerteur/filament-monitor) inside a filament
dry box, with the display and buttons free, the mini-USB plug connected and the sensor vents open.

Device reference (official NC-7004-675 manual, PEARL 2024, p. 8/10/39):
  65 x 95 x 14 mm (W x H x D), 70 g. Front: display + 3 buttons. Back: keyhole eye at the top,
  CR2032 twist cover near the middle. Bottom edge: mini-USB jack, reset hole, sensor vent slots.
  The manual gives the size in whole millimetres. MEASURE YOUR UNIT and set DEV_* below if it differs.

Coordinates: X = width, Y = up (as mounted on a box wall), Z = out of the wall. The back plate lies on
the print bed (Z = 0), so the part prints flat with no supports.

Run:  <cadenv>/python make_mount.py      -> out/*.step, *.stl, *.3mf, fit-check.md, render-*.png
"""
from __future__ import annotations

from collections import Counter
import json
import math
import sys
import zipfile
from pathlib import Path

import cadquery as cq
from OCP.BRepExtrema import BRepExtrema_DistShapeShape

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"

# ---------------------------------------------------------------- parameters (mm)
P = dict(
    DEV_W=65.0, DEV_H=95.0, DEV_D=14.0,   # logger body (manual)
    DEV_R=4.0,                            # corner radius seen from the front
    CLR=0.4,                              # side clearance per side
    CLR_D=0.4,                            # depth clearance (front-back)
    PLATE_T=2.4,                          # back plate thickness
    WALL=2.4,                             # side rail thickness
    RAIL_TOP=78.0,                        # rails end here (Y); top of the logger stays open for slide-in
    LIP=2.2,                              # how far the front lips reach over the logger edge
    LIP_TOP=0.8,                          # flat on top of the 45 deg lip
    PAD_W=3.5,                            # bottom support pads, width from each side (vents stay open)
    PAD_T=2.4,                            # pad thickness below the logger
    TAIL=36.0,                            # back plate extension below the logger (plug + cable clip)
    CABLE_D=3.8,                          # USB cable diameter for the clip
    CLIP_Y=-30.0,                         # clip centre height
    WIN_W=40.0, WIN_Y0=14.0, WIN_Y1=60.0, WIN_R=6.0,  # window over the battery cover
    SCREW_D=3.4, SCREW_CS=6.8,            # countersunk holes for M3 / 3.5 mm screws
)


def build(p=P):
    W, H, D = p["DEV_W"], p["DEV_H"], p["DEV_D"]
    T, WALL, CLR = p["PLATE_T"], p["WALL"], p["CLR"]
    Wc = W + 2 * CLR                      # cavity width
    Zf = T + D + p["CLR_D"]               # cavity front plane
    x_out = Wc / 2 + WALL                 # outer half width
    y_bot = -p["PAD_T"]                   # underside of the pads
    y_tail = y_bot - p["TAIL"]

    # logger reference body: sits on the pads, against the back plate
    dev = (cq.Workplane("XY").workplane(offset=T)
           .center(0, H / 2).rect(W, H).extrude(D)
           .edges("|Z").fillet(p["DEV_R"]).faces(">Z").edges().fillet(1.5))

    # back plate incl. tail
    plate_h = p["RAIL_TOP"] - y_tail
    plate = (cq.Workplane("XY").center(0, y_tail + plate_h / 2)
             .rect(2 * x_out, plate_h).extrude(T)
             .edges("|Z").fillet(4.0))

    # side rails with 45 deg front lips (profile in XZ, extruded along Y)
    lip, lip_top = p["LIP"], p["LIP_TOP"]
    rail_len = p["RAIL_TOP"] - y_bot
    def rail(side):
        s = 1 if side > 0 else -1
        xi = s * Wc / 2                    # inner face
        xo = s * x_out
        pts = [(xo, 0), (xo, Zf + lip + lip_top), (xi - s * lip, Zf + lip + lip_top),
               (xi - s * lip, Zf + lip), (xi, Zf), (xi, 0)]
        prof = cq.Workplane("XZ", origin=(0, y_bot, 0)).polyline(pts).close()
        return prof.extrude(-rail_len)     # XZ normal is -Y, so negative extrudes up (+Y)
    rails = rail(+1).union(rail(-1))

    # bottom corner pads (support the logger, keep plug and vents free)
    pads = cq.Workplane("XY")
    for s in (+1, -1):
        x0 = s * Wc / 2 - s * p["PAD_W"]
        cx = (x0 + s * x_out) / 2
        pw = abs(s * x_out - x0)
        pads = pads.union(cq.Workplane("XY").center(cx, y_bot / 2)
                          .rect(pw, -y_bot).extrude(Zf))

    body = plate.union(rails).union(pads)

    # window over the battery cover (coin access without removing the logger)
    win = (cq.Workplane("XY").center(0, (p["WIN_Y0"] + p["WIN_Y1"]) / 2)
           .rect(p["WIN_W"], p["WIN_Y1"] - p["WIN_Y0"]).extrude(T + 0.2)
           .translate((0, 0, -0.1)).edges("|Z").fillet(p["WIN_R"]))
    body = body.cut(win)

    # countersunk screw holes (cone opens towards the logger side, Z = T)
    holes = [(0.0, 68.0), (-(x_out - 7), y_tail + 8), ((x_out - 7), y_tail + 8)]
    for (hx, hy) in holes:
        r, rcs = p["SCREW_D"] / 2, p["SCREW_CS"] / 2
        cs_h = rcs - r                      # 90 deg countersink
        drill = cq.Workplane("XY").center(hx, hy).circle(r).extrude(T + 0.2).translate((0, 0, -0.1))
        cone = cq.Solid.makeCone(r, rcs + 0.01, cs_h + 0.01,
                                 pnt=cq.Vector(hx, hy, T - cs_h), dir=cq.Vector(0, 0, 1))
        body = body.cut(drill).cut(cq.Workplane().add(cone))

    # cable clip: C-ring with the opening facing away from the plate, axis along Y
    cd = p["CABLE_D"]
    ri, ro = cd / 2 + 0.1, cd / 2 + 2.0
    cz = T + ro - 0.4
    ring = (cq.Workplane("XZ", origin=(0, p["CLIP_Y"] + 4, 0)).center(0, cz)
            .circle(ro).circle(ri).extrude(8))
    slot = (cq.Workplane("XY").center(0, p["CLIP_Y"]).rect(cd * 0.72, 10)
            .extrude(ro * 2).translate((0, 0, cz)))
    foot = cq.Workplane("XY").center(0, p["CLIP_Y"]).rect(ro * 1.6, 8).extrude(cz)
    clip = ring.union(foot).cut(slot).cut(
        cq.Workplane("XZ", origin=(0, p["CLIP_Y"] + 4.1, 0)).center(0, cz).circle(ri).extrude(8.2))
    body = body.union(clip)

    return body, dev, dict(Wc=Wc, Zf=Zf, x_out=x_out, y_bot=y_bot, y_tail=y_tail, holes=holes,
                           clip=(0, p["CLIP_Y"], cz, ri, ro))


def min_dist(a, b):
    d = BRepExtrema_DistShapeShape(a.val().wrapped, b.val().wrapped)
    d.Perform()
    return d.Value()


def vol(wp):
    # An error in the CAD kernel is not evidence of zero interference.
    return sum(s.Volume() for s in wp.solids().vals())


def fit_check(body, dev, g, p=P):
    W, H, D, T = p["DEV_W"], p["DEV_H"], p["DEV_D"], p["PLATE_T"]
    rows = []
    def add(name, ok, value, need):
        rows.append((name, "PASS" if ok else "FAIL", value, need))

    inter = vol(body.intersect(dev))
    add("Logger vs cradle interference", inter < 1e-6, f"{inter:.4f} mm3", "0 mm3")
    gap = min_dist(body, dev)
    add("Smallest logger-cradle gap", gap >= 0.0, f"{gap:.2f} mm", ">= 0 (touches pads/plate by design)")
    side_gap = (g["Wc"] - W) / 2
    add("Side clearance per side", 0.25 <= side_gap <= 0.6, f"{side_gap:.2f} mm", "0.25-0.6 mm (FDM slide fit)")
    front_gap = g["Zf"] - (T + D)
    add("Depth clearance under the lips", 0.2 <= front_gap <= 0.6, f"{front_gap:.2f} mm", "0.2-0.6 mm")
    add("Lip overlap on the logger edge", p["LIP"] - side_gap >= 1.5,
        f"{p['LIP'] - side_gap:.2f} mm", ">= 1.5 mm (holds it against pull-out)")

    # keep-outs: things that must stay reachable or open
    def keepout(name, solid, need="no cradle material"):
        v = vol(body.intersect(solid))
        add(name, v < 1e-6, f"{v:.3f} mm3 overlap", need)
    # front: display and buttons, everything inside the lip line
    inner = W - 2 * (p["LIP"] - side_gap) - 0.6
    keepout("Front face free (display, -, +, SET)",
            cq.Workplane("XY").center(0, H / 2).rect(inner, H).extrude(30).translate((0, 0, T + D)))
    # bottom edge: mini-USB plug overmold + reset hole + vents, everything between the pads
    pad_in = g["Wc"] / 2 - p["PAD_W"]
    keepout("Bottom edge free between pads (USB, reset, vents)",
            cq.Workplane("XY").center(0, -11).rect(2 * pad_in - 0.4, 22).extrude(D).translate((0, 0, T)))
    keepout("Mini-USB plug overmold (12 x 8 x 20 mm, x within +/-12)",
            cq.Workplane("XY").center(0, -10).rect(24, 20).extrude(8).translate((0, 0, T + D / 2 - 4)))
    # back: battery cover (~25 mm) +/-3.5 mm off centre, either side; 27 mm for coin access
    for sx in (-3.5, 3.5):
        keepout(f"Battery cover access, cover at x={sx:+.1f}",
                cq.Workplane("XY").center(sx, 29).circle(13.5).extrude(T + 0.2).translate((0, 0, -0.1)))
    # top: slide-in path
    keepout("Slide-in path above the rails",
            cq.Workplane("XY").center(0, (p["RAIL_TOP"] + H + 40) / 2)
            .rect(W + 0.2, H + 40 - p["RAIL_TOP"]).extrude(D).translate((0, 0, T + 0.05)))
    # cable clip must hold the cable
    ri = g["clip"][3]
    add("Cable clip bore vs cable", ri * 2 >= p["CABLE_D"],
        f"bore {ri * 2:.2f} / cable {p['CABLE_D']:.2f} mm", "bore >= cable, slot 0.72 x cable")
    return rows


def closed_mesh(verts, tris):
    """Weld face boundaries at export precision; fail on open or collapsed edges."""
    indices = {}
    mapping = []
    for pt in verts:
        key = tuple(round(v, 4) for v in (pt.x, pt.y, pt.z))
        mapping.append(indices.setdefault(key, len(indices)))
    faces = [tuple(mapping[i] for i in tri) for tri in tris]
    edges = Counter((a, b) for face in faces for a, b in zip(face, face[1:] + face[:1]))
    if not edges or any(a == b or n != 1 or edges[b, a] != 1 for (a, b), n in edges.items()):
        raise ValueError("3MF requires two opposite uses of each mesh edge")
    return indices.keys(), faces


def export_3mf(step_path: Path, out: Path):
    shape = cq.importers.importStep(str(step_path))
    verts, tris = closed_mesh(*shape.val().tessellate(0.02, 0.2))
    v = "".join(f'<vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>' for x, y, z in verts)
    t = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tris)
    model = ('<?xml version="1.0" encoding="UTF-8"?>'
             '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
             f'<resources><object id="1" type="model" name="logger-cradle"><mesh><vertices>{v}</vertices>'
             f'<triangles>{t}</triangles></mesh></object></resources><build><item objectid="1"/></build></model>')
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/3dmodel.model", model)


def render(parts, path: Path, eye=(0.55, 0.35, 1.0), title=None, size=(900, 900)):
    """Offscreen VTK render. eye = camera direction from the model centre (X right, Y up, Z front)."""
    import vtk
    ren = vtk.vtkRenderer(); ren.SetBackground(1, 1, 1)
    tmp = OUT / "_render_tmp.stl"
    for wp, rgb, alpha in parts:
        cq.exporters.export(wp, str(tmp), tolerance=0.02, angularTolerance=0.15)
        rd = vtk.vtkSTLReader(); rd.SetFileName(str(tmp)); rd.Update()
        poly = vtk.vtkPolyData(); poly.DeepCopy(rd.GetOutput())
        nm = vtk.vtkPolyDataNormals(); nm.SetInputData(poly); nm.SetFeatureAngle(35); nm.Update()
        mp = vtk.vtkPolyDataMapper(); mp.SetInputData(nm.GetOutput())
        ac = vtk.vtkActor(); ac.SetMapper(mp)
        pr = ac.GetProperty(); pr.SetColor(*rgb); pr.SetOpacity(alpha)
        pr.SetAmbient(0.25); pr.SetDiffuse(0.75); pr.SetSpecular(0.15); pr.SetSpecularPower(20)
        ren.AddActor(ac)
        if alpha >= 1.0:  # dark outline edges for readability
            fe = vtk.vtkFeatureEdges(); fe.SetInputData(nm.GetOutput()); fe.SetFeatureAngle(40)
            fe.BoundaryEdgesOff(); fe.NonManifoldEdgesOff(); fe.ManifoldEdgesOff(); fe.Update()
            em = vtk.vtkPolyDataMapper(); em.SetInputData(fe.GetOutput()); em.ScalarVisibilityOff()
            ea = vtk.vtkActor(); ea.SetMapper(em); ea.GetProperty().SetColor(0.25, 0.05, 0.05)
            ea.GetProperty().SetLineWidth(1.2); ren.AddActor(ea)
    tmp.unlink(missing_ok=True)
    ren.SetUseDepthPeeling(1); ren.SetMaximumNumberOfPeels(8)
    cam = ren.GetActiveCamera()
    ren.ResetCamera()
    fx, fy, fz = cam.GetFocalPoint()
    cam.SetPosition(fx + eye[0] * 400, fy + eye[1] * 400, fz + eye[2] * 400)
    cam.SetViewUp(0, 1, 0); ren.ResetCamera(); cam.Zoom(1.15)
    if title:
        tx = vtk.vtkTextActor(); tx.SetInput(title); tx.GetTextProperty().SetFontSize(22)
        tx.GetTextProperty().SetColor(0.15, 0.15, 0.15); tx.SetDisplayPosition(20, size[1] - 40)
        ren.AddActor2D(tx)
    win = vtk.vtkRenderWindow(); win.SetOffScreenRendering(1); win.SetAlphaBitPlanes(1)
    win.SetMultiSamples(0); win.AddRenderer(ren); win.SetSize(*size); win.Render()
    w2i = vtk.vtkWindowToImageFilter(); w2i.SetInput(win); w2i.SetScale(1); w2i.Update()
    png = vtk.vtkPNGWriter(); png.SetFileName(str(path)); png.SetInputConnection(w2i.GetOutputPort()); png.Write()
    win.Finalize()


def main():
    OUT.mkdir(exist_ok=True)
    size = " x ".join(f"{P[k]:g}" for k in ("DEV_W", "DEV_H", "DEV_D"))
    body, dev, g = build()
    rows = fit_check(body, dev, g)
    bb = body.val().BoundingBox()

    cq.exporters.export(body, str(OUT / "logger-cradle.step"))
    cq.exporters.export(body, str(OUT / "logger-cradle.stl"), tolerance=0.02, angularTolerance=0.2)
    cq.exporters.export(cq.Assembly().add(body, name="cradle").add(dev, name="logger_reference").toCompound(),
                        str(OUT / "logger-cradle_with-logger.step"))
    export_3mf(OUT / "logger-cradle.step", OUT / "logger-cradle.3mf")

    fails = [r for r in rows if r[1] == "FAIL"]
    lines = ["# Fit check – NC-7004-675 logger cradle", "",
             f"Cradle outside: {bb.xlen:.1f} x {bb.ylen:.1f} x {bb.zlen:.1f} mm (W x H x D), "
             f"volume {body.val().Volume() / 1000:.1f} cm3.", "",
             f"Logger reference {size} mm. Model checks only; physical fit is unverified.", "",
             "| check | result | value | needs |", "|---|---|---|---|"]
    lines += [f"| {a} | {b} | {c} | {d} |" for a, b, c, d in rows]
    lines += ["", f"**{len(rows) - len(fails)}/{len(rows)} PASS**" + (", FAIL: " + ", ".join(f[0] for f in fails) if fails else "")]
    (OUT / "fit-check.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (OUT / "params.json").write_text(json.dumps(P, indent=2), encoding="utf-8")

    red, grey = (0.80, 0.22, 0.20), (0.62, 0.64, 0.68)
    render([(body, red, 1.0)], OUT / "render-cradle.png", title="Logger cradle - slide the logger in from the top")
    render([(body, red, 1.0), (dev, grey, 0.45)], OUT / "render-with-logger.png",
           title=f"With NC-7004-675 (grey, {size} mm)")
    render([(body, red, 1.0), (dev, grey, 0.45)], OUT / "render-bottom.png", eye=(0.45, -0.6, 0.9),
           title="Bottom edge: USB, reset, vents free; cable clip")
    render([(body, red, 1.0)], OUT / "render-back.png", eye=(-0.5, 0.3, -1.0),
           title="Back: battery window, countersunk holes / tape area")
    from PIL import Image
    sheet = Image.new("RGB", (900, 900), "white")
    for i, name in enumerate(("with-logger", "bottom", "cradle", "back")):
        with Image.open(OUT / f"render-{name}.png") as view:
            sheet.paste(view.convert("RGB").resize((450, 450), Image.Resampling.LANCZOS),
                        (450 * (i % 2), 450 * (i // 2)))
    sheet.save(OUT / "render-sheet.png")
    print("\n".join(lines))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
