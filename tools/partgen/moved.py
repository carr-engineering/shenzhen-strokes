#!/usr/bin/env python3
"""Find finished strokes that ended up far from where the source drawing has them: a stroke given to the wrong part
is often drawn in a corner, too small for faults.py to notice.

moved.py [OUT.json]    writes [character, largest shift, stroke] with the largest first (shares of the character's size)."""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "strokepack")]
import recipe  # noqa: E402
import shape  # noqa: E402

OUT = HERE.parents[1] / "build/partgen"


def boxes(strokes):
    """The strokes' boxes, relative to the box of the whole character."""
    b = []
    for s in strokes:
        p = np.array(list(shape.flatten(*recipe.unpack(s), step=20)), float)
        b.append(np.r_[p.min(0), p.max(0)])
    b = np.array(b)
    low, high = b[:, :2].min(0), b[:, 2:].max(0)
    return (b - np.tile(low, 2)) / np.tile(np.maximum(high - low, 60), 2)


def resized(r, a, b):
    """How much the worst part of two strokes or more changed its size, shape or place: a part drawn far too small."""
    own, worst = np.array(r.get("d", r["p"])), 0.0
    for k in set(own.tolist()):
        m = own == k
        if m.sum() < 2:
            continue
        A, B = (np.r_[x[m][:, :2].min(0), x[m][:, 2:].max(0)] for x in (a, b))
        sa, sb = np.maximum(A[2:] - A[:2], .08), np.maximum(B[2:] - B[:2], .08)
        size = max(abs(np.log(np.hypot(*sb) / np.hypot(*sa))), .7 * np.abs(np.log(sb / sa)).max())
        worst = max(worst, float(size + np.abs((A[:2] + A[2:]) / 2 - (B[:2] + B[2:]) / 2).max()))
    return worst


def main():
    found, parts = [], []
    for f in sorted((OUT / "explorer/d").glob("*.json"), key=lambda p: int(p.stem)):
        for r in json.loads(f.read_text()):
            if len(r["g"]) > 2:
                a, b = boxes(r["o"]), boxes(r["g"])
                d = np.abs(a - b).max(1)
                parts.append((resized(r, a, b), r["c"]))
                found.append([r["c"], round(float(d.max()), 3), int(d.argmax())])
    found.sort(key=lambda x: -x[1])
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT / "moved.json"
    out.write_text(json.dumps(found, ensure_ascii=False))
    print(len(found), "drawings;", sum(x[1] > .35 for x in found), "with a stroke moved by more than 0.35:",
          "".join(x[0] for x in found if x[1] > .35))
    print("parts that changed most:", "".join(c for _, c in sorted(parts, reverse=True)[:120]))


if __name__ == "__main__":
    main()
