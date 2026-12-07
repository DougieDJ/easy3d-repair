#!/usr/bin/env python3
"""Command-line use:  python repair_cli.py model.stl [more.stl ...]

Writes <name>_fixed.stl next to each input."""
import argparse
import json
from pathlib import Path

from repair_core import repair_mesh


def main():
    ap = argparse.ArgumentParser(description="Repair 3D-print meshes")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--max-hole-mm", type=float, default=None,
                    help="leave holes larger than this open (default: fill all)")
    ap.add_argument("--keep-small-parts", action="store_true",
                    help="do not delete tiny separate shells")
    a = ap.parse_args()
    for f in a.files:
        p = Path(f)
        out = p.with_name(p.stem + "_fixed.stl")
        print(f"\n=== {p.name}")
        rep = repair_mesh(str(p), str(out), max_hole_mm=a.max_hole_mm,
                          min_shell_faces=0 if a.keep_small_parts else 500)
        print(json.dumps({k: rep[k] for k in ("steps", "ok")}, indent=2))
        print("->", out)


if __name__ == "__main__":
    main()
