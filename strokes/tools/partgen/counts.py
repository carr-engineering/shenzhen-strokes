#!/usr/bin/env python3
"""Parts drawn with an unusual number of strokes: a missing stroke (曠 without the last stroke of 日), a stroke split in
two (冫 of 𠗦), or strokes given to the wrong part.

    python strokes/tools/partgen/counts.py [--rare 3]

Most of what it lists is a regional form (艹 with four strokes), so it is a list to look at, not a test.
"""
from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "build/partgen/explorer/d"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rare", type=int, default=3, help="list a count only when at most this many characters have it")
    a = ap.parse_args()
    rows = {r["c"]: r for f in DATA.glob("*.json") for r in json.loads(f.read_text())}
    where = collections.defaultdict(set)
    for c, r in rows.items():
        for own, parts in (("q", "Q"), ("p", "P")):
            for k, p in enumerate(r[parts]):
                if p["l"] in rows and p["l"] != c:
                    where[p["l"], sum(x == k for x in r[own])].add(c)
    for (label, n), chars in sorted(where.items(), key=lambda x: (len(x[1]), x[0])):
        usual = len(rows[label]["g"])
        if n != usual and len(chars) <= a.rare:
            print(f"{label} {usual} -> {n}: {''.join(sorted(chars))}")


if __name__ == "__main__":
    main()
