# Easy 3D Repair: full details

[Back to README](../README.md)

## Run it

Double-click **Start Easy 3D Repair.command**. (Close its Terminal window to stop the app.)

If macOS says it can't be opened, right-click it, choose Open, then Open again. You only need to do that once.

Or from a terminal:

```bash
./run.sh
```

First launch creates a private Python environment (about a minute). Then your browser opens at http://127.0.0.1:8765. Drop in one or more models, wait, and download `<name>_fixed.stl`. Originals are never modified.

Command line instead:

```bash
venv/bin/python repair_cli.py model.stl other.stl      # writes model_fixed.stl, ...
```

## Files it can read

STL, 3MF, AMF, PLY, OBJ, OFF, STEP/STP, IGES/IGS, FBX, glTF/GLB, USD/USDA/USDC/USDZ, WRL/WRZ, DAE, DXF, BLEND. Output is always STL.

- **Units and orientation:** everything is converted to millimetres and Z-up. 3MF, AMF, DAE, USD and Blender files use their own declared units; DAE and USD use their own up direction. VRML (WRL/WRZ) is read as Y-up, and glTF/GLB is rotated from Y-up. glTF, OBJ, PLY and VRML have no reliable units, so 1 unit is taken as 1 mm.
- **STEP / IGES:** CAD surfaces are converted to triangles, so very fine curved detail is approximated.
- **VRML and DAE:** shapes only, colours and textures are ignored.
- **DXF:** only 3D mesh faces (3DFACE) are read, ASCII DXF only.
- **BLEND:** needs Blender installed. FBX also uses Blender when it's installed (exact units and orientation), otherwise a built-in reader that assumes Y-up and 1 unit = 1 mm. USD files the built-in reader can't open fall back to Blender too.

## Many files at once

Drop as many files as you like. A tracker shows "12 of 50 complete". When they're all done, **Download all** saves them one by one with a pause between each (15 seconds by default, you can change it), so nothing piles up in memory. Your browser may ask once to allow multiple downloads. A copy of every repaired file is also saved in the `fixed` folder next to the app.

## What it fixes

1. Welds vertices, removes duplicate and zero-area faces
2. Makes face directions (normals) consistent
3. Cuts out faces that still face the wrong way or sit on non-manifold edges
4. Fills every resulting hole with a patch matched to the surface
5. Deletes tiny floating specks (under 500 triangles and about 1% of the model's size)
6. Makes sure the model is right-side-out, then re-checks everything and shows before/after

## Limits (be aware)

- Hole patches are simple fans, fine for small defects (a few mm). Big holes get a crude patch; the app warns when it fills one over 15 mm. Use the "leave holes larger than" option to skip those.
- It doesn't fix self-intersecting surfaces or thin/weak walls.
- Multi-part models are supported; use "Keep tiny separate parts" if small parts are intentional.

## Files

- `repair_core.py` — the repair pipeline
- `app.py` + `static/index.html` — local web server and UI
- `repair_cli.py` — command-line version
