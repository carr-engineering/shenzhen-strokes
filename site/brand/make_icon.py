#!/usr/bin/env python3
"""The Shenzhen Strokes icon: 笔画 ("strokes") on two cards, drawn with this library's own strokes.

    make_icon.py ICONFORGE_FOLDER OUT_FOLDER       needs fonttools cairosvg pillow skia-pathops

The cards come from the icon generator of the Shenzhen Dictionary (iconforge); only the characters are replaced."""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
forge, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
sys.path.insert(0, str(forge))
from iconforge import glyphs  # noqa: E402

script = """import {readFileSync} from 'node:fs'; import {StrokePack, outlinePath} from './js/core/dist/index.js';
const p = new StrokePack(new Uint8Array(readFileSync('tools/fixtures/strokes.hzp')));
console.log(JSON.stringify(Object.fromEntries([...process.argv[1]].map(c => [c, p.read(c).strokes.map(s => outlinePath(s))]))));"""
CHARS = "笔画"
STROKES = json.loads(subprocess.run(["node", "--input-type=module", "-e", script, CHARS], cwd=ROOT, check=True, capture_output=True, text=True).stdout)


import pathops  # noqa: E402
from fontTools.pens.svgPathPen import SVGPathPen  # noqa: E402
from fontTools.pens.transformPen import TransformPen  # noqa: E402
from fontTools.svgLib.path import parse_path  # noqa: E402


def outline(char):
    """The strokes joined into one shape, a little bolder so that it holds at small sizes."""
    whole = pathops.Path()
    for d in STROKES[char]:
        one = pathops.Path()
        parse_path(d, one.getPen())
        bold = pathops.Path(one)
        bold.stroke(BOLD, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4)
        bold.convertConicsToQuads()
        whole = pathops.op(whole, pathops.op(one, bold, pathops.PathOp.UNION), pathops.PathOp.UNION)
    return whole


BOLD, EM = 20, 372.0
SHAPES = {c: outline(c) for c in CHARS}


def size(char, em, face=None):
    x0, y0, x1, y1 = SHAPES[char].bounds
    return (x1 - x0) * em / 1024, (y1 - y0) * em / 1024


def path(char, em=None, cx=0.0, cy=0.0, face=None):
    k, (x0, y0, x1, y1) = (em or EM) / 1024, SHAPES[char].bounds
    pen = SVGPathPen(None, ntos=lambda v: f"{round(v, 2):g}")
    SHAPES[char].draw(TransformPen(pen, (k, 0, 0, k, cx - (x0 + x1) / 2 * k, cy - (y0 + y1) / 2 * k)))
    return pen.getCommands()


glyphs.ink_size, glyphs.em_for, glyphs.glyph_path = size, lambda char, face=None: EM, path
for name, module in list(sys.modules.items()):
    if name.startswith("iconforge"):
        for f in ("ink_size", "em_for", "glyph_path"):
            if hasattr(module, f):
                setattr(module, f, getattr(glyphs, f))
sys.argv = ["build.py", "--cards", "笔:#2F6B4A,画:#A9722B", "--out", str(out), "--only", "web,png,svg"]
import runpy  # noqa: E402

runpy.run_path(str(forge / "build.py"), run_name="__main__")
