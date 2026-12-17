"""Resolve stale map references against one prototype's own model library."""

import re
import struct
from collections import defaultdict

from . import models

# Match complete quoted key/value pairs. Never rewrite dialogue, entity outputs,
# brush numbers or arbitrary occurrences of a filename in the BSP.
FIELDS = re.compile(rb'"([^"\r\n]+)"[ \t]+"([^"\r\n]*)"')
MODEL_FIELDS = {b"model", b"childmodel", b"shootmodel"}


def category(path):
    parts = path.split("/")
    # A cinematic mesh and an NPC can have the same name and parent folder.
    depth = 3 if parts[1] == "character" else 2
    return "/".join(parts[:depth])


class ModelIndex:
    def __init__(self, entries):
        self.entries = entries
        self.by_name = defaultdict(list)
        self.resolved = {}
        for path in entries:
            if path.startswith("models/") and path.endswith(".mdl"):
                self.by_name[category(path), path.rsplit("/", 1)[1]].append(path)

    def candidates(self, path):
        folder, filename = path.rsplit("/", 1)
        kind = category(path)
        matches = self.by_name[kind, filename]
        if (
            not matches
            and kind == "models/character/npc"
            and filename.endswith("_ref.mdl")
        ):
            # Older character references such as beckett_ref became beckett.
            stem = filename.removesuffix("_ref.mdl")
            if folder.endswith("/" + stem):
                matches = [
                    p
                    for p in self.by_name[kind, stem + ".mdl"]
                    if p.endswith("/" + stem + "/" + stem + ".mdl")
                ]
        if len(matches) > 1:
            parent = folder.rsplit("/", 1)[-1]
            matches = [p for p in matches if p.endswith("/" + parent + "/" + filename)]
        return matches

    def resolve(self, path):
        if path in self.entries:
            return path
        if path not in self.resolved:
            choices = self.candidates(path)
            target = None
            if len(choices) == 1 and len(choices[0].encode("latin1")) < 128:
                candidate = choices[0]
                # In a maps-only export the model pass never runs. Check the
                # complete replacement bundle once before introducing a link.
                try:
                    models.bundle(
                        candidate[:-4], self.entries[candidate].read(), self.entries
                    )
                except ValueError, struct.error, OverflowError:
                    pass
                else:
                    target = candidate
            self.resolved[path] = target
        return self.resolved[path]


class MapReferences:
    def __init__(self, index):
        self.index = index
        self.changes = {}

    def replace(self, raw):
        path = raw.decode("latin1").lower().replace("\\", "/")
        if not path.startswith("models/") or not path.endswith(".mdl"):
            return raw
        target = self.index.resolve(path)
        if target == path:
            return raw
        record = self.changes.setdefault(path, {"replacement": target, "count": 0})
        record["count"] += 1
        return target.encode("latin1") if target else raw

    def entities(self, data):
        def field(m):
            if m[1].lower() not in MODEL_FIELDS:
                return m[0]
            return m[0][: m.start(2) - m.start()] + self.replace(m[2]) + b'"'

        return FIELDS.sub(field, data)

    def dictionary(self, data, start, size):
        # Static and detail prop dictionaries both begin with count + char[128][].
        if size < 4:
            raise ValueError("missing prop dictionary")
        (count,) = struct.unpack_from("<I", data, start)
        if 4 + 128 * count > size:
            raise ValueError("prop dictionary outside game lump")
        for j in range(count):
            pos = start + 4 + 128 * j
            raw = bytes(data[pos : pos + 128]).partition(b"\0")[0]
            replacement = self.replace(raw)
            if replacement != raw:
                data[pos : pos + 128] = replacement.ljust(128, b"\0")
