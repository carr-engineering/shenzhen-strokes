#!/usr/bin/env python3
"""Measure the projects in the README's comparison, all in the same way.

    python3 strokes/tools/compare_projects.py        # needs Node for Brotli, about 100 MB of downloads, nothing kept

hanzi: distinct Han characters; kana, radicals and single strokes are left out.
all:   every drawing in one stream, Brotli at its highest setting. This suits the others best: a page can't
       read one character out of such a stream, but it can out of strokes.hzp.
one:   one character's own record with gzip -9, the median of a sample.
"""
import gzip, io, json, re, statistics, subprocess, tarfile, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

NPM = {
    "hanzi-writer-data": "https://registry.npmjs.org/hanzi-writer-data/-/hanzi-writer-data-2.0.1.tgz",
    "hanzi-stroke-data": "https://registry.npmjs.org/@michaelledger/hanzi-stroke-data/-/hanzi-stroke-data-1.0.0.tgz",
    "taiwan-strokes": "https://registry.npmjs.org/taiwan-strokes/-/taiwan-strokes-1.0.0.tgz",
}
ANIMCJK = "https://raw.githubusercontent.com/parsimonhi/animCJK/5bcfadee2ecdea8f87bea22fef6985017b116191/graphics%s.txt"
KANJIVG = "https://github.com/KanjiVG/kanjivg/releases/download/r20260714/kanjivg-20260714.xml.gz"
BROTLI = """const z=require("zlib"),k=z.constants,c=[];process.stdin.on("data",d=>c.push(d)).on("end",()=>{const b=Buffer.concat(c);
console.log(z.brotliCompressSync(b,{params:{[k.BROTLI_PARAM_QUALITY]:11,[k.BROTLI_PARAM_LGWIN]:24,[k.BROTLI_PARAM_SIZE_HINT]:b.length}}).length)})"""


def get(url):
    for last in (False, False, True):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "curl/8"}), timeout=120).read()
        except OSError:
            if last:
                raise


def is_han(c):
    o = ord(c)
    return o == 0x3007 or any(a <= o <= b for a, b in ((0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF), (0x20000, 0x3FFFF)))


def row(name, records):
    """records: (character, bytes) for every drawing, repeats included."""
    blob = b"\n".join(r for _, r in records)
    whole = int(subprocess.run(["node", "-e", BROTLI], input=blob, capture_output=True, check=True).stdout)
    one = statistics.median(len(gzip.compress(r, 9)) for _, r in records[::7])
    return f"{name:34}{len({c for c, _ in records if is_han(c)}):>8,} hanzi  all {whole / 1e6:5.1f} MB  one {one / 1e3:.1f} KB"


def npm(name):
    tar = tarfile.open(fileobj=io.BytesIO(get(NPM[name])))
    files = ((m.name.rsplit("/", 1)[-1].removesuffix(".json"), m) for m in tar if m.name.endswith(".json"))
    return [row(name, sorted((c, tar.extractfile(m).read()) for c, m in files if len(c) == 1))]


def animcjk(_):
    every = [(json.loads(x)["character"], x) for part in ("ZhHans", "ZhHant", "Ja", "Ko") for x in get(ANIMCJK % part).splitlines() if x.strip()]
    first = {}
    for c, x in every:
        first.setdefault(c, x)
    return [row("AnimCJK, all regional forms", every), row("AnimCJK, one form each", list(first.items()))]


def kanjivg(_):
    entries = re.findall(rb'<kanji id="kvg:kanji_([0-9a-f]+)">.*?</kanji>', (xml := gzip.decompress(get(KANJIVG))), re.S)
    return [row("KanjiVG", list(zip((chr(int(e, 16)) for e in entries), re.findall(rb"<kanji .*?</kanji>", xml, re.S), strict=True)))]


if __name__ == "__main__":
    file = Path(__file__).parents[1] / "strokes.hzp"
    print(f"strokes.hzp: {file.stat().st_size / 1e6:.2f} MB, already compressed", flush=True)
    with ThreadPoolExecutor(3) as pool:
        for lines in pool.map(lambda job: job[0](job[1]), [*((npm, n) for n in NPM), (animcjk, None), (kanjivg, None)]):
            print(*lines, sep="\n", flush=True)
