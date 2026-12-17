"""Rewrite packed Source 6 topology as Bloodlines 107."""

import itertools
import struct

# OE public/studio.cpp DAT_2c06ce30 orders active weight indices by
# influence count, then lexicographically. Unused source bytes can be stale.
ROWS = {
    key: index
    for index, key in enumerate(
        p for count in range(5) for p in itertools.permutations(range(4), count)
    )
}
VERTEX = struct.Struct("<4B4hHB")
STRIP = struct.Struct("<4ihBii")


def span(data, pos, count, width):
    if count < 0 or pos < 0 or pos + count * width > len(data):
        raise ValueError("array outside file")
    return range(pos, pos + count * width, width)


def convert(data, checksum, geometry):
    version, _, _, _, key, lods, materials, parts, start = struct.unpack_from(
        "<9i", data
    )
    if version != 6 or key != checksum or parts != len(geometry) or not 0 < lods <= 16:
        raise ValueError("VTX header or MDL checksum mismatch")
    out = bytearray(data[:36])
    struct.pack_into("<i", out, 0, 107)
    struct.pack_into("<i", out, 32, 36)

    def allocate(n):
        at = len(out)
        out.extend(bytes(n))
        return at

    def children(old, new, src_width, dst_width, expected=None):
        count, offset = struct.unpack_from("<ii", data, old)
        if expected is not None and count != expected:
            raise ValueError("VTX/MDL hierarchy mismatch")
        source = span(data, old + offset, count, src_width)
        dest = allocate(count * dst_width)
        struct.pack_into("<ii", out, new, count, dest - new)
        return [(pos, dest + j * dst_width) for j, pos in enumerate(source)]

    def group(old, new, limit, skip, take):
        nv, vo, ni, io, ns, so, flags = struct.unpack_from("<6iB", data, old)
        if take != ni:
            # Two static meshes exceed 32K indices. Split between triangles
            # and reuse the full vertex table, preserving mesh-local IDs.
            idx, first, verts, base, bones, mode, count, _ = STRIP.unpack_from(
                data, old + so
            )
            if (ns, idx, first, mode, bones, count) != (1, ni, 0, 1, 0, 0) or ni % 3:
                raise ValueError("cannot split this oversized strip")
            io += 2 * skip
        if not all(0 <= n <= 32767 for n in (nv, take, ns)):
            raise ValueError("strip group exceeds retail signed short limit")
        strips = span(data, old + so, ns, STRIP.size)
        dest = allocate(ns * 16)
        for j, pos in enumerate(strips):
            idx, first, verts, base, bones, mode, count, offset = STRIP.unpack_from(
                data, pos
            )
            if (
                min(idx, first, verts, base) < 0
                or first + idx > ni
                or base + verts > nv
            ):
                raise ValueError("strip outside group")
            if take != ni:
                idx = take
            p = dest + j * 16
            struct.pack_into(
                "<4hBBhi",
                out,
                p,
                idx,
                first,
                verts,
                base,
                bones,
                mode,
                count,
                len(out) - p,
            )
            for change in span(data, pos + offset, count, 8):
                out.extend(struct.pack("<hh", *struct.unpack_from("<ii", data, change)))
        start = len(out)
        for pos in span(data, old + vo, nv, VERTEX.size):
            record = VERTEX.unpack_from(data, pos)
            mesh_id, count = record[-2:]
            if mesh_id >= limit or count > 4 or record[:count] not in ROWS:
                raise ValueError("invalid mesh vertex or weight order")
            out.extend(struct.pack("<H4hH", ROWS[record[:count]], *record[4:9]))
        indices = len(out)
        span(data, old + io, take, 2)
        raw = data[old + io : old + io + 2 * take]
        if take and max(struct.unpack(f"<{take}H", raw)) >= nv:
            raise ValueError("index outside vertex table")
        out.extend(raw)
        # Record form also works for static MDLs using full precision vertices.
        # Cloth simulation is absent, so clear its dispatch bit.
        struct.pack_into(
            "<3hBxiii",
            out,
            new,
            nv,
            take,
            ns,
            flags & 3 | 8,
            start - new,
            indices - new,
            dest - new,
        )

    bodies = span(data, start, parts, 8)
    allocate(parts * 8)
    for j, bp in enumerate(bodies):
        models = children(bp, 36 + j * 8, 8, 8, len(geometry[j]))
        for (model, dmodel), meshes in zip(models, geometry[j]):
            for level, dlevel in children(model, dmodel, 12, 12, lods):
                out[dlevel + 8 : dlevel + 12] = data[level + 8 : level + 12]
                for (mesh, dmesh), limit in zip(
                    children(level, dlevel, 9, 8, len(meshes)), meshes
                ):
                    count, offset = struct.unpack_from("<ii", data, mesh)
                    groups = []
                    for g in span(data, mesh + offset, count, 25):
                        ni = struct.unpack_from("<i", data, g + 8)[0]
                        span(data, g + struct.unpack_from("<i", data, g + 12)[0], ni, 2)
                        for skip in range(0, max(1, ni), 32766):
                            groups.append((g, skip, min(32766, ni - skip)))
                    dest = allocate(len(groups) * 20)
                    struct.pack_into(
                        "<hBxi", out, dmesh, len(groups), data[mesh + 8], dest - dmesh
                    )
                    for k, (old, skip, take) in enumerate(groups):
                        group(old, dest + 20 * k, limit, skip, take)

    # Rebuild the replacement lists too. Some names precede the list header.
    dst = allocate(8 * lods)
    struct.pack_into("<i", out, 24, dst)
    for j, old in enumerate(span(data, materials, lods, 8)):
        for src, pos in children(old, dst + j * 8, 6, 6):
            ident, offset = struct.unpack_from("<hi", data, src)
            start = src + offset
            span(data, start, 1, 1)
            end = data.index(b"\0", start)
            struct.pack_into("<hi", out, pos, ident, len(out) - pos)
            out.extend(data[start : end + 1])
    return bytes(out)
