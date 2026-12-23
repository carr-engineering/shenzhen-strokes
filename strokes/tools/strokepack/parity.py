#!/usr/bin/env python3
"""Write what the reference decoder reads for some characters, for the Kotlin parity test.

    python strokes/tools/strokepack/parity.py PACK OUT.json.gz [--every 400]
"""
import argparse
import gzip
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import read  # noqa: E402
import shape  # noqa: E402


def one(a):
    path, chars = a
    P, out = read.Pack(Path(path).read_bytes()), {}
    for c in chars:
        h, rows = P.read(c), []
        for v in h["strokes"]:
            p, q = shape.thin(v[read.RING])
            flat = [*p[0], *q.reshape(-1)]
            rows.append([[round(900 - x if i & 1 else x, 2) for i, x in enumerate(flat)],
                         [round(900 - x if i & 1 else x, 2) for i, x in enumerate(v[read.NS:].reshape(-1))]])
        out[c] = {"op": h["op"].strip(), "parts": [P.names[p["label"]] for p in h["parts"]], "owner": h["owner"],
                  "radical": [int(x) for x in h["radical"]], "child": h["child"],
                  "children": [[o.strip(), x] for o, x in h["children"]], "strokes": rows, "tree": P.parts(c)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pack")
    ap.add_argument("out")
    ap.add_argument("--every", type=int, default=400)
    a = ap.parse_args()
    # and some whose parts are grouped, have no code point, or are drawn with fewer strokes than on their own
    chars = sorted({*read.Pack(Path(a.pack).read_bytes()).characters()[:: a.every], *"贏脳兼犀龘㒖㒫"}, key=ord)
    with ProcessPoolExecutor(4) as pool:
        out = {k: v for d in pool.map(one, [(a.pack, chars[i::16]) for i in range(16)]) for k, v in d.items()}
    text = json.dumps(dict(sorted(out.items())), ensure_ascii=False, separators=(",", ":")).encode()
    Path(a.out).write_bytes(gzip.compress(text, 9, mtime=0))
    print(len(out), "characters")


if __name__ == "__main__":
    main()
