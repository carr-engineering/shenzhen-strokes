#!/usr/bin/env python3
"""Refresh layout constraints in state.pkl without changing the fitted drawing library.

Rebuild with standard.py when membership or the source data changes. Run compose.py
afterwards to regenerate the explorer from this state.
"""
import argparse
import json
import pickle
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from build_components import OUTPUT, load_corpus  # noqa: E402
from constraints import constrain  # noqa: E402

OUT = HERE.parent.parent / "build/partgen"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, default=HERE.parents[2] / "shenzhen-dictionary/pipeline/out/packs/decomposition.db")
    args = parser.parse_args()
    path = OUT / "state.pkl"
    state = pickle.loads(path.read_bytes())
    corpus, sha = load_corpus()
    layer = json.loads(OUTPUT.read_bytes())
    if layer["corpusSha256"] != sha:
        raise ValueError("Stale component layer")
    with sqlite3.connect(args.pack.resolve().as_uri() + "?mode=ro", uri=True) as pack:
        ids = dict(pack.execute("select ch, ids from decomp"))
    records = state["extra"] | corpus
    mappings = state["extra"] | layer["characters"]
    changed = []
    for ch, info in state["chars"].items():
        current = [(p["label"], p["slot"], p["idx"]) for p in info["parts"]]
        leaves, tree = constrain(ch, records[ch], mappings[ch], ids.get(ch), current, info["layout"])
        if [(l, s) for l, _, s in leaves] != [(l, s) for l, _, s in current]:
            raise ValueError(f"{ch}: membership changed. Rebuild with standard.py.")
        if tree != info["layout"]:
            info["layout"] = tree
            changed.append(ch)
    print("Updated layouts:", len(changed), "".join(changed))
    if changed:
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(pickle.dumps(state))
        tmp.replace(path)


if __name__ == "__main__":
    main()
