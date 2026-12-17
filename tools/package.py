"""Build the portable x64 package using the uv-managed CPython runtime."""

import shutil
import struct
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def build():
    if (
        sys.platform != "win32"
        or sys.version_info[:2] != (3, 15)
        or struct.calcsize("P") != 8
    ):
        raise SystemExit("Build with uv run --python 3.15 on Windows x64")
    base = Path(sys.base_prefix)
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    name = f"vtmb-beta-converter-{version}-win64"
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=dist) as work:
        dest = Path(work) / name
        runtime = dest / "runtime"
        runtime.mkdir(parents=True)
        for file in (
            "python.exe",
            "python315.dll",
            "python3.dll",
            "vcruntime140.dll",
            "vcruntime140_1.dll",
            "LICENSE.txt",
        ):
            shutil.copyfile(base / file, runtime / file)
        for file in (
            "unicodedata.pyd",
            "zlib1.dll",
            "_bz2.pyd",
            "_lzma.pyd",
            "_zstd.pyd",
        ):
            shutil.copyfile(base / "DLLs" / file, runtime / file)
        with zipfile.ZipFile(runtime / "python315.zip", "w") as lib:
            for path in (base / "Lib").rglob("*.py"):
                rel = path.relative_to(base / "Lib")
                if rel.parts[0] not in {
                    "site-packages",
                    "test",
                    "ensurepip",
                    "idlelib",
                    "tkinter",
                    "turtledemo",
                    "venv",
                }:
                    lib.write(path, rel.as_posix())
        (runtime / "python315._pth").write_text("python315.zip\n.\n", encoding="ascii")
        shutil.copytree(
            ROOT / "src/vtmb_beta_converter",
            runtime / "vtmb_beta_converter",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        shutil.copyfile(ROOT / "README.md", dest / "README.md")
        shutil.copyfile(
            ROOT / "converter.example.toml", dest / "converter.example.toml"
        )
        for tool, flag in (("Convert", ""), ("Convert with UP", "--up")):
            (dest / (tool + ".cmd")).write_text(
                '@echo off\nsetlocal\n"%~dp0runtime\\python.exe" -B -m vtmb_beta_converter '
                + flag
                + " %*\n"
                'set "result=%errorlevel%"\nif not defined VTMB_NO_PAUSE pause\nexit /b %result%\n',
                encoding="ascii",
            )
        subprocess.run(
            [runtime / "python.exe", "-B", "-m", "vtmb_beta_converter", "--help"],
            cwd=dest,
            check=True,
        )
        print(shutil.make_archive(str(dist / name), "zip", work, name))


if __name__ == "__main__":
    build()
