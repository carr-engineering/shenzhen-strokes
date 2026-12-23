"""Contact sheets of drawings, for looking at many characters at once. Needs numpy and opencv."""
import cv2
import numpy as np

from generate import flatten
import generate_stroke_data as codec

PALETTE = [(43, 58, 178), (179, 111, 47), (79, 138, 61), (18, 122, 176), (160, 70, 140), (120, 120, 30), (60, 60, 200)]


def contours(path):
    """One polygon per subpath, y down, canvas units."""
    out, cur = [], []
    for cmd, c in codec.parse_path(path):
        if cmd == "M" and cur:
            out.append(cur)
            cur = []
        if cmd != "Z":
            cur.append((cmd, c))
    if cur:
        out.append(cur)
    return [flatten(c) * [1, -1] + [0, 900] for c in out]


def draw(strokes, size=150, comp=None, over=4):
    big = size * over
    im = np.full((big, big, 3), 255, np.uint8)
    for i, s in enumerate(strokes):
        polys = [np.rint(p * (big / 1024) * 16).astype(np.int32) for p in contours(s)]
        col = (30, 30, 30) if comp is None else PALETTE[comp[i] % len(PALETTE)]
        cv2.fillPoly(im, polys, col, lineType=cv2.LINE_AA, shift=4)
    return cv2.resize(im, (size, size), interpolation=cv2.INTER_AREA)


def sheet(path, cells, cols=8, size=150):
    """cells: [[image, image, ...]] one group per character, drawn next to each other. A thin rule separates groups."""
    rows = []
    for i in range(0, len(cells), cols):
        row = []
        for g in cells[i: i + cols]:
            im = np.hstack(g)
            im = cv2.copyMakeBorder(im, 3, 3, 3, 3, cv2.BORDER_CONSTANT, value=(205, 205, 205))
            row.append(im)
        while len(row) < cols:
            row.append(np.full_like(row[0], 255))
        rows.append(np.hstack(row))
    cv2.imwrite(str(path), np.vstack(rows))
