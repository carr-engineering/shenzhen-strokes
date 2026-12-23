#!/usr/bin/env python3
"""Rebuild characters from a shared library of part drawings, one drawing per part, with stroke
weight evening.

1. Decompose each character "down to radicals" with its AnimCJK entry (see fit_experiment.py).
2. For every part key (label, stroke count, slot) pick one representative drawing (the medoid).
3. Place the representative into the part's box in the character (per-axis scale, as a recipe).
4. Even the weight: non-uniform scaling makes strokes thinner or thicker than drawn. Each placed
   stroke's width (outline area / centreline length) is brought back to the representative's own
   width, adjusted for the target character's density (busier characters are drawn thinner), by
   moving every outline point toward or away from the nearest point on the stroke's median.

Writes build/partgen/generated.json.gz (records + recipes) and build/partgen/report.json, plus a
comparison sheet for --sheet characters and the most extreme cases. Needs numpy.
"""
from __future__ import annotations

import argparse
import collections
import gzip
import json
import math
import sqlite3
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from fit_experiment import bbox, leaf_parts, medoids, radical_set, resample  # noqa: E402
from acjk import ParseError, display_label, parse, strokes  # noqa: E402
from build_components import load_animcjk, load_corpus  # noqa: E402
import generate_stroke_data as codec  # noqa: E402

ROOT = HERE.parent.parent
OUT = ROOT / "build/partgen"
FALLBACK = 25.0     # a part instance further than this from its shared drawing keeps its own drawing
SHORT = 90          # medians shorter than this are dots: width is not measured on them
LIMITS = (0.6, 1.7)  # weight correction factor bounds
DEADBAND = 0.06      # corrections smaller than this are left alone


# ---- geometry -------------------------------------------------------------------------------

def flatten(commands, steps=8):
    pts, cur = [], (0.0, 0.0)
    for cmd, c in commands:
        if cmd in "ML":
            cur = (c[0], c[1]); pts.append(cur)
        elif cmd == "Q":
            for t in np.linspace(0, 1, steps + 1)[1:]:
                pts.append(((1 - t) ** 2 * cur[0] + 2 * (1 - t) * t * c[0] + t * t * c[2],
                            (1 - t) ** 2 * cur[1] + 2 * (1 - t) * t * c[1] + t * t * c[3]))
            cur = (c[2], c[3])
        elif cmd == "C":
            for t in np.linspace(0, 1, steps + 1)[1:]:
                pts.append(((1 - t) ** 3 * cur[0] + 3 * (1 - t) ** 2 * t * c[0] + 3 * (1 - t) * t * t * c[2] + t ** 3 * c[4],
                            (1 - t) ** 3 * cur[1] + 3 * (1 - t) ** 2 * t * c[1] + 3 * (1 - t) * t * t * c[3] + t ** 3 * c[5]))
            cur = (c[4], c[5])
    return np.asarray(pts)


def area(commands):
    p = flatten(commands)
    x, y = p[:, 0], p[:, 1]
    return abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1))) / 2


def length(median):
    m = np.asarray(median, float)
    return float(np.linalg.norm(np.diff(m, axis=0), axis=1).sum()) if len(m) > 1 else 0.0


def width(commands, median):
    n = length(median)
    return area(commands) / n if n >= SHORT else None


def densify(median, step=6.0):
    m = np.asarray(median, float)
    if len(m) == 1:
        return m
    out = [m[0]]
    for a, b in zip(m[:-1], m[1:]):
        k = max(1, int(np.linalg.norm(b - a) // step))
        out.extend(a + (b - a) * t for t in np.linspace(0, 1, k + 1)[1:])
    return np.asarray(out)


def reweight(commands, median, factor):
    """Scale every outline coordinate's distance from the nearest median point by factor."""
    line = densify(median)
    out = []
    for cmd, c in commands:
        xy = np.asarray(c, float).reshape(-1, 2)
        if len(xy):
            d = np.linalg.norm(xy[:, None] - line[None], axis=-1)
            near = line[d.argmin(axis=1)]
            xy = near + (xy - near) * factor
        out.append((cmd, tuple(float(round(v)) for v in xy.ravel())))
    return out


def place(commands, src, dst):
    sx = (dst[1] - dst[0]) / (src[1] - src[0])
    sy = (dst[3] - dst[2]) / (src[3] - src[2])
    out = []
    for cmd, c in commands:
        out.append((cmd, tuple(float(round((v - src[0]) * sx + dst[0] if i % 2 == 0 else (v - src[2]) * sy + dst[2]))
                               for i, v in enumerate(c))))
    return out


def place_median(median, src, dst):
    sx = (dst[1] - dst[0]) / (src[1] - src[0])
    sy = (dst[3] - dst[2]) / (src[3] - src[2])
    return [[round((x - src[0]) * sx + dst[0]), round((y - src[2]) * sy + dst[2])] for x, y in median]


def svg(commands):
    return " ".join(" ".join([cmd, *(str(int(v)) for v in c)]) for cmd, c in commands)


# ---- generator ------------------------------------------------------------------------------

def density_curve(corpus):
    """Median stroke width by character stroke count, smoothed and made monotone."""
    by = collections.defaultdict(list)
    for rec in corpus.values():
        n = len(rec["strokes"])
        for s, m in zip(rec["strokes"], rec["medians"]):
            w = width(codec.parse_path(s), m)
            if w:
                by[min(n, 36)].append(w)
    xs = sorted(by)
    ys = [float(np.median(by[x])) for x in xs]
    smooth = [float(np.median(ys[max(0, i - 2): i + 3])) for i in range(len(ys))]
    for i in range(1, len(smooth)):
        smooth[i] = min(smooth[i], smooth[i - 1])
    return lambda n: float(np.interp(min(n, 36), xs, smooth))


def decompose(corpus, animcjk, radicals):
    is_radical = lambda label: bool(label) and label in radicals  # noqa: E731
    instances, per_char, uncovered = collections.defaultdict(list), {}, []
    for ch in sorted(corpus, key=ord):
        rec, root = corpus[ch], None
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
            parts.append((key, len(instances[key]) - 1))
        per_char[ch] = parts
    return instances, per_char, uncovered


def choose(instances, corpus):
    """One representative per key: the medoid of its instances' normalised medians."""
    reps, errors = {}, {}
    for key, items in instances.items():
        arr, dims = [], []
        for ch, idx, (x0, x1, y0, y1) in items:
            w, h = x1 - x0, y1 - y0
            arr.append([(resample(corpus[ch]["medians"][i]) - [x0, y0]) / [w, h] for i in idx])
            dims.append([w, h])
        chosen, best = medoids(np.asarray(arr), np.asarray(dims), 1)
        reps[key], errors[key] = chosen[0], best
    return reps, errors


def build(corpus, instances, per_char, reps, density, even=True, errors=None):
    """errors: per-key instance errors; when given, outliers and whole-character parts keep their own drawing."""
    out = {}
    for ch, parts in per_char.items():
        n = len(corpus[ch]["strokes"])
        strokes_, medians_, comps, recipe = [None] * n, [None] * n, [None] * n, []
        for p, (key, t) in enumerate(parts):
            _, idx, box = instances[key][t]
            r = reps[key]
            if errors is not None and (len(idx) == n or errors[key][t] > FALLBACK):
                r = t                                   # its own drawing
            src_ch, src_idx, src_box = instances[key][r]
            src = corpus[src_ch]
            ratio = density(n) / density(len(src["strokes"]))
            recipe.append({"part": key[0], "slot": key[2], "from": src_ch, "own": r == t and r != reps[key],
                           "box": [round(v) for v in box]})
            for i, j in zip(idx, src_idx):
                cmds = codec.parse_path(src["strokes"][j])
                placed = place(cmds, src_box, box)
                med = place_median(src["medians"][j], src_box, box)
                factor = 1.0
                if even:
                    w0, w1 = width(cmds, src["medians"][j]), width(placed, med)
                    if w0 and w1:
                        factor = min(max(w0 * ratio / w1, LIMITS[0]), LIMITS[1])
                        if abs(factor - 1) < DEADBAND:
                            factor = 1.0
                    if factor != 1.0:
                        placed = reweight(placed, med, factor)
                strokes_[i], medians_[i], comps[i] = svg(placed), med, p
        out[ch] = {"strokes": strokes_, "medians": medians_, "strokeComponents": comps,
                   "components": [k[0] for k, _ in parts], "recipe": recipe}
    return out


# ---- scoring --------------------------------------------------------------------------------

def geometry_error(orig, gen):
    d = [np.linalg.norm(resample(a) - resample(b), axis=1).mean() for a, b in zip(orig["medians"], gen["medians"])]
    return float(np.mean(d))


def weight_error(orig, gen):
    """Median over measurable strokes of |ln(generated width / original width)|."""
    e = []
    for so, mo, sg, mg in zip(orig["strokes"], orig["medians"], gen["strokes"], gen["medians"]):
        wo, wg = width(codec.parse_path(so), mo), width(codec.parse_path(sg), mg)
        if wo and wg:
            e.append(abs(math.log(wg / wo)))
    return (float(np.median(e)), float(np.max(e))) if e else (0.0, 0.0)


def stroke_ratios(orig, gen):
    """Per stroke: generated width / original width (None for dots and short strokes)."""
    out = []
    for so, mo, sg, mg in zip(orig["strokes"], orig["medians"], gen["strokes"], gen["medians"]):
        wo, wg = width(codec.parse_path(so), mo), width(codec.parse_path(sg), mg)
        out.append(round(wg / wo, 2) if wo and wg else None)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pack", type=Path, default=ROOT.parents[1] / "shenzhen-dictionary/pipeline/out/packs/decomposition.db")
    ap.add_argument("--hsk", type=Path, default=ROOT.parents[1] / "shenzhen-dictionary/pipeline/out/mandarin.db")
    ap.add_argument("--sheet", default="商周")
    ap.add_argument("--extremes", type=int, default=30)
    args = ap.parse_args()

    corpus, corpus_sha = load_corpus()
    animcjk = load_animcjk()
    radicals = radical_set(animcjk, args.pack)
    instances, per_char, uncovered = decompose(corpus, animcjk, radicals)
    reps, errors = choose(instances, corpus)
    density = density_curve(corpus)
    plain = build(corpus, instances, per_char, reps, density, even=False)
    even = build(corpus, instances, per_char, reps, density, even=True)
    guarded = build(corpus, instances, per_char, reps, density, even=True, errors=errors)
    own = [(ch, i) for ch, rec in guarded.items() for i, r in enumerate(rec["recipe"]) if r["own"]]
    own_strokes = sum(len(instances[per_char[ch][i][0]][per_char[ch][i][1]][1]) for ch, i in own)

    hsk = {}
    if args.hsk.exists():
        hsk = dict(sqlite3.connect(args.hsk).execute("select ch, level from hsk_char"))
    rows = {}
    for ch in per_char:
        g = geometry_error(corpus[ch], plain[ch])
        wp, wpmax = weight_error(corpus[ch], plain[ch])
        we, wemax = weight_error(corpus[ch], even[ch])
        gg = geometry_error(corpus[ch], guarded[ch])
        wg, wgmax = weight_error(corpus[ch], guarded[ch])
        rows[ch] = {"geometry": round(g, 1), "geometry_guarded": round(gg, 1), "weight_guarded_max": round(wgmax, 3), "weight_plain": round(wp, 3), "weight_plain_max": round(wpmax, 3),
                    "weight_even": round(we, 3), "weight_even_max": round(wemax, 3), "hsk": hsk.get(ch, 0)}

    def stats(key, subset):
        v = np.array([rows[c][key] for c in subset])
        return {"median": round(float(np.median(v)), 3), "p90": round(float(np.percentile(v, 90)), 3),
                "p99": round(float(np.percentile(v, 99)), 3), "max": round(float(v.max()), 3)}

    hsk_chars = [c for c in rows if rows[c]["hsk"]]
    report = {"characters": len(corpus), "decomposed": len(per_char), "uncovered": len(uncovered),
              "library_drawings": len(reps), "corpus_sha256": corpus_sha,
              "own_drawings": len(own), "own_strokes": own_strokes,
              "library_bytes": sum(len(codec.encode_record({"strokes": [corpus[instances[k][r][0]]["strokes"][i] for i in instances[k][r][1]],
                                                              "medians": [corpus[instances[k][r][0]]["medians"][i] for i in instances[k][r][1]]}))
                                   for k, r in reps.items()),
              "own_bytes": sum(len(codec.encode_record({"strokes": [corpus[ch]["strokes"][i] for i in instances[per_char[ch][j][0]][per_char[ch][j][1]][1]],
                                                          "medians": [corpus[ch]["medians"][i] for i in instances[per_char[ch][j][0]][per_char[ch][j][1]][1]]}))
                               for ch, j in own)}
    for name, subset in (("all", list(rows)), ("hsk", hsk_chars)):
        report[name] = {k: stats(k, subset) for k in ("geometry", "geometry_guarded", "weight_guarded_max", "weight_plain", "weight_even", "weight_plain_max", "weight_even_max")}
        # share of characters whose typical stroke is more than 20% off the original weight
        report[name]["weight_plain_over_20pct"] = round(sum(rows[c]["weight_plain"] > math.log(1.2) for c in subset) / len(subset) * 100, 1)
        report[name]["weight_even_over_20pct"] = round(sum(rows[c]["weight_even"] > math.log(1.2) for c in subset) / len(subset) * 100, 1)

    worst_geo = sorted(rows, key=lambda c: -rows[c]["geometry"])[: args.extremes]
    worst_weight = sorted(rows, key=lambda c: -rows[c]["weight_plain"])[: args.extremes]
    worst_hsk = sorted(hsk_chars, key=lambda c: -rows[c]["geometry"])[: args.extremes]
    sheet = {}
    for group, chars in (("asked", [c for c in args.sheet if c in rows]), ("geometry", worst_geo),
                         ("weight", worst_weight), ("hsk", worst_hsk)):
        for ch in chars:
            sheet.setdefault(ch, {"groups": [], "original": corpus[ch]["strokes"], "plain": plain[ch]["strokes"],
                                  "even": even[ch]["strokes"], "guarded": guarded[ch]["strokes"],
                                  "ratio_plain": stroke_ratios(corpus[ch], plain[ch]),
                                  "ratio_even": stroke_ratios(corpus[ch], even[ch]),
                                  "ratio_guarded": stroke_ratios(corpus[ch], guarded[ch]),
                                  "geometry_even": round(geometry_error(corpus[ch], even[ch]), 1),
                                  "comp": guarded[ch]["strokeComponents"],
                                  "own": [r["own"] for r in guarded[ch]["recipe"]], "parts": [r["part"] for r in even[ch]["recipe"]],
                                  "from": [r["from"] for r in even[ch]["recipe"]], **rows[ch]})["groups"].append(group)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    (OUT / "sheet.json").write_text(json.dumps(sheet, ensure_ascii=False))
    (OUT / "scores.json").write_text(json.dumps(rows, ensure_ascii=False))
    with gzip.open(OUT / "generated.json.gz", "wt", encoding="utf-8") as f:
        json.dump({"format": "partgen/0", "corpusSha256": corpus_sha, "records": guarded}, f, ensure_ascii=False)
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
