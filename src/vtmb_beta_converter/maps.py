"""Rebuild beta BSP containers, embedded material archives and terrain."""

import io
import re
import struct
import zipfile

from . import physics, terrain16, textures
from .packs import asset_name


def pak(data):
    result = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(result, "w") as dst:
        for item in src.infolist():
            name = asset_name(item.filename)
            content = src.read(item)
            if name.endswith(".vtf"):
                tth, ttz = textures.convert(content)
                for ext, raw in (("tth", tth), ("ttz", ttz)):
                    dst.writestr(zipfile.ZipInfo(name[:-3] + ext), raw)
            else:
                dst.writestr(zipfile.ZipInfo(name), content)
    return result.getvalue()


def records(data, width):
    if len(data) % width:
        raise ValueError(f"partial {width} byte record")
    for j in range(0, len(data), width):
        yield data[j : j + width]


def faces16(data):
    # Four average colors and four style IDs grow to eight each.
    return b"".join(
        f[:16]
        + bytes(16)
        + f[16:36]
        + b"\xff" * 4
        + f[40:44]
        + bytes(4)
        + f[44:48]
        + bytes(4)
        + f[48:]
        for f in records(data, 80)
    )


def terrain(lumps):
    info = bytearray()
    tris = 0
    for rec in records(lumps[26], 172):
        first, power = struct.unpack_from("<ii", rec, 12)
        if (
            not 2 <= power <= 4
            or first < 0
            or (first + ((1 << power) + 1) ** 2) * 20 > len(lumps[33])
        ):
            raise ValueError("invalid displacement range")
        info.extend(rec[:16] + struct.pack("<i", tris) + rec[16:])
        tris += 2 << (2 * power)
    lumps[26] = info
    # All retail triangles in the base install have zero tags.
    lumps[48] = bytes(tris * 2)


def game_lump(raw, old, new, refs=None):
    result = bytearray(raw)
    (count,) = struct.unpack_from("<i", raw)
    if not 0 <= count <= (len(raw) - 4) // 16:
        raise ValueError("invalid game lump count")
    for j in range(4, 4 + 16 * count, 16):
        key, _flags, version, pos, size = struct.unpack_from("<4sHHii", raw, j)
        if size and not (old <= pos <= pos + size <= old + len(raw)):
            raise ValueError("game lump outside container")
        if refs and size and key in (b"prps", b"prpd"):
            refs.dictionary(result, pos - old, size)
        if pos:
            struct.pack_into("<i", result, j + 8, pos - old + new)
        if key == b"prps" and version == 3:
            if size != 12 or any(raw[pos - old : pos - old + 12]):
                raise ValueError("nonempty static prop v3 table")
            struct.pack_into("<H", result, j + 6, 4)
    return result


def dust_sprites(entities):
    # CFunc_Dust::Spawn falls back to a literal if SpriteName is absent.
    # The client strips .vmt in place, which faults on that read-only string.
    def fix(match):
        block = match[0]
        if not re.search(
            rb'"classname"\s+"func_dust(?:motes|cloud)"', block, re.IGNORECASE
        ):
            return block
        sprite = re.search(rb'"spritename"\s+"([^"]*)"', block, re.IGNORECASE)
        value = b"particle/sparkles"
        if sprite:
            if sprite[1]:
                return block
            return block[: sprite.start(1)] + value + block[sprite.end(1) :]
        return block[:-1] + b'"SpriteName" "' + value + b'"\n}'

    return re.sub(rb"\{[^{}]*\}", fix, entities)


def convert(data, refs=None):
    magic, version = struct.unpack_from("<4si", data)
    if len(data) < 1036 or magic != b"VBSP" or version not in (16, 17):
        raise ValueError("expected prototype BSP 16 or 17")
    out = bytearray(data[:1036])
    struct.pack_into("<i", out, 4, 17)
    lumps = []
    for j in range(64):
        pos, size = struct.unpack_from("<II", data, 8 + 16 * j)
        if size and (pos < 1036 or pos + size > len(data)):
            raise ValueError(f"lump {j} outside BSP")
        lumps.append(data[pos : pos + size])
    lumps[0] = dust_sprites(lumps[0])
    if refs:
        lumps[0] = refs.entities(lumps[0])
    if version == 16:
        for j in (7, 27):
            lumps[j] = faces16(lumps[j])
        if lumps[26]:
            terrain16.unpack_terrain(lumps)
    if len(lumps[7]) % 104 or len(lumps[27]) % 104:
        raise ValueError("unexpected face layout")
    if lumps[26]:
        if lumps[48]:
            raise ValueError("already has retail displacement triangles")
        terrain(lumps)
    lumps[29] = physics.world(lumps[29])
    if lumps[40]:
        lumps[40] = pak(lumps[40])
    # Keep the zip last. Game sublump addresses are absolute file positions.
    for j in [i for i in range(64) if i != 40] + [40]:
        raw = lumps[j]
        out.extend(bytes(-len(out) % 4))
        if j == 35 and raw:
            raw = game_lump(raw, struct.unpack_from("<I", data, 568)[0], len(out), refs)
        struct.pack_into("<II", out, 8 + 16 * j, len(out) if raw else 0, len(raw))
        out.extend(raw)
    return bytes(out)
