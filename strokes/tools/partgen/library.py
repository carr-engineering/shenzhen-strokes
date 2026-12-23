#!/usr/bin/env python3
"""Choose the shared part drawings, and give every part of every character the best one.

Reads build/partgen/state.pkl (standard.py: which strokes form which part) and reviewed.pkl
(reviewed.py: the drawings) and rebuilt.pkl (rebuild.py), redraws traced strokes (brush.py), and writes state.pkl again with new
donors. Membership and layout do not change, so this takes a minute, not standard.py's half hour.

How well a drawing suits a place is judged by shape, not only by distance:
  place   mean distance between the pen lines once the drawing is scaled into the place's box
  worst   the same for its worst stroke
  shape   the worst stroke's deviation as a share of that stroke's own length (a small part drawn
          from a differently built donor is close in units and still wrong: 八 in 肃)
  aspect  how unevenly the drawing would be stretched, which turns brush strokes into slabs
Each is divided by its limit; the cost is the largest. 1 or less is a good fit.

A part gets as few drawings as cover all its places at --tol: its standalone character first, then
greedily the drawing that suits the most places left. Every place then uses the best of them.
"""
from __future__ import annotations

import argparse
import collections
import multiprocessing
import pickle
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from brush import repair  # noqa: E402
from fit_experiment import bbox, resample  # noqa: E402
from pen import Curves  # noqa: E402
import generate_stroke_data as codec  # noqa: E402

OUT = HERE.parents[1] / "build/partgen"
S = 9
LIMIT = {"place": 30.0, "worst": 52.0, "shape": 0.17, "aspect": 0.60}
POOL = 220
STRETCH = 0.62          # how unevenly a loosely fitting part may still be scaled (log of the ratio)
ROUGH = 6.5             # tolerance for parts that would otherwise show a traced stroke
_G = {}


def norm_shape(rec, idx):
    b = bbox(rec, idx)
    o, d = np.array([b[0], b[2]], float), np.array([b[1] - b[0], b[3] - b[2]], float)
    return np.stack([(resample(rec["medians"][i], S) - o) / d for i in idx]), d, b


def cost(src, sdim, dst, dims):
    """src (n,S,2) with size sdim against dst (m,n,S,2) with sizes dims (m,2) -> (m,)"""
    D = dims[:, None, None, :]
    diff = (src[None] - dst) * D
    per = np.linalg.norm(diff, axis=-1).mean(-1)                      # m, n
    T = dst * D
    ln = np.linalg.norm(np.diff(T, axis=2), axis=-1).sum(-1)          # m, n
    c = diff - diff.mean(2, keepdims=True)
    dev = np.sqrt((c ** 2).sum(-1).mean(-1)) / (ln + 25)
    ratio = np.log(dims / sdim)
    aspect = np.abs(ratio[:, 0] - ratio[:, 1])
    if src.shape[0] == 1:                                             # one stroke: a flat box has no aspect
        aspect = np.minimum(aspect, 0.3)
    size = np.abs(ratio).max(1) / 1.5
    return np.stack([per.mean(1) / LIMIT["place"], per.max(1) / LIMIT["worst"], dev.max(1) / LIMIT["shape"],
                     aspect / LIMIT["aspect"], size / LIMIT["aspect"]]).max(0) + 0.05 * aspect


def same_strokes(src, dst):
    """Stroke by stroke the same place and direction (a trace can list its strokes in another order)."""
    if np.linalg.norm(src.mean(1) - dst.mean(1), axis=-1).max() > 0.27:
        return False
    a, b = src[:, -1] - src[:, 0], dst[:, -1] - dst[:, 0]
    cos = (a * b).sum(-1) / np.maximum(np.linalg.norm(a, axis=-1) * np.linalg.norm(b, axis=-1), 1e-6)
    small = np.minimum(np.linalg.norm(a, axis=-1), np.linalg.norm(b, axis=-1)) < 0.15
    return bool((small | (cos > 0.35)).all())


def choose(key):
    """-> [(donor char, idx)], [(place, drawing, cost)] for one part."""
    label, n = key
    rec, places, hsk, base, tol = _G["records"], _G["places"][key], _G["hsk"], _G["base"], _G["tol"]
    shp = [norm_shape(rec[ch], idx) for ch, _, idx in places]
    X, D = np.stack([s[0] for s in shp]), np.stack([s[1] for s in shp])
    m = len(places)
    whole = np.array([len(idx) == len(rec[ch]["strokes"]) for ch, _, idx in places])
    drawings, C, shapes, sizes = [], [], [], []
    if label in base and len(base[label]["strokes"]) == n:
        s = norm_shape(base[label], list(range(n)))
        drawings.append((label, list(range(n))))
        C.append(cost(s[0], s[1], X, D))
        shapes.append(s[0])
        sizes.append(s[1])
    ok = np.array([ch in base for ch, _, _ in places])                # donors are hand drawn only
    open_ = ~whole
    if C:
        open_ &= C[0] > tol
    rng = np.random.default_rng(3)
    cand = np.flatnonzero(ok & ~whole)
    if len(cand):
        pool = cand if len(cand) <= POOL else rng.choice(cand, POOL, replace=False)
        E = np.stack([cost(X[c], D[c], X, D) for c in pool])
        prefer = np.array([0.4 if hsk.get(places[c][0]) else 0.0 for c in pool])
        while open_.any():
            hits = ((E <= tol) & open_).sum(1)
            if hits.max() == 0:
                rest = np.flatnonzero(open_ & ok)
                if not len(rest) or len(cand) <= POOL:
                    break
                pool = rest if len(rest) <= POOL else rng.choice(rest, POOL, replace=False)
                E = np.stack([cost(X[c], D[c], X, D) for c in pool])
                prefer = np.array([0.4 if hsk.get(places[c][0]) else 0.0 for c in pool])
                hits = ((E <= tol) & open_).sum(1)
                if hits.max() == 0:
                    break
            mean = np.where(open_ & (E <= tol), E, 0).sum(1) / np.maximum(hits, 1)
            b = int(np.argmax(np.where(hits > 0, hits + prefer - mean, -1)))
            drawings.append((places[pool[b]][0], places[pool[b]][2]))
            C.append(E[b])
            shapes.append(X[pool[b]])
            sizes.append(D[pool[b]])
            open_ &= E[b] > tol
    out = []
    M = np.stack(C) if C else np.full((1, m), np.inf)
    best = M.argmin(0)
    traced = _G["traced"]
    for t in range(m):
        c = float(M[best[t], t])
        # a part traced from a skeleton takes a hand drawing even when the fit is loose
        rough = bool(traced.get(places[t][0], set()) & set(places[t][2]))
        if rough and c > tol:
            fits = [d for d in np.argsort(M[:, t]) if M[d, t] <= ROUGH and same_strokes(shapes[d], X[t])
                    and (n == 1 or abs(np.log(D[t][0] / D[t][1] / sizes[d][0] * sizes[d][1])) < STRETCH)]
            best[t] = fits[0] if fits else best[t]
            c = float(M[best[t], t]) if fits else ROUGH + 1
        near = c <= (ROUGH if rough else tol)
        out.append((t, -1 if whole[t] and not (rough and near) or not near else int(best[t]), c, list(map(float, shp[t][2]))))
    return key, drawings, out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tol", type=float, default=1.0)
    ap.add_argument("--state", type=Path, default=OUT / "state.pkl")
    args = ap.parse_args()
    state = pickle.loads(args.state.read_bytes())
    rv = pickle.loads((OUT / "reviewed.pkl").read_bytes())
    base = rv["base"]
    curves = Curves(base)
    fixed, errs = repair(rv["exp"], rv["traced"], base, curves.target)
    # characters that began as a trace of a printed font are drawn anew, so nothing of the trace is left
    rebuilt = pickle.loads((OUT / "rebuilt.pkl").read_bytes())
    fixed.update(rebuilt)
    errs = [x for x in errs if x[1] not in rebuilt]
    rv["traced"] = {c: v for c, v in rv["traced"].items() if c not in rebuilt}
    # drawings come from the review, everything else (colour groups, source file) stays as it was
    extra = {c: {**state["extra"][c], "strokes": r["strokes"], "medians": r["medians"]} for c, r in {**rv["exp"], **fixed, **rv["add"]}.items()}
    records = {**extra, **base}
    places = collections.defaultdict(list)
    for ch, info in state["chars"].items():
        for k, p in enumerate(info["parts"]):
            places[(p["label"], len(p["idx"]))].append((ch, k, p["idx"]))
    raw = collections.defaultdict(set)             # strokes no hand-drawn stroke could replace
    for e, c, i in errs:
        if fixed[c]["strokes"][i] == rv["exp"][c]["strokes"][i]:
            raw[c].add(i)
    traced = {c: set(v) for c, v in rv["traced"].items()}
    _G.update(traced=traced, records=records, places=places, hsk=state["hsk"], base=base, tol=args.tol)
    keys = sorted(places, key=lambda k: -len(places[k]))
    kinds, used, lib = collections.Counter(), set(), {}
    with multiprocessing.get_context("fork").Pool() as pool:
        for key, drawings, rows in pool.imap_unordered(choose, keys, chunksize=1):
            lib[key] = drawings
            for t, d, c, box in rows:
                ch, k, idx = places[key][t]
                p = state["chars"][ch]["parts"][k]
                whole = d < 0 and len(idx) == len(records[ch]["strokes"])
                src, sidx = (ch, idx) if d < 0 else drawings[d]
                kind = "whole" if whole else "own" if d < 0 else "base" if src == key[0] and len(sidx) == len(
                    records[src]["strokes"]) else "variant"
                p.pop("rough", None)
                if d >= 0 and traced.get(ch, set()) & set(idx):
                    # compose.py: go back to the own strokes only for a real collision, never when they are raw
                    p["rough"] = "raw" if raw[ch] & set(idx) else "redrawn"
                p.update({"from": src, "sidx": list(sidx), "kind": kind, "drawing": d, "err": 0.0 if d < 0 else c,
                          "box": box})
                kinds[(state["chars"][ch]["set"][0], kind)] += 1
                used.add((src, tuple(sidx)))
    left = [(ch, p["label"]) for ch in traced for p in state["chars"][ch]["parts"] if p["from"] == ch and traced[ch] & set(p["idx"])]
    print("parts still traced:", len(left), " ".join(f"{c}:{l}" for c, l in left))
    size = 0
    for ch, idx in used:
        r = records[ch]
        size += len(codec.encode_record({"strokes": [r["strokes"][i] for i in idx], "medians": [r["medians"][i] for i in idx]}))
    state["extra"], state["base"], state["curves"] = extra, base, curves
    (OUT / "state.pkl").write_bytes(pickle.dumps(state))
    print(dict(kinds))
    print(f"drawings stored: {len(used)}, {size / 1e6:.2f} MB; most drawings per part:",
          [(k[0], len(v), len(places[k])) for k, v in sorted(lib.items(), key=lambda x: -len(x[1]))[:12]])


if __name__ == "__main__":
    main()
