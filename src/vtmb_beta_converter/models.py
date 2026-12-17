"""Relocate prototype studio models into the retail IDST 2531 layout."""

import struct

from . import legacy, physics, topology
from .normals import normal_delta
from .topology import span


def integer(data, offset):
    return struct.unpack_from("<i", data, offset)[0]


def put(data, offset, value):
    struct.pack_into("<i", data, offset, value)


def weights(values, count):
    if count == 1:
        return (255, 0, 0)
    total = sum(values[:count])
    if not 2 <= count <= 4 or min(values[:count]) < 0 or not 0 < total <= 1.01:
        raise ValueError("invalid skin weights")
    # Round cumulative weights so all four slots sum to exactly 255.
    result = [0, 0, 0]
    prev = 0
    for j in range(min(3, count)):
        end = (
            255
            if j + 1 == count
            else max(
                prev + 1,
                min(255 - (count - j - 1), round(255 * sum(values[: j + 1]) / total)),
            )
        )
        result[j] = end - prev
        prev = end
    return result


class Studio:
    """Write changed tables first, then a single block of relative-addressed source data.

    Deferred links into that block keep offsets positive. Embedded RLE channels,
    strings, event arrays, hitboxes, tangents and IK data move together.
    """

    def __init__(self, data):
        self.data = data
        self.version = integer(data, 4)
        self.header = h = legacy.header(data, self.version)
        if len(h) != 404 or integer(h, 140) != len(data):
            raise ValueError("invalid MDL header")
        self.out = bytearray(h[:232] + bytes(8) + h[232:404] + bytes(12))
        self.euler = []
        self.links = []
        self.geometry = []
        self.bones = integer(h, 232)
        put(self.out, 4, 2531)
        put(self.out, 420, 1)
        struct.pack_into("<3f", self.out, 144, 0.5, 0.5, 0.5)
        if integer(h, 336):
            struct.pack_into("<ff", self.out, 232, 0.065, 0.1)

    def alloc(self, n):
        pos = len(self.out)
        self.out.extend(bytes(n))
        return pos

    def link(self, base, field, old, relative):
        if relative:
            target = old + relative
            if not 0 <= target <= len(self.data):
                raise ValueError(f"out of bounds reference at {old}+{field}")
            self.links.append((base + field, target - base))

    def copy(self, src, dst, n):
        span(self.data, src, 1, n)
        self.out[dst : dst + n] = self.data[src : src + n]

    def table(self, field, old, new):
        count, start = struct.unpack_from("<ii", self.header, field)
        source = span(self.data, start, count, old)
        dest = self.alloc(count * new)
        put(self.out, field + 12, dest)
        return zip(source, range(dest, dest + count * new, new))

    def skeleton(self):
        d, o = self.data, self.out
        v = self.version
        bone_size = 156 if v >= 731 else 144 if v == 25 else 148
        for src, dst in self.table(232, bone_size, 160):
            if v >= 731:
                self.copy(src, dst, 156)
            else:
                self.copy(src, dst, 44)
                angles = struct.unpack_from("<3f", d, src + 44)
                self.euler.append((angles, struct.unpack_from("<3f", d, src + 68)))
                struct.pack_into("<4f", o, dst + 44, *legacy.quat(*angles))
                self.copy(src + 56, dst + 60, 12)
                struct.pack_into("<4f", o, dst + 72, *([1 / 32767] * 4))
                self.copy(src + 80, dst + 88, bone_size - 80)
            for f in (0, 144, 152):
                self.link(dst, f, src, integer(o, dst + f))
            flags = integer(o, dst + 136)
            put(
                o,
                dst + 136,
                (flags >> 6) & 0xFFFC | (flags & 4) >> 2 | (flags & 32) >> 4,
            )
            put(o, dst + 156, 1)
        if v in (25, 27, 28, 128, 129, 229):
            # Hitbox sets were introduced after these flat box arrays.
            count, start = struct.unpack_from("<ii", self.header, 248)
            width = 48 if v <= 27 else 32
            struct.pack_into("<ii", o, 256, 1, len(o))
            o.extend(struct.pack("<iii", 12, count, 20) + b"default\0")
            for box in span(d, start, count, width):
                if width == 32:
                    o.extend(d[box : box + 32])
                else:
                    o.extend(
                        d[box : box + 8]
                        + d[box + 16 : box + 28]
                        + d[box + 32 : box + 44]
                    )
        for src, dst in self.table(396, 116, 116):
            self.copy(src, dst, 116)
            self.link(dst, 0, src, integer(d, src))
            old = src + integer(d, src + 16)
            put(o, dst + 16, len(o) - dst)
            for p in span(d, old, self.bones, 8):
                o.extend(d[p : p + 8] + bytes(48))
        for src, dst in self.table(388, 24, 28):
            self.copy(src, dst, 4)
            put(o, dst + 4, -1)
            self.copy(src + 4, dst + 8, 20)
        width = 80 if v <= 27 else 52 if v in (28, 128) else 60
        for src, dst in self.table(256, width, 72):
            if width == 80:
                self.copy(src, dst, 24)
                self.copy(src + 32, dst + 24, 12)
                self.copy(src + 48, dst + 36, 12)
                self.copy(src + 64, dst + 48, 4)
                put(o, dst + 16, 0)
            else:
                self.copy(src, dst, width)
            if integer(o, dst + 52):
                raise ValueError("animation IK rules")
            for f in (0, 20, 56):
                self.link(dst, f, src, integer(o, dst + f))
            offset = integer(o, dst + 48)
            if v >= 731:
                span(d, src + offset, self.bones, 32)
                self.link(dst, 48, src, offset)
            else:
                tracks = legacy.euler_tracks(self, src + offset, integer(o, dst + 12))
                put(o, dst + 48, tracks - dst)

    def sequences(self):
        d, o = self.data, self.out
        stride = legacy.SEQUENCE[self.version]
        for src, dst in self.table(264, stride, 764):
            if stride > 724:
                legacy.sequence(self, src, dst, stride)
            elif stride == 724:
                self.copy(src, dst, 724)
            else:
                self.copy(src, dst, 620)
                self.copy(src + 616, dst + 620, 80)
                put(o, dst + 696, -1)
                self.copy(src + 692, dst + 700, 24)
            struct.pack_into("<7i3f", o, dst + 724, *([-1] * 7), 0, 1, 1)
            for f in (0, 4, 24, 664, 704):
                self.link(dst, f, src, integer(o, dst + f))
            # Beta has one knockback list. Use it for the first direction.
            count, offset = struct.unpack_from("<ii", o, dst + 708)
            swings = span(d, src + offset, count, 76)
            put(o, dst + 712, len(o) - dst)
            for old in swings:
                pos = self.alloc(188)
                self.copy(old, pos, 44)
                o[pos + 56 : pos + 120] = b"\xff" * 64
                for k in range(4):
                    self.link(pos, 120 + 4 * k, old, integer(d, old + 60 + 4 * k))
                o[pos + 185] = 255

    def flexes(self, old, new):
        d, o = self.data, self.out
        count, offset = struct.unpack_from("<ii", d, old + 16)
        records = span(d, old + offset, count, 28)
        start = self.alloc(count * 32)
        put(o, new + 20, start - new)
        for j, f in enumerate(records):
            at = start + 32 * j
            self.copy(f, at, 24)
            n, delta = struct.unpack_from("<ii", d, f + 20)
            put(o, at + 24, len(o) - at)
            for p in span(d, f + delta, n, 28):
                if not 0 <= integer(d, p) < integer(d, old + 8):
                    raise ValueError("flex vertex outside mesh")
                direction, length = normal_delta(*struct.unpack_from("<3f", d, p + 16))
                o.extend(d[p : p + 16] + struct.pack("<HBx", direction, length))

    def model(self, src, dst):
        d, o = self.data, self.out
        shift = 0 if self.version >= 431 else 64
        self.copy(src, dst, 128 - shift)
        p = src + 136 - shift
        self.copy(p, dst + 136, 12)
        nm, offset, nv, vo, to = struct.unpack_from("<5i", d, p)
        planar = self.version in (25, 27, 28, 30, 128, 129, 130, 229)
        if not planar and nv and to - vo != 64 * nv:
            raise ValueError("unexpected vertex layout")
        tangents = integer(d, p + 24) if planar and self.version != 25 else to
        if self.version != 25:
            self.link(dst, 152, src, tangents)
        struct.pack_into("<3f", o, dst + 172, 1, 1, 1)
        if not planar:
            put(o, dst + 192, integer(d, p + 28))
            self.link(dst, 196, src, integer(d, p + 32))
        model_fields = p
        meshes = span(d, src + offset, nm, 68)
        start = self.alloc(nm * 60)
        put(o, dst + 140, start - dst)
        limits = []
        for j, p in enumerate(meshes):
            at = start + 60 * j
            self.copy(p, at, 48)
            if p + integer(d, p + 4) != src:
                raise ValueError("mesh owner mismatch")
            n, first = struct.unpack_from("<ii", d, p + 8)
            if min(n, first) < 0 or n + first > nv:
                raise ValueError("mesh outside vertex buffer")
            limits.append(n)
            put(o, at + 4, dst - at)
            self.flexes(p, at)
        put(o, dst + 148, len(o) - dst)
        if planar:
            for values, bones, count, vertex in legacy.planar(
                self, src, model_fields, nv
            ):
                o.extend(
                    struct.pack("<4B4h", *weights(values, count), count, *bones)
                    + vertex
                )
            if self.version == 25:
                put(o, dst + 152, len(o) - dst)
                o.extend(struct.pack("<4f", 1, 0, 0, 1) * nv)
        else:
            for p in span(d, src + vo, nv, 64):
                count = integer(d, p + 24)
                w = weights(struct.unpack_from("<4f", d, p), count)
                o.extend(bytes((*w, count)) + d[p + 16 : p + 24] + d[p + 32 : p + 64])
        return limits

    def build(self):
        d, o = self.data, self.out
        self.skeleton()
        self.sequences()
        for src, dst in self.table(284, 32, 20):
            self.copy(src, dst, 16)
            self.link(dst, 0, src, integer(d, src))
        for src, dst in self.table(292, 4, 4):
            self.link(0, dst, 0, integer(d, src))
        for src, dst in self.table(312, 16, 16):
            self.copy(src, dst, 16)
            self.link(dst, 0, src, integer(d, src))
            width = {
                25: 116,
                27: 120,
                28: 120,
                30: 120,
                128: 152,
                129: 152,
                130: 152,
                131: 140,
                229: 152,
                231: 140,
                431: 204,
            }.get(self.version, 208)
            models = span(d, src + integer(d, src + 12), integer(d, src + 4), width)
            base = self.alloc(224 * len(models))
            put(o, dst + 12, base - dst)
            self.geometry.append(
                [self.model(m, base + j * 224) for j, m in enumerate(models)]
            )
        for f in (244, 252, 280, 308, 324, 332, 340, 348, 356, 364, 372, 380, 384):
            if f != 252 or self.version not in (25, 27, 28, 128, 129, 229):
                self.link(0, f + 8, 0, integer(self.header, f))
        o.extend(bytes(-len(o) % 16))
        for field, offset in self.links:
            put(o, field, len(o) + offset)
        o.extend(d)
        put(o, 140, len(o))
        return bytes(o)


def material_paths(data, entries):
    """Append matching NPC material directories after the original search paths."""

    def string(pos):
        return (
            data[pos : data.index(b"\0", pos)]
            .decode("latin1")
            .replace("\\", "/")
            .lower()
        )

    count, start = struct.unpack_from("<ii", data, 300)
    offsets = [integer(data, p) for p in span(data, start, count, 4)]
    folders = [string(p).rstrip("/") + "/" for p in offsets]
    prefix = "models/character/npc/"
    additional = []
    for folder in folders:
        if not folder.startswith(prefix):
            continue
        tail = folder[len(prefix) :]
        if not tail or tail.startswith(("common/", "unique/")):
            continue
        candidate = prefix + "common/" + tail
        if candidate in folders or candidate in additional:
            continue
        for pos in span(data, integer(data, 296), integer(data, 292), 20):
            name = string(pos + integer(data, pos)) + ".vmt"
            if "materials/" + candidate + name in entries:
                additional.append(candidate)
                break
    if not additional:
        return data
    out = bytearray(data)
    for folder in additional:
        offsets.append(len(out))
        out.extend(folder.encode("latin1") + b"\0")
    out.extend(bytes(-len(out) % 4))
    struct.pack_into("<ii", out, 300, len(offsets), len(out))
    out.extend(struct.pack(f"<{len(offsets)}i", *offsets))
    put(out, 140, len(out))
    return bytes(out)


def bundle(base, raw, entries):
    model = Studio(raw)
    result = {base + ".mdl": material_paths(model.build(), entries)}
    for ext in (".dx80.vtx", ".dx7_2bone.vtx"):
        if base + ext in entries:
            result[base + ext] = topology.convert(
                entries[base + ext].read(), integer(raw, 8), model.geometry
            )
    if len(result) == 1:
        raise ValueError("no VTX sibling")
    if base + ".phy" in entries:
        result[base + ".phy"] = physics.model(entries[base + ".phy"].read())
    return result
