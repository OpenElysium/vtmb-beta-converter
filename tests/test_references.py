import struct
import unittest
from unittest.mock import Mock, patch

from vtmb_beta_converter import maps, models
from vtmb_beta_converter.references import MapReferences, ModelIndex


class ModelPathTests(unittest.TestCase):
    old = "models/character/npc/stripper/stripper.mdl"
    common = "models/character/npc/common/stripper/stripper.mdl"
    cinematic = "models/cinematic/characters/npc/stripper/stripper.mdl"

    def refs(self, *names):
        return MapReferences(ModelIndex({n: Mock() for n in names}))

    @patch.object(models, "bundle")
    def test_duplicate_basename_and_unchanged_non_model_fields(self, bundle):
        refs = self.refs(self.common, self.cinematic)
        raw = (
            f'"model" "{self.old.upper()}"\n"model" "{self.cinematic}"\n'
            f'"message" "{self.old}"\n"ChildModel" "{self.old}"\n'
            '"model" "*1"\n'
        ).encode()
        out = refs.entities(raw)
        self.assertEqual(out.count(self.common.encode()), 2)
        self.assertIn(f'"message" "{self.old}"'.encode(), out)
        self.assertIn(self.cinematic.encode(), out)
        self.assertIn(b'"model" "*1"', out)
        self.assertEqual(
            refs.changes[self.old], {"replacement": self.common, "count": 2}
        )
        bundle.assert_called_once()

    def test_exact_ambiguous_and_missing(self):
        refs = self.refs(self.common, self.old)
        path = self.old.upper().replace("/", "\\").encode()
        self.assertEqual(refs.replace(path), path)
        self.assertFalse(refs.changes)
        refs = self.refs(self.common, self.common.replace("common", "unique"))
        self.assertEqual(refs.replace(path), path)
        self.assertIsNone(refs.changes[self.old]["replacement"])
        self.assertEqual(self.refs(self.cinematic).replace(path), path)

    @patch.object(models, "bundle", side_effect=ValueError("bad VTX"))
    def test_failed_bundle_is_not_a_replacement(self, _):
        refs = self.refs(self.common)
        self.assertEqual(refs.replace(self.old.encode()), self.old.encode())
        self.assertIsNone(refs.changes[self.old]["replacement"])

    @patch.object(models, "bundle")
    def test_game_lump_dictionary_and_absolute_relocation(self, _):
        for key in (b"prps", b"prpd"):
            refs = self.refs(self.common)
            sub = struct.pack("<I128s", 1, self.old.encode()) + b"tail"
            game = struct.pack("<i4sHHii", 1, key, 0, 4, 1020, len(sub)) + sub
            result = maps.game_lump(game, 1000, 2200, refs)
            self.assertEqual(struct.unpack_from("<i", result, 12)[0], 2220)
            self.assertEqual(result[24:152], self.common.encode().ljust(128, b"\0"))
            self.assertEqual(result[152:], b"tail")
            with self.assertRaises(ValueError):
                maps.game_lump(
                    game[:20] + struct.pack("<I", 2) + sub[4:], 1000, 2200, refs
                )

    @patch.object(models, "bundle")
    def test_named_character_reference(self, _):
        target = "models/character/npc/unique/downtown/nines/nines.mdl"
        refs = self.refs(target)
        self.assertEqual(
            refs.replace(b"models/character/npc/nines/nines_ref.mdl"), target.encode()
        )
        self.assertEqual(
            refs.replace(b"models/character/npc/other/nines_ref.mdl"),
            b"models/character/npc/other/nines_ref.mdl",
        )

    def test_material_fallback_preserves_search_order(self):
        data = bytearray(448)
        struct.pack_into("<4i", data, 292, 1, 424, 1, 444)
        struct.pack_into("<ii", data, 424, 24, 0)
        data.extend(b"body\0")
        struct.pack_into("<i", data, 444, len(data))
        data.extend(b"models/character/npc/Stripper/\0")
        self.assertEqual(models.material_paths(data, {}), data)
        entries = {"materials/models/character/npc/common/stripper/body.vmt"}
        fixed = models.material_paths(data, entries)
        n, index = struct.unpack_from("<ii", fixed, 300)
        self.assertEqual(n, 2)
        original, fallback = struct.unpack_from("<ii", fixed, index)
        self.assertEqual(original, 453)
        self.assertTrue(
            fixed[fallback:].startswith(b"models/character/npc/common/stripper/\0")
        )
        self.assertEqual(struct.unpack_from("<i", fixed, 140)[0], len(fixed))
        self.assertEqual(models.material_paths(fixed, entries), fixed)
