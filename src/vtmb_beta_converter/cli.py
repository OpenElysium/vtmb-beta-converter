"""Convert one build or a directory of prototype builds to Open Elysium mods."""

import argparse
import json
import re
import struct
import sys
import zipfile
import zlib
from collections import Counter
from pathlib import Path

from . import config, maps, models, textures
from .packs import assets
from .references import MapReferences, ModelIndex

GROUPS = {
    "maps": (".bsp",),
    "textures": (".vtf", ".vmt"),
    "models": (".mdl",),
    "sound": (".wav", ".mp3", ".lip", ".vcd", ".vfe", "sound/schemes/"),
    "particles": ("particles/",),
}


def gameinfo(up=False):
    parent = "            Game    Unofficial_Patch\n" if up else ""
    return (
        '"GameInfo"\n{\n    Game "Bloodlines Prototype"\n'
        "    FileSystem\n    {\n        SteamAppId 2600\n        ToolsAppId 211\n"
        "        SearchPaths\n        {\n            Game    |gameinfo_path|.\n"
        + parent
        + "            Game    Vampire\n        }\n    }\n}\n"
    )


def convert_one(name, entries, warnings, refs=None):
    raw = entries[name].read()
    base, ext = name.rsplit(".", 1)
    if ext == "vtf":
        try:
            header, payload = textures.convert(raw)
        except ValueError as original:
            try:
                repaired = textures.recover(raw)
                header, payload = textures.convert(repaired)
            except ValueError:
                raise original
            w, h = struct.unpack_from("<HH", repaired, 16)
            warnings[name] = f"Truncated top mip removed. Recovered {w}x{h}."
        return {base + ".tth": header, base + ".ttz": payload}
    if ext == "bsp":
        output = maps.convert(raw, refs)
        if (
            struct.unpack_from("<i", raw, 4)[0] == 16
            and struct.unpack_from("<I", raw, 428)[0]
        ):
            warnings[name] = (
                "Reconstructed legacy terrain with approximate lightmap samples and disconnected edges."
            )
        return {name: output}
    if ext == "mdl":
        return models.bundle(base, raw, entries)
    if ext == "vfe":
        # These two tables are byte-identical to retail and retain a 64-byte name.
        field = (
            72
            if name
            in ("expressions/phonemes_weak.vfe", "expressions/phonemes_strong.vfe")
            else 136
        )
        if raw[:8] != b"EFV\0" + bytes(4) or struct.unpack_from("<i", raw, field)[
            0
        ] != len(raw):
            raise ValueError("unexpected expression table header")
    return {name: raw}


def discover(source):
    if source.is_file() and source.suffix.lower() in (".vpk", ".exe"):
        source = source.parent
    if not source.is_dir():
        raise ValueError(f"Not a build directory: {source}")

    def usable(root):
        return any(root.glob("pack*.vpk")) or any(
            (root / name).is_dir() for name in ("models", "maps", "materials")
        )

    if usable(source):
        return [source]
    if usable(source / "Vampire"):
        return [source / "Vampire"]
    builds = source / "builds" if (source / "builds").is_dir() else source
    found = [
        child / "Vampire"
        for child in sorted(builds.iterdir())
        if child.is_dir() and usable(child / "Vampire")
    ]
    if not found:
        raise ValueError(
            "No packs, maps, models or materials found. Select a build or Vampire directory."
        )
    return found


def mod_name(root):
    label = (
        root.parent.name if root.name.lower() in ("vampire", "extracted") else root.name
    )
    return "Beta_" + re.sub("[^a-zA-Z0-9_-]", "_", label)[:40]


def process(source, target, types, match, up=False, start="asylum_interior"):
    print(f"Indexing {source}", flush=True)
    entries = assets(source)
    suffixes = tuple(t for t in types if t.startswith("."))
    folders = tuple(t for t in types if t.endswith("/"))
    names = [
        n
        for n in entries
        if match in n
        and (n.endswith(suffixes) or (n.startswith(folders) and n.endswith(".txt")))
    ]
    if not names:
        raise ValueError("No matching assets")
    target.mkdir(parents=True)
    (target / "cfg").mkdir()
    counts = Counter()
    errors = {}
    warnings = {}
    versions = Counter()
    model_index = ModelIndex(entries)
    references = {}
    (target / "gameinfo.txt").write_text(gameinfo(up), encoding="ascii")
    with target.with_suffix(".jsonl").open("x", encoding="utf8") as log:
        for j, name in enumerate(names):
            if j % 500 == 0:
                print(f"[{j}/{len(names)}] {name}", flush=True)
            try:
                if name.endswith((".mdl", ".bsp")):
                    versions[
                        f"{name[-3:]} {struct.unpack_from('<i', entries[name].read(8), 4)[0]}"
                    ] += 1
                refs = MapReferences(model_index) if name.endswith(".bsp") else None
                outputs = convert_one(name, entries, warnings, refs)
                if refs and refs.changes:
                    references[name] = refs.changes
            except (
                ValueError,
                struct.error,
                zipfile.BadZipFile,
                zlib.error,
                OverflowError,
            ) as exc:
                errors[name] = str(exc)
                continue
            for rel, data in outputs.items():
                path = target / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                counts[path.suffix] += 1
            print(
                json.dumps(
                    {"source": name, "outputs": {k: len(v) for k, v in outputs.items()}}
                ),
                file=log,
            )
    config.launcher(target, start)
    summary = {
        "source": str(source),
        "parent": "Unofficial_Patch" if up else "Vampire",
        "selected": len(names),
        "versions": versions,
        "written": counts,
        "warnings": warnings,
        "skipped": errors,
        "map_models": references,
    }
    report = target.with_suffix(".json")
    report.write_text(json.dumps(summary, indent=2), encoding="utf8")
    print(
        f"{len(names) - len(errors)}/{len(names)} inputs processed, {len(errors)} skipped. See {report}"
    )
    print(f"Mod folder: {target}\n{dict(counts)}")
    return bool(errors)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "source",
        type=Path,
        nargs="?",
        help="build, Vampire, extracted or builds directory",
    )
    parser.add_argument(
        "destination",
        type=Path,
        nargs="?",
        help="new output directory (default: Converted beside input)",
    )
    parser.add_argument(
        "--only",
        choices=GROUPS,
        nargs="+",
        default=[g for g in GROUPS if g != "particles"],
        help="select groups (particles are opt-in)",
    )
    parser.add_argument("--match", default="", help="case-insensitive path substring")
    parser.add_argument(
        "--up",
        action="store_true",
        help="mount Unofficial_Patch between the mod and Vampire",
    )
    parser.add_argument(
        "--config", type=Path, help="install fresh mod folders using a local TOML file"
    )
    args = parser.parse_args(argv)
    try:
        start = "asylum_interior"
        if args.config:
            if args.source or args.destination or args.up:
                parser.error("Set paths and UP in the config file when using --config")
            settings = config.read_config(args.config.resolve())
            roots = [root for source in settings.sources for root in discover(source)]
            target = settings.game
            args.up = settings.up
            start = settings.start
            if any(
                root.parent == target or target.is_relative_to(root) for root in roots
            ):
                raise ValueError("Keep the prototype and target game separate")
        else:
            if not args.source:
                parser.error("Specify a source folder or --config")
            source = args.source.resolve()
            roots = discover(source)
            if source.is_file():
                source = source.parent
            target = (
                args.destination.resolve()
                if args.destination
                else source.parent / "Converted"
            )
            if not args.destination:
                index = 1
                while target.exists():
                    index += 1
                    target = source.parent / f"Converted-{index}"
            if target.exists() or any(target.is_relative_to(r) for r in roots):
                raise ValueError("Use a new directory outside the input assets")
        jobs = {}
        for root in roots:
            mod = target / (mod_name(root) + ("_UP" if args.up else ""))
            if mod in jobs or any(
                p.exists()
                for p in (mod, mod.with_suffix(".json"), mod.with_suffix(".jsonl"))
            ):
                raise ValueError(
                    f"Output already exists or duplicate build name: {mod}"
                )
            if args.config and len(bytes(str(mod), "utf8")) >= 128:
                raise ValueError(f"Choose a shorter game path for the engine: {mod}")
            jobs[mod] = root
        types = tuple(ext for group in args.only for ext in GROUPS[group])
        match = args.match.lower().replace(chr(92), "/")
        status = 0
        for mod, root in jobs.items():
            try:
                partial = process(root, mod, types, match, args.up, start)
                status = max(status, int(partial))
            except (OSError, ValueError) as exc:
                print(f"{root}: {exc}", file=sys.stderr)
                status = 2
        return status
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
