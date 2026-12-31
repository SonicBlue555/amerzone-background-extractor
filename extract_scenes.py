#!/usr/bin/env python3
"""Extract Amerzone scene/script metadata to scenes.json.

Usage:
    python extract_scenes.py <game_folder> <output_folder>

Reads the chapter LST scripts (plain or inside PAKF .pak archives), TST
clickable-zone files and VR headers, and writes <output_folder>/scenes.json
with warps, clickable rectangles, gotowarp links and VR kinds.
Pure Python 3, standard library only.
"""
import json
import os
import sys
import time

import amerzonescenes


def extract_scenes(game_dir, out_dir):
    """Scan scripts/TST/VR headers and write <out_dir>/scenes.json."""
    t0 = time.time()
    data = amerzonescenes.scan_scenes(game_dir)
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "scenes.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    return data, path, time.time() - t0


def main(argv):
    if len(argv) != 3 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0 if len(argv) == 2 and argv[1] in ("-h", "--help") else 1
    game_dir, out_dir = argv[1], argv[2]
    if not os.path.isdir(game_dir):
        print("Error: game folder not found: %s" % game_dir)
        return 1
    data, path, elapsed = extract_scenes(game_dir, out_dir)
    scenes = data["scenes"]
    links = [lk for s in scenes for lk in s["links"]]
    print("scenes %d (%d warped, %d implicit), zones %d, links %d (%d resolved, %d unresolved) -> %s (%.1fs)" % (
        len(scenes), sum(1 for s in scenes if s["warped"]),
        sum(1 for s in scenes if not s["warped"]),
        sum(len(s["zones"]) for s in scenes), len(links),
        sum(1 for lk in links if lk["scene"]), len(data["unresolved"]),
        path, elapsed))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
