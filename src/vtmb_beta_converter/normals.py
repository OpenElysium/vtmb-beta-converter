"""StudioRender format 1 unit vectors, ordered by latitude then longitude."""

from math import atan2, cos, hypot, pi, sin, tau

# Measured ring lengths for the 5,314 directions in OE public/studio.cpp.
HALF = (
    1,
    8,
    16,
    20,
    28,
    32,
    40,
    44,
    52,
    56,
    60,
    68,
    72,
    76,
    84,
    88,
    92,
    96,
    100,
    104,
    108,
    112,
    116,
    116,
    120,
    124,
    124,
    124,
    128,
    128,
    128,
    128,
    128,
)
COUNTS = HALF + HALF[-2::-1]
RINGS = [
    (sum(COUNTS[:k]), n, sin(k * pi / 64), -cos(k * pi / 64))
    for k, n in enumerate(COUNTS)
]


def normal_delta(x, y, z):
    length = hypot(x, y, z)
    size = min(255, round(length * 127.5))
    if not size:
        return 0, 0
    angle = atan2(y, x)
    radial = hypot(x, y)
    row = round(atan2(radial, -z) * 64 / pi)
    best = -float("inf")
    index = 0
    for start, n, r, h in RINGS[max(0, row - 1) : row + 2]:
        j = round(angle * n / tau)
        dot = radial * r * cos(angle - j * tau / n) + z * h
        if dot > best:
            index = start + j % n
            best = dot
    return index * 12, size
