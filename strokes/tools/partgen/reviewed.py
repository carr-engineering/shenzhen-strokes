#!/usr/bin/env python3
"""Export the dictionary's reviewed drawings for the part generator -> build/partgen/reviewed.pkl.

base: the animator corpus, exp: the approved expansion with its refits, add: the Cantonese
additions, traced: {character: [stroke indexes]} still drawn from a skeleton, not by a brush,
printed: the characters whose drawing began as a trace of a printed-style font (rebuild.py).
Run again whenever pipeline/strokes changes there.
"""
import argparse
import csv
import gzip
import json
import pickle
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--strokes", type=Path, default=ROOT.parents[1] / "shenzhen-dictionary/pipeline/strokes")
    args = ap.parse_args()
    sys.path[:0] = [str(args.strokes), str(ROOT / "tools")]
    import build
    import generate_stroke_data as codec

    base = build.load_corpus(codec)
    exp = build.component_data.apply_expansion(build.release.read(codec, base))
    build.apply_reviews(codec, base, exp)
    with (args.strokes / "characters.tsv").open() as f:
        add = {c: r for c, r in build.generate(codec, base, csv.DictReader(f, delimiter="\t")).items() if c not in base}
    evidence = json.loads(gzip.decompress((args.strokes / "expansion/released.json.gz").read_bytes()))["evidence"]
    traced = {}
    for ch, e in evidence.items():
        if e["method"] != "trajectory":
            continue
        done = e["trajectory"].get("brushes") or [None] * len(exp[ch]["strokes"])
        plan = build.REFITS.get(ch)
        refit = {i for p in (plan["pieces"] if plan else []) if p[0] for i in p[3]}
        if ch in build.REDRAW or ch in build.TRAVEL:
            continue
        left = [i for i, b in enumerate(done) if not b and i not in refit]
        if left:
            traced[ch] = left
    out = ROOT / "build/partgen/reviewed.pkl"
    out.write_bytes(pickle.dumps({"base": base, "exp": exp, "add": add, "traced": traced,
                                  "printed": sorted(c for c, e in evidence.items() if e["method"] == "trajectory")}))
    print(len(base), len(exp), len(add), "traced:", len(traced), sum(map(len, traced.values())))


if __name__ == "__main__":
    main()
