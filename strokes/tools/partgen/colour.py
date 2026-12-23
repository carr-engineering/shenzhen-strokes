"""Keep radical highlighting intact when a colour uses several fitted drawings."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from build_components import OUTPUT  # noqa: E402


def mappings(state):
    return state["extra"] | json.loads(OUTPUT.read_bytes())["characters"]


def colour(row, mapping):
    """Preserve raw donor details as D/d whenever the display groups them."""
    p, parts = row.get("d", row["p"]), row.get("D", row["P"])
    rad = mapping["radStrokes"]
    if len({p[i] for i in rad}) <= 1:
        return
    owners = mapping["strokeComponents"]
    if len({owners[i] for i in rad}) != 1:
        raise ValueError(f"{row['c']}: inconsistent radical metadata")
    labels = []
    for k, label in enumerate(mapping["components"]):
        indices = {p[i] for i, owner in enumerate(owners) if owner == k}
        if any(owner != k and p[i] in indices for i, owner in enumerate(owners)):
            raise ValueError(f"{row['c']}: a drawing crosses colour boundaries")
        if len(indices) == 1:
            labels.append({**parts[next(iter(indices))], "l": label})
        else:
            labels.append({"l": label, "k": "group", "f": row["c"],
                           "e": max(parts[j]["e"] for j in indices), "drawings": sorted(indices)})
    row.update(d=p, D=parts, p=owners, P=labels)
