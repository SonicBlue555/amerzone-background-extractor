"""Self-check for Amerzone scene/TST/LST/PAKF parsing using synthetic data.

Run:  python test_scenes.py
"""
import os
import struct
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import amerzonescenes as sc
import amerzonelib as az


def pack_pakf(name, data):
    """Build a PAKF archive using literal chunks (method 3)."""
    comp = bytearray()
    for i in range(0, len(data), 128):
        chunk = data[i:i + 128]
        comp.append(len(chunk) - 1)
        comp += chunk
    nm = name.encode("latin1")[:15].ljust(16, b"\0")
    return (b"PAKF" + struct.pack("<I", 36 + len(comp)) + nm
            + struct.pack("<III", 3, len(comp), len(data)) + bytes(comp))


def vr_header(kind):
    b = bytearray(16)
    b[0:4] = bytes.fromhex("ab84fa12")
    struct.pack_into("<I", b, 8, az.CHUNK_STATIC_3D if kind == "pano" else az.CHUNK_STATIC_2D)
    return bytes(b)


def test_pakf():
    payload = bytes(range(256)) * 2
    data = pack_pakf("AMERZONE.LST", payload)
    name, out = sc.unpack_pakf(data)
    assert name == "AMERZONE.LST" and out == payload
    # literal 'A' + back-reference offset 1, length 5 -> "AAAAAA"
    comp = bytes([0x00, ord("A"), 0x80 | 0x40 | 4, 0])
    header = (b"PAKF" + struct.pack("<I", 36 + len(comp))
              + b"X.PCX".ljust(16, b"\0")
              + struct.pack("<III", 3, len(comp), 6))
    name, out = sc.unpack_pakf(header + comp)
    assert name == "X.PCX" and out == b"AAAAAA", (name, out)
    for bad in (b"nope", data[:10], data[:-1]):
        try:
            sc.unpack_pakf(bad)
            raise AssertionError("bad PAKF accepted")
        except sc.SceneError:
            pass


def test_tst():
    b = struct.pack("<I", 2)
    b += struct.pack("<4f", 5, 2, 9, 4)      # x: 5..2 y: 9..4 -> [2,4,5,9]
    b += struct.pack("<4f", -1.5, 2.5, 3, -4)
    zones = sc.parse_tst_bytes(b)
    assert zones == [[2.0, 4.0, 5.0, 9.0], [-1.5, -4.0, 2.5, 3.0]], zones
    try:
        sc.parse_tst_bytes(b[:-1])
        raise AssertionError("truncated TST accepted")
    except sc.SceneError:
        pass


def test_lst():
    text = """
[bools] junk ignored because [warp] starts next
[bool]=foo
; comment with gotowarp ignore.vr
[warp]=A.VR,A.TST
[test]=-1
   gotowarp b.vr
[test]=0
   ifor=foo
   gotowarp B.vr
[test]=1
   gotowarp missing.vr
   gotowarp warp 413c.vr
[warp]=no_tst.vr
[test]=0
"""
    warps = sc.parse_lst(text)
    assert len(warps) == 2
    w0 = warps[0]
    assert w0["vr"] == "a.vr" and w0["tst"] == "a.tst"
    assert [(t["index"], [(l["target"], l["extra"]) for l in t["links"]]) for t in w0["tests"]] == [
        (-1, [("b.vr", None)]),
        (0, [("b.vr", None)]),
        (1, [("missing.vr", None), ("warp", "413c.vr")]),
    ], w0["tests"]
    assert warps[1]["vr"] == "no_tst.vr" and warps[1]["tst"] is None


def test_scan_scenes():
    with tempfile.TemporaryDirectory() as tmp:
        # plain .lst chapter
        ch = os.path.join(tmp, "01TEST")
        os.makedirs(ch)
        open(os.path.join(ch, "A.VR"), "wb").write(vr_header("static"))
        open(os.path.join(ch, "B.VR"), "wb").write(vr_header("pano"))
        open(os.path.join(ch, "C.VR"), "wb").write(vr_header("static"))
        tst = struct.pack("<I", 2) + struct.pack("<4f", 10, 20, 30, 40) + struct.pack("<4f", 1, 2, 3, 4)
        open(os.path.join(ch, "A.TST"), "wb").write(tst)
        open(os.path.join(ch, "AMERZONE.LST"), "wb").write(b"""
[bool]=x
[warp]=A.vr,A.tst
[test]=-1
  gotowarp B.vr
[test]=0
  gotowarp B.vr
[test]=1
  gotowarp missing.vr
[test]=2
  gotowarp C.vr
[warp]=B.vr
[test]=0
""")
        # packed .pak script chapter
        ch2 = os.path.join(tmp, "02PACK")
        os.makedirs(ch2)
        open(os.path.join(ch2, "D.VR"), "wb").write(vr_header("static"))
        open(os.path.join(ch2, "AMERZONE.PAK"), "wb").write(pack_pakf("AMERZONE.LST", b"""
[warp]=D.vr
[test]=0
  gotowarp A.vr
"""))
        data = sc.scan_scenes(tmp)
        assert [c["name"] for c in data["chapters"]] == ["01TEST", "02PACK"]
        idx = sc.scene_index(data)
        assert set(idx) == {"01TEST/a", "01TEST/b", "01TEST/c", "02PACK/d"}, idx.keys()
        a = idx["01TEST/a"]
        assert a["warped"] is True and a["vr_kind"] == "static"
        assert a["zones"] == [[10.0, 30.0, 20.0, 40.0], [1.0, 3.0, 2.0, 4.0]]
        assert a["tests"][0]["index"] == -1 and a["tests"][0]["rect"] is None
        assert a["tests"][0]["links"][0]["scene"] == "01TEST/b"
        assert a["tests"][2]["index"] == 1 and a["tests"][2]["rect"] == [1.0, 3.0, 2.0, 4.0]
        assert a["tests"][2]["links"][0]["scene"] is None
        # test index 2 has no zone in the 2-zone TST -> rect None but link resolved
        assert a["tests"][3]["rect"] is None and a["tests"][3]["links"][0]["scene"] == "01TEST/c"
        c = idx["01TEST/c"]
        assert c["warped"] is False and c["zones"] == [] and c["links"] == []
        b = idx["01TEST/b"]
        assert b["vr_kind"] == "pano" and b["warped"] is True
        d = idx["02PACK/d"]
        assert d["warped"] is True and len(d["links"]) == 1
        assert d["links"][0]["target"] == "a.vr" and d["links"][0]["scene"] is None
        assert len(data["unresolved"]) == 2
        assert {u["target"] for u in data["unresolved"]} == {"missing.vr", "a.vr"}


if __name__ == "__main__":
    test_pakf()
    test_tst()
    test_lst()
    test_scan_scenes()
    print("test_scenes OK")
