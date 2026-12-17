"""Path configuration and portable content mod launchers."""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Install:
    sources: list[Path]
    game: Path
    up: bool
    start: str


def read_config(path):
    settings = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    unknown = settings.keys() - {"betas", "game_root", "unofficial_patch", "start_map"}
    if unknown:
        raise ValueError(f"Unknown settings: {', '.join(sorted(unknown))}")

    def folder(value):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Expected a nonempty directory path")
        return (path.parent / Path(value).expanduser()).resolve()

    betas = settings.get("betas")
    if not isinstance(betas, list) or not betas:
        raise ValueError("Set betas to a list of build directories")
    game = folder(settings.get("game_root"))
    if not (game / "Vampire.exe").is_file() or not (game / "Vampire").is_dir():
        raise ValueError(f"Expected Vampire.exe and Vampire under {game}")
    up = "unofficial_patch" in settings
    if up:
        patch = folder(settings["unofficial_patch"])
        if (
            patch != (game / "Unofficial_Patch").resolve()
            or not (patch / "gameinfo.txt").is_file()
        ):
            raise ValueError(
                "Point unofficial_patch to the Unofficial_Patch folder beside Vampire.exe, or omit it for OE"
            )
    start = settings.get("start_map", "asylum_interior")
    if not isinstance(start, str) or not re.fullmatch("[a-zA-Z0-9_-]{1,63}", start):
        raise ValueError("Use a map name without an extension or path")
    return Install([folder(item) for item in betas], game, up, start)


def launcher(target, start):
    maps = sorted(f.stem for f in (target / "maps").glob("*.bsp"))
    if not maps:
        return
    (target / "maps.txt").write_text("\n".join(maps) + "\n", encoding="utf8")
    if start not in maps:
        start = next((m for m in maps if re.fullmatch("[a-zA-Z0-9_-]{1,63}", m)), None)
    if not start:
        return
    # The UP loader fails on a quoted -game token. Use the sanitized folder name.
    (target / "Play.cmd").write_text(
        '@echo off\nsetlocal\ncd /d "%~dp0.." || exit /b 2\n'
        "if not exist Vampire.exe (echo Put this mod beside Vampire.exe & pause & exit /b 2)\n"
        f"Vampire.exe -game {target.name} -window -w 1024 -h 768 -console +map {start}\n",
        encoding="ascii",
    )
