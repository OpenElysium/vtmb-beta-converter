"""Index the Troika pack format directly, without an extraction pass."""

import ntpath
import struct
from dataclasses import dataclass
from pathlib import Path


def asset_name(raw: str) -> str:
    name = raw.replace("\\", "/").lower()
    if any(
        not part or part in (".", "..") or ":" in part or ntpath.isreserved(part)
        for part in name.split("/")
    ):
        raise ValueError(f"unsafe asset path {raw!r}")
    return name


@dataclass(frozen=True)
class Entry:
    file: Path
    offset: int
    size: int

    def read(self, limit=None):
        n = self.size if limit is None else min(limit, self.size)
        with self.file.open("rb") as stream:
            stream.seek(self.offset)
            data = stream.read(n)
        if len(data) != n:
            raise ValueError(f"short read in {self.file}")
        return data


def directory(path: Path):
    size = path.stat().st_size
    with path.open("rb") as stream:
        for footer in (8, 9):
            if size < footer:
                continue
            stream.seek(-footer, 2)
            count, index = struct.unpack("<II", stream.read(8))
            end = size - footer
            if not 0 < count <= min(1_000_000, (end - index) // 13):
                continue
            stream.seek(index)
            entries = []
            for _ in range(count):
                if stream.tell() + 12 > end:
                    break
                (length,) = struct.unpack("<I", stream.read(4))
                if not 0 < length <= min(1024, end - stream.tell() - 8):
                    break
                name = stream.read(length).decode("latin1")
                offset, n = struct.unpack("<II", stream.read(8))
                if offset + n > index:
                    break
                entries.append((name, Entry(path, offset, n)))
            if len(entries) == count and stream.tell() == end:
                return [(asset_name(name), entry) for name, entry in entries]
    raise ValueError(f"invalid pack directory in {path}")


def assets(root: Path):
    if (root / "Vampire").is_dir():
        root = root / "Vampire"
    result = {}
    for pack in sorted(root.glob("pack*.vpk")):
        result.update(directory(pack))
    for folder in (
        "maps",
        "materials",
        "models",
        "sound",
        "scenes",
        "expressions",
        "particles",
    ):
        for path in (root / folder).rglob("*"):
            if path.is_file():
                result[asset_name(str(path.relative_to(root)))] = Entry(
                    path, 0, path.stat().st_size
                )
    return result
