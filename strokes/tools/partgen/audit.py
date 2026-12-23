#!/usr/bin/env python3
"""Quality audit of the decompositions in build/partgen/state.pkl.

Checks every layout node against what its operator says about geometry (on stroke medians):
  ⿰ ⿲  children left to right, not overlapping much across
  ⿱ ⿳  children top to bottom
  ⿴ ⿵ ⿶ ⿷ ⿸ ⿹ ⿺  the frame reaches past the inner part on each side it encloses
and lists parts whose strokes fit their library drawing badly. Writes build/partgen/audit.json.
"""
from __future__ import annotations

import collections
import json
import pickle
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from fit_experiment import bbox  # noqa: E402
from build_components import load_corpus  # noqa: E402

OUT = HERE.parent.parent / "build/partgen"
SIDES = {"⿴": "LRTB", "⿵": "LRT", "⿶": "LRB", "⿷": "LTB", "⿸": "LT", "⿹": "RT", "⿺": "LB"}


def strokes_of(t):
    if not t[0] and t[1] and not isinstance(t[1][0], tuple):
        return list(t[1][0])
    return [s for k in t[1] for s in strokes_of(k)]


def node_problem(op, boxes, margin=8.0):
    """None, or a short reason the children's strokes do not sit where op puts them."""
    if op in "⿰⿲":
        for a, b in zip(boxes, boxes[1:]):
            ov = min(a[1], b[1]) - max(a[0], b[0])
            if (a[0] + a[1]) >= (b[0] + b[1]) or ov > 0.5 * min(a[1] - a[0], b[1] - b[0]) + margin:
                return "not left to right"
    elif op in "⿱⿳":
        for a, b in zip(boxes, boxes[1:]):
            ov = min(a[3], b[3]) - max(a[2], b[2])
            if (a[2] + a[3]) <= (b[2] + b[3]) or ov > 0.5 * min(a[3] - a[2], b[3] - b[2]) + margin:
                return "not top to bottom"
    elif op in SIDES and len(boxes) == 2:
        o, i = boxes
        need = {"L": o[0] < i[0] - margin, "R": o[1] > i[1] + margin,
                "B": o[2] < i[2] - margin, "T": o[3] > i[3] + margin}
        missing = [s for s in SIDES[op] if not need[s]]
        if missing:
            return "frame does not enclose on " + "".join(missing)
    return None


def audit(chars, records):
    issues = collections.defaultdict(list)
    for ch, info in chars.items():
        rec = records[ch]
        part_of = {s: k for k, p in enumerate(info["parts"]) for s in p["idx"]}

        def walk(t, depth):
            op, kids = t[0], t[1]
            if not op or not isinstance(kids[0], tuple):
                return
            base = op.lstrip("~")
            sets = [strokes_of(k) for k in kids]
            if all(sets) and not op.startswith("~"):
                why = node_problem(base, [bbox(rec, s) for s in sets])
                if why:
                    inside = len({part_of[s] for s in strokes_of(t)}) == 1
                    issues["layout"].append({"ch": ch, "op": base, "depth": depth, "labels": [k[2] for k in kids],
                                             "why": why, "inside_part": inside, "set": info["set"]})
            for k in kids:
                walk(k, depth + 1)

        walk(info["layout"], 0)
        for p in info["parts"]:
            if p["err"] > 30:
                issues["fit"].append({"ch": ch, "label": p["label"], "err": round(p["err"], 1), "set": info["set"]})
    return issues


def main():
    state = pickle.loads((OUT / "state.pkl").read_bytes())
    corpus, _ = load_corpus()
    records = {**state["extra"], **corpus}
    issues = audit(state["chars"], records)
    lay = issues["layout"]
    print("layout problems:", len(lay), "in", len({x["ch"] for x in lay}), "characters")
    print("  by operator:", collections.Counter(x["op"] for x in lay).most_common())
    print("  by reason:", collections.Counter(x["why"] for x in lay).most_common(8))
    print("  inside one part (display only):", sum(x["inside_part"] for x in lay))
    print("  top level:", sum(x["depth"] == 0 for x in lay))
    print("  by set:", collections.Counter(x["set"] for x in lay))
    print("fit over 30:", len(issues["fit"]))
    (OUT / "audit.json").write_text(json.dumps(issues, ensure_ascii=False, indent=0))


if __name__ == "__main__":
    main()
