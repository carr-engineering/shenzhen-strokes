#!/usr/bin/env python3
"""Build the component layer strokes/fixtures/component-units.json: for every character of the stroke
corpus, the pieces its strokes are coloured by, which strokes form each piece, its radical strokes,
and where that came from (the "tier").

Sources, highest confidence first:
  verified             component-strokes.tsv, exact assignments for this drawing order
  reviewed / proposed  strokes/tools/component-overrides.tsv, in AnimCJK "acjk" notation (or "whole")
  animcjk              AnimCJK dictionaryZhHans.txt, then dictionaryZhHant.txt, pinned by commit and
                       SHA-256; used when the entry parses and its stroke count equals ours
  fallback             the corpus' own Make Me a Hanzi top-level components, when every stroke is
                       mapped and the split is not mostly loose strokes
  whole                anything else: the character is one piece (one colour), with the reason

Pieces follow strokes/tools/acjk.py radical_units ("AnimCJK depth"). The output is deterministic: same
corpus, AnimCJK files and overrides give byte-identical JSON. --check rebuilds and fails when the
committed layer differs. No downloads happen here; strokes/tools/prepare_bundled_data.sh fetches inputs.
"""
from __future__ import annotations

import argparse
import collections
import gzip
import hashlib
import json
import sys
from pathlib import Path

from ownership import EXCEPTIONS, check, load_exact
from acjk import ParseError, parse, radical_strokes, radical_units, strokes, walk_nodes

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "fixtures/source-data.json.gz"
CORPUS_MANIFEST = ROOT / "fixtures/source-manifest.json"
ANIMCJK_DIR = ROOT / "fixtures/animcjk"
ANIMCJK_COMMIT = "5bcfadee2ecdea8f87bea22fef6985017b116191"
ANIMCJK_FILES = {  # file -> SHA-256, in priority order (our glyphs are mainland forms)
    "dictionaryZhHans.txt": "90b7bcb0e34879d78ef031cc3c5f5411f5e3f225d7fd1177b6410278326289be",
    "dictionaryZhHant.txt": "8dcd443af2718a718bc27239d466f2e1da6a590952eceec3b8b662c2855e7b9d",
}
OVERRIDES = ROOT / "tools/component-overrides.tsv"
OUTPUT = ROOT / "fixtures/component-units.json"
REPORT = ROOT / "build/reports/component-units.md"
STROKE_CHARS = {chr(c) for c in range(0x31C0, 0x31F0)}  # CJK Strokes block
SINGLE_STROKE_RADICALS = set("一丨丶丿乙亅乚乛𠃌⺄")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_corpus() -> tuple[dict, str]:
    raw = gzip.decompress(CORPUS.read_bytes())
    digest = sha256(raw)
    expected = json.loads(CORPUS_MANIFEST.read_text())["sha256"]
    if digest != expected:
        raise ValueError(f"corpus checksum mismatch: {digest}")
    return json.loads(raw), digest


def load_animcjk() -> dict[str, list[tuple[str, str]]]:
    entries: dict[str, list[tuple[str, str]]] = {}
    for name, expected in ANIMCJK_FILES.items():
        raw = (ANIMCJK_DIR / name).read_bytes()
        if sha256(raw) != expected:
            raise ValueError(f"{name}: SHA-256 mismatch (run strokes/tools/prepare_bundled_data.sh)")
        tag = "hans" if "Hans" in name else "hant"
        for line in raw.decode("utf-8").splitlines():
            if line.strip():
                record = json.loads(line)
                entries.setdefault(record["character"], []).append((tag, record["acjk"]))
                if record.get("radical"):
                    entries.setdefault("\0radical-forms", []).append(("", record["radical"][0]))
    return entries


def load_overrides() -> dict[str, tuple[str, str, str]]:
    out = {}
    for number, line in enumerate(OVERRIDES.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != 4 or fields[2] not in ("reviewed", "verified", "proposed"):
            raise ValueError(f"{OVERRIDES.name}:{number}: expected character, decomposition, reviewed|verified|proposed, note")
        char, decomposition, status, note = fields
        if char in out:
            raise ValueError(f"{OVERRIDES.name}:{number}: duplicate override for {char}")
        out[char] = (decomposition, status, note)
    return out


def build() -> tuple[dict, dict]:
    corpus, corpus_sha = load_corpus()
    animcjk = load_animcjk()
    overrides = load_overrides()
    exact = load_exact()
    unknown = (set(overrides) | set(exact)) - set(corpus)
    if unknown:
        raise ValueError(f"overrides for characters without stroke data: {''.join(sorted(unknown))}")

    # Radical forms as AnimCJK writes them: its radical field and every radical-marked component.
    radical_forms = {form for _, form in animcjk.pop("\0radical-forms", [])}
    for versions in animcjk.values():
        for _, text in versions:
            try:
                radical_forms |= {n.label for n in walk_nodes(parse(text)) if n.radical and n.label}
            except ParseError:
                pass

    def one_stroke(label: str) -> bool:
        return (label in STROKE_CHARS or label in SINGLE_STROKE_RADICALS
                or (label in corpus and len(corpus[label]["strokes"]) == 1))

    def from_acjk(text: str, count: int):
        root = parse(text)
        if len(strokes(root)) != count:
            raise ValueError(f"{len(strokes(root))} strokes vs our {count}")
        return radical_units(root, radical_forms, one_stroke), radical_strokes(root)

    characters, flags = {}, collections.defaultdict(list)
    for char in sorted(corpus, key=ord):
        entry = corpus[char]
        count = len(entry["strokes"])
        pieces = radicals = tier = reason = None
        if char in overrides:
            decomposition, status, _ = overrides[char]
            if decomposition == "whole":
                pieces, tier = [(char, list(range(count)))], status
            else:
                try:
                    pieces, radicals = from_acjk(decomposition, count)
                except (ParseError, ValueError) as e:
                    raise ValueError(f"override for {char}: {e}") from None
                tier = status
        if pieces is None:
            problems = []
            for tag, text in animcjk.get(char, []):
                try:
                    pieces, radicals = from_acjk(text, count)
                    tier = "animcjk"
                    break
                except ParseError:
                    problems.append(f"AnimCJK {tag} entry is malformed")
                except ValueError as e:
                    problems.append(f"AnimCJK {tag}: {e}")
            reason = "; ".join(problems) or "not in AnimCJK"
        if pieces is None:
            labels, members = entry.get("components"), entry.get("strokeComponents")
            if char in radical_forms:
                pieces, tier = [(char, list(range(count)))], "whole"
                reason = f"{reason}; a radical, so one piece"
            elif not labels or members is None or None in members:
                pieces, tier = [(char, list(range(count)))], "whole"
                reason = f"{reason}; Make Me a Hanzi leaves strokes unmapped"
            else:
                grouped = collections.defaultdict(list)
                for i, m in enumerate(members):
                    grouped[m].append(i)
                candidate = sorted(((labels[k], v) for k, v in grouped.items()), key=lambda g: g[1][0])
                loose = sum(1 for _, s in candidate if len(s) == 1)
                if len(grouped) != len(labels) or (len(candidate) > 1 and loose >= 2 and 2 * loose >= len(candidate)):
                    pieces, tier = [(char, list(range(count)))], "whole"
                    reason = f"{reason}; Make Me a Hanzi split is mostly loose strokes"
                else:
                    pieces, tier = candidate, "fallback"
        if tier in ("animcjk", "reviewed", "verified", "proposed"):
            reason = None
        radicals = radicals or entry.get("radStrokes", [])
        if char in exact:
            radicals, replacement = exact[char]
            if replacement is not None:
                pieces, tier, reason = replacement, "verified", None
        check(char, count, pieces, radicals)
        record = {
            "components": [label for label, _ in pieces],
            "strokeComponents": [next(k for k, (_, s) in enumerate(pieces) if i in s) for i in range(count)],
            "radStrokes": radicals,
            "tier": tier,
        }
        if char in exact:
            record["strokeOverride"] = True
        if reason:
            record["why"] = reason
        characters[char] = record
        loose = sum(1 for _, s in pieces if len(s) == 1)
        if len(pieces) > 1 and loose >= 2 and 2 * loose >= len(pieces):
            flags["mostly loose strokes"].append(char)
        if any(label[:1] in "⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻" for label, _ in pieces):
            flags["piece without its own character"].append(char)

    layer = {
        "format": "component-units/1",
        "corpusSha256": corpus_sha,
        "animcjk": {"commit": ANIMCJK_COMMIT, "files": ANIMCJK_FILES},
        "strokeOverridesSha256": sha256(EXCEPTIONS.read_bytes()),
        "overridesSha256": sha256(OVERRIDES.read_bytes()),
        "characters": characters,
    }
    return layer, flags


def serialize(layer: dict) -> bytes:
    """Canonical JSON with one character per line, so a changed split is a one-line diff."""
    head = {k: v for k, v in layer.items() if k != "characters"}
    lines = [json.dumps(head, ensure_ascii=False, sort_keys=True)[:-1] + ', "characters": {']
    items = list(layer["characters"].items())
    for n, (char, record) in enumerate(items):
        comma = "," if n < len(items) - 1 else ""
        lines.append(f"  {json.dumps(char, ensure_ascii=False)}: {json.dumps(record, ensure_ascii=False, sort_keys=True)}{comma}")
    lines.append("}}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def report(layer: dict, flags: dict) -> str:
    chars = layer["characters"]
    tiers = collections.Counter(r["tier"] for r in chars.values())
    out = ["# Component layer report", "",
           f"Corpus `{layer['corpusSha256'][:12]}`, AnimCJK `{layer['animcjk']['commit'][:7]}`, "
           f"overrides `{layer['overridesSha256'][:12]}`.", "", "| Tier | Characters |", "| --- | --- |"]
    out += [f"| {t} | {tiers[t]} |" for t in ("reviewed", "verified", "proposed", "animcjk", "fallback", "whole")]
    out += ["", f"Most pieces in one character: {max(len(r['components']) for r in chars.values())}", ""]
    for title, tier in (("Fallback to Make Me a Hanzi", "fallback"), ("Whole character, one colour", "whole")):
        rows = [(c, r.get("why", "")) for c, r in chars.items() if r["tier"] == tier]
        out += [f"## {title} ({len(rows)})", ""] + [f"- {c} {'+'.join(chars[c]['components'])}: {w}" for c, w in rows] + [""]
    for title, items in sorted(flags.items()):
        out += [f"## Flag: {title} ({len(items)})", "",
                " ".join(f"{c}={'+'.join(chars[c]['components'])}" for c in items), ""]
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail when the committed layer is out of date")
    args = parser.parse_args()
    layer, flags = build()
    data = serialize(layer)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(report(layer, flags), encoding="utf-8")
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_bytes() != data:
            sys.exit(f"{OUTPUT.relative_to(ROOT)} is out of date: run strokes/tools/build_components.py")
        print("component layer is up to date")
        return
    OUTPUT.write_bytes(data)
    tiers = collections.Counter(r["tier"] for r in layer["characters"].values())
    print(f"wrote {OUTPUT.relative_to(ROOT)} ({len(data):,} bytes): {dict(tiers)}; report {REPORT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
