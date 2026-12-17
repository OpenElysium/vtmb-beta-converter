"""Losslessly split prototype VTF 7.0/7.1 into Troika TTH/TTZ."""

import itertools
import struct
import zlib


def image_size(fmt, w, h):
    if fmt in (13, 14, 15):
        return ((w + 3) // 4) * ((h + 3) // 4) * (8 if fmt == 13 else 16)
    if fmt in (0, 3, 12, 23):
        return w * h * (3 if fmt == 3 else 4)
    raise ValueError(f"unsupported VTF format {fmt}")


def layout(data):
    magic, major, minor, header, w, h, flags, frames = struct.unpack_from(
        "<4sIIIHHIH", data
    )
    fmt, count, low, lw, lh = struct.unpack_from("<iBiBB", data, 52)
    if (magic, major, header) != (b"VTF\0", 7, 64) or minor > 1:
        raise ValueError("expected 64 byte VTF 7.0/7.1 header")
    if not min(w, h, frames, count) or count > max(w, h).bit_length():
        raise ValueError("invalid VTF dimensions or mip count")
    start = 64 + (image_size(low, lw, lh) if lw and lh else 0)
    sizes = [
        image_size(fmt, max(1, w >> level), max(1, h >> level)) * frames
        for level in reversed(range(count))
    ]
    faces = (7 if minor else 6) if flags & 0x4000 else 1
    offsets = [start]
    for size in sizes:
        offsets.append(offsets[-1] + size * faces)
    if offsets[-1] != len(data):
        raise ValueError(
            f"VTF size {len(data)}, expected {offsets[-1]} ({w}x{h}, {count} mips, {frames} frames, {faces} faces)"
        )
    return offsets


def convert(data):
    offsets = layout(data)
    count = len(offsets) - 1
    inline = min(3, count - 1)
    codec = zlib.compressobj(4)
    payload = bytearray()
    rows = bytearray()
    for j, (start, end) in enumerate(itertools.pairwise(offsets)):
        rows.extend(struct.pack("<II", start, len(payload)))
        if j >= inline:
            payload.extend(codec.compress(data[start:end]))
            payload.extend(
                codec.flush(zlib.Z_FINISH if j == count - 1 else zlib.Z_SYNC_FLUSH)
            )
    rows.extend(struct.pack("<II", len(data), len(payload)))
    prefix = offsets[inline]
    header = struct.pack("<4sHBBI", b"TTH\0", 1, count, inline, prefix)
    tth = header + rows + data[:prefix]
    if tth[12 + len(rows) :] + zlib.decompress(payload) != data:
        raise ValueError("texture round trip failed")
    return tth, bytes(payload)


def recover(data):
    """Keep the largest intact pyramid when a file ends inside the top mip."""
    if len(data) < 64:
        raise ValueError("truncated VTF header")
    w, h, flags, frames = struct.unpack_from("<HHIH", data, 16)
    fmt, count, low, lw, lh = struct.unpack_from("<iBiBB", data, 52)
    if not (
        flags & 0x4000 == 0
        and count > 1
        and count == max(w, h).bit_length()
        and frames == 1
    ):
        raise ValueError("cannot recover this VTF")
    size = 64 + (image_size(low, lw, lh) if lw and lh else 0)
    for level in reversed(range(count)):
        x, y = max(w >> level, 1), max(h >> level, 1)
        end = size + image_size(fmt, x, y)
        if end > len(data):
            if level or size == 64:
                break
            fixed = bytearray(data[:size])
            struct.pack_into("<HH", fixed, 16, max(w // 2, 1), max(h // 2, 1))
            fixed[56] = count - 1
            return bytes(fixed)
        size = end
    raise ValueError("no usable truncated top mip")
