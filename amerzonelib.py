"""Amerzone: The Explorer's Legacy (1999 PC) Phoenix VR file decoding.

Pure Python (standard library only) reader/decoder for the 4X Technologies
Phoenix VR files used by Amerzone.

VR file format and DCT/Huffman decoding follow ScummVM's PhoenixVR engine
(``engines/phoenixvr/vr.cpp``, ``video/4xm_utils.cpp``,
``common/compression/huffman.h``), GPL-3.0:
    https://github.com/scummvm/scummvm
Format notes also cross-checked against OpenFVR (Alys-Elica):
    https://github.com/Alys-Elica/OpenFVR

Only Python 3 is needed (no third-party packages).
"""
import struct

# Chunk ids (little-endian in the file)
CHUNK_VR = 0x12FA84AB
CHUNK_STATIC_2D = 0xA0B1C400
CHUNK_STATIC_3D = 0xA0B1C200
CHUNK_ANIMATION = 0xA0B1C201
CHUNK_ANIMATION_BLOCK = 0xA0B1C211
CHUNK_ANIMATION_RESTART = 0xA0B1C221
# "HEAD" ASCII magic (newer engine)
V2_CHUNK_VR = 0x44414548
V2_CHUNK_STATIC_2D = 0x43505453   # STPC
V2_CHUNK_STATIC_3D = 0x50575453   # STWP
V2_CHUNK_ANIMATION = 0x50574E41   # ANWP
V2_CHUNK_ANIMATION_BLOCK = 0x4D415246  # FRAM
V2_CHUNK_ANIMATION_RESTART = 0x504D554A  # JUMP

STATIC_W = 640
STATIC_H = 480
VRT_W = 256
VRT_H = 6144
FACE = 512
TILE = 256

ZIGZAG = [
    0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4,
    5, 12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7,
    14, 21, 28, 35, 42, 49, 56, 57, 50, 43, 36, 29, 22,
    15, 23, 30, 37, 44, 51, 58, 59, 52, 45, 38, 31, 39,
    46, 53, 60, 61, 54, 47, 55, 62, 63,
]

QY = [
    16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55,
    14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29, 51, 87, 80, 62,
    18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
    49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99,
]
QUV = [
    17, 18, 24, 47, 99, 99, 99, 99, 18, 21, 26, 66, 99, 99, 99, 99,
    24, 26, 56, 99, 99, 99, 99, 99, 47, 66, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99,
]
Q = [
    0x4000, 0x58C5, 0x539F, 0x4B42, 0x4000, 0x3249, 0x22A3, 0x11A8,
    0x58C5, 0x7B21, 0x73FC, 0x6862, 0x58C5, 0x45BF, 0x300B, 0x187E,
    0x539F, 0x73FC, 0x6D41, 0x6254, 0x539F, 0x41B3, 0x2D41, 0x1712,
    0x4B42, 0x6862, 0x6254, 0x587E, 0x4B42, 0x3B21, 0x28BA, 0x14C3,
    0x4000, 0x58C5, 0x539F, 0x4B42, 0x4000, 0x3249, 0x22A3, 0x11A8,
    0x3249, 0x45BF, 0x41B3, 0x3B21, 0x3249, 0x2782, 0x1B37, 0x0DE0,
    0x22A3, 0x300B, 0x2D41, 0x28BA, 0x22A3, 0x1B37, 0x12BF, 0x098E,
    0x11A8, 0x187E, 0x1712, 0x14C3, 0x11A8, 0x0DE0, 0x098E, 0x04DF,
]

FIX_1_082392200 = 70936
FIX_1_414213562 = 92682
FIX_1_847759065 = 121095
FIX_2_613125930 = 171254


class VRDecodeError(Exception):
    pass


def _rev8_table():
    out = []
    for v in range(256):
        r = 0
        x = v
        for _ in range(8):
            r = (r << 1) | (x & 1)
            x >>= 1
        out.append(r)
    return out


REV8 = _rev8_table()
REV_TABLES = {n: [0] * (1 << n) for n in range(1, 16)}
for _n in range(1, 16):
    for _v in range(1 << _n):
        _r = 0
        _x = _v
        for _ in range(_n):
            _r = (_r << 1) | (_x & 1)
            _x >>= 1
        REV_TABLES[_n][_v] = _r


def _reverse_bits(value, n):
    if n == 0:
        return 0
    if n == 8:
        return REV8[value & 0xFF]
    if 1 <= n < 16:
        return REV_TABLES[n][value & ((1 << n) - 1)]
    r = 0
    for _ in range(n):
        r = (r << 1) | (value & 1)
        value >>= 1
    return r


def _read_int(value, n):
    if n == 0:
        return 0
    if not (value & (1 << (n - 1))):
        value += 1 - (1 << n)
    return value


def _tdiv(a, b):
    """C++ truncating integer division."""
    q = abs(a) // abs(b)
    return -q if (a < 0) != (b < 0) else q


class BitReader:
    """MSB-first bit reader with zero padding past EOF (ScummVM BitStream8MSB)."""

    __slots__ = ("data", "size", "bytepos", "buf", "bits")

    def __init__(self, data, offset=0, size=None):
        self.data = data
        self.size = len(data) if size is None else size
        self.bytepos = offset
        self.buf = 0
        self.bits = 0

    def _fill(self, k):
        data = self.data
        n = self.size
        bp = self.bytepos
        buf = self.buf
        bits = self.bits
        while bits < k:
            if bp < n:
                buf = (buf << 8) | data[bp]
            else:
                buf <<= 8
            bp += 1
            bits += 8
        self.bytepos = bp
        self.buf = buf
        self.bits = bits

    def get_bits(self, k):
        if k == 0:
            return 0
        if self.bits < k:
            self._fill(k)
        sh = self.bits - k
        v = (self.buf >> sh) & ((1 << k) - 1)
        self.bits = sh
        self.buf &= (1 << sh) - 1 if sh else 0
        return v

    def peek_bits(self, k):
        if self.bits < k:
            self._fill(k)
        return (self.buf >> (self.bits - k)) & ((1 << k) - 1)

    def skip(self, k):
        if k <= 0:
            return
        if self.bits < k:
            self._fill(k)
        sh = self.bits - k
        self.bits = sh
        self.buf &= (1 << sh) - 1 if sh else 0


def _build_huffman(freqs, symbols):
    """Canonical Huffman tree construction ported from ScummVM Huffman."""
    n = len(freqs)
    codes = [0] * n
    lengths = [0] * n
    syms = [[-1, -1, f] for f in freqs]  # zero, one, freq

    def append_bit(top, bit):
        queue = [top]
        qh = 0
        while qh < len(queue):
            idx = queue[qh]
            qh += 1
            if idx < n:
                if bit:
                    codes[idx] |= 1 << lengths[idx]
                lengths[idx] += 1
            else:
                queue.append(syms[idx][0])
                queue.append(syms[idx][1])

    while True:
        s1 = -1
        s2 = -1
        for idx, sym in enumerate(syms):
            f = sym[2]
            if f != 0:
                if s1 != -1 and f >= syms[s1][2]:
                    if s2 == -1 or f < syms[s2][2]:
                        s2 = idx
                else:
                    s2 = s1
                    s1 = idx
        if s2 == -1:
            break
        total = syms[s1][2] + syms[s2][2]
        syms[s1][2] = 0
        syms[s2][2] = 0
        syms.append([s1, s2, total])
        append_bit(s1, 0)
        append_bit(s2, 1)
    return codes, lengths


class HuffmanDecoder:
    """Canonical Huffman decoder matching ScummVM's prefix-table decoder."""

    __slots__ = ("prefix_sym", "prefix_len", "long_codes")

    def __init__(self, codes, lengths, symbols):
        self.prefix_sym = [-1] * 256
        self.prefix_len = [0] * 256
        maxlen = max(lengths) if lengths else 0
        self.long_codes = [[] for _ in range(max(maxlen - 8, 0))]
        for i, length in enumerate(lengths):
            if length == 0:
                continue
            code = codes[i]
            symbol = symbols[i]
            if length <= 8:
                start = code << (8 - length)
                end = start | ((1 << (8 - length)) - 1)
                for j in range(start, end + 1):
                    self.prefix_sym[j] = symbol
                    self.prefix_len[j] = length
            else:
                self.long_codes[length - 9].append((code, symbol))

    def get_symbol(self, bits):
        code8 = bits.peek_bits(8)
        length = self.prefix_len[code8]
        if length:
            bits.skip(length)
            return self.prefix_sym[code8]
        bits.skip(8)
        code = code8
        for lst in self.long_codes:
            code = (code << 1) | bits.get_bits(1)
            for expected, symbol in lst:
                if code == expected:
                    return symbol
        raise VRDecodeError("unknown Huffman code")


def load_huffman(huff, offset=0):
    """Parse ScummVM's compressed frequency table and build a decoder."""
    n = len(huff)
    freqs = []
    symbols = []
    freq_first = huff[offset]
    offset += 1
    while True:
        if offset >= n:
            raise VRDecodeError("Huffman table truncated")
        freq_last = huff[offset]
        offset += 1
        if freq_first <= freq_last:
            count = freq_last - freq_first + 1
            if offset + count > n:
                raise VRDecodeError("Huffman frequencies truncated")
            for idx in range(freq_first, freq_last + 1):
                freq = huff[offset]
                offset += 1
                if freq != 0:
                    freqs.append(freq)
                    symbols.append(idx)
        if offset >= n:
            raise VRDecodeError("Huffman table truncated")
        freq_first = huff[offset]
        offset += 1
        if freq_first == 0:
            break
    freqs.append(1)
    symbols.append(256)  # sentinel symbol
    codes, lengths = _build_huffman(freqs, symbols)
    return HuffmanDecoder(codes, lengths, symbols), offset


def quant_tables(quality):
    if quality == 0:
        raise VRDecodeError("invalid quality 0")
    if quality < 0:
        q = 5000
    else:
        if quality > 100:
            quality = 100
        if quality >= 50:
            q = 2 * (100 - quality)
        else:
            q = 5000 // quality
    qy = [0] * 64
    qc = [0] * 64
    for i in range(64):
        v = (QY[i] * q + 50) // 100
        if v > 255:
            v = 255
        elif v < 8:
            v = 8
        qy[i] = (v * Q[i]) >> 13
        v = (QUV[i] * q + 50) // 100
        if v > 255:
            v = 255
        elif v < 8:
            v = 8
        qc[i] = (v * Q[i]) >> 13
    return qy, qc


def _mul_const(var, const):
    v = (var * const) & 0xFFFFFFFF
    if v & 0x80000000:
        v -= 0x100000000
    return v >> 16


def _idct_scalar(b, shift=4):
    """Port of ScummVM's FourXM idct() on one 64-entry list (in place)."""
    tmp = [0] * 64
    for i in range(8):
        b0 = b[i]
        b4 = b[32 + i]
        b2 = b[16 + i]
        b6 = b[48 + i]
        tmp10 = b0 + b4
        tmp11 = b0 - b4
        tmp13 = b2 + b6
        tmp12 = _mul_const(b2 - b6, FIX_1_414213562) - tmp13
        tmp0 = tmp10 + tmp13
        tmp3 = tmp10 - tmp13
        tmp1 = tmp11 + tmp12
        tmp2 = tmp11 - tmp12
        b5 = b[40 + i]
        b3 = b[24 + i]
        b1 = b[8 + i]
        b7 = b[56 + i]
        z13 = b5 + b3
        z10 = b5 - b3
        z11 = b1 + b7
        z12 = b1 - b7
        tmp7 = z11 + z13
        tmp11 = _mul_const(z11 - z13, FIX_1_414213562)
        z5 = _mul_const(z10 + z12, FIX_1_847759065)
        tmp10 = _mul_const(z12, FIX_1_082392200) - z5
        tmp12 = _mul_const(z10, -FIX_2_613125930) + z5
        tmp6 = tmp12 - tmp7
        tmp5 = tmp11 - tmp6
        tmp4 = tmp10 + tmp5
        tmp[i] = tmp0 + tmp7
        tmp[56 + i] = tmp0 - tmp7
        tmp[8 + i] = tmp1 + tmp6
        tmp[48 + i] = tmp1 - tmp6
        tmp[16 + i] = tmp2 + tmp5
        tmp[40 + i] = tmp2 - tmp5
        tmp[32 + i] = tmp3 + tmp4
        tmp[24 + i] = tmp3 - tmp4
    for i in range(0, 64, 8):
        tmp10 = tmp[i] + tmp[i + 4]
        tmp11 = tmp[i] - tmp[i + 4]
        tmp13 = tmp[i + 2] + tmp[i + 6]
        tmp12 = _mul_const(tmp[i + 2] - tmp[i + 6], FIX_1_414213562) - tmp13
        tmp0 = tmp10 + tmp13
        tmp3 = tmp10 - tmp13
        tmp1 = tmp11 + tmp12
        tmp2 = tmp11 - tmp12
        z13 = tmp[i + 5] + tmp[i + 3]
        z10 = tmp[i + 5] - tmp[i + 3]
        z11 = tmp[i + 1] + tmp[i + 7]
        z12 = tmp[i + 1] - tmp[i + 7]
        tmp7 = z11 + z13
        tmp11 = _mul_const(z11 - z13, FIX_1_414213562)
        z5 = _mul_const(z10 + z12, FIX_1_847759065)
        tmp10 = _mul_const(z12, FIX_1_082392200) - z5
        tmp12 = _mul_const(z10, -FIX_2_613125930) + z5
        tmp6 = tmp12 - tmp7
        tmp5 = tmp11 - tmp6
        tmp4 = tmp10 + tmp5
        b[i] = (tmp0 + tmp7) >> shift
        b[i + 7] = (tmp0 - tmp7) >> shift
        b[i + 1] = (tmp1 + tmp6) >> shift
        b[i + 6] = (tmp1 - tmp6) >> shift
        b[i + 2] = (tmp2 + tmp5) >> shift
        b[i + 5] = (tmp2 - tmp5) >> shift
        b[i + 4] = (tmp3 + tmp4) >> shift
        b[i + 3] = (tmp3 - tmp4) >> shift


def _decode_block(huff, huff_bits, ac_bits, dc_bits, qy, qc):
    block = [[0] * 64, [0] * 64, [0] * 64]
    zigzag = ZIGZAG
    for channel in range(3):
        ac = block[channel]
        dc8 = REV8[dc_bits.get_bits(8)]
        if dc8 >= 128:
            dc8 -= 256
        iquant = qy if channel == 0 else qc
        ac[0] = iquant[0] * dc8
        idx = 1
        while idx < 64:
            b = huff.get_symbol(huff_bits)
            # ScummVM asserts b < 0x100 in debug builds, but release builds
            # keep going; the sentinel symbol 256 then acts as a zero-run escape
            # (h=16, l=0), which is needed by e.g. 04VR_FLEUVE/warp512.vr.
            if b == 0:
                break
            if b == 0xF0:
                idx += 16
                continue
            h = b >> 4
            l = b & 0x0F
            idx += h
            if l and idx < 64:
                ac_idx = zigzag[idx]
                k = _read_int(_reverse_bits(ac_bits.get_bits(l), l), l)
                ac[ac_idx] = iquant[ac_idx] * k
                idx += 1
        _idct_scalar(ac, 4)
    return block


def decode_vr_image(vr_data, quality, width, height):
    """Decode one VR image payload (after quality/dataSize header) to RGB bytes."""
    n = len(vr_data)
    if n < 12:
        raise VRDecodeError("VR image payload too short")
    huff_size = struct.unpack_from("<I", vr_data, 0)[0]
    huff_start = 8
    if huff_start + huff_size + 4 > n:
        raise VRDecodeError("VR Huffman stream exceeds payload")
    huff = vr_data[huff_start:huff_start + huff_size]
    huff_dec, huff_offset = load_huffman(huff, 0)
    dc_offset = struct.unpack_from("<I", vr_data, huff_start + huff_size)[0]
    ac_start = huff_size + 12
    ac_end = ac_start + 4 + dc_offset
    dc_start = ac_end
    if ac_start > n or ac_end > n or dc_start > n:
        raise VRDecodeError("VR AC/DC offsets out of range")
    huff_bits = BitReader(huff, huff_offset, len(huff))
    ac_bits = BitReader(vr_data, ac_start, ac_end)
    dc_bits = BitReader(vr_data, dc_start, n)
    qy, qc = quant_tables(quality)

    blocks_x = (width + 7) // 8
    blocks_y = (height + 7) // 8
    total_blocks = blocks_x * blocks_y
    # Output as RGB888. For now decode sequentially in pure Python; the NumPy
    # fast path lives in decode_vr_image_np below.
    out = bytearray(width * height * 3)
    for bi in range(total_blocks):
        block = _decode_block(huff_dec, huff_bits, ac_bits, dc_bits, qy, qc)
        dst_x = (bi % blocks_x) * 8
        dst_y = (bi // blocks_x) * 8
        ys, cbs, crs = block
        for by in range(8):
            yy = dst_y + by
            if yy >= height:
                break
            row = (yy * width + dst_x) * 3
            base = by * 8
            for bx in range(8):
                if dst_x + bx >= width:
                    break
                i = base + bx
                yv = ys[i] + 128
                cb = cbs[i]
                cr = crs[i]
                r = yv + _tdiv(cr << 4, 10)
                g = yv - _tdiv(cb, 3) - _tdiv(cr * 8, 10)
                b = yv + cb * 2
                if r < 0:
                    r = 0
                elif r > 255:
                    r = 255
                if g < 0:
                    g = 0
                elif g > 255:
                    g = 255
                if b < 0:
                    b = 0
                elif b > 255:
                    b = 255
                out[row + bx * 3] = r
                out[row + bx * 3 + 1] = g
                out[row + bx * 3 + 2] = b
    return bytes(out)


def parse_vr(data):
    """Parse a Phoenix VR file; returns dict with image + animation metadata.

    Keys: version, kind ('pano'/'static'), width, height, rgb (bytes, RGB888),
    quality, animations (list of {name, frames, restart_at_frame}).
    """
    if len(data) < 12:
        raise VRDecodeError("VR file too short")
    magic = struct.unpack_from("<I", data, 0)[0]
    if magic == CHUNK_VR:
        version = 1
    elif magic == V2_CHUNK_VR:
        version = 2
    else:
        raise VRDecodeError("not a VR file (magic 0x%08x)" % magic)
    if version != 1:
        raise VRDecodeError("VR v2 (HEAD) is not supported yet")
    fsize = struct.unpack_from("<I", data, 4)[0]
    if fsize > len(data):
        raise VRDecodeError("VR file truncated (header says %d, got %d)" % (fsize, len(data)))
    pos = 8
    result = None
    animations = []
    while pos < fsize:
        chunk_pos = pos
        if pos + 8 > fsize:
            raise VRDecodeError("VR chunk header truncated")
        chunk_id, chunk_size = struct.unpack_from("<II", data, pos)
        pos += 8
        if chunk_pos + chunk_size > fsize or chunk_size < 8:
            raise VRDecodeError("VR chunk size out of range")
        if chunk_id in (CHUNK_STATIC_2D, CHUNK_STATIC_3D):
            if pos + 8 > fsize:
                raise VRDecodeError("VR image header truncated")
            quality, data_size = struct.unpack_from("<II", data, pos)
            pos += 8
            if pos + data_size > fsize:
                raise VRDecodeError("VR image data truncated")
            vr_data = data[pos:pos + data_size]
            if chunk_id == CHUNK_STATIC_3D:
                kind, width, height = "pano", VRT_W, VRT_H
            else:
                kind, width, height = "static", STATIC_W, STATIC_H
            rgb = decode_vr_image(vr_data, quality, width, height)
            if result is not None:
                raise VRDecodeError("multiple images in one VR file")
            result = {"kind": kind, "width": width, "height": height,
                      "rgb": rgb, "quality": quality}
        elif chunk_id in (CHUNK_ANIMATION,):
            if pos + 32 + 4 > fsize:
                raise VRDecodeError("VR animation header truncated")
            raw_name = data[pos:pos + 32]
            name = raw_name.split(b"\0", 1)[0].decode("latin1", "replace")
            num_frames = struct.unpack_from("<I", data, pos + 32)[0]
            pos += 36
            frames = 0
            restart = None
            anim_end = chunk_pos + chunk_size
            while pos < anim_end:
                if pos + 8 > anim_end:
                    break
                fpos = pos
                fid, fsize2 = struct.unpack_from("<II", data, pos)
                pos += 8
                if fid == CHUNK_ANIMATION_BLOCK:
                    frames += 1
                    pos = fpos + fsize2
                elif fid == CHUNK_ANIMATION_RESTART:
                    if fsize2 >= 12:
                        restart = struct.unpack_from("<i", data, pos)[0]
                    pos = fpos + fsize2
                else:
                    pos = fpos + fsize2
                if fsize2 < 8:
                    break
            animations.append({"name": name, "frames": frames,
                               "declared_frames": num_frames,
                               "restart_at_frame": restart})
        else:
            # Unknown chunk: skip
            pass
        pos = chunk_pos + chunk_size
    if result is None:
        raise VRDecodeError("VR file has no image chunk")
    result["version"] = version
    result["animations"] = animations
    return result


def decode_vr_file(path):
    with open(path, "rb") as f:
        return parse_vr(f.read())


def raw_to_cubemap_atlas(rgb, width, height):
    """Convert a decoded 256x6144 VR strip to the 2048x1536 cubemap atlas
    layout used by OpenFVR's VrConverter (for compatibility/preview)."""
    if (width, height) != (VRT_W, VRT_H):
        raise ValueError("not a panoramic VR image")
    out = bytearray(2048 * 1536 * 3)
    # Faces are stored top-to-bottom as 6 blocks of 1024 rows; each face is
    # split into 4 256x256 tiles: top-left, top-right, bottom-right, bottom-left.
    # Standard 4x3 cubemap cross: Up at row0/col1; Left/Front/Right/Back across
    # row1; Down at row2/col1. Face order in the VR strip: Down, Left, Up,
    # Right, Front, Back (matches OpenFVR's converter).
    cells = [(1, 2), (0, 1), (1, 0), (2, 1), (1, 1), (3, 1)]  # (col,row)
    src_stride = width * 3
    for face, (col, row) in enumerate(cells):
        fx = col * 512
        fy = row * 512
        face_row0 = face * 1024
        for ty, tx, tile in ((0, 0, 0), (0, 256, 1), (256, 256, 2), (256, 0, 3)):
            sy0 = face_row0 + tile * 256
            for y in range(256):
                src = (sy0 + y) * src_stride
                dst = ((fy + ty + y) * 2048 + (fx + tx)) * 3
                out[dst:dst + 256 * 3] = rgb[src:src + 256 * 3]
    return bytes(out)
