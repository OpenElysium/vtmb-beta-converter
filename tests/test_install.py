import contextlib
import io
import struct
import tempfile
import unittest
from pathlib import Path

from vtmb_beta_converter import cli, config


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.game = self.root / "Game"
        (self.game / "Vampire").mkdir(parents=True)
        (self.game / "Vampire.exe").touch()
        (self.game / "Unofficial_Patch").mkdir()
        (self.game / "Unofficial_Patch/gameinfo.txt").write_text("base patch")
        for date in ("2004-01-26", "2004-02-01"):
            folder = self.root / "Prototypes" / date / "Vampire"
            (folder / "maps").mkdir(parents=True)
            (folder / "particles").mkdir()
            (folder / "particles/test.txt").write_text("unsupported")
            for name in ("diner", "yard"):
                (folder / f"maps/{name}.bsp").write_bytes(
                    struct.pack("<4sI", b"VBSP", 17) + bytes(1028)
                )
        self.file = self.root / "converter.local.toml"
        self.file.write_text(
            "betas=['Prototypes']\ngame_root='Game'\nstart_map='yard'\n"
        )

    def test_oe(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["--config", str(self.file)]), 0)
        for date in ("2004-01-26", "2004-02-01"):
            mod = self.game / f"Beta_{date}"
            self.assertTrue((mod / "cfg").is_dir())
            self.assertIn(
                f"-game Beta_{date} -window -w 1024 -h 768 -console +map yard",
                (mod / "Play.cmd").read_text(),
            )
            self.assertNotIn("Unofficial_Patch", (mod / "gameinfo.txt").read_text())
            self.assertFalse((mod / "particles").exists())
            self.assertEqual(
                (mod / "maps.txt").read_text().splitlines(), ["diner", "yard"]
            )
        with (
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as failure,
        ):
            cli.main(["--config", str(self.file)])
        self.assertEqual(failure.exception.code, 2)

    def test_up(self):
        self.file.write_text(
            self.file.read_text() + "unofficial_patch='Game/Unofficial_Patch'\n"
        )
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["--config", str(self.file)]), 0)
        info = (self.game / "Beta_2004-01-26_UP/gameinfo.txt").read_text()
        self.assertLess(info.index("|gameinfo_path|"), info.index("Unofficial_Patch"))
        self.assertLess(info.index("Unofficial_Patch"), info.index("Vampire"))
        self.assertEqual(
            (self.game / "Unofficial_Patch/gameinfo.txt").read_text(), "base patch"
        )

    def test_wrong_patch_and_bad_map(self):
        for setting in (
            "unofficial_patch='Prototypes'",
            "start_map='a & b'",
            "start_map='../bad'",
        ):
            self.file.write_text("betas=['Prototypes']\ngame_root='Game'\n" + setting)
            with self.assertRaises(ValueError):
                config.read_config(self.file)
