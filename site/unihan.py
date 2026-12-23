#!/usr/bin/env python3
"""Write site/unihan.tsv: readings, meaning and radical of every character we draw, the most used first.

    python3 site/unihan.py path/to/Unihan.zip      # https://www.unicode.org/Public/UCD/latest/ucd/Unihan.zip

Columns: character, pinyin, jyutping, meaning, radical.strokes, simplified forms, traditional forms.
Order: how often the character is read in kHanyuPinlu, then characters in everyday use (kUnihanCore2020), then the rest.
"""
import collections
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "strokes/tools/strokepack"))
import read  # noqa: E402  (needs numpy)

FIELDS = {"kMandarin", "kCantonese", "kDefinition", "kRSUnicode", "kSimplifiedVariant", "kTraditionalVariant", "kHanyuPinlu", "kUnihanCore2020"}


def main():
    drawn = read.Pack((ROOT / "strokes/strokes.hzp").read_bytes()).characters()
    data = collections.defaultdict(dict)
    with zipfile.ZipFile(sys.argv[1]) as z:
        for name in z.namelist():
            for line in z.read(name).decode().splitlines():
                if line.startswith("U+"):
                    cp, field, value = line.split("\t", 2)
                    if field in FIELDS:
                        data[chr(int(cp[2:], 16))][field] = value

    def forms(ch, field):
        return "".join(c for c in (chr(int(x, 16)) for x in re.findall(r"U\+([0-9A-F]+)", data[ch].get(field, ""))) if c != ch)

    def rank(ch):
        used = sum(map(int, re.findall(r"\((\d+)\)", data[ch].get("kHanyuPinlu", ""))))
        core = data[ch].get("kUnihanCore2020", "")
        return -used, not core, -len(core), ord(ch)

    rows = []
    for ch in sorted(drawn, key=rank):
        d = data[ch]
        row = [ch, d.get("kMandarin", ""), d.get("kCantonese", ""), d.get("kDefinition", ""), d.get("kRSUnicode", "").split(" ")[0],
               forms(ch, "kSimplifiedVariant"), forms(ch, "kTraditionalVariant")]
        rows.append("\t".join(x.replace("\t", " ") for x in row).rstrip("\t"))
    (ROOT / "site/unihan.tsv").write_text("\n".join(rows) + "\n")
    print(len(rows), "characters,", sum(1 for ch in drawn if data[ch].get("kDefinition")), "with a meaning")


if __name__ == "__main__":
    main()
