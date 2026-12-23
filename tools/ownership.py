"""Exact assignments for the pinned stroke order. All runtime indices are zero based."""
from pathlib import Path

EXCEPTIONS = Path(__file__).with_name("component-strokes.tsv")


def indices(spec):
    result = []
    for group in spec.split(","):
        start, _, end = group.partition("-")
        lo, hi = int(start), int(end or start)
        if lo < 1 or hi < lo:
            raise ValueError(f"invalid stroke range {group}")
        result.extend(range(lo - 1, hi))
    if result != sorted(set(result)):
        raise ValueError(f"unordered or repeated stroke in {spec}")
    return result


def pieces(spec):
    return [(label, indices(strokes)) for label, strokes in
            (item.split(":") for item in spec.split())]


def load_exact():
    out = {}
    for line in EXCEPTIONS.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        ch, rad, spec = line.split("\t")
        if ch in out or len(ch) != 1:
            raise ValueError(f"invalid or duplicate exception for {ch}")
        out[ch] = indices(rad), None if spec == "-" else pieces(spec)
    return out


def check(ch, count, groups, radical):
    if (not groups or any(not label or not idx or idx != sorted(idx) for label, idx in groups)
            or sorted(s for _, idx in groups for s in idx) != list(range(count))
            or groups != sorted(groups, key=lambda g: g[1][0])):
        raise ValueError(f"{ch}: expected a complete partition in first-stroke order")
    if (not radical or radical != sorted(set(radical))
            or not any(set(radical) <= set(idx) for _, idx in groups)):
        raise ValueError(f"{ch}: missing, invalid or split radical {radical}")
