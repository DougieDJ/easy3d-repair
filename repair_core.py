"""Mesh repair pipeline: the same fixes that were applied to wendigo2_.stl.

Steps
  1. Weld vertices, drop duplicate + zero-area faces
  2. Fix face winding (make all normals consistent)
  3. Cut out faces that still conflict (neighbours facing opposite ways) and
     faces on non-manifold edges
  4. Fill every remaining hole with a patch oriented to match the surface
  5. Remove tiny stray shells / leftover fragments
  6. Make sure normals point outward, then verify
"""
from collections import defaultdict

import networkx as nx
import numpy as np
import trimesh
from trimesh import repair


# ----------------------------------------------------------------- helpers
def _dkeys(F):
    """Directed-edge keys (int64) for every face edge, in face order."""
    d = F[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2).astype(np.int64)
    return d[:, 0] * (1 << 32) + d[:, 1], d


def _conflict_faces(F):
    """Faces that share a directed edge with another face (wrong winding)."""
    keys, _ = _dkeys(F)
    u, inv, cnt = np.unique(keys, return_inverse=True, return_counts=True)
    bad = cnt[inv] > 1
    return np.unique(np.nonzero(bad)[0] // 3)


def _nonmanifold_faces(F):
    """Faces touching an undirected edge used by more than two faces."""
    d = np.sort(F[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1).astype(np.int64)
    keys = d[:, 0] * (1 << 32) + d[:, 1]
    u, inv, cnt = np.unique(keys, return_inverse=True, return_counts=True)
    bad = cnt[inv] > 2
    return np.unique(np.nonzero(bad)[0] // 3)


def _open_edge_count(m):
    e = np.unique(m.edges_sorted, axis=0, return_counts=True)[1]
    return int((e == 1).sum()), int((e > 2).sum())


def _components(m):
    return sorted(
        trimesh.graph.connected_components(
            m.face_adjacency, nodes=np.arange(len(m.faces)), min_len=1),
        key=len, reverse=True)


def _diagnose(m):
    """Cheap, honest snapshot of mesh health (used for before/after)."""
    mm = m.copy()
    mm.merge_vertices()
    s = np.sort(mm.faces, axis=1)
    _, c = np.unique(s, axis=0, return_counts=True)
    open_e, nonman = _open_edge_count(mm)
    comps = _components(mm)
    return {
        "triangles": int(len(mm.faces)),
        "open_edges": open_e,
        "non_manifold_edges": nonman,
        "duplicate_faces": int((c > 1).sum()),
        "zero_area_faces": int((mm.area_faces < 1e-12).sum()),
        "flipped_face_conflicts": int(len(_conflict_faces(mm.faces))),
        "shells": len(comps),
        "watertight": bool(mm.is_watertight),
        "winding_consistent": bool(mm.is_winding_consistent),
        "volume": float(mm.volume) if mm.is_watertight else None,
    }


def _boundary_loops(F):
    """Ordered loops of boundary vertices, oriented along the face winding."""
    keys, d = _dkeys(F)
    kset = set(keys.tolist())
    bnd = [(int(a), int(b)) for a, b in d.tolist()
           if (int(b) * (1 << 32) + int(a)) not in kset]
    nxt = defaultdict(list)
    for a, b in bnd:
        nxt[a].append(b)
    used, loops = set(), []
    for a, b in bnd:
        if (a, b) in used:
            continue
        path, pos = [a], {a: 0}
        used.add((a, b))
        n = b
        while True:
            if n in pos:  # closed a (sub)loop
                k = pos[n]
                loops.append(path[k:])
                for v in path[k + 1:]:
                    pos.pop(v)
                path = path[:k + 1]
                if k == 0 and not [x for x in nxt[n] if (n, x) not in used]:
                    break
            else:
                pos[n] = len(path)
                path.append(n)
            c = [x for x in nxt[n] if (n, x) not in used]
            if not c:
                break
            used.add((n, c[0]))
            n = c[0]
    return loops


def _fill_loops(m, max_hole_mm=None):
    """Close boundary loops. Returns (new mesh, filled, skipped, largest)."""
    loops = _boundary_loops(m.faces)
    V = m.vertices.copy()
    newV, newF = [], []
    filled = skipped = 0
    largest = 0.0
    for l in loops:
        if len(l) < 3:
            continue
        pts = V[l]
        size = float(np.ptp(pts, axis=0).max())
        if max_hole_mm is not None and size > max_hole_mm:
            skipped += 1
            continue
        largest = max(largest, size)
        filled += 1
        if len(l) == 3:
            newF.append([l[0], l[2], l[1]])
            continue
        ci = len(V) + len(newV)
        newV.append(pts.mean(0))
        for k in range(len(l)):
            newF.append([l[(k + 1) % len(l)], l[k], ci])
    if newF:
        V2 = np.vstack([V, np.array(newV)]) if newV else V
        F2 = np.vstack([m.faces, np.array(newF)])
        m = trimesh.Trimesh(V2, F2, process=False)
    return m, filled, skipped, largest


def _drop_small_shells(m, min_faces, rel_size):
    """Remove shells that are both small in triangle count and tiny in size."""
    comps = _components(m)
    if len(comps) <= 1:
        return m, 0
    diag = float(np.linalg.norm(m.extents))
    keep = np.zeros(len(m.faces), bool)
    dropped = 0
    for i, c in enumerate(comps):
        if i == 0:
            keep[c] = True
            continue
        sub = m.vertices[np.unique(m.faces[c])]
        size = float(np.linalg.norm(np.ptp(sub, axis=0)))
        if len(c) >= min_faces or size > rel_size * diag:
            keep[c] = True
        else:
            dropped += 1
    if dropped:
        m = m.copy()
        m.update_faces(keep)
        m.remove_unreferenced_vertices()
    return m, dropped


# --------------------------------------------------------------- main entry
def repair_mesh(path, out_path, log=print, max_hole_mm=None,
                min_shell_faces=500, shell_rel_size=0.01):
    """Repair `path`, write binary STL to `out_path`, return a report dict."""
    log("Loading mesh…")
    from loaders import load_any
    m, load_notes = load_any(path, log)
    for n in load_notes:
        log(n)
    m.merge_vertices()
    log(f"Loaded {len(m.faces):,} triangles")

    before = _diagnose(m)
    log("Diagnosed original: "
        f"{before['open_edges']} open edges, {before['shells']} shells, "
        f"{before['flipped_face_conflicts']} flipped-face conflicts")

    steps = {}

    # 1. duplicates + degenerates
    n0 = len(m.faces)
    m.update_faces(m.unique_faces())
    m.update_faces(m.nondegenerate_faces())
    m.remove_unreferenced_vertices()
    steps["duplicate_or_degenerate_faces_removed"] = n0 - len(m.faces)

    # 2. stray shells (first pass)
    m, d1 = _drop_small_shells(m, min_shell_faces, shell_rel_size)
    steps["stray_shells_removed"] = d1
    log(f"Removed {d1} stray shell(s)")

    # 3. winding + conflicts + non-manifold
    repair.fix_winding(m)
    removed_bad = 0
    for it in range(10):
        bad = np.union1d(_conflict_faces(m.faces), _nonmanifold_faces(m.faces))
        if len(bad) == 0:
            break
        keep = np.ones(len(m.faces), bool)
        keep[bad] = False
        m.update_faces(keep)
        m.remove_unreferenced_vertices()
        removed_bad += len(bad)
        repair.fix_winding(m)
    steps["bad_faces_cut_out"] = removed_bad
    log(f"Cut out {removed_bad} faulty face(s)")

    # 4. fill holes
    m, filled, skipped, largest = _fill_loops(m, max_hole_mm)
    steps["holes_filled"] = filled
    steps["holes_skipped_too_large"] = skipped
    steps["largest_hole_filled_mm"] = round(largest, 2)
    log(f"Filled {filled} hole(s); largest ≈ {largest:.2f} mm"
        + (f"; skipped {skipped} larger than limit" if skipped else ""))

    # 5. leftovers created by cutting
    m.merge_vertices()
    m.update_faces(m.unique_faces())
    m.remove_unreferenced_vertices()
    m, d2 = _drop_small_shells(m, min_shell_faces, shell_rel_size)
    steps["leftover_fragments_removed"] = d2
    log(f"Removed {d2} leftover fragment(s)")

    # 6. orientation
    if m.is_watertight and m.volume < 0:
        m.invert()
        steps["normals_inverted_globally"] = True
        log("Flipped model inside-out → outward")

    after = _diagnose(m)
    m.export(out_path)
    log("Saved repaired STL")

    return {
        "before": before,
        "after": after,
        "steps": steps,
        "load_notes": load_notes,
        "size_mm": [round(float(x), 2) for x in m.extents],
        # Multi-part models (several separate solids) are legitimate, so the
        # shell count is reported but does not decide success.
        "ok": bool(after["watertight"] and after["winding_consistent"]),
    }
