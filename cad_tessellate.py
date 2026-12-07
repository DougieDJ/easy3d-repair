"""Helper: turn a STEP / IGES file into a triangle mesh (.npz with v, f), in mm.
Runs as a separate process so a CAD-kernel crash can't take the app down.
Usage: cad_tessellate.py input out.npz
"""
import sys

import numpy as np


def main(src, dst):
    import gmsh
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        if src.lower().endswith((".step", ".stp")):
            gmsh.option.setString("Geometry.OCCTargetUnit", "MM")
        gmsh.option.setNumber("Geometry.OCCSewFaces", 1)
        gmsh.option.setNumber("Geometry.OCCFixSmallEdges", 1)
        gmsh.option.setNumber("Geometry.OCCFixSmallFaces", 1)
        gmsh.model.add("m")
        gmsh.merge(src)
        if not gmsh.model.getEntities(2):
            raise RuntimeError("no surfaces found in the file")
        x0, y0, z0, x1, y1, z1 = gmsh.model.getBoundingBox(-1, -1)
        diag = float(np.linalg.norm([x1 - x0, y1 - y0, z1 - z0])) or 1.0
        gmsh.option.setNumber("Mesh.MeshSizeMax", diag / 60.0)
        gmsh.option.setNumber("Mesh.MeshSizeMin", diag / 3000.0)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 40)
        gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 1)
        gmsh.option.setNumber("Mesh.Algorithm", 6)
        gmsh.model.mesh.generate(2)
        tags, coords, _ = gmsh.model.mesh.getNodes()
        etypes, _, enodes = gmsh.model.mesh.getElements(2)
        tri = None
        for t, nodes in zip(etypes, enodes):
            if t == 2:
                tri = np.asarray(nodes, dtype=np.int64).reshape(-1, 3)
        if tri is None or not len(tri):
            raise RuntimeError("meshing produced no triangles")
        lut = np.zeros(int(tags.max()) + 1, dtype=np.int64)
        lut[tags.astype(np.int64)] = np.arange(len(tags))
        v = np.asarray(coords, dtype=np.float64).reshape(-1, 3)
        np.savez(dst, v=v, f=lut[tri])
    finally:
        gmsh.finalize()


if __name__ == "__main__":
    try:
        main(sys.argv[1], sys.argv[2])
    except Exception as e:
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(1)
