#!/usr/bin/env python3
"""A standard part library: one base drawing per part plus a few reusable variants.

Library, per part (label + stroke count):
  base      the part's own standalone character drawing (大 for 大), when the corpus has it with the
            same stroke count. Every placement that the base fits within --tol uses the base.
  variants  for the placements the base does not fit (positional forms: 口 squeezed on the left,
            八 inside 冏, 禾 split around 北), the drawing that fits the most of them within --tol,
            repeated until all are covered. A variant is named by the slot most of its users share.
  single    a placement no other drawing fits keeps its own drawing (a variant used once).
Split components (禾 … 禾 around 北) are one part. Placements whose strokes do not match the part
(AnimCJK stroke order differs from ours, e.g. 亾) are detected and listed, not used as candidates.

Also audits the old medoid library: where each part's drawing came from and how well it fitted.
Writes build/partgen/standard-*.json. Needs numpy.
"""
from __future__ import annotations

import argparse
import collections
from functools import lru_cache
import json
import math
import sqlite3
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from fit_experiment import bbox, radical_set, resample  # noqa: E402
from generate import (density_curve, geometry_error, place, place_median, reweight, stroke_ratios,  # noqa: E402
                      svg, width, weight_error, DEADBAND, LIMITS)
from acjk import ParseError, display_label, parse, strokes, walk_nodes  # noqa: E402
import assign as assign_mod  # noqa: E402
from constraints import constrain
from build_components import OUTPUT, load_animcjk, load_corpus  # noqa: E402
import generate_stroke_data as codec  # noqa: E402

ROOT = HERE.parent.parent
OUT = ROOT / "build/partgen"
CAP = 160


def parts_of(root, is_radical):
    """Radical-depth parts; pieces of one split component are merged. [(label, slot, [strokes])]."""
    contains = {}

    def mark(n):
        here = any([mark(c) for c in n.children])
        contains[id(n)] = here
        return here or is_radical(n.label)

    mark(root)
    chains = strokes(root)
    if is_radical(root.label) or not contains[id(root)]:
        return [(display_label(root), ("", 0), list(range(len(chains))))]
    parent_of = {}
    for n in walk_nodes(root):
        for i, c in enumerate(n.children):
            parent_of[id(c)] = (n, i)
    groups = {}
    for s, chain in enumerate(chains):
        pick = next((m for m in chain if is_radical(m.label) or not contains[id(m)]), chain[-1] if chain else root)
        parent, index = parent_of.get(id(pick), (root, 0))
        key = pick.identity()
        if key not in groups:
            slot = (parent.idc or "", index) if not pick.split else ("split", 0)
            groups[key] = (display_label(pick), slot, [])
        groups[key][2].append(s)
    return sorted(groups.values(), key=lambda g: g[2][0])


@lru_cache(maxsize=32768)
def _sample(points):
    return resample(points)


def shape(rec, idx):
    box = bbox(rec, idx)
    x0, x1, y0, y1 = box
    w, h = x1 - x0, y1 - y0
    return np.asarray([(_sample(tuple(map(tuple, rec["medians"][i]))) - [x0, y0]) / [w, h] for i in idx]), np.asarray([w, h]), box


def fit_error(src_norm, dst_norm, dst_dims):
    """Mean distance when the source shape is scaled into each destination box. -> (len(dst),)"""
    d = (src_norm[None] - dst_norm) * dst_dims[:, None, None, :]
    return np.linalg.norm(d, axis=-1).mean(axis=(1, 2))


def stroke_class(median):
    """0 horizontal, 1 vertical, 2 falling left, 3 falling right, 4 bent (hooks and turns)."""
    m = np.asarray(median, float)
    seg = np.diff(m, axis=0)
    if len(seg) >= 2:
        ang = np.degrees(np.arctan2(seg[:, 1], seg[:, 0]))
        turn = np.abs((np.diff(ang) + 180) % 360 - 180)
        if turn.max() > 70:
            return 4
    dx, dy = m[-1] - m[0]
    if abs(dy) < 0.35 * abs(dx):
        return 0
    if abs(dx) < 0.35 * abs(dy):
        return 1
    return 2 if dx < 0 else 3


def class_widths(corpus):
    """Median stroke width by (stroke class, character stroke count), smoothed and monotone."""
    by = collections.defaultdict(list)
    for rec in corpus.values():
        n = min(len(rec["strokes"]), 36)
        for st, md in zip(rec["strokes"], rec["medians"]):
            w = width(codec.parse_path(st), md)
            if w:
                by[(stroke_class(md), n)].append(w)
    curves = {}
    for c in range(5):
        xs = sorted(n for (k, n) in by if k == c and len(by[(k, n)]) >= 20)
        ys = [float(np.median(by[(c, x)])) for x in xs]
        sm = [float(np.median(ys[max(0, i - 2): i + 3])) for i in range(len(ys))]
        for i in range(1, len(sm)):
            sm[i] = min(sm[i], sm[i - 1])
        curves[c] = (xs, sm)
    return lambda c, n: float(np.interp(min(n, 36), *curves[c]))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pack", type=Path, default=ROOT.parents[1] / "shenzhen-dictionary/pipeline/out/packs/decomposition.db")
    ap.add_argument("--hsk", type=Path, default=ROOT.parents[1] / "shenzhen-dictionary/pipeline/out/mandarin.db")
    ap.add_argument("--tol", type=float, nargs="+", default=[35])
    ap.add_argument("--use", type=float, default=35, help="split tolerance used for the generated set")
    ap.add_argument("--misaligned", type=float, default=60,
                    help="a placement this far from every other drawing of its part, and from its base, is misaligned")
    ap.add_argument("--extra", type=Path, nargs="*",
                    default=[ROOT.parents[1] / "shenzhen-dictionary/pipeline/out/strokes/expansion.hzb",
                             ROOT.parents[1] / "shenzhen-dictionary/pipeline/out/strokes/additional.hzb"],
                    help="further stroke archives (generated expansion): decomposed and matched to the library")
    args = ap.parse_args()

    corpus, corpus_sha = load_corpus()
    animcjk = load_animcjk()
    radicals = radical_set(animcjk, args.pack)
    is_radical = lambda label: bool(label) and label in radicals  # noqa: E731
    hsk = dict(sqlite3.connect(args.hsk).execute("select ch, level from hsk_char")) if args.hsk.exists() else {}

    # ---- placements --------------------------------------------------------------------------
    roots, chosen, source = {}, {}, {}
    for ch in sorted(corpus, key=ord):
        rec = corpus[ch]
        for _, text in animcjk.get(ch, []):
            try:
                cand = parse(text)
            except ParseError:
                continue
            if len(strokes(cand)) == len(rec["strokes"]):
                roots[ch] = cand
                chosen[ch] = parts_of(cand, is_radical)
                source[ch] = "animcjk"
                break

    def make_inst(chosen):
        inst = collections.defaultdict(list)      # (label, n) -> [dict]
        per_char = {}
        for ch in sorted(chosen, key=ord):
            rec = corpus[ch]
            per_char[ch] = []
            for label, slot, idx in chosen[ch]:
                norm, dims, box = shape(rec, idx)
                key = (label, len(idx))
                inst[key].append({"ch": ch, "idx": idx, "slot": slot, "norm": norm, "dims": dims, "box": box,
                                  "whole": len(idx) == len(rec["strokes"])})
                per_char[ch].append((key, len(inst[key]) - 1))
        return inst, per_char

    inst, per_char = make_inst(chosen)

    # ---- library per part: base + one typical drawing per position ---------------------------
    def build_library(split_tol, merge_tol=12.0):
        """Per part: the standalone base; per position (slot), the most typical drawing (medoid);
        a position gets a second drawing only when some of its uses are further than split_tol
        from the first. A position drawing the base already fits nearly as well is dropped."""
        lib, assign, misaligned = {}, {}, []
        for key, items in inst.items():
            label, n = key
            m = len(items)
            norms = np.stack([it["norm"] for it in items])
            dims = np.stack([it["dims"] for it in items])
            whole = np.array([it["whole"] for it in items])
            drawings, rep, err_of = [], [None] * m, np.full(m, np.inf)
            base = corpus.get(label)
            base_err = None
            if base is not None and len(base["strokes"]) == n:
                bn, _, _ = shape(base, list(range(n)))
                base_err = fit_error(bn, norms, dims)
                drawings.append({"kind": "base", "from": label, "idx": list(range(n)), "slot": "", "users": 0})
            # misaligned: far from every other placement of the part and from the base
            bad = np.zeros(m, bool)
            if m >= 3:
                sample = np.arange(m) if m <= CAP else np.random.default_rng(1).choice(m, CAP, replace=False)
                near = np.full(m, np.inf)
                for c in sample:
                    e = fit_error(items[c]["norm"], norms, dims)
                    e[[t for t in range(m) if items[t]["ch"] == items[c]["ch"]]] = np.inf
                    near = np.minimum(near, e)
                if base_err is not None:
                    near = np.minimum(near, base_err)
                bad = near > args.misaligned
            by_slot = collections.defaultdict(list)
            for t, it in enumerate(items):
                if not it["whole"] and not bad[t]:
                    by_slot[it["slot"]].append(t)
            for slot, members in sorted(by_slot.items(), key=lambda kv: -len(kv[1])):
                members = np.asarray(members)
                pool = members if len(members) <= CAP else np.random.default_rng(2).choice(members, CAP, replace=False)
                E = np.stack([fit_error(items[c]["norm"], norms[members], dims[members]) for c in pool])
                left = np.ones(len(members), bool)
                while left.any():
                    # medoid of what is left: the most typical drawing for this position
                    score = np.where(left[None], E, 0).sum(axis=1) / left.sum()
                    score += np.array([0 if hsk.get(items[c]["ch"]) else 1.0 for c in pool])  # prefer common donors
                    score += np.array([3.0 if source.get(items[c]["ch"]) == "ids" else 0 for c in pool])
                    still = np.isin(pool, members[left])          # the drawing must come from a use still open
                    if not still.any():
                        still[:] = True
                        pool_left = members[left]
                        E2 = np.stack([fit_error(items[c]["norm"], norms[members], dims[members]) for c in pool_left])
                        s2 = np.where(left[None], E2, 0).sum(axis=1) / left.sum()
                        c = int(pool_left[int(np.argmin(s2))])
                        e = E2[list(pool_left).index(c)]
                    else:
                        score[~still] = np.inf
                        c = int(pool[int(np.argmin(score))])
                        e = None
                    if e is None:
                        e = E[list(pool).index(c)]
                    # the base replaces this drawing when it fits these uses nearly as well
                    use_base = base_err is not None and base_err[members][left].mean() <= e[left].mean() + 3
                    if use_base:
                        di, e = 0, base_err[members]
                    else:
                        di = len(drawings)
                        drawings.append({"kind": "variant", "from": items[c]["ch"], "idx": items[c]["idx"],
                                         "slot": "".join(map(str, slot)), "users": 0})
                    took = left & (e <= split_tol)
                    if not took.any():
                        if use_base:            # the base fits none of them within tolerance: use a drawing instead
                            use_base = False
                            e = E[list(pool).index(c)] if c in pool else fit_error(items[c]["norm"], norms[members], dims[members])
                            di = len(drawings)
                            drawings.append({"kind": "variant", "from": items[c]["ch"], "idx": items[c]["idx"],
                                             "slot": "".join(map(str, slot)), "users": 0})
                            took = left & (e <= split_tol)
                        if not took.any():
                            took = left.copy()
                    for j in np.flatnonzero(took):
                        t = members[j]
                        rep[t], err_of[t] = di, e[j]
                    left &= ~took
            # merge position drawings that are nearly the same shape (one drawing, several positions)
            for di, d in enumerate(drawings):
                if d["kind"] != "variant" or d.get("merged") is not None:
                    continue
                dn, _, _ = shape(corpus[d["from"]], d["idx"])
                users = [t for t in range(m) if rep[t] == di]
                for dj in range(di + 1, len(drawings)):
                    o = drawings[dj]
                    if o["kind"] != "variant" or o.get("merged") is not None:
                        continue
                    ou = [t for t in range(m) if rep[t] == dj]
                    if not ou:
                        continue
                    e = fit_error(dn, norms[ou], dims[ou])
                    if e.max() <= merge_tol:
                        for t, v in zip(ou, e):
                            rep[t], err_of[t] = di, v
                        o["merged"] = di
            for t, it in enumerate(items):
                if rep[t] is None:
                    kind = "whole" if it["whole"] else "misaligned"
                    rep[t], err_of[t] = len(drawings), 0.0
                    drawings.append({"kind": kind, "from": it["ch"], "idx": it["idx"], "slot": "", "users": 0})
                    if kind == "misaligned":
                        misaligned.append(it["ch"])
                drawings[rep[t]]["users"] += 1
                assign[(it["ch"], key, t)] = (rep[t], float(err_of[t]))
            for d in drawings:
                if d["kind"] == "variant" and d.get("merged") is not None:
                    d["kind"] = "merged"
            lib[key] = drawings
        return lib, assign, misaligned

    def bytes_of(lib):
        total, seen = 0, set()
        for key, drawings in lib.items():
            for d in drawings:
                if d["kind"] == "merged" or (d["kind"] == "base" and not d["users"]):
                    continue
                k = (d["from"], tuple(d["idx"]))
                if k in seen:
                    continue
                seen.add(k)
                rec = corpus[d["from"]]
                total += len(codec.encode_record({"strokes": [rec["strokes"][i] for i in d["idx"]],
                                                  "medians": [rec["medians"][i] for i in d["idx"]]}))
        return total

    # ---- audit of the old medoid library ----------------------------------------------------
    old = json.loads((OUT / "sheet.json").read_text()) if (OUT / "sheet.json").exists() else {}
    audit = collections.Counter()
    base_vs = []
    for key, items in inst.items():
        label, n = key
        base = corpus.get(label)
        if base is None or len(base["strokes"]) != n:
            audit["no standalone character with that stroke count"] += len(items)
            continue
        bn, _, _ = shape(base, list(range(n)))
        e = fit_error(bn, np.stack([it["norm"] for it in items]), np.stack([it["dims"] for it in items]))
        for it, v in zip(items, e):
            if not it["whole"]:
                base_vs.append(v)
                audit["standalone character exists"] += 1
    base_vs = np.asarray(base_vs)

    report = {"placements": sum(map(len, inst.values())), "parts": len(inst),
              "standalone_fit": {f"under_{t}": round(float((base_vs < t).mean() * 100), 1) for t in (10, 15, 20, 25, 40)},
              "audit": dict(audit), "tol": {}}
    print(f"placements {report['placements']}, parts {report['parts']}")
    print("standalone base fits:", report["standalone_fit"], dict(audit))

    results = {}
    for tol in sorted(set(args.tol) | {args.use}):
        lib, assign, misaligned = build_library(tol)
        kinds = collections.Counter(d["kind"] for ds in lib.values() for d in ds)
        uses = collections.Counter()
        for (ch, key, t), (di, e) in assign.items():
            uses[lib[key][di]["kind"]] += 1
        row = {"drawings": dict(kinds), "placements_by_kind": dict(uses), "bytes": bytes_of(lib),
               "misaligned": len(set(misaligned)),
               "variants_per_part": {k: v for k, v in collections.Counter(
                   sum(d["kind"] in ("base", "variant") and d["users"] > 0 for d in ds) for ds in lib.values()).most_common(8)}}
        report["tol"][tol] = row
        results[tol] = (lib, assign, misaligned)
        print(f"tol {tol}: {json.dumps(row, ensure_ascii=False)}")

    # ---- pass 2: check every assignment by shape, decompose the rest from IDS ----------------
    lib, assign, misaligned = results[args.use]
    refs = collections.defaultdict(list)
    for key, drawings in lib.items():
        for d in drawings:
            if d["kind"] in ("base", "variant") and (d["users"] or d["kind"] == "base"):
                refs[key].append(shape(corpus[d["from"]], d["idx"])[0])
    pack = sqlite3.connect(args.pack)
    ids_rows = {c: (i, n) for c, i, n in pack.execute("select ch, ids, strokes from decomp")}
    ids_of = lambda c: (ids_rows.get(c) or (None, None))[0]  # noqa: E731
    count_of = lambda c: len(corpus[c]["strokes"]) if c in corpus else (ids_rows.get(c) or (None, None))[1]  # noqa: E731
    known = {k[0] for k in refs}

    def contains(node):
        return any([is_radical(c.label) or contains(c) for c in node.children])

    acjk_leaf = lambda node: is_radical(node.label) or not contains(node)  # noqa: E731
    ids_leaf = lambda node: (node.label, node.count) in refs or not node.children  # noqa: E731
    changes = {"kept": 0, "reordered": 0, "ids": 0, "none": 0}
    reordered = []
    layouts = {}
    for ch in sorted(corpus, key=ord):
        rec = corpus[ch]
        n = len(rec["strokes"])
        base_score = assign_mod.leaf_score(refs, fit_error, shape, rec)
        score = lambda label, idx: 0.0 if len(idx) == n else base_score(label, idx)  # noqa: E731
        box_fn = lambda idx: bbox(rec, idx)  # noqa: E731
        if ch in roots:
            current = chosen[ch]
            cur = sum(score(l, i) * len(i) for l, _, i in current) / n
            tree = assign_mod.from_acjk(roots[ch], strokes, display_label)
            new, leaves, lay = assign_mod.solve(tree, rec, acjk_leaf, score, box_fn, with_layout=True)
            if new < cur - 5 and sorted(len(i) for _, _, i in leaves) == sorted(len(i) for _, _, i in current) \
                    and [l for l, _, _ in sorted(leaves, key=lambda x: x[0])] == [l for l, _, _ in sorted(current, key=lambda x: x[0])]:
                chosen[ch], source[ch] = leaves, "reordered"
                layouts[ch] = lay
                changes["reordered"] += 1
                reordered.append((ch, round(cur, 1), round(new, 1)))
            else:
                lay = assign_mod.acjk_layout(roots[ch], strokes, display_label, rec)
                lay, perm, _ = assign_mod.repair(lay, rec, score)
                if any(k != v for k, v in perm.items()):
                    chosen[ch] = [(l, sl, sorted(perm[s] for s in i)) for l, sl, i in chosen[ch]]
                layouts[ch] = lay
                changes["kept"] += 1
            continue
        tree = assign_mod.from_ids(ch, ids_of, count_of, lambda c: c in known)
        if tree is None or not tree.children:
            chosen[ch], source[ch] = [(ch, ("", 0), list(range(n)))], "none"
            layouts[ch] = ("", [list(range(n))], ch)
            changes["none"] += 1
            continue
        _, leaves, lay = assign_mod.solve(tree, rec, ids_leaf, score, box_fn, with_layout=True)
        chosen[ch], source[ch] = leaves, "ids"
        layouts[ch] = lay
        changes["ids"] += 1
    layer = json.loads(OUTPUT.read_bytes())
    if layer["corpusSha256"] != corpus_sha:
        raise ValueError("Stale component layer")
    for ch, rec in corpus.items():
        chosen[ch], layouts[ch] = constrain(ch, rec, layer["characters"][ch], ids_of(ch), chosen[ch], layouts[ch])
    for ch in chosen:
        if source[ch] == "none" and len(chosen[ch]) > 1:
            source[ch] = "archive"
    print("pass 2:", changes)
    report["pass2"] = changes
    report["reordered"] = reordered
    report["still_whole"] = "".join(c for c in sorted(corpus, key=ord) if source[c] == "none")
    inst, per_char = make_inst(chosen)
    lib, assign, misaligned = build_library(args.use)
    row = {"drawings": dict(collections.Counter(d["kind"] for ds in lib.values() for d in ds)), "bytes": bytes_of(lib),
           "unusual": len(set(misaligned))}
    report["final"] = row
    print("final library:", row)
    state = {"chars": {}, "hsk": hsk}
    for ch, parts in per_char.items():
        out = []
        for key, t in parts:
            it = inst[key][t]
            di, e = assign[(ch, key, t)]
            d = lib[key][di]
            out.append({"label": key[0], "slot": list(it["slot"]), "idx": it["idx"], "box": list(it["box"]),
                        "from": d["from"], "sidx": d["idx"], "kind": d["kind"], "drawing": di, "err": float(e)})
        state["chars"][ch] = {"source": source[ch], "layout": layouts[ch], "parts": out, "set": "base"}

    # ---- the generated expansion: decompose from IDS, match each part to its library drawing --
    cands = collections.defaultdict(list)
    for key, drawings in lib.items():
        for di, d in enumerate(drawings):
            if d["kind"] in ("base", "variant") and (d["users"] or d["kind"] == "base"):
                cands[key].append((di, shape(corpus[d["from"]], d["idx"])[0]))
    extra = {}
    for path in args.extra:
        raw = path.read_bytes()
        file = "released" if path.stem == "expansion" else path.stem
        count = int.from_bytes(raw[4:8], "little")
        payload = raw[20 + count * 12:]
        for i in range(count):
            cp, off, ln = (int.from_bytes(raw[20 + i * 12 + k: 24 + i * 12 + k], "little") for k in (0, 4, 8))
            ch = chr(cp)
            if ch in corpus or ch in extra:
                continue
            r = codec.decode_record(payload[off: off + ln])
            extra[ch] = {"strokes": [svg(o) for o in r["outlines"]], "medians": r["medians"], "file": file,
                         "components": r["components"], "strokeComponents": r["strokeComponents"],
                         "radStrokes": r["radStrokes"]}
    allrec = {**extra, **corpus}
    count_all = lambda c: len(allrec[c]["strokes"]) if c in allrec else (ids_rows.get(c) or (None, None))[1]  # noqa: E731
    xchanges = collections.Counter()
    for ch in sorted(extra, key=ord):
        rec = extra[ch]
        n = len(rec["strokes"])
        base_score = assign_mod.leaf_score(refs, fit_error, shape, rec)
        score = lambda label, idx: 0.0 if len(idx) == n else base_score(label, idx)  # noqa: E731
        box_fn = lambda idx: bbox(rec, idx)  # noqa: E731
        tree = assign_mod.from_ids(ch, ids_of, count_all, lambda c: c in known)
        if tree is None or not tree.children:
            leaves, lay, src = [(ch, ("", 0), list(range(n)))], ("", [list(range(n))], ch), "none"
        else:
            _, leaves, lay = assign_mod.solve(tree, rec, ids_leaf, score, box_fn, with_layout=True)
            src = "ids"
        leaves, lay = constrain(ch, rec, rec, ids_of(ch), leaves, lay)
        if src == "none" and len(leaves) > 1:
            src = "archive"
        xchanges[src] += 1
        out = []
        for label, slot, idx in leaves:
            norm, dims, box = shape(rec, idx)
            best_ = None
            if len(idx) < n:
                for di, ref in cands.get((label, len(idx)), []):
                    e = float(fit_error(ref, norm[None], dims[None])[0])
                    if best_ is None or e < best_[1]:
                        best_ = (di, e)
            if best_ is not None and best_[1] <= args.use:
                d = lib[(label, len(idx))][best_[0]]
                out.append({"label": label, "slot": list(slot), "idx": idx, "box": list(box), "from": d["from"],
                            "sidx": d["idx"], "kind": d["kind"], "drawing": best_[0], "err": best_[1]})
                xchanges["matched parts"] += 1
            else:
                kind = "whole" if len(idx) == n else "own"
                out.append({"label": label, "slot": list(slot), "idx": idx, "box": list(box), "from": ch,
                            "sidx": idx, "kind": kind, "drawing": -1, "err": 0.0})
                xchanges[kind + " parts"] += 1
        state["chars"][ch] = {"source": src, "layout": lay, "parts": out, "set": rec["file"]}
    report["extra"] = dict(xchanges)
    print("expansion:", dict(xchanges))
    import pickle
    OUT.mkdir(parents=True, exist_ok=True)
    state["extra"] = extra
    (OUT / "state.pkl").write_bytes(pickle.dumps(state))

    # ---- generate with the chosen tolerance -------------------------------------------------
    density = density_curve(corpus)
    target = class_widths(corpus)
    gen = {}
    for ch, parts in per_char.items():
        rec = corpus[ch]
        n = len(rec["strokes"])
        S, M, comps, recipe = [None] * n, [None] * n, [None] * n, []
        for p, (key, t) in enumerate(parts):
            it = inst[key][t]
            di, e = assign[(ch, key, t)]
            d = lib[key][di]
            src = corpus[d["from"]]
            src_box = bbox(src, d["idx"])
            ratio = density(n) / density(len(src["strokes"]))
            recipe.append({"part": key[0], "drawing": di, "kind": d["kind"], "from": d["from"],
                           "slot": d["slot"], "box": [round(v) for v in it["box"]]})
            for i, j in zip(it["idx"], d["idx"]):
                cmds = codec.parse_path(src["strokes"][j])
                placed = place(cmds, src_box, it["box"])
                med = place_median(src["medians"][j], src_box, it["box"])
                w0, w1 = width(cmds, src["medians"][j]), width(placed, med)
                if w0 and w1:
                    # half the donor's own weight, half the standard weight for this kind of stroke here
                    want = math.sqrt(w0 * ratio * target(stroke_class(med), n))
                    f = min(max(want / w1, LIMITS[0]), LIMITS[1])
                    if abs(f - 1) >= DEADBAND:
                        placed = reweight(placed, med, f)
                S[i], M[i], comps[i] = svg(placed), med, p
        gen[ch] = {"strokes": S, "medians": M, "strokeComponents": comps, "recipe": recipe}

    rows = {}
    for ch in gen:
        g = geometry_error(rec := corpus[ch], gen[ch])
        w, wmax = weight_error(rec, gen[ch])
        rows[ch] = {"geometry": round(g, 1), "weight_max": round(wmax, 3), "hsk": hsk.get(ch, 0), "source": source[ch]}
    v = np.array([r["geometry"] for r in rows.values() if r["source"] != "none"])
    vh = np.array([r["geometry"] for r in rows.values() if r["hsk"] and r["source"] != "none"])
    for src in ("animcjk", "reordered", "ids"):
        vs = np.array([r["geometry"] for r in rows.values() if r["source"] == src])
        if len(vs):
            report.setdefault("by_source", {})[src] = {"n": len(vs), "median": float(np.median(vs)),
                                                       "p90": float(np.percentile(vs, 90)), "max": float(vs.max())}
    report["generated"] = {"median": float(np.median(v)), "p90": float(np.percentile(v, 90)), "max": float(v.max()),
                           "hsk_median": float(np.median(vh)), "hsk_p90": float(np.percentile(vh, 90)), "hsk_max": float(vh.max())}
    print("generated:", report["generated"])

    # Library listing for review: every part with its drawings and who uses them.
    listing = []
    for key, drawings in sorted(inst and lib.items(), key=lambda kv: -len(inst[kv[0]])):
        listing.append({"part": key[0], "n": key[1], "placements": len(inst[key]),
                        "drawings": [{**d, "strokes": [corpus[d["from"]]["strokes"][i] for i in d["idx"]]}
                                     for d in drawings if d["kind"] in ("base", "variant")]})
        listing[-1]["drawings"].sort(key=lambda d: (d["kind"] != "base", -d["users"]))
    sheet = {}
    for ch, v_ in old.items():
        if ch in gen and rows[ch]["source"] != "none":
            sheet[ch] = {**{k: v_[k] for k in ("groups", "original", "plain", "guarded", "hsk", "geometry", "geometry_guarded")},
                         "old_parts": v_["parts"], "old_from": v_["from"],
                         "standard": gen[ch]["strokes"], "geometry_standard": rows[ch]["geometry"],
                         "ratio_standard": stroke_ratios(corpus[ch], gen[ch]), "ratio_plain": v_["ratio_plain"],
                         "ratio_guarded": v_["ratio_guarded"], "recipe": gen[ch]["recipe"]}
    worst = sorted(rows, key=lambda c: -rows[c]["geometry"])[:30]
    rng = np.random.default_rng(7)
    ids_chars = [c for c in rows if rows[c]["source"] == "ids"]
    picks = {"standard_worst": worst,
             "reordered": [c for c, _, _ in sorted(reordered, key=lambda r: r[2] - r[1])[:30]],
             "ids_sample": list(rng.choice(ids_chars, min(30, len(ids_chars)), replace=False)),
             "ids_worst": sorted(ids_chars, key=lambda c: -rows[c]["geometry"])[:20]}
    for group, chars in picks.items():
      for ch in chars:
        if ch not in sheet:
            sheet[ch] = {"groups": [], "original": corpus[ch]["strokes"], "hsk": rows[ch]["hsk"],
                         "standard": gen[ch]["strokes"], "geometry_standard": rows[ch]["geometry"],
                         "ratio_standard": stroke_ratios(corpus[ch], gen[ch]), "recipe": gen[ch]["recipe"]}
        sheet[ch]["groups"] = sheet[ch]["groups"] + [group]
        sheet[ch]["source"] = rows[ch]["source"]
        sheet[ch]["comp"] = gen[ch]["strokeComponents"]
        if group == "reordered":
            old_parts = [(l, i) for l, _, i in parts_of(roots[ch], is_radical)]
            sheet[ch]["animcjk_parts"] = [[l, i] for l, i in old_parts]
    report["misaligned_chars"] = "".join(sorted(set(misaligned), key=ord))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "standard-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str))
    (OUT / "standard-sheet.json").write_text(json.dumps(sheet, ensure_ascii=False))
    (OUT / "standard-library.json").write_text(json.dumps(listing[:400], ensure_ascii=False))


if __name__ == "__main__":
    main()
