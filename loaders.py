"""Read many 3D file formats into one trimesh.Trimesh (millimetres, Z-up).

load_any(path, log) -> (mesh, notes)

Formats:
  STL 3MF AMF PLY OBJ OFF glTF/GLB DAE DXF(3DFACE) WRL/WRZ    pure Python
  USD/USDA/USDC/USDZ                                          usd-core
  STEP/STP IGES/IGS                                           gmsh (isolated subprocess)
  FBX                                                         Blender if installed, else assimp
  BLEND                                                       Blender (required)
  + Blender as a fallback for USD / FBX files the readers above can't open
"""
import gzip
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import trimesh

HERE = Path(__file__).parent

SUPPORTED = {
    ".stl", ".3mf", ".amf", ".ply", ".step", ".stp", ".iges", ".igs", ".obj",
    ".fbx", ".gltf", ".glb", ".usd", ".usdc", ".usda", ".usdz", ".wrl",
    ".wrz", ".dae", ".dxf", ".blend", ".off",
}

MM = {"micron": 0.001, "micrometer": 0.001, "millimeter": 1.0, "centimeter": 10.0,
      "meter": 1000.0, "inch": 25.4, "foot": 304.8}


# ---------------------------------------------------------------- helpers
def _y_up_to_z_up(v):
    """(x, y, z) with Y up  ->  Z up (rotate +90 deg about X)."""
    return np.column_stack([v[:, 0], -v[:, 2], v[:, 1]])


def _x_up_to_z_up(v):
    return np.column_stack([v[:, 1], v[:, 2], v[:, 0]])


def _mesh(v, f):
    v = np.asarray(v, dtype=np.float64).reshape(-1, 3)
    f = np.asarray(f, dtype=np.int64).reshape(-1, 3)
    if len(v) == 0 or len(f) == 0:
        raise ValueError("No triangles found in that file.")
    return trimesh.Trimesh(v, f, process=False)


def _fan(face_lists):
    """Triangulate polygons (convex fan)."""
    tris = []
    for p in face_lists:
        for k in range(1, len(p) - 1):
            tris.append((p[0], p[k], p[k + 1]))
    return tris


def find_blender():
    exe = shutil.which("blender")
    if exe:
        return exe
    for p in ("/Applications/Blender.app/Contents/MacOS/Blender",
              "/opt/homebrew/bin/blender",
              "/usr/local/bin/blender",
              "C:/Program Files/Blender Foundation/Blender/blender.exe"):
        if Path(p).exists():
            return p
    for p in sorted(Path("/Applications").glob("Blender*.app")):
        c = p / "Contents/MacOS/Blender"
        if c.exists():
            return str(c)
    return None


def _scene_to_mesh(path):
    loaded = trimesh.load(str(path), force="mesh", process=False)
    if not isinstance(loaded, trimesh.Trimesh) or len(loaded.faces) == 0:
        raise ValueError("No triangle mesh found in that file.")
    return loaded


# ---------------------------------------------------------------- readers
def _read_3mf(path, notes):
    m = _scene_to_mesh(path)
    unit = "millimeter"
    try:
        with zipfile.ZipFile(path) as z:
            name = next(n for n in z.namelist() if n.lower().endswith(".model"))
            with z.open(name) as fh:
                for _, el in ET.iterparse(fh, events=("start",)):
                    unit = el.attrib.get("unit", "millimeter")
                    break
    except Exception:
        pass
    s = MM.get(unit.lower(), 1.0)
    if s != 1.0:
        m.apply_scale(s)
        notes.append(f"3MF units: {unit} → converted to mm")
    return m


def _read_amf(path, notes):
    raw = Path(path).read_bytes()
    if raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            n = next((x for x in z.namelist() if x.lower().endswith(".amf")), None)
            if n is None:
                raise ValueError("Compressed AMF contains no .amf file.")
            raw = z.read(n)
    root = ET.fromstring(raw)

    def tag(e):
        return e.tag.rsplit("}", 1)[-1]

    unit = root.attrib.get("unit", "millimeter")
    verts, faces, base = [], [], 0
    for obj in (e for e in root if tag(e) == "object"):
        for mesh in (e for e in obj if tag(e) == "mesh"):
            nv = 0
            for e in mesh:
                if tag(e) == "vertices":
                    for vtx in e:
                        c = next(x for x in vtx if tag(x) == "coordinates")
                        d = {tag(x): float(x.text) for x in c}
                        verts.append((d["x"], d["y"], d["z"]))
                        nv += 1
            for vol in (e for e in mesh if tag(e) == "volume"):
                for t in (e for e in vol if tag(e) == "triangle"):
                    d = {tag(x): int(x.text) for x in t}
                    faces.append((d["v1"] + base, d["v2"] + base, d["v3"] + base))
            base += nv
    m = _mesh(verts, faces)
    s = MM.get(unit.lower(), 1.0)
    if s != 1.0:
        m.apply_scale(s)
        notes.append(f"AMF units: {unit} → converted to mm")
    return m


def _read_gltf(path, notes):
    m = _scene_to_mesh(path)
    m.vertices = _y_up_to_z_up(m.vertices)
    notes.append("glTF is Y-up → rotated to Z-up (size taken as-is, 1 unit = 1 mm)")
    return m


def _read_dae(path, notes):
    m = _scene_to_mesh(path)
    head = Path(path).read_bytes()[:20000].decode("utf-8", "ignore")
    mu = re.search(r"<unit[^>]*\bmeter\s*=\s*\"([^\"]+)\"", head)
    up = re.search(r"<up_axis>\s*([XYZ])_UP", head)
    if mu:
        s = float(mu.group(1)) * 1000.0
        if abs(s - 1.0) > 1e-9:
            m.apply_scale(s)
            notes.append(f"COLLADA unit: {float(mu.group(1))} m per unit → converted to mm")
    axis = up.group(1) if up else "Y"      # COLLADA default is Y_UP
    if axis == "Y":
        m.vertices = _y_up_to_z_up(m.vertices)
        notes.append("COLLADA up axis is Y → rotated to Z-up")
    elif axis == "X":
        m.vertices = _x_up_to_z_up(m.vertices)
        notes.append("COLLADA up axis is X → rotated to Z-up")
    return m


_INSUNITS = {1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0, 13: 0.001, 14: 100.0}


def _read_dxf(path, notes):
    raw = Path(path).read_bytes()
    if raw.startswith(b"AutoCAD Binary DXF"):
        raise ValueError("Binary DXF isn't supported — save it as ASCII DXF.")
    lines = raw.decode("utf-8", "ignore").splitlines()
    verts, faces = [], []
    insunits = None
    i, n = 0, len(lines) - 1
    cur = None
    pending_var = None
    while i < n:
        code = lines[i].strip()
        val = lines[i + 1].strip()
        i += 2
        if code == "9":
            pending_var = val
            continue
        if pending_var == "$INSUNITS" and code == "70":
            try:
                insunits = int(val)
            except ValueError:
                pass
            pending_var = None
            continue
        if code == "0":
            if cur is not None:
                _flush_3dface(cur, verts, faces)
                cur = None
            if val == "3DFACE":
                cur = {}
            continue
        if cur is not None and code.isdigit():
            c = int(code)
            if 10 <= c <= 13 or 20 <= c <= 23 or 30 <= c <= 33:
                try:
                    cur[c] = float(val)
                except ValueError:
                    pass
    if cur is not None:
        _flush_3dface(cur, verts, faces)
    if not faces:
        raise ValueError("No 3D faces (3DFACE) found. Only DXF files made of 3D mesh faces are supported.")
    m = _mesh(verts, faces)
    s = _INSUNITS.get(insunits, 1.0)
    if s != 1.0:
        m.apply_scale(s)
        notes.append("DXF drawing units converted to mm")
    return m


def _flush_3dface(d, verts, faces):
    pts = [(d.get(10 + k, 0.0), d.get(20 + k, 0.0), d.get(30 + k, 0.0)) for k in range(4)]
    b = len(verts)
    verts.extend(pts)
    faces.append((b, b + 1, b + 2))
    if pts[3] != pts[2]:
        faces.append((b, b + 2, b + 3))


_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _read_vrml(path, notes):
    raw = Path(path).read_bytes()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    text = raw.decode("utf-8", "ignore")
    text = re.sub(r"(?m)#.*$", " ", text).replace(",", " ")

    events = []   # (pos, kind, payload)
    for mt in re.finditer(r"(?:DEF\s+(\S+)\s+)?Coordinate3?\s*\{\s*point\s*\[([^\]]*)\]", text):
        pts = np.array([float(x) for x in _NUM.findall(mt.group(2))])
        pts = pts[: len(pts) // 3 * 3].reshape(-1, 3)
        events.append((mt.start(), "coord", (mt.group(1), pts)))
    for mt in re.finditer(r"coord\s+USE\s+(\S+)", text):
        events.append((mt.start(), "use", mt.group(1)))
    for mt in re.finditer(r"coordIndex\s*\[([^\]]*)\]", text):
        idx = [int(float(x)) for x in _NUM.findall(mt.group(1))]
        events.append((mt.start(), "index", idx))
    events.sort(key=lambda e: e[0])

    named, cur = {}, None
    verts, faces, base = [], [], 0
    used = {}
    pend_index = []
    for _, kind, p in events:
        if kind == "coord":
            if p[0]:
                named[p[0]] = p[1]
            cur = p[1]
        elif kind == "use":
            cur = named.get(p, cur)
        else:
            pend_index.append((cur, p))
    # an index list that appears before its coordinates uses the next coords
    if pend_index and pend_index[0][0] is None:
        nxt = next((e[2][1] for e in events if e[1] == "coord"), None)
        pend_index = [(nxt if c is None else c, i) for c, i in pend_index]

    for pts, idx in pend_index:
        if pts is None:
            continue
        key = id(pts)
        if key not in used:
            used[key] = base
            verts.append(pts)
            base += len(pts)
        off = used[key]
        poly, polys = [], []
        for k in idx:
            if k < 0:
                if len(poly) >= 3:
                    polys.append(poly)
                poly = []
            else:
                poly.append(k + off)
        if len(poly) >= 3:
            polys.append(poly)
        faces.extend(_fan(polys))
    if not faces:
        raise ValueError("No mesh shapes (IndexedFaceSet) found in that VRML file.")
    m = _mesh(np.vstack(verts), faces)
    m.vertices = _y_up_to_z_up(m.vertices)
    notes.append("VRML read as Y-up → rotated to Z-up; colours ignored")
    return m


def _read_usd(path, notes):
    from pxr import Usd, UsdGeom
    stage = Usd.Stage.Open(str(path))
    if stage is None:
        raise ValueError("Could not open the USD file.")
    mpu = UsdGeom.GetStageMetersPerUnit(stage) or 0.01
    up = UsdGeom.GetStageUpAxis(stage)
    verts, faces, base = [], [], 0
    for prim in Usd.PrimRange(stage.GetPseudoRoot(), Usd.TraverseInstanceProxies()):
        if not prim.IsA(UsdGeom.Mesh):
            continue
        img = UsdGeom.Imageable(prim)
        if img.ComputePurpose() in ("guide", "proxy"):
            continue
        mesh = UsdGeom.Mesh(prim)
        pts = mesh.GetPointsAttr().Get()
        counts = mesh.GetFaceVertexCountsAttr().Get()
        idx = mesh.GetFaceVertexIndicesAttr().Get()
        if pts is None or counts is None or idx is None:
            continue
        P = np.asarray(pts, dtype=np.float64).reshape(-1, 3)
        M = np.array(UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default()))
        P = P @ M[:3, :3] + M[3, :3]          # USD uses row vectors
        counts = np.asarray(counts)
        idx = np.asarray(idx, dtype=np.int64)
        ends = np.cumsum(counts)
        starts = ends - counts
        tris = []
        if np.all(counts == 3):
            tris = idx.reshape(-1, 3)
        else:
            tris = np.array(_fan([idx[s:e].tolist() for s, e in zip(starts, ends) if e - s >= 3]),
                            dtype=np.int64).reshape(-1, 3)
        flip = mesh.GetOrientationAttr().Get() == "leftHanded"
        if flip:
            tris = tris[:, ::-1]
        verts.append(P)
        faces.append(tris + base)
        base += len(P)
    if not verts:
        raise ValueError("No meshes found in the USD file.")
    m = _mesh(np.vstack(verts), np.vstack(faces))
    if up == "Y":
        m.vertices = _y_up_to_z_up(m.vertices)
        notes.append("USD up axis is Y → rotated to Z-up")
    s = mpu * 1000.0
    if abs(s - 1.0) > 1e-9:
        m.apply_scale(s)
        notes.append(f"USD units: {mpu} m per unit → converted to mm")
    return m


def _read_assimp(path, notes):
    import assimp_py
    flags = (assimp_py.Process_Triangulate | assimp_py.Process_PreTransformVertices
             | assimp_py.Process_JoinIdenticalVertices)
    sc = assimp_py.import_file(str(path), flags)
    verts, faces, base = [], [], 0
    for me in sc.meshes:
        v = np.asarray(me.vertices, dtype=np.float64).reshape(-1, 3)
        f = np.asarray(me.indices, dtype=np.int64).reshape(-1, 3)
        verts.append(v)
        faces.append(f + base)
        base += len(v)
    if not verts:
        raise ValueError("No meshes found in the file.")
    m = _mesh(np.vstack(verts), np.vstack(faces))
    m.vertices = _y_up_to_z_up(m.vertices)
    notes.append("Read without Blender: assumed Y-up (rotated to Z-up) and 1 unit = 1 mm. "
                 "Install Blender for exact FBX units and orientation.")
    return m


def _run_helper(args, timeout):
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    return p


def _read_cad(path, notes, log):
    """STEP / IGES via gmsh, in a subprocess so a crash can't take the app down."""
    log("Tessellating CAD model (this can take a while)…")
    with tempfile.TemporaryDirectory(prefix="cad_") as d:
        out = Path(d) / "mesh.npz"
        p = _run_helper([sys.executable, str(HERE / "cad_tessellate.py"), str(path), str(out)], 900)
        if p.returncode != 0 or not out.exists():
            msg = (p.stderr or p.stdout or "").strip().splitlines()
            raise ValueError("Could not read the CAD file: " + (msg[-1] if msg else "unknown error"))
        z = np.load(out)
        m = _mesh(z["v"], z["f"])
    notes.append("CAD surfaces converted to triangles (mm). Very fine curved detail is approximated.")
    return m


def _read_blender(path, notes, log):
    exe = find_blender()
    if not exe:
        raise ValueError("This file type needs Blender (free, blender.org). "
                         "Install it and try again.")
    log("Reading with Blender…")
    with tempfile.TemporaryDirectory(prefix="blend_") as d:
        out = Path(d) / "mesh.npz"
        p = _run_helper([exe, "-b", "--factory-startup", "-P", str(HERE / "blender_export.py"),
                         "--", str(path), str(out)], 600)
        if not out.exists():
            tail = [l for l in (p.stdout + "\n" + p.stderr).splitlines() if l.strip()]
            msg = next((l for l in reversed(tail) if "ERROR:" in l), tail[-1] if tail else "unknown error")
            raise ValueError("Blender could not read the file: " + msg.replace("ERROR:", "").strip())
        z = np.load(out)
        m = _mesh(z["v"], z["f"])
        notes.append(str(z["note"]) if "note" in z.files else "Read with Blender")
    return m


# ---------------------------------------------------------------- entry
def load_any(path, log=print):
    path = Path(path)
    ext = path.suffix.lower()
    notes = []
    if ext not in SUPPORTED:
        raise ValueError(f"Unsupported file type {ext}")

    if ext == ".3mf":
        m = _read_3mf(path, notes)
    elif ext == ".amf":
        m = _read_amf(path, notes)
    elif ext in (".gltf", ".glb"):
        m = _read_gltf(path, notes)
    elif ext == ".dae":
        m = _read_dae(path, notes)
    elif ext == ".dxf":
        m = _read_dxf(path, notes)
    elif ext in (".wrl", ".wrz"):
        m = _read_vrml(path, notes)
    elif ext in (".step", ".stp", ".iges", ".igs"):
        m = _read_cad(path, notes, log)
    elif ext == ".blend":
        m = _read_blender(path, notes, log)
    elif ext in (".usd", ".usda", ".usdc", ".usdz"):
        try:
            m = _read_usd(path, notes)
        except Exception as e:
            if not find_blender():
                raise
            log(f"USD reader failed ({e}); trying Blender…")
            notes.clear()
            m = _read_blender(path, notes, log)
    elif ext == ".fbx":
        if find_blender():
            try:
                m = _read_blender(path, notes, log)
            except Exception as e:
                log(f"Blender failed ({e}); trying built-in FBX reader…")
                notes.clear()
                m = _read_assimp(path, notes)
        else:
            m = _read_assimp(path, notes)
    else:                                   # STL, PLY, OBJ, OFF
        m = _scene_to_mesh(path)
    return m, notes
