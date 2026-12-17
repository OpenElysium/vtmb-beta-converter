"""Older beta studios used Euler angles, planar meshes and 32x32 blend grids."""

import struct
from math import cos, sin

from .topology import span

SEQUENCE = {
    25: 4256,
    27: 4256,
    28: 4236,
    30: 4248,
    128: 4236,
    129: 4248,
    130: 4248,
    131: 4252,
    229: 4248,
    231: 4252,
    431: 4252,
    531: 4252,
    731: 4252,
    931: 4316,
    1031: 4292,
    1131: 4300,
    1231: 716,
    1331: 724,
}


def header(data, version):
    if data[:4] != b"IDST" or version not in SEQUENCE:
        raise ValueError(f"unsupported MDL {version}")
    if version >= 1231:
        return data[:404]
    size = 128 if version >= 431 else 64
    base = 12 + size
    out = bytearray(404)
    out[:base] = data[:base]
    out[140:144] = data[base : base + 4]
    if version <= 27:
        for k in range(6):
            out[156 + k * 12 : 168 + k * 12] = data[80 + k * 16 : 92 + k * 16]
        flags = 176
    else:
        out[156:228] = data[base + 4 : base + 76]
        flags = base + 76
    end = 404 if version >= 1131 else 396 if version >= 231 else 388
    out[228:end] = data[flags : flags + end - 228]
    if version == 25:
        out[384:388] = bytes(4)
    return out


def quat(x, y, z):
    a, b, c = sin(x / 2), sin(y / 2), sin(z / 2)
    d, e, f = cos(x / 2), cos(y / 2), cos(z / 2)
    return (
        a * e * f - d * b * c,
        d * b * f + a * e * c,
        d * e * c - a * b * f,
        d * e * f + a * b * c,
    )


def channel(data, p, frames):
    result = []
    while len(result) < frames:
        valid, total = struct.unpack_from("<BB", data, p)
        if not 0 < valid <= total:
            raise ValueError("invalid animation run")
        result.extend(struct.unpack_from(f"<{valid}h", data, p + 2))
        result.extend([result[-1]] * (total - valid))
        p += 2 + 2 * valid
    return result[:frames]


def euler_tracks(model, start, frames):
    d, o = model.data, model.out
    if not 1 <= frames <= 65536 or frames * model.bones > 4_000_000:
        raise ValueError("invalid legacy animation length")
    dest = model.alloc(model.bones * 32)
    for j, p in enumerate(span(d, start, model.bones, 28)):
        at = dest + j * 32
        model.copy(p, at, 4)
        offsets = struct.unpack_from("<6i", d, p + 4)
        for k, offset in enumerate(offsets[:3]):
            model.link(at, 4 + k * 4, p, offset)
        if not any(offsets[3:]):
            continue
        angles, scales = model.euler[j]
        channels = [
            channel(d, p + off, frames) if off else [0] * frames for off in offsets[3:]
        ]
        rotations = [
            quat(*(angles[k] + sample[k] * scales[k] for k in range(3)))
            for sample in zip(*channels)
        ]
        for k, values in enumerate(zip(*rotations)):
            struct.pack_into("<i", o, at + 16 + 4 * k, len(o) - at)
            for first in range(0, frames, 255):
                run = [round(v * 32767) for v in values[first : first + 255]]
                n = 1 if min(run) == max(run) else len(run)
                o.extend(struct.pack(f"<BB{n}h", n, len(run), *run[:n]))
    o.extend(bytes(-len(o) % 4))
    return dest


def sequence(model, src, dst, stride):
    d, o = model.data, model.out
    model.copy(src, dst, 28)
    pad = 12 if model.version <= 27 else 0
    model.copy(src + 28 + pad // 3, dst + 28, 12)
    model.copy(src + 40 + 2 * pad // 3, dst + 40, 12)
    model.copy(src + 52 + pad, dst + 52, 4)
    model.copy(src + 4152 + pad, dst + 568, 52)
    a, b = struct.unpack_from("<ii", o, dst + 572)
    if not (1 <= a <= 16 and 1 <= b <= 16):
        raise ValueError("legacy blend grid too large")
    for x in range(a):
        for y in range(b):
            value = struct.unpack_from("<i", d, src + 56 + pad + 4 * (32 * x + y))[0]
            struct.pack_into("<h", o, dst + 56 + 2 * (16 * x + y), value)
    model.copy(src + 4200 + pad, dst + 620, 4)
    struct.pack_into("<iii", o, dst + 696, -1, 0, 0)
    struct.pack_into("<ii", o, dst + 716, 0x800000, 0x7F7FFFFF)
    if stride >= 4248 and not pad:
        model.copy(src + 4240, dst + 660, 8)
    if stride >= 4292:
        model.copy(src + 4252, dst + 672, 24)
    if stride == 4300:
        model.copy(src + 4276, dst + 700, 24)


def planar(model, m, p, nv):
    d, _o = model.data, model.out
    v = model.version
    pos, norm, uv, other, skin = struct.unpack_from("<5i", d, p + 12)
    if v == 25:
        skin, other = other, 0
    step = 16 if v <= 27 else 12
    for off, width in ((pos, step), (norm, step), (uv, 8), (skin, 40)):
        span(d, m + off, nv, width)
    for j in range(nv):
        a = m + skin + j * 40
        bones = struct.unpack_from("<4i", d, a)
        weights = struct.unpack_from("<4f", d, a + 16)
        count = struct.unpack_from("<i", d, a + 32)[0]
        x = m + pos + j * step
        y = m + norm + j * step
        z = m + uv + j * 8
        yield weights, bones, count, d[x : x + 12] + d[y : y + 12] + d[z : z + 8]
