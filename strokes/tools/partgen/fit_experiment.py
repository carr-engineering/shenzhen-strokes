#!/usr/bin/env python3
"""Feasibility experiment: rebuild every base character from a shared library of part drawings.

Each character is cut "down to radicals" with its AnimCJK decomposition: a stroke belongs to the
outermost part on its chain that is a radical form, or that contains no radical form below it.
Single-stroke radicals (一 丨 丶 …) never form a part of their own. Every part instance is keyed by
(label, stroke count, slot), where slot is the parent's IDS operator and the child's position.
For each key we pick k representative drawings (k-medoids) and refit every instance by scaling a
representative into the instance's own bounding box, as a recipe would. Error is the mean distance
between fitted and original medians, sampled at 7 points per stroke, on the 1,024-unit canvas.

Read-only: prints a report and writes JSON under build/partgen/. Needs numpy.
"""
from __future__ import annotations

import argparse
import collections
import gzip
from functools import lru_cache
import json
import math
import sqlite3
import sys
import unicodedata
from pathlib import Path

import numpy as np

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))
from acjk import ParseError, display_label, parse, strokes, walk_nodes  # noqa: E402
from build_components import SINGLE_STROKE_RADICALS, STROKE_CHARS, load_animcjk, load_corpus  # noqa: E402
import generate_stroke_data as codec  # noqa: E402

ROOT = TOOLS.parent
OUT = ROOT / "build/partgen"
SAMPLES = 7


def radical_set(animcjk, pack: Path | None) -> set[str]:
    forms = {unicodedata.normalize("NFKC", chr(c)) for c in range(0x2F00, 0x2FD6)}
    forms |= {unicodedata.normalize("NFKC", chr(c)) for c in range(0x2E80, 0x2EF4)}
    forms |= {form for _, form in animcjk.get("\0radical-forms", [])}
    for versions in animcjk.values():
        for _, text in versions:
            try:
                forms |= {n.label for n in walk_nodes(parse(text)) if n.radical and n.label}
            except ParseError:
                pass
    if pack and pack.exists():
        db = sqlite3.connect(pack)
        forms |= {f for f, in db.execute("select form from radical_form")}
    return forms - SINGLE_STROKE_RADICALS - STROKE_CHARS


def leaf_parts(root, is_radical):
    """[(node, slot, [stroke indexes])] at radical depth, ordered by first stroke."""
    contains = {}

    def mark(n):
        here = any([mark(c) for c in n.children])
        contains[id(n)] = here
        return here or is_radical(n.label)

    mark(root)
    chains = strokes(root)
    if is_radical(root.label) or not contains[id(root)]:
        return [(root, ("", 0), list(range(len(chains))))]
    parent_of = {}
    for n in walk_nodes(root):
        for i, c in enumerate(n.children):
            parent_of[id(c)] = (n, i)
    groups = {}
    for s, chain in enumerate(chains):
        pick = next((m for m in chain if is_radical(m.label) or not contains[id(m)]), chain[-1] if chain else root)
        parent, index = parent_of.get(id(pick), (root, 0))
        key = id(pick)
        if key not in groups:
            groups[key] = (pick, (parent.idc or "", index), [])
        groups[key][2].append(s)
    return sorted(groups.values(), key=lambda g: g[2][0])


@lru_cache(maxsize=32768)
def _bounds(outline):
    xs, ys = [], []
    for _, coords in codec.parse_path(outline):
        xs.extend(coords[0::2])
        ys.extend(coords[1::2])
    return min(xs), max(xs), min(ys), max(ys)


def bbox(record, indexes):
    left, right, bottom, top = zip(*(_bounds(record["strokes"][i]) for i in indexes))
    x0, x1, y0, y1 = min(left), max(right), min(bottom), max(top)
    return x0, max(x1, x0 + 20), y0, max(y1, y0 + 20)


def resample(points, n=SAMPLES):
    p = np.asarray(points, float)
    if len(p) == 1:
        return np.repeat(p, n, axis=0)
    seg = np.linalg.norm(np.diff(p, axis=0), axis=1)
    t = np.concatenate([[0], np.cumsum(seg)])
    if t[-1] == 0:
        return np.repeat(p[:1], n, axis=0)
    u = np.linspace(0, t[-1], n)
    return np.stack([np.interp(u, t, p[:, 0]), np.interp(u, t, p[:, 1])], axis=1)


def medoids(norm, dims, k, cap=48, seed=0):
    """Greedy k-medoids. norm: (m, s, 7, 2) in the unit box; dims: (m, 2). Returns (chosen, errors)."""
    m = len(norm)
    rng = np.random.default_rng(seed)
    cand = np.arange(m) if m <= cap else rng.choice(m, cap, replace=False)
    # err[c, t]: mean distance when candidate c is scaled into target t's box.
    diff = (norm[cand][:, None] - norm[None]) * dims[None, :, None, None, :]
    err = np.linalg.norm(diff, axis=-1).mean(axis=(2, 3))
    chosen, best, rep = [], np.full(m, np.inf), np.zeros(m, int)
    for _ in range(min(k, len(cand))):
        gain = np.minimum(err, best[None]).sum(axis=1)
        c = int(np.argmin(gain))
        chosen.append(int(cand[c]))
        rep = np.where(err[c] < best, int(cand[c]), rep)
        best = np.minimum(best, err[c])
    medoids.rep = rep
    return chosen, best


def adaptive(norm, dims, tol, cap=48, seed=0):
    """Add representatives until every instance fits within tol; leftovers keep their own drawing."""
    m = len(norm)
    rng = np.random.default_rng(seed)
    cand = np.arange(m) if m <= cap else rng.choice(m, cap, replace=False)
    diff = (norm[cand][:, None] - norm[None]) * dims[None, :, None, None, :]
    err = np.linalg.norm(diff, axis=-1).mean(axis=(2, 3))
    chosen, best, rep = [], np.full(m, np.inf), np.arange(m)
    while (best > tol).any():
        covered = ((err <= tol) & (best[None] > tol)).sum(axis=1)
        c = int(np.argmax(covered))
        if covered[c] == 0:
            break
        chosen.append(int(cand[c]))
        rep = np.where(err[c] < best, int(cand[c]), rep)
        best = np.minimum(best, err[c])
    own = np.flatnonzero(best > tol)
    best[own] = 0.0
    rep[own] = own
    adaptive.rep = rep
    return chosen + [int(i) for i in own], best


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pack", type=Path, default=ROOT.parents[1] / "shenzhen-dictionary/pipeline/out/packs/decomposition.db")
    ap.add_argument("--hsk", type=Path, default=ROOT.parents[1] / "shenzhen-dictionary/pipeline/out/mandarin.db")
    ap.add_argument("--k", type=int, nargs="*", default=[1, 3])
    ap.add_argument("--tol", type=float, nargs="*", default=[6, 10, 15])
    ap.add_argument("--sheet", default="", help="characters to render with each mode (build/partgen/fit-sheet.json)")
    args = ap.parse_args()

    corpus, _ = load_corpus()
    animcjk = load_animcjk()
    radicals = radical_set(animcjk, args.pack)
    is_radical = lambda label: bool(label) and label in radicals  # noqa: E731

    instances = collections.defaultdict(list)   # key -> [(char, [stroke indexes], bbox)]
    per_char, uncovered = {}, []
    for ch in sorted(corpus, key=ord):
        rec = corpus[ch]
        root = None
        for _, text in animcjk.get(ch, []):
            try:
                cand = parse(text)
            except ParseError:
                continue
            if len(strokes(cand)) == len(rec["strokes"]):
                root = cand
                break
        if root is None:
            uncovered.append(ch)
            continue
        parts = []
        for node, slot, idx in leaf_parts(root, is_radical):
            key = (display_label(node), len(idx), slot)
            instances[key].append((ch, idx, bbox(rec, idx)))
            parts.append(key)
        per_char[ch] = parts

    hsk = set()
    if args.hsk.exists():
        hsk = {c for c, in sqlite3.connect(args.hsk).execute("select ch from hsk_char")}

    keys = list(instances)
    print(f"characters {len(corpus)}, decomposed {len(per_char)}, no matching AnimCJK entry {len(uncovered)}")
    print(f"part instances {sum(map(len, instances.values()))}, distinct keys {len(keys)}, "
          f"keys used once {sum(len(v) == 1 for v in instances.values())}")

    # Normalised medians per instance.
    norm, dims = {}, {}
    for key in keys:
        arr, dd = [], []
        for ch, idx, (x0, x1, y0, y1) in instances[key]:
            w, h = x1 - x0, y1 - y0
            pts = [(resample(corpus[ch]["medians"][i]) - [x0, y0]) / [w, h] for i in idx]
            arr.append(pts)
            dd.append([w, h])
        norm[key], dims[key] = np.asarray(arr), np.asarray(dd)

    lib_records = {}
    report = {}
    assign = collections.defaultdict(dict)
    for k in [*args.k, *(f"tol{t:g}" for t in args.tol)]:
        err_char = collections.defaultdict(list)   # char -> [(stroke count, mean error)]
        library_bytes, library_count = 0, 0
        for key in keys:
            fn = medoids if isinstance(k, int) else adaptive
            chosen, best = (medoids(norm[key], dims[key], k) if isinstance(k, int)
                            else adaptive(norm[key], dims[key], float(k[3:])))
            for t, r in enumerate(fn.rep):
                assign[k][(instances[key][t][0], key, t)] = int(r)
            library_count += len(chosen)
            for c in chosen:
                ch, idx, _ = instances[key][c]
                rec = corpus[ch]
                part = {"strokes": [rec["strokes"][i] for i in idx], "medians": [rec["medians"][i] for i in idx]}
                library_bytes += len(codec.encode_record(part))
                if k == 1:
                    lib_records[f"{key[0]}|{key[1]}|{key[2][0]}{key[2][1]}|{c}"] = ch
            for (ch, idx, _), e in zip(instances[key], best):
                # A key whose only instance is itself is stored, so it fits exactly.
                err_char[ch].append((len(idx), 0.0 if len(instances[key]) == 1 else float(e)))
        scores = {ch: sum(n * e for n, e in v) / sum(n for n, _ in v) for ch, v in err_char.items()}
        parts_total = sum(len(v) for v in per_char.values())
        recipe_bytes = parts_total * 9 + sum(len(corpus[c]["strokes"]) for c in per_char) + len(per_char) * 2
        row = {"library_drawings": library_count, "library_bytes": library_bytes, "recipe_bytes_est": recipe_bytes}
        for name, subset in (("all", scores), ("hsk", {c: s for c, s in scores.items() if c in hsk})):
            v = np.array(list(subset.values()))
            row[name] = {"n": len(v), **{f"under_{t}": round(float((v < t).mean() * 100), 1) for t in (10, 15, 25, 35, 50)},
                         "median": round(float(np.median(v)), 1), "p90": round(float(np.percentile(v, 90)), 1)}
        report[k] = row
        print(f"{k}: library {library_count} drawings, {library_bytes/1e6:.2f} MB raw + recipes ~{recipe_bytes/1e6:.2f} MB")
        for name in ("all", "hsk"):
            r = row[name]
            print(f"   {name:4s} n={r['n']:5d} median {r['median']:5.1f} p90 {r['p90']:5.1f} | "
                  + " ".join(f"<{t}: {r[f'under_{t}']}%" for t in (10, 15, 25, 35, 50)))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "fit-report.json").write_text(json.dumps({"report": report, "uncovered": "".join(uncovered),
                                                    "keys": len(keys)}, ensure_ascii=False, indent=1))
    if args.sheet:
        sheet = {}
        for ch in args.sheet:
            if ch not in per_char:
                continue
            rec = corpus[ch]
            out = {"original": rec["strokes"]}
            for k in assign:
                paths = list(rec["strokes"])
                for key, items in ((key, instances[key]) for key in set(per_char[ch])):
                    for t, (c2, idx, box) in enumerate(items):
                        if c2 != ch:
                            continue
                        src_ch, src_idx, src_box = items[assign[k][(ch, key, t)]]
                        sx = (box[1] - box[0]) / (src_box[1] - src_box[0])
                        sy = (box[3] - box[2]) / (src_box[3] - src_box[2])
                        for i, j in zip(idx, src_idx):
                            parts = []
                            for cmd, co in codec.parse_path(corpus[src_ch]["strokes"][j]):
                                xy = [round((v - src_box[0]) * sx + box[0]) if n % 2 == 0 else round((v - src_box[2]) * sy + box[2])
                                      for n, v in enumerate(co)]
                                parts.append(" ".join([cmd, *map(str, xy)]))
                            paths[i] = " ".join(parts)
                out[str(k)] = paths
            sheet[ch] = out
        (OUT / "fit-sheet.json").write_text(json.dumps(sheet, ensure_ascii=False))
    top = sorted(instances.items(), key=lambda kv: -len(kv[1]))[:25]
    print("most shared parts:", " ".join(f"{k[0]}{k[2][0]}{k[2][1]}×{len(v)}" for k, v in top))


if __name__ == "__main__":
    main()
