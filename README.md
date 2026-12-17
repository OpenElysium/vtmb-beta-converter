# VTMB Beta Converter

Turn the January 26 and February 1, 2004 Bloodlines prototypes into separate content mods. Explore their maps with **Open Elysium** or **retail Bloodlines 1.2 with the Unofficial Patch loader**.

Bring your own prototype files and installed game. The converter reads the original packs and loose maps directly. Each build gets its own folder, so the two builds can coexist. The converter leaves your base game files, patch files and saves alone.

This is an experimental asset converter. Maps can render while quests, AI and scripted events fail. Use a separate save for each mod.

## Portable download for Windows x64

[Download the v0.1.1 ZIP](https://github.com/OpenElysium/vtmb-beta-converter/releases/download/v0.1.1/vtmb-beta-converter-0.1.1-win64.zip) and extract it. Python is included.

1. Drag the folder containing a prototype's `Vampire.exe` onto `Convert.cmd` for OE or `Convert with UP.cmd` for retail with UP.
2. Open the new `Converted` directory next to the input folder. Copy the entire `Beta_...` directory beside your installed game's `Vampire.exe`.
3. Open `Play.cmd` inside the mod. The default map is Asylum. See [Play a map](#play-a-map) to change it.

For automatic installation, copy `converter.example.toml` to `converter.local.toml`, edit the paths as shown below and run `.\Convert.cmd --config converter.local.toml` from the extracted directory in PowerShell.

## Install from source on Windows

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and download or clone this repository. In PowerShell, open the project directory and run

```powershell
Copy-Item converter.example.toml converter.local.toml
notepad converter.local.toml
```

For a retail installation with UP, edit the paths to match your machine. Single quotes keep Windows backslashes literal.

```toml
betas = ['D:\BloodlinesBetas\2004-01-26', 'D:\BloodlinesBetas\2004-02-01']
game_root = 'D:\Games\Bloodlines'
unofficial_patch = 'D:\Games\Bloodlines\Unofficial_Patch'
start_map = 'asylum_interior'
```

For Open Elysium without UP, point `game_root` at the folder containing its `Vampire.exe` and `Vampire` directory. Omit `unofficial_patch`.

```toml
betas = ['D:\BloodlinesBetas']
game_root = 'D:\Games\Open Elysium'
start_map = 'diner_interior'
```

Each entry in `betas` can point at a build, its `Vampire` directory, or a folder containing dated builds. The converter looks for `Vampire\pack*.vpk` and `Vampire\maps\*.bsp`. A loader's `extracted` folder works for loose assets, but normally lacks the maps. Relative paths are resolved from the TOML file. Keep the game path short for the original engine. Allow roughly 5 GB of free space per build.

Close the game. Save the file and run

```powershell
uv run vtmb-beta-converter --config converter.local.toml
```

uv manages Python 3.15. The converter only uses the standard library. The game directory must be writable. No game process starts during conversion.

## Play a map

For the UP example, open `D:\Games\Bloodlines\Beta_2004-02-01_UP\Play.cmd`. It opens the configured map in a 1024×768 window. Press Enter if UP waits at the loading screen. For a different map, open `maps.txt` in the mod folder and change the name after `+map` in `Play.cmd`. With the developer console enabled, you can also enter `map diner_interior`.

You can also launch directly from the game directory. Pick the command for your installation.

```powershell
# Retail with UP
.\Vampire.exe -game Beta_2004-02-01_UP -window -w 1024 -h 768 +map asylum_interior

# Open Elysium
.\Vampire.exe -game Beta_2004-01-26 -window -w 1024 -h 768 +map diner_interior
```

The converter generates a `gameinfo.txt` in each mod. For UP the search order is the converted folder, then `Unofficial_Patch`, then `Vampire`. The OE example uses the converted folder and `Vampire`. A missing start map falls back to the first available map with a console-safe name. Keep the generated folder name when moving a mod.

A summary JSON and a per-file JSONL manifest sit next to each mod directory. Exit code 0 means all selected inputs converted, 1 means some assets were skipped, and 2 means a setup or processing error. The two known missing or mismatched model pairs cause code 1 on both complete builds. Check the report before playing. For a fresh run, move the old mod and both reports aside first. Back up any saves in the mod directory.

## Convert without installing

To write to a new folder instead of the game directory, supply paths directly. Add `--up` to generate the UP mount order.

```powershell
uv run vtmb-beta-converter 'D:\BloodlinesBetas' 'D:\Converted' --up
uv run vtmb-beta-converter 'D:\BloodlinesBetas\2004-02-01' 'D:\OneMap' --only maps --match asylum_interior
```

Copy the generated `Beta_...` folder beside `Vampire.exe` to install. A filtered export only contains the matching inputs and their direct file siblings. Use a full conversion to get map dependencies.

## Updating from v0.1.0

Regenerate the mod from your original prototype files. The changes affect both maps and models. Back up your old mod and its reports first, including any saves. You can also convert into a new staging folder and compare the results before replacing anything.

The converter checks model paths in map entities and static and detail prop dictionaries. It preserves existing paths and searches the same build and model category for unambiguous replacements. Each replacement must have a convertible MDL and VTX bundle. The report's `map_models` section lists the old path, replacement and reference count for each affected map. A null replacement means the original reference was kept. Files supplied by the parent game can still load there.

Both versions of `girlsgirlsgirls` now have 63 corrected model references. The cinematic model also searches the relocated material directory. All four rooms rendered textured characters on the January build in OE Release and the February build in retail with UP. The starting hallway itself is empty.

## What converts

- BSP 16 and 17 maps become retail BSP 17. The converter rebuilds terrain tables, fixes game lump offsets, converts embedded cubemaps, marks IVP collision surfaces and supplies a missing dust sprite default.
- VTF 7.0 and 7.1 textures become TTH/TTZ pairs. Every pair is decompressed and compared to its input. The damaged top level of `brick/bldg261la.vtf` is discarded, leaving a 256×256 texture.
- Models become MDL 2531 with VTX 107 companions and PHY collision where present. The converter rebuilds skeleton, mesh, material, sequence and include tables, preserves compatible animation tracks and converts older Euler rotations to quaternions.
- VMT materials, WAV and MP3 audio, sound schemes, LIP, VCD and compatible VFE files are carried over. Particle definitions are opt-in with `--only maps textures models sound particles` because several use syntax the final game rejects.

The converter excludes executables, game DLLs, Python scripts, dialogues and gameplay data. Retail or UP scripts may expect different map names and entities. Expect missing sounds, script errors, AI warnings and gameplay differences. Cloth simulation is omitted. Facial animation, melee metadata, old rigs and physics may differ. The oldest terrain in `yard` and `musext` uses approximate lightmap samples and lacks the retail neighbor graph.

## Tested builds

| Prototype | Maps | Models converted | Loose texture pairs |
| --- | ---: | ---: | ---: |
| 2004-01-26 | 142 | 3,021 of 3,023 | 8,604 |
| 2004-02-01 | 149 | 3,215 of 3,217 | 8,721 |

Both builds lack a matching VTX for `models/error.mdl` and have incompatible topology for `models/character/monster/undead/male2/undead_male2.mdl`. The converter skips both bundles. Counts describe file conversion. Only selected levels were tested in game.

Windowed smoke tests reached the January Asylum and February diner, Santa Monica and yard in OE main x86 Release. The January diner and February Asylum also rendered on retail 1.2 with UP 12.0. Both engines rendered February maps `warr_scripted_1`, `la_exterior` and `oceanhouse_interior`. OE also rendered `la`, `lanew` and `sea_cave`. UP logged skipped entity baselines in LA Exterior and Ocean House, so some objects may be missing or behave incorrectly. These tests did not cover the unpatched executable, every map or campaign play.

## Development

```powershell
uv run python -m unittest discover -s tests -v
uv build
uv run tools/package.py
```

The last command builds a portable Windows x64 ZIP from a uv-managed CPython 3.15 install. Extract the whole ZIP and drag a build onto `Convert.cmd` or `Convert with UP.cmd`. To install from a configuration file in the extracted directory, run `.\Convert.cmd --config converter.local.toml`. The package contains the converter and its Python runtime. Keep game data and local configurations out of the repository.
