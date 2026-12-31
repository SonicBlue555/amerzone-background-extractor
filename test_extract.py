"""Real-data check for the Amerzone VR decoder.

Takes the installed Amerzone game folder as an argument or from AMERZONE_DIR;
no game data is included and there is no built-in path.

    python test_extract.py "<path-to-Amerzone>"
"""
import hashlib
import json
import os
import struct
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import amerzonelib as az
import amerzonescenes as sc
import extract_amerzone


def read_png(path):
    data = open(path, "rb").read()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    w, h = struct.unpack_from(">II", data, 16)
    return w, h


def main(argv):
    game = argv[1] if len(argv) > 1 else os.environ.get("AMERZONE_DIR")
    if not game:
        sys.exit("Amerzone game folder not set: pass it as an argument or set AMERZONE_DIR.")
    if not os.path.isdir(game):
        sys.exit("game folder not found: %s" % game)

    # Inventory of the 5-CD/1999 English GOG release
    counts = {"static": 0, "pano": 0, "invalid": 0}
    chapters = {}
    for dirpath, _dirnames, filenames in os.walk(game):
        for fn in filenames:
            if not fn.lower().endswith(".vr"):
                continue
            p = os.path.join(dirpath, fn)
            with open(p, "rb") as f:
                h = f.read(12)
            typ = struct.unpack_from("<I", h, 8)[0] if len(h) >= 12 else 0
            if h[:4] == bytes.fromhex("ab84fa12") and typ in (0xa0b1c200, 0xa0b1c400):
                kind = "pano" if typ == 0xa0b1c200 else "static"
                counts[kind] += 1
                rel = os.path.relpath(p, game)
                ch = rel.split(os.sep)[0] if os.sep in rel else "_root"
                chapters.setdefault(ch, {"pano": 0, "static": 0})[kind] += 1
            else:
                counts["invalid"] += 1
    assert counts == {"static": 230, "pano": 413, "invalid": 1}, counts
    assert chapters["01VR_PHARE"] == {"pano": 129, "static": 48}, chapters
    assert chapters["05VR_VILLAGEMARAIS"] == {"pano": 99, "static": 37}, chapters

    # Static sample (also has an animation chunk parsed as metadata)
    vr = az.decode_vr_file(os.path.join(game, "01VR_PHARE", "EJECTDISK.VR"))
    assert (vr["kind"], vr["width"], vr["height"], vr["quality"]) == ("static", 640, 480, 100)
    assert vr["animations"] == [{"name": "eject", "frames": 16,
                                 "declared_frames": 16, "restart_at_frame": None}], vr["animations"]
    assert hashlib.sha256(vr["rgb"]).hexdigest() == (
        "09a9af2fa00b93b764ea4e336cd6f5e8cff3b8b59f4c16a2d5027b68301619f0")

    # Panoramic sample: raw 256x6144 strip and 2048x1536 cubemap atlas
    vr = az.decode_vr_file(os.path.join(game, "07VRTEMPLE_VOLCAN", "WARP823.VR"))
    assert (vr["kind"], vr["width"], vr["height"]) == ("pano", 256, 6144)
    assert hashlib.sha256(vr["rgb"]).hexdigest() == (
        "93a0e569b46176e7677914bbc52221036f69a514f3a1c7b7f9ed018c0efea946")
    atlas = az.raw_to_cubemap_atlas(vr["rgb"], vr["width"], vr["height"])
    assert len(atlas) == 2048 * 1536 * 3
    assert hashlib.sha256(atlas).hexdigest() == (
        "74550c302f4e238f2ff28c79397220f03597b8759af3367c8deeab09121e5189")

    # The panorama that crashes OpenFVR's VrConverter still decodes here
    vr = az.decode_vr_file(os.path.join(game, "05VR_VILLAGEMARAIS", "WARP608.VR"))
    assert (vr["kind"], vr["width"], vr["height"]) == ("pano", 256, 6144)
    assert hashlib.sha256(vr["rgb"]).hexdigest() == (
        "cbd3743275d7bc60151f3b4d2de4be151ad7ae56d27ee67e98d607cfbbf8b266")

    # Dummy/invalid VR file (repeating 0x2104 pattern) is rejected cleanly
    try:
        az.decode_vr_file(os.path.join(game, "03VR_PUEBLO", "WARP422C.VR"))
        raise AssertionError("invalid VR accepted")
    except az.VRDecodeError:
        pass

    # Scene / script / TST metadata for all six chapter folders
    scene_data = sc.scan_scenes(game)
    assert len(scene_data["chapters"]) == 6
    assert len(scene_data["scenes"]) == 642
    zones = sum(len(s["zones"]) for s in scene_data["scenes"])
    links = [lk for s in scene_data["scenes"] for lk in s["links"]]
    assert zones == 1688, zones
    assert len(links) == 1395, len(links)
    assert sum(1 for lk in links if lk["scene"]) == 1312
    assert len(scene_data["unresolved"]) == 83
    by_id = sc.scene_index(scene_data)
    assert len(by_id["01VR_PHARE/options"]["zones"]) == 11
    assert len(by_id["01VR_PHARE/password"]["links"]) == 10  # merged duplicate warp
    # sample link: options test 0 -> interface.vr
    opt_links = [(lk["test"], lk["scene"]) for lk in by_id["01VR_PHARE/options"]["links"]]
    assert (0, "01VR_PHARE/interface") in opt_links, opt_links[:5]

    with tempfile.TemporaryDirectory() as tmp:
        ok, skipped, log_path = extract_amerzone.extract(game, tmp, only=["EJECTDISK"],
                                                         jobs=1, quiet=True)
        assert skipped == 0 and ok >= 1, (ok, skipped)
        png = os.path.join(tmp, "01VR_PHARE", "EJECTDISK.png")
        assert os.path.isfile(png)
        assert read_png(png) == (640, 480)
        man = json.load(open(os.path.join(tmp, "vrs.json"), encoding="utf-8"))
        assert man["count"] == ok
        assert any(v["source"] == "01VR_PHARE/EJECTDISK.VR" for v in man["vrs"])
        assert ("extracted %d VR files (0 skipped)" % ok) in open(log_path, encoding="utf-8").read()
    print("test_extract OK (643 valid VRs: 230 static + 413 pano; sample hashes matched; WARP608 decoded)")


if __name__ == "__main__":
    main(sys.argv)
