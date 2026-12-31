#!/usr/bin/env python3
"""Extract Amerzone: The Explorer's Legacy (1999 PC) VR backgrounds to PNG.

Usage:
    python extract_amerzone.py <game_folder> <output_folder> [--only NAME,...] [--jobs N] [--raw-panos]

<game_folder> is the installed game folder (e.g. GOG's Amerzone directory).
Every valid .vr file is decoded with the built-in Phoenix VR decoder:
- static files -> 640x480 PNG
- panoramic files -> 2048x1536 cubemap-atlas PNG (or 256x6144 strip with --raw-panos)

Writes PNGs next to the same relative chapter folders, plus vrs.json and
extract_log.txt.  Requires only Python 3 (standard library).  No game data is
included.
"""
import concurrent.futures
import json
import os
import struct
import sys
import time
import zlib

import amerzonelib

TITLE = "Amerzone VR Background Extractor"


def write_png(path, w, h, rgb):
    """Write top-first RGB bytes as an 8-bit opaque RGB PNG."""
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)))
        f.write(chunk(b"IDAT", zlib.compress(bytes(raw), 6)))
        f.write(chunk(b"IEND", b""))


def scan_vrs(game_dir):
    """Find .vr files under game_dir, returning sorted relative paths."""
    out = []
    for dirpath, _dirnames, filenames in os.walk(game_dir):
        for fn in filenames:
            if fn.lower().endswith(".vr"):
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, game_dir)
                out.append(rel)
    return sorted(out, key=lambda p: (p.lower().split(os.sep)[0], p.lower()))


def _worker(task):
    rel, game_dir, out_dir, raw_panos = task
    src = os.path.join(game_dir, rel)
    rel_out = rel[:-3] + ".png"
    dst = os.path.join(out_dir, rel_out)
    t0 = time.time()
    try:
        vr = amerzonelib.decode_vr_file(src)
        if vr["kind"] == "pano" and not raw_panos:
            w, h = 2048, 1536
            rgb = amerzonelib.raw_to_cubemap_atlas(vr["rgb"], vr["width"], vr["height"])
        else:
            w, h = vr["width"], vr["height"]
            rgb = vr["rgb"]
        write_png(dst, w, h, rgb)
        chapter = rel.split(os.sep)[0] if os.sep in rel else ""
        return {
            "ok": True, "source": rel.replace(os.sep, "/"),
            "chapter": chapter, "file": os.path.basename(src),
            "kind": vr["kind"], "width": vr["width"], "height": vr["height"],
            "quality": vr["quality"],
            "animations": vr["animations"],
            "output": rel_out.replace(os.sep, "/"),
            "output_size": [w, h], "seconds": round(time.time() - t0, 2),
        }
    except Exception as e:
        return {"ok": False, "source": rel.replace(os.sep, "/"),
                "error": "%s: %s" % (type(e).__name__, e),
                "seconds": round(time.time() - t0, 2)}


def extract(game_dir, out_dir, only=None, jobs=None, raw_panos=False, quiet=False, progress=None):
    game_dir = os.path.abspath(game_dir)
    out_dir = os.path.abspath(out_dir)
    rels = scan_vrs(game_dir)
    if not rels:
        raise ValueError("no .vr files found in %s (not an installed Amerzone folder?)" % game_dir)
    if only:
        wanted = {x.lower() for x in only}
        rels = [r for r in rels
                if os.path.splitext(os.path.basename(r))[0].lower() in wanted]
    if not jobs or jobs < 1:
        jobs = min(os.cpu_count() or 1, 8)
    os.makedirs(out_dir, exist_ok=True)
    tasks = [(rel, game_dir, out_dir, raw_panos) for rel in rels]
    results = []
    log = []
    if jobs == 1:
        iterator = map(_worker, tasks)
    else:
        pool = concurrent.futures.ProcessPoolExecutor(max_workers=jobs)
        iterator = pool.map(_worker, tasks)
    try:
        for i, res in enumerate(iterator, 1):
            results.append(res)
            if res["ok"]:
                line = "ok   %s (%s %dx%d, %.2fs)" % (
                    res["source"], res["kind"], res["width"], res["height"], res["seconds"])
            else:
                line = "skip %s: %s" % (res["source"], res["error"])
            log.append(line)
            if not quiet:
                print("[%d/%d] %s" % (i, len(tasks), line), flush=True)
            if progress is not None:
                try:
                    progress(i, len(tasks), res)
                except Exception:
                    pass
    finally:
        if jobs != 1:
            pool.shutdown()
    good = [r for r in results if r["ok"]]
    bad = [r for r in results if not r["ok"]]
    manifest = {
        "game": "Amerzone: The Explorer's Legacy",
        "decoder": "amerzonelib (ScummVM PhoenixVR reference)",
        "count": len(good),
        "skipped": len(bad),
        "vrs": good,
    }
    with open(os.path.join(out_dir, "vrs.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)
    log.append("extracted %d VR files (%d skipped) -> %s" % (len(good), len(bad), out_dir))
    log_path = os.path.join(out_dir, "extract_log.txt")
    with open(log_path, "w", encoding="utf-8") as f:
        f.write("\n".join(log) + "\n")
    return len(good), len(bad), log_path


def main(argv):
    args = []
    only = None
    jobs = None
    raw_panos = False
    i = 1
    while i < len(argv):
        a = argv[i]
        if a in ("-h", "--help"):
            print(__doc__)
            return 0
        if a == "--only" and i + 1 < len(argv):
            only = [x for x in argv[i + 1].split(",") if x]
            i += 2
            continue
        if a.startswith("--only="):
            only = [x for x in a.split("=", 1)[1].split(",") if x]
        elif a == "--jobs" and i + 1 < len(argv):
            jobs = int(argv[i + 1])
            i += 2
            continue
        elif a.startswith("--jobs="):
            jobs = int(a.split("=", 1)[1])
        elif a == "--raw-panos":
            raw_panos = True
        elif a.startswith("--"):
            print("Unknown option: %s" % a)
            print(__doc__)
            return 1
        else:
            args.append(a)
        i += 1
    if len(args) != 2:
        print(__doc__)
        return 1
    game_dir, out_dir = args
    if not os.path.isdir(game_dir):
        print("Error: game folder not found: %s" % game_dir)
        return 1
    try:
        ok, skipped, log_path = extract(game_dir, out_dir, only=only, jobs=jobs,
                                        raw_panos=raw_panos)
    except Exception as e:
        print("Error: %s" % e)
        return 1
    print("extracted %d VR files (%d skipped) -> %s" % (ok, skipped, out_dir))
    print("log:", log_path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
