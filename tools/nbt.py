"""Minimal NBT reader for the port's verification tools.

Structure templates are gzipped big-endian NBT.  This reads the subset the
campaign's checks need (compound/list/string/int/long/byte/short/float/double/
arrays) and returns plain Python values, so a template's palette and block
list can be counted without the game.
"""

from __future__ import annotations

import gzip
import struct

TAG_END = 0
TAG_BYTE = 1
TAG_SHORT = 2
TAG_INT = 3
TAG_LONG = 4
TAG_FLOAT = 5
TAG_DOUBLE = 6
TAG_BYTE_ARRAY = 7
TAG_STRING = 8
TAG_LIST = 9
TAG_COMPOUND = 10
TAG_INT_ARRAY = 11
TAG_LONG_ARRAY = 12


class Reader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0

    def take(self, n: int) -> bytes:
        out = self.data[self.pos : self.pos + n]
        if len(out) != n:
            raise ValueError("truncated NBT")
        self.pos += n
        return out

    def unpack(self, fmt: str):
        size = struct.calcsize(fmt)
        return struct.unpack(fmt, self.take(size))[0]

    def string(self) -> str:
        return self.take(self.unpack(">H")).decode("utf-8", "replace")

    def payload(self, tag: int):
        if tag == TAG_BYTE:
            return self.unpack(">b")
        if tag == TAG_SHORT:
            return self.unpack(">h")
        if tag == TAG_INT:
            return self.unpack(">i")
        if tag == TAG_LONG:
            return self.unpack(">q")
        if tag == TAG_FLOAT:
            return self.unpack(">f")
        if tag == TAG_DOUBLE:
            return self.unpack(">d")
        if tag == TAG_BYTE_ARRAY:
            return self.take(self.unpack(">i"))
        if tag == TAG_STRING:
            return self.string()
        if tag == TAG_LIST:
            kind = self.unpack(">b")
            count = self.unpack(">i")
            return [self.payload(kind) for _ in range(count)]
        if tag == TAG_COMPOUND:
            out = {}
            while True:
                kind = self.unpack(">b")
                if kind == TAG_END:
                    return out
                name = self.string()
                out[name] = self.payload(kind)
        if tag == TAG_INT_ARRAY:
            count = self.unpack(">i")
            return [self.unpack(">i") for _ in range(count)]
        if tag == TAG_LONG_ARRAY:
            count = self.unpack(">i")
            return [self.unpack(">q") for _ in range(count)]
        raise ValueError(f"unknown NBT tag {tag}")


def load(path: str) -> dict:
    """The root compound of a (gzipped) NBT file."""
    with open(path, "rb") as handle:
        raw = handle.read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    reader = Reader(raw)
    kind = reader.unpack(">b")
    if kind != TAG_COMPOUND:
        raise ValueError(f"{path}: root tag {kind} is not a compound")
    reader.string()
    return reader.payload(TAG_COMPOUND)


def palette_blocks(template: dict) -> list[str]:
    """Every block id a template's palette names, in palette order."""
    return [entry["Name"] for entry in template.get("palette", [])]


def block_counts(template: dict) -> dict[str, int]:
    """How many blocks of each id a template places."""
    palette = template["palette"]
    counts: dict[str, int] = {}
    for block in template.get("blocks", []):
        index = block.get("state", 0)
        name = palette[index]["Name"] if index < len(palette) else "<bad palette index>"
        counts[name] = counts.get(name, 0) + 1
    return counts
