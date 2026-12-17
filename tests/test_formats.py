import io
import json
import struct
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path

from vtmb_beta_converter import (
    cli,
    legacy,
    maps,
    models,
    packs,
    physics,
    textures,
    topology,
)
from vtmb_beta_converter.normals import normal_delta


def vtf(minor=1, faces=1):
    raw = bytearray(64)
    struct.pack_into(
        "<4sIIIHHIH",
        raw,
        0,
        b"VTF\0",
        7,
        minor,
        64,
        32,
        32,
        0x4000 if faces > 1 else 0,
        1,
    )
    struct.pack_into("<iBiBB", raw, 52, 13, 6, -1, 0, 0)
    return bytes(raw) + bytes(
        j % 256 for j in range((8 + 8 + 8 + 32 + 128 + 512) * faces)
    )


class Assets(unittest.TestCase):
    def test_texture_prefixes(self):
        for raw in (vtf(), vtf(0, 6), vtf(1, 7)):
            head, payload = textures.convert(raw)
            prefix = head[12 + 8 * 7 :]
            for k in range(4, 7):
                raw_end, compressed = struct.unpack_from("<II", head, 12 + 8 * k)
                self.assertEqual(
                    prefix + zlib.decompressobj().decompress(payload[:compressed]),
                    raw[:raw_end],
                )
            self.assertEqual(prefix + zlib.decompress(payload), raw)

    def test_salvage_only_damaged_top_mip(self):
        fixed = textures.recover(vtf()[:-1])
        self.assertEqual(struct.unpack_from("<HH", fixed, 16), (16, 16))
        self.assertEqual(textures.layout(fixed)[-1], len(fixed))
        with self.assertRaises(ValueError):
            textures.recover(vtf()[:80])

    def test_packs_and_mod(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "builds" / "2004-02-01" / "Vampire"
            root.mkdir(parents=True)
            raw = vtf()
            name = b"Materials\\Test.vtf"
            index = (
                struct.pack("<I", len(name))
                + name
                + struct.pack("<4I", 0, len(raw), 1, len(raw))
            )
            file = root / "pack000.vpk"
            for footer in (b"", b"\x01"):
                file.write_bytes(raw + index + footer)
                self.assertEqual(packs.directory(file)[0][1].read(), raw)
            dest = Path(tmp) / "output"
            self.assertEqual(cli.main([str(root.parents[1]), str(dest), "--up"]), 0)
            mod = dest / "Beta_2004-02-01_UP"
            self.assertIn(
                "Game    Unofficial_Patch", (mod / "gameinfo.txt").read_text()
            )
            self.assertTrue((mod / "materials/test.ttz").exists())
            self.assertEqual(
                json.loads(mod.with_suffix(".json").read_text())["skipped"], {}
            )
            file.write_bytes(raw + index[:-1])
            with self.assertRaises(ValueError):
                packs.directory(file)

    def test_unsafe_names(self):
        for name in (
            "../escape",
            "/absolute",
            "C:/temp",
            "bad:stream",
            "AUX.txt",
            "a/../b",
            "foo. ",
        ):
            with self.assertRaises(ValueError):
                packs.asset_name(name)

    def test_bsp_relocation(self):
        data = bytearray(1036)
        struct.pack_into("<4sI", data, 0, b"VBSP", 17)

        def add(n, raw):
            struct.pack_into("<II", data, 8 + 16 * n, len(data), len(raw))
            data.extend(raw)

        add(0, b'{\n"classname" "func_dustmotes"\n}\n\0')
        add(26, bytes(16) + struct.pack("<i", 2) + bytes(152))
        add(33, bytes(20 * 25))
        add(
            35,
            struct.pack("<I4sHHII", 1, b"prps", 0, 4, len(data) + 20, 12) + bytes(12),
        )
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as pak:
            pak.writestr("materials/maps/a.vtf", vtf())
        add(40, buffer.getvalue())
        output = maps.convert(bytes(data))
        self.assertIn(b'"SpriteName" "particle/sparkles"', output)
        self.assertEqual(struct.unpack_from("<I", output, 428)[0], 176)
        self.assertEqual(struct.unpack_from("<I", output, 780)[0], 64)
        pos = struct.unpack_from("<I", output, 568)[0]
        self.assertEqual(struct.unpack_from("<I", output, pos + 12)[0], pos + 20)
        with zipfile.ZipFile(io.BytesIO(output)) as result:
            self.assertEqual(
                result.namelist(), ["materials/maps/a.tth", "materials/maps/a.ttz"]
            )

    def test_phy(self):
        raw = bytearray(100)
        struct.pack_into("<5I", raw, 0, 16, 0, 1, 99, 80)
        struct.pack_into("<2I", raw, 48, 80 << 8, 48)
        self.assertEqual(physics.model(raw)[64:68], b"IVPS")
        with self.assertRaises(ValueError):
            physics.model(raw[:-1])

    def test_vertex_encoding(self):
        self.assertEqual(normal_delta(0, 0, 1), (5313 * 12, 128))
        self.assertEqual(normal_delta(0, 0, -2), (0, 255))
        self.assertEqual(sum(models.weights([0.7, 0.2, 0.1, 0], 3)), 255)
        self.assertEqual(
            legacy.channel(b"\x02\x04\x01\x00\x02\x00", 0, 4), [1, 2, 2, 2]
        )
        self.assertEqual(legacy.quat(0, 0, 0), (0, 0, 0, 1))
        self.assertEqual(topology.ROWS[0, 1, 2], 17)

    def test_vtx_strip(self):
        data = bytearray(struct.pack("<9i", 6, 24, 0, 3, 41, 1, 167, 1, 36))
        data.extend(struct.pack("<6ifiiB", 1, 8, 1, 8, 1, 12, 0, 1, 9, 0))
        data.extend(struct.pack("<6iB", 3, 52, 3, 97, 1, 25, 2))
        data.extend(topology.STRIP.pack(3, 0, 3, 0, 1, 1, 0, 0))
        for j in range(3):
            data.extend(topology.VERTEX.pack(0, 1, 2, 3, 0, -1, -1, -1, j, 1))
        data.extend(struct.pack("<3Hii", 0, 1, 2, 0, 0))
        struct.pack_into("<i", data, 24, len(data) - 8)
        result = topology.convert(data, 41, [[[3]]])
        self.assertEqual(struct.unpack_from("<i", result)[0], 107)
        self.assertEqual(struct.unpack_from("<3hB", result, 72), (3, 3, 1, 10))
        with self.assertRaises(ValueError):
            topology.convert(data, 42, [[[3]]])
