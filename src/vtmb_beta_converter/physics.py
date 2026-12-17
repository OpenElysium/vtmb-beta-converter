"""IVP compact surfaces appear both in .phy siblings and BSP lump 29."""

import struct


def surfaces(buf, start, end, count):
    pos = start
    for _ in range(count):
        (length,) = struct.unpack_from("<I", buf, pos)
        pos += 4
        if length < 48 or pos + length > end:
            raise ValueError("invalid collision surface extent")
        packed, tree = struct.unpack_from("<II", buf, pos + 28)
        if (
            packed >> 8 != length
            or not 48 <= tree < length
            or buf[pos + 44 : pos + 48] not in (bytes(4), b"IVPS")
        ):
            raise ValueError("unknown collision surface layout")
        buf[pos + 44 : pos + 48] = b"IVPS"
        pos += length
    return pos


def model(data):
    size, ident, count = struct.unpack_from("<III", data)
    if (size, ident) != (16, 0):
        raise ValueError("invalid PHY")
    result = bytearray(data)
    surfaces(result, 16, len(data), count)
    return result


def world(data):
    result = bytearray(data)
    pos = 0
    while pos < len(data):
        index, size, text, count = struct.unpack_from("<iiii", data, pos)
        if index == -1:
            break
        pos += 16
        if min(size, text, count) < 0 or pos + size + text > len(data):
            raise ValueError("invalid BSP physics lump")
        if surfaces(result, pos, pos + size, count) != pos + size:
            raise ValueError("collision surface size mismatch")
        pos += size + text
    return result
