"""Self-check for the Amerzone Phoenix VR decoder using synthetic VR data.

No game data is needed:  python test_decoder.py
"""
import json
import os
import struct
import sys
import tempfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import amerzonelib as az
import extract_amerzone
import run_amerzone


def reverse8(v):
    return az.REV8[v & 0xFF]


def make_vr_data(blocks_dc):
    """Build a DC-only VR image payload for blocks_dc=[(Y,Cb,Cr), ...]."""
    # Minimal Huffman frequency header: symbol 0 with frequency 1, then the
    # sentinel symbol 256 (frequency 1) added by load_huffman.  Both get
    # 1-bit codes: symbol 0 -> bit 0, symbol 256 -> bit 1.
    huff_header = bytes([0x00, 0x00, 0x01, 0x00])
    # one 0 bit per channel for the AC end-of-block symbol
    nbits = len(blocks_dc) * 3
    ac_code_bytes = b"\x00" * ((nbits + 7) // 8)
    huff = huff_header + ac_code_bytes
    dc_bytes = bytearray()
    for y, cb, cr in blocks_dc:
        dc_bytes.append(reverse8(y))
        dc_bytes.append(reverse8(cb))
        dc_bytes.append(reverse8(cr))
    # ScummVM layout: [huffSize][u32][huff bytes][dcOffset=0][4 bytes AC
    # area][DC stream].
    return (struct.pack("<II", len(huff), 0) + huff
            + struct.pack("<I", 0)
            + b"\x00\x00\x00\x00" + bytes(dc_bytes))


def make_anim_chunk(name="eject", frames=1, restart=-1):
    payload = name.encode("latin1").ljust(32, b"\0") + struct.pack("<I", frames)
    for i in range(frames):
        body = bytes([i]) * 4
        payload += struct.pack("<II", az.CHUNK_ANIMATION_BLOCK, 8 + len(body)) + body
    if restart >= 0:
        payload += struct.pack("<II", az.CHUNK_ANIMATION_RESTART, 12) + struct.pack("<i", restart)
    return struct.pack("<II", az.CHUNK_ANIMATION, 8 + len(payload)) + payload


def make_vr_file(kind, blocks_dc, quality=100, anim_chunk=None):
    chunk_id = az.CHUNK_STATIC_3D if kind == "pano" else az.CHUNK_STATIC_2D
    vr_data = make_vr_data(blocks_dc)
    chunk_size = 16 + len(vr_data)
    anim = anim_chunk or b""
    fsize = 8 + chunk_size + len(anim)
    data = bytearray()
    data += struct.pack("<II", az.CHUNK_VR, fsize)
    data += struct.pack("<II", chunk_id, chunk_size)
    data += struct.pack("<II", quality, len(vr_data))
    data += vr_data
    data += anim
    return bytes(data)


def read_png(path):
    data = open(path, "rb").read()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, w, h = 8, b"", None, None
    while pos < len(data):
        n = struct.unpack_from(">I", data, pos)[0]
        tag = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + n]
        pos += 12 + n
        if tag == b"IHDR":
            w, h, depth, ctype = struct.unpack_from(">IIBB", body, 0)
            assert depth == 8 and ctype == 2
        elif tag == b"IDAT":
            idat += body
        elif tag == b"IEND":
            break
    raw = zlib.decompress(idat)
    stride = w * 3 + 1
    rows = []
    for y in range(h):
        assert raw[y * stride] == 0
        rows.append(raw[y * stride + 1:(y + 1) * stride])
    return w, h, rows


def test_bitreader():
    br = az.BitReader(bytes([0b10110010, 0b01101001]))
    assert br.get_bits(3) == 0b101
    assert br.peek_bits(4) == 0b1001
    br.skip(2)
    assert br.get_bits(5) == 0b01001
    # 6 bits left in the second byte, then zero padding beyond EOF
    assert br.get_bits(8) == 0b10100100
    assert br.get_bits(8) == 0
    assert az._reverse_bits(0b110, 3) == 0b011
    assert az._read_int(0b10, 2) == 2
    assert az._read_int(0b01, 2) == -2
    assert az._read_int(1, 1) == 1
    assert az._read_int(0, 1) == -1
    assert az._tdiv(-10, 3) == -3 and az._tdiv(10, 3) == 3


def test_dc_image_decode():
    # 16x16 = 4 blocks with known DC values (quality 100 => DC maps 1:1 to Y/Cb/Cr)
    blocks = [(0, 0, 0), (10, 10, 10), (-10, -10, -10), (127, -128, 127)]
    vr_data = make_vr_data(blocks)
    rgb = az.decode_vr_image(vr_data, 100, 16, 16)
    assert len(rgb) == 16 * 16 * 3

    def px(x, y):
        o = (y * 16 + x) * 3
        return tuple(rgb[o:o + 3])

    assert px(1, 1) == (128, 128, 128), px(1, 1)
    assert px(9, 1) == (154, 127, 158), px(9, 1)
    assert px(1, 9) == (102, 129, 98), px(1, 9)
    assert px(9, 9) == (255, 196, 0), px(9, 9)


def test_parse_vr_and_animations():
    # 640x480 = 80x60 blocks of neutral grey DC (0,0,0) -> (128,128,128)
    blocks = [(0, 0, 0)] * (80 * 60)
    anim = make_anim_chunk("eject", frames=2, restart=1)
    data = make_vr_file("static", blocks, quality=100, anim_chunk=anim)
    vr = az.parse_vr(data)
    assert vr["kind"] == "static" and vr["width"] == 640 and vr["height"] == 480
    assert vr["quality"] == 100
    assert vr["rgb"][:3] == bytes([128, 128, 128])
    assert vr["rgb"][-3:] == bytes([128, 128, 128])
    assert vr["animations"] == [{"name": "eject", "frames": 2,
                                 "declared_frames": 2, "restart_at_frame": 1}], vr["animations"]

    # bad magic / truncated data raise VRDecodeError
    try:
        az.parse_vr(b"\x21\x04\x21\x04" * 8)
        raise AssertionError("bad magic accepted")
    except az.VRDecodeError:
        pass
    try:
        az.parse_vr(data[:20])
        raise AssertionError("truncated VR accepted")
    except az.VRDecodeError:
        pass


def test_cubemap_atlas():
    raw = bytearray(256 * 6144 * 3)
    # each 256x256 tile gets a unique grey value: face*4 + tile
    for face in range(6):
        for tile in range(4):
            val = face * 4 + tile
            y0 = face * 1024 + tile * 256
            row = bytes([val]) * (256 * 3)
            for y in range(256):
                start = (y0 + y) * 256 * 3
                raw[start:start + 256 * 3] = row
    atlas = az.raw_to_cubemap_atlas(bytes(raw), 256, 6144)
    assert len(atlas) == 2048 * 1536 * 3

    def sample(px, py):
        o = (py * 2048 + px) * 3
        return atlas[o]

    cells = [(1, 2), (0, 1), (1, 0), (2, 1), (1, 1), (3, 1)]
    # source tile order: TL(0), TR(1), BR(2), BL(3) -> atlas quadrants TL,TR,BR,BL
    quad = [(0, 0, 0), (256, 0, 1), (256, 256, 2), (0, 256, 3)]
    for face, (col, row) in enumerate(cells):
        for qx, qy, tile in quad:
            x = col * 512 + qx + 10
            y = row * 512 + qy + 10
            assert sample(x, y) == face * 4 + tile, (face, tile, sample(x, y))
    # unused cells stay black (e.g. top-left cell)
    assert sample(10, 10) == 0 and sample(2048 - 10, 10) == 0
    try:
        az.raw_to_cubemap_atlas(b"\0" * (640 * 480 * 3), 640, 480)
        raise AssertionError("static image accepted as pano")
    except ValueError:
        pass


def test_extract_cli():
    # small synthetic static VR (all grey) + one invalid VR file
    data = make_vr_file("static", [(0, 0, 0)] * (80 * 60))
    with tempfile.TemporaryDirectory() as tmp:
        game = os.path.join(tmp, "game")
        os.makedirs(os.path.join(game, "01TEST"))
        open(os.path.join(game, "01TEST", "SAMPLE.VR"), "wb").write(data)
        open(os.path.join(game, "01TEST", "BROKEN.VR"), "wb").write(b"\x21\x04" * 32)
        out = os.path.join(tmp, "out")
        ok, skipped, log_path = extract_amerzone.extract(game, out, only=["SAMPLE"],
                                                         jobs=1, quiet=True)
        assert (ok, skipped) == (1, 0), (ok, skipped)
        w, h, rows = read_png(os.path.join(out, "01TEST", "SAMPLE.png"))
        assert (w, h) == (640, 480)
        assert rows[0][0:3] == bytes([128, 128, 128])
        man = json.load(open(os.path.join(out, "vrs.json"), encoding="utf-8"))
        assert man["count"] == 1 and man["vrs"][0]["source"] == "01TEST/SAMPLE.VR"
        assert man["vrs"][0]["output"] == "01TEST/SAMPLE.png"
        # full run (no --only) skips the broken VR file
        out2 = os.path.join(tmp, "out2")
        ok2, skipped2, _ = extract_amerzone.extract(game, out2, jobs=1, quiet=True)
        assert (ok2, skipped2) == (1, 1), (ok2, skipped2)
        # one-step pipeline (extract + scenes; gallery needs Pillow, tested separately)
        out3 = os.path.join(tmp, "pipeline")
        res = run_amerzone.run_pipeline(game, out3, jobs=1, make_gallery=False)
        assert (res["extracted"], res["skipped"]) == (1, 1), res
        assert res["scenes"] == 1 and res["zones"] == 0, res
        assert res["gallery"] is None
        assert os.path.isfile(os.path.join(out3, "scenes.json"))
        assert os.path.isfile(os.path.join(out3, "vrs.json"))
        assert os.path.isfile(os.path.join(out3, "01TEST", "SAMPLE.png"))


if __name__ == "__main__":
    test_bitreader()
    test_dc_image_decode()
    test_parse_vr_and_animations()
    test_cubemap_atlas()
    test_extract_cli()
    print("test_decoder OK")
