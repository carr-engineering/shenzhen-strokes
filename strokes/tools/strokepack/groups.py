#!/usr/bin/env python3
"""The inner layouts of a pack: that 脳 is 月 beside (𭕄 above 凶), when the middle group has no character of its own.

A character's recipe lists 月 𭕄 凶. The label text of the pack ends with a line per layout: its operators, with a dot
for each part, then the characters built that way ("⿰.⿱..脳…"). A reader that does not know these lines skips them.

    python strokes/tools/strokepack/groups.py IN.hzp OUT.hzp     # write them again from structure.tsv, drawings untouched
"""
import collections
import re
import struct
import sys
import zlib
from pathlib import Path

OPERATORS = "⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻⿼⿽"
TABLE = Path(__file__).resolve().parents[1] / "partgen/structure.tsv"
TOKEN = re.compile(r"&[^;]*;|.", re.S)


def table():
    rows = (line.rstrip("\n").split("\t") for line in TABLE.open() if not line.startswith("# character"))
    return {c: s for c, s in rows}


def lines(chars):
    want, known = collections.defaultdict(str), table()
    for c in sorted(chars, key=ord):
        t = TOKEN.findall(known.get(c, ""))
        if sum(x in OPERATORS for x in t) > 1:
            want["".join(x if x in OPERATORS else "." for x in t)] += c
    return [k + want[k] for k in sorted(want)]


def main(source, target):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import read
    data = Path(source).read_bytes()
    pack, at, head = read.Pack(data), 4, []
    while len(head) < 10:
        v = shift = 0
        while True:
            b, at = data[at], at + 1
            v, shift = v | (b & 127) << shift, shift + 7
            if b < 128:
                break
        head.append(v)

    def uv(v):
        return bytes([v]) if v < 128 else bytes([v & 127 | 128]) + uv(v >> 7)
    start = at + head[2] + 1 + head[7] + head[8]
    text = "\n".join([*(x for x in pack.names if len(x) > 1), *lines(pack.characters())]).encode()
    out = data[:4] + b"".join(map(uv, [*head[:9], len(text)])) + data[at:start] + text + data[start + head[9]:-4]
    Path(target).write_bytes(out + struct.pack(">I", zlib.crc32(out)))
    print(f"{len(data):,} -> {len(out) + 4:,} bytes")


if __name__ == "__main__":
    main(*sys.argv[1:])
