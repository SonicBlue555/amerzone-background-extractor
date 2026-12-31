"""Amerzone: The Explorer's Legacy (PC) scene/script/zone parsing.

Parses the Phoenix VR chapter files used by Amerzone (GOG 1999 PC release):
- PAKF compressed archives (method 3) holding .lst scripts / .pcx / .gif
- TST clickable-zone rectangles (static VR: pixels; panoramic VR: radians)
- LST chapter scripts: [warp] declarations, [test] blocks and gotowarp links

PAKF/LST/TST formats follow ScummVM's PhoenixVR engine (pakf.cpp,
region_set.cpp, script_v1.cpp) and OpenFVR's format notes, GPL-3.0:
    https://github.com/scummvm/scummvm
    https://github.com/Alys-Elica/OpenFVR
Pure Python (standard library only).
"""
import os
import re
import struct


class SceneError(Exception):
    pass


def unpack_pakf(data):
    """Decompress a PAKF archive -> (inner_name, uncompressed_bytes)."""
    if len(data) < 36 or data[:4] != b"PAKF":
        raise SceneError("not a PAKF archive")
    fsize = struct.unpack_from("<I", data, 4)[0]
    if fsize != len(data):
        raise SceneError("PAKF size mismatch (%d vs %d)" % (fsize, len(data)))
    name = data[8:24].split(b"\0", 1)[0].decode("latin1")
    method, csize, usize = struct.unpack_from("<III", data, 24)
    if method != 3:
        raise SceneError("unsupported PAKF method %d" % method)
    src = data[36:36 + csize]
    out = bytearray()
    p = 0
    n = len(src)
    while p < n:
        c = src[p]
        p += 1
        if c & 0x80:
            length = (c & 0x3F) + 1
            if c & 0x40:
                if p >= n:
                    raise SceneError("PAKF truncated offset")
                offset = src[p] + 1
                p += 1
            else:
                if p + 2 > n:
                    raise SceneError("PAKF truncated offset")
                offset = ((src[p] << 8) | src[p + 1]) + 1
                p += 2
            if offset > len(out):
                raise SceneError("PAKF invalid back-reference")
            for _ in range(length):
                out.append(out[-offset])
        else:
            length = c + 1
            if p + length > n:
                raise SceneError("PAKF truncated literals")
            out += src[p:p + length]
            p += length
    if len(out) != usize:
        raise SceneError("PAKF size mismatch (%d vs %d)" % (len(out), usize))
    return name, bytes(out)


def read_pakf(path):
    with open(path, "rb") as f:
        return unpack_pakf(f.read())


def parse_tst_bytes(data):
    """Parse a TST clickable-zone file into [[left, top, right, bottom], ...]."""
    if len(data) < 4:
        raise SceneError("TST too short")
    n = struct.unpack_from("<I", data, 0)[0]
    if 4 + n * 16 > len(data):
        raise SceneError("TST truncated")
    zones = []
    for i in range(n):
        a, b, c, d = struct.unpack_from("<4f", data, 4 + i * 16)
        zones.append([min(a, b), min(c, d), max(a, b), max(c, d)])
    return zones


def parse_tst(path):
    with open(path, "rb") as f:
        return parse_tst_bytes(f.read())


def _norm_name(s):
    s = s.strip().lower().replace("\\", "/")
    return s


def parse_lst(text):
    """Parse an Amerzone LST script into a list of warp dicts.

    Each warp: {vr, tst, line, tests: [{index, line, links: [
        {target, extra, line, text}]}]}
    Targets are lower-case names as written in the script (e.g. 'warp100.vr').
    """
    warps = []
    cur_warp = None
    cur_test = None
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue
        low = line.lower()
        if low.startswith("[warp]"):
            m = re.match(r"^\[warp\]\s*=\s*(.*)$", line, re.I)
            if not m:
                continue
            parts = [p.strip() for p in m.group(1).split(",")]
            vr = _norm_name(parts[0]) if parts else ""
            tst = _norm_name(parts[1]) if len(parts) > 1 and parts[1].strip() else None
            cur_warp = {"vr": vr, "tst": tst, "line": lineno, "tests": []}
            warps.append(cur_warp)
            cur_test = None
            continue
        if low.startswith("[test]"):
            m = re.match(r"^\[test\]\s*=\s*(-?\d+)", line, re.I)
            if m and cur_warp is not None:
                cur_test = {"index": int(m.group(1)), "line": lineno, "links": []}
                cur_warp["tests"].append(cur_test)
            continue
        if cur_warp is not None and cur_test is not None:
            for gm in re.finditer(r"gotowarp\s+([^\s;]+)(?:\s+([^\s;]+))?", line, re.I):
                cur_test["links"].append({
                    "target": _norm_name(gm.group(1)),
                    "extra": _norm_name(gm.group(2)) if gm.group(2) else None,
                    "line": lineno,
                    "text": line,
                })
    return warps


def _vr_kind(path):
    """Return 'static'/'pano'/None from a VR file header without decoding."""
    try:
        with open(path, "rb") as f:
            h = f.read(12)
    except OSError:
        return None
    if len(h) < 12 or h[:4] != bytes.fromhex("ab84fa12"):
        return None
    typ = struct.unpack_from("<I", h, 8)[0]
    if typ == 0xA0B1C400:
        return "static"
    if typ == 0xA0B1C200:
        return "pano"
    return None


def _find_chapter_script(chapter_dir):
    """Find the chapter script: plain *.lst, else *.pak containing a .lst."""
    names = sorted(os.listdir(chapter_dir))
    for fn in names:
        if fn.lower().endswith(".lst"):
            p = os.path.join(chapter_dir, fn)
            if os.path.isfile(p):
                with open(p, "rb") as f:
                    return fn, f.read().decode("latin1"), p
    for fn in names:
        if not fn.lower().endswith(".pak"):
            continue
        p = os.path.join(chapter_dir, fn)
        if not os.path.isfile(p):
            continue
        try:
            inner, out = read_pakf(p)
        except Exception:
            continue
        if inner.lower().endswith(".lst"):
            return inner, out.decode("latin1"), p + ":" + inner
    return None, None, None


def _resolve_target(chapter, link, vr_stems):
    """Return scene id for a gotowarp link if the target VR exists."""
    t = link["target"]
    stem = t[:-3] if t.lower().endswith(".vr") else t
    if stem in vr_stems:
        return "%s/%s" % (chapter, stem)
    extra = link.get("extra")
    if extra:
        # original scripts sometimes contain "gotowarp warp 413c.vr"
        combined = (stem + extra).lower()
        if combined.endswith(".vr"):
            combined = combined[:-3]
        if combined in vr_stems:
            return "%s/%s" % (chapter, combined)
    return None


def scan_scenes(game_dir):
    """Scan chapter folders and build scenes from VR/TST/LST data.

    Returns {"chapters": [...], "scenes": [...], "unresolved": [...]}.
    Each scene corresponds to a valid VR file (warped or not):
      id, chapter, stem, vr (actual filename), vr_rel, vr_kind,
      warped (bool), script (source description or None), tst, zones, tests, links
    Zone rects are [left, top, right, bottom] in pixels (static) or radians
    (panoramic) as stored in the TST file.
    """
    game_dir = os.path.abspath(game_dir)
    top_dirs = sorted(d for d in os.listdir(game_dir)
                      if os.path.isdir(os.path.join(game_dir, d)))
    chapters = []
    scenes = []
    unresolved = []
    for chapter in top_dirs:
        cdir = os.path.join(game_dir, chapter)
        try:
            names = sorted(os.listdir(cdir))
        except OSError:
            continue
        vr_files = {}
        for fn in names:
            if fn.lower().endswith(".vr"):
                kind = _vr_kind(os.path.join(cdir, fn))
                stem = fn[:-3].lower()
                vr_files[stem] = {"file": fn, "kind": kind}
        if not vr_files:
            continue
        script_name, script_text, script_src = _find_chapter_script(cdir)
        warps = parse_lst(script_text) if script_text else []
        tst_cache = {}

        def get_zones(tst_name):
            if not tst_name:
                return []
            stem = tst_name[:-4] if tst_name.lower().endswith(".tst") else tst_name
            if stem in tst_cache:
                return tst_cache[stem]
            # find file case-insensitively
            path = None
            for fn in names:
                if fn.lower() == stem + ".tst":
                    path = os.path.join(cdir, fn)
                    break
            zones = parse_tst(path) if path else []
            tst_cache[stem] = zones
            return zones

        chapter_scenes = []
        warped_stems = set()
        valid_stems = {stem for stem, info in vr_files.items() if info["kind"]}
        # A few VR files are declared by more than one [warp] (e.g. password.vr);
        # merge their tests/links into one scene entry.
        warps_by_stem = {}
        for warp in warps:
            vr = warp["vr"]
            stem = vr[:-3] if vr.lower().endswith(".vr") else vr
            info = vr_files.get(stem)
            if info is None or info["kind"] is None:
                continue  # virtual warp or VR file absent
            warps_by_stem.setdefault(stem, []).append(warp)
        for stem, stem_warps in warps_by_stem.items():
            info = vr_files[stem]
            warped_stems.add(stem)
            zones = get_zones(stem_warps[0]["tst"])
            tests_by_idx = {}
            test_order = []
            links = []
            for warp in stem_warps:
                for t in warp["tests"]:
                    idx = t["index"]
                    if idx not in tests_by_idx:
                        rect = zones[idx] if 0 <= idx < len(zones) else None
                        tests_by_idx[idx] = {"index": idx, "rect": rect, "links": []}
                        test_order.append(idx)
                    tlinks = tests_by_idx[idx]["links"]
                    for lk in t["links"]:
                        target_scene = _resolve_target(chapter, lk, valid_stems)
                        seen = any(x["target"] == lk["target"] and x["scene"] == target_scene
                                   for x in tlinks)
                        if seen:
                            continue
                        item = {"target": lk["target"], "scene": target_scene,
                                "line": lk["line"]}
                        tlinks.append(item)
                        links.append({"test": idx, "target": lk["target"],
                                      "scene": target_scene, "line": lk["line"]})
                        if target_scene is None:
                            unresolved.append({"chapter": chapter, "scene": stem,
                                               "test": idx, "target": lk["target"],
                                               "line": lk["line"]})
            tests = [tests_by_idx[i] for i in test_order]
            chapter_scenes.append({
                "id": "%s/%s" % (chapter, stem),
                "chapter": chapter,
                "stem": stem,
                "vr": info["file"],
                "vr_rel": "%s/%s" % (chapter, info["file"]),
                "vr_kind": info["kind"],
                "warped": True,
                "script": script_src,
                "warp_line": stem_warps[0]["line"],
                "warp_lines": [w["line"] for w in stem_warps],
                "tst": stem_warps[0]["tst"],
                "zones": zones,
                "tests": tests,
                "links": links,
            })
        # VR files with no warp entry still get a scene entry (no zones/links)
        for stem, info in sorted(vr_files.items()):
            if stem in warped_stems or info["kind"] is None:
                continue
            chapter_scenes.append({
                "id": "%s/%s" % (chapter, stem),
                "chapter": chapter,
                "stem": stem,
                "vr": info["file"],
                "vr_rel": "%s/%s" % (chapter, info["file"]),
                "vr_kind": info["kind"],
                "warped": False,
                "script": script_src,
                "warp_line": None,
                "tst": None,
                "zones": [],
                "tests": [],
                "links": [],
            })
        chapter_scenes.sort(key=lambda s: s["stem"])
        scenes.extend(chapter_scenes)
        chapters.append({
            "name": chapter,
            "script": script_src,
            "vr_files": len(vr_files),
            "warps": len(warps),
            "scenes": len(chapter_scenes),
            "warped_scenes": len(warped_stems),
            "zones": sum(len(s["zones"]) for s in chapter_scenes),
            "links": sum(len(s["links"]) for s in chapter_scenes),
            "unresolved": sum(1 for u in unresolved if u["chapter"] == chapter),
        })
    return {"chapters": chapters, "scenes": scenes, "unresolved": unresolved}


def scene_index(scene_data):
    """Return scenes keyed by scene id."""
    return {s["id"]: s for s in scene_data["scenes"]}
