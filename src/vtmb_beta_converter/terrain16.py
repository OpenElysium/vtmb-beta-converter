"""BSP16 stored displacement vertices in fixed blocks and shipped no sample table."""

import itertools
from functools import lru_cache
from struct import pack, unpack_from


def triangles(x, y, r):
    # Order used by InitPowerInfoTriInfos_R in OE common/disp_powerinfo.cpp.
    if r > 1:
        half = r // 2
        for a, b in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
            yield from triangles(x + a * half, y + b * half, half)
    else:
        ring = (
            (1, -1),
            (0, -1),
            (-1, -1),
            (-1, 0),
            (-1, 1),
            (0, 1),
            (1, 1),
            (1, 0),
            (1, -1),
        )
        for (a, b), (c, d) in itertools.pairwise(ring):
            yield x, y, a, b, c, d


@lru_cache(maxsize=128)
def samples(power, w, h):
    # Approximate legacy luxel locations on the regular parameter grid.
    half = 1 << (power - 1)
    faces = list(triangles(half, half, half))
    data = bytearray()
    for row in range(h + 1):
        for col in range(w + 1):
            for j, (x, y, a, b, c, d) in enumerate(faces):
                dx = col * 2 * half - x * w
                dy = row * 2 * half - y * h
                u = c * dy * w - d * dx * h
                v = b * dx * h - a * dy * w
                if min(u, v, w * h - u - v) >= 0:
                    if j >= 255:
                        data.append(255)
                    alpha = round(255 * u / (w * h))
                    beta = min(255 - alpha, round(255 * v / (w * h)))
                    data.extend(
                        (j if j < 255 else j - 255, alpha, beta, 255 - alpha - beta)
                    )
                    break
            else:
                raise ValueError("no displacement triangle for lightmap sample")
    return data


def unpack_terrain(lumps):
    info, verts, positions = bytearray(), bytearray(), bytearray()
    source = lumps[26]
    if len(source) % 5884:
        raise ValueError("unknown legacy displacement layout")
    faces = {
        unpack_from("<h", lumps[7], p + 44)[0]: p // 104
        for p in range(0, len(lumps[7]), 104)
    }
    for j, start in enumerate(range(0, len(source), 5884)):
        rec = source[start : start + 5884]
        power, minimum, angle, contents, _, alpha, _, count = unpack_from(
            "<8i", rec, 5792
        )
        if power not in (2, 3, 4) or count != ((1 << power) + 1) ** 2 or j not in faces:
            raise ValueError("bad legacy displacement")
        face = faces[j]
        w, h = unpack_from("<ii", lumps[7], face * 104 + 88)
        if not (
            0 < w <= 256
            and 0 < h <= 256
            and 0 <= alpha <= len(lumps[34]) - (w + 1) * (h + 1)
        ):
            raise ValueError("invalid legacy lightmap")
        info.extend(
            rec[:12]
            + pack(
                "<8i",
                len(verts) // 20,
                power,
                minimum,
                angle,
                contents,
                face,
                alpha,
                len(positions),
            )
        )
        # No authored neighbor graph. Mark edges unconnected, allow every vertex.
        info.extend((b"\xff\xff" + bytes(4)) * 8 + bytes(40) + b"\xff" * 40)
        positions.extend(samples(power, w, h))
        for k in range(count):
            verts.extend(
                rec[12 + k * 12 : 24 + k * 12]
                + rec[3480 + k * 4 : 3484 + k * 4]
                + rec[4636 + k * 4 : 4640 + k * 4]
            )
    lumps[26], lumps[32], lumps[33], lumps[34] = info, lumps[34], verts, positions
