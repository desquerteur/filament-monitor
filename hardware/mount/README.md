# Slide-in cradle for the NC-7004-675

**Measure before printing.** This is a CAD-checked design, not a physical fit test.
The reference body is **65 × 95 × 14 mm** (width × height × depth). The
[PEARL manual, p. 39](https://microsites.pearl.de/storage/rel/52/237919.pdf#page=39)
rounds to whole millimetres. Different [logger revisions](../../docs/hardware.md)
share a model number. Check your actual case with calipers, including its thickest
point, and compare the ports, battery cover and cable with the drawing.

![Four CAD views: logger in the rails, bottom clearance, empty cradle and back window](out/render-sheet.png)

## Choose a file

- [Editable STEP](out/logger-cradle.step) for CAD, or [single-body 3MF](out/logger-cradle.3mf)
  for your slicer. Both contain the cradle only, not the grey logger reference.
- [MINI+ binary G-code](print/logger-cradle_MINIIS_PETG.bgcode) **only** for the
  original dimensions, Prusa MINI/MINI+ Input Shaper profile, 0.4 mm nozzle and
  Generic PETG. Check printer compatibility and preview the toolpath before use.
  For any other setup or a modified model, slice anew.
- [Slice estimate](print/slice-report.md): **1 h 11 min, 26.57 g**. Back plate
  flat on the bed, 0.20 mm STRUCTURAL, three perimeters, 25% gyroid, no supports
  or brim. These are slicer estimates, not measured print results.

## Check the fit and install

1. Allow space for the **70.6 × 116.4 × 19.8 mm** cradle and enough room above
   to slide the logger out. Nominal clearance is **0.4 mm per side** and **0.4 mm
   under the lips**. The cable clip assumes a 3.8 mm cable. Compare your plug
   and vent locations against the [12 model checks](out/fit-check.md).
2. If the measured dimensions differ, adjust `DEV_W`, `DEV_H`, `DEV_D` and
   `CABLE_D` in [make_mount.py](make_mount.py) and rebuild. Check the real
   fit without forcing the logger or bending the connector before fixing the
   cradle to the wall.
3. Attach the back plate with suitable foam tape or countersunk M3 screws.
   Keep the back window clear and screw heads flush. Check wall thickness,
   spool clearance and the lid seal before making any holes.
4. Insert from above with the display facing out. Route the mini-USB cable down
   through the clip without covering the sensor vents or reset opening.
   If the box wall blocks the battery window, slide the logger out for access.
   Mounting requires **no reset or battery removal**. Back up readings before
   battery service; a battery/SET reset erases logger memory.

## Rebuild from source

This folder is the maintained source, imported from the original cradle model
at `73aaa61`. Edit the model and [slicing overrides](overrides.ini) here.
The app and installer do not need CAD tools.

Use Python with CadQuery 2.8, VTK and Pillow. For CAD only, run
`python make_mount.py` here. For a full refresh, use PowerShell 7 and
PrusaSlicer 2.9.7 with a separate data directory containing the MINIIS profiles:

```powershell
pwsh -File ./slice.ps1 -Python python -Slicer prusa-slicer-console.exe -DataDir ./profiles
```

[The rebuild script](slice.ps1) runs the model first. It regenerates the
[parameters](out/params.json), fit report, STEP, mesh and render sheet, then
slices the new STL and extracts estimates from the binary itself. A failed
fit check stops slicing. **Discard stale outputs after any failure.** Review
and commit regenerated outputs with the source; do not copy in a previous slice.
The STL, assembly STEP, individual views and slicer project are local intermediates.
