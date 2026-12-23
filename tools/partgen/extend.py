#!/usr/bin/env python3
"""Add characters to build/partgen/state.pkl without touching the ones already there.

    extend.py seed     structure and a first drawing for every dictionary character that has none -> seeds.pkl
    extend.py draw     pieces of hand-drawn characters for the drafts, then the library's drawing for every part
    extend.py place    size and position of each part from the open Kai fonts (place.py)
    extend.py merge    into state.pkl and placed.pkl (the previous files are kept as *.before)

Where a character comes from:
  draft   the dictionary's stroke-order draft (pipeline/out/stroke-coverage/drafts.json.gz), drawn again by rebuild.py;
          drafts taken from AnimCJK are hand drawings and stay as they are
  host    a part that some finished character contains, with that character's stroke order
  parts   put together from its own parts (IDS), frame first and closed last
  copy    a compatibility code point: the drawing of the character it stands for (compose.py)
"""
from __future__ import annotations

import argparse
import collections
import gzip
import json
import multiprocessing as mp
import pickle
import sqlite3
import sys
import unicodedata
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import assign  # noqa: E402
import pen  # noqa: E402
import place  # noqa: E402
import structure  # noqa: E402
from fit_experiment import bbox  # noqa: E402
from library import cost, norm_shape  # noqa: E402
from standard import fit_error, shape  # noqa: E402

OUT = HERE.parents[1] / "build/partgen"
DICT = HERE.parents[2] / "shenzhen-dictionary"
HAND = ("ZhHans", "ZhHant", "Ja")
FULL = np.array([60.0, 960.0, -60.0, 840.0])
MISSING = {"枅": "⿰木开"}         # structures the dictionary does not give
# strokes and small pieces that no finished character names as a part: [(character, first stroke, one past the last, box)]
PIECES = {
    "⺂": [("买", 0, 1)], "⺄": [("飞", 0, 1)], "⺕": [("尹", 0, 3)], "㇂": [("戈", 1, 2)], "㇄": [("四", 3, 4)], "㇇": [("又", 0, 1)],
    "㇉": [("与", 1, 2)], "㇝": [("尐", 3, 4)], "㇣": [("〇", 0, 1)], "乁": [("亪", 6, 7)], "夨": [("吳", 3, 7)], "奊": [("䜁", 7, 17)],
    "龰": [("足", 3, 7)], "𠂊": [("久", 0, 2)], "𠃋": [("厶", 0, 1)], "𠃌": [("习", 0, 1)], "𠃍": [("口", 1, 2)], "𠘧": [("沿", 3, 5)],
    "𠨧": [("𨙞", 7, 25)], "𡿨": [("巛", 0, 1)], "𥈠": [("㲊", 0, 14)], "𦉪": [("奐", 2, 6)], "𦉰": [("岡", 0, 5)], "𨸏": [("𨻪", 0, 8)],
    "𩙿": [("飮", 0, 9)], "𫝀": [("五", 1, 4)], "𬻞": [("鬬", 10, 20)], "𭠍": [("尧", 0, 3)], "𮩴": [("𠗦", 3, 12)], "𰀠": [("旅", 7, 10)],
    "𰆊": [("卫", 0, 2)], "𠄟": [("二", 1, 2, (90, 940, 470, 580)), ("二", 0, 1, (280, 760, 190, 290))],
    "𢎘": [("又", 0, 1, (230, 740, 400, 790)), ("与", 1, 2, (270, 790, -60, 500))],
    "𭁟": [("同", 0, 2, (90, 930, -80, 800)), ("同", 0, 2, (430, 930, -80, 520))],
}
FONT = {"𠃎": [(700, 760), (715, 40), (180, 20)]}      # one stroke: the open Kai glyph is the drawing, with this pen line
INNER_FIRST = "廴辶⻌⻍⻎"


def leaves(tree):
    if not tree[0] and tree[1] and not isinstance(tree[1][0], tuple):
        return list(tree[1][0])
    return [s for k in tree[1] for s in leaves(k)]


def walk(tree, slot=("", 0)):
    yield tree, slot
    if tree[0]:
        for i, k in enumerate(tree[1]):
            yield from walk(k, (tree[0].lstrip("~"), i))


def renumber(tree, at):
    if not tree[0]:
        return ("", [sorted(at[s] for s in tree[1][0])], tree[2])
    return (tree[0], [renumber(k, at) for k in tree[1]], tree[2])


def pack():
    db = sqlite3.connect(DICT / "pipeline/out/packs/decomposition.db")
    rows = {c: (i, n, r) for c, i, n, r in db.execute("select ch, ids, strokes, radical from decomp")}
    forms = collections.defaultdict(set)
    for f, r in db.execute("select form, radical from radical_form"):
        forms[r].add(f)
    return rows, forms


# Characters no fit gets right: finished strokes at the places read off the open font's glyph.
# {character: [(source, first stroke, end, (left, right, bottom, top))]}, in writing order
def _jiong(frame, left, right, inner, base, hook="四"):
    """囧, whose inner box stands on the frame's last stroke."""
    return [("囗", 0, 2, frame), ("四", 2, 3, left), (hook, 3 if hook == "四" else 4, 4 if hook == "四" else 5, right), ("口", 0, 2, inner), ("囗", 2, 3, base)]


READ_OFF = {
    "𠨧": [("興", 0, 4, (205, 385, 455, 820)), ("囟", 0, 6, (370, 605, 480, 840)), ("興", 10, 13, (605, 785, 465, 775)),
          ("奚", 7, 10, (180, 880, 140, 480)), ("㔾", 0, 2, (350, 745, -10, 275))],
    "𨙞": [("辵", 0, 7, (110, 915, 5, 830)), ("興", 0, 4, (475, 585, 515, 800)), ("囟", 0, 6, (590, 755, 530, 805)),
          ("興", 10, 13, (740, 875, 535, 775)), ("奚", 7, 10, (430, 880, 290, 535)), ("㔾", 0, 2, (565, 835, 155, 395))],
    "㒨": [("仁", 0, 2, (95, 385, 20, 815)), ("興", 0, 13, (345, 850, 470, 810)), ("奚", 7, 10, (315, 930, 210, 480)), ("祀", 4, 7, (480, 820, 25, 320))],
    "𠔥": [("合", 0, 2, (165, 850, 540, 810)), ("兼", 2, 6, (160, 860, 215, 640)), ("兼", 6, 7, (390, 435, 240, 600)),
          ("兼", 7, 8, (510, 555, 245, 620)), ("杰", 4, 8, (190, 840, 10, 190))],
    "𤔿": [("奚", 0, 4, (280, 735, 710, 885)), ("尸", 0, 3, (95, 760, 45, 710)), ("止", 0, 4, (285, 490, 290, 510)), ("川", 1, 2, (485, 530, 320, 515)),
          ("川", 2, 3, (545, 590, 325, 520)), ("祀", 4, 7, (605, 870, 305, 540)), ("璦", 14, 17, (230, 930, -45, 325))],
    "㡪": [("幀", 0, 3, (75, 375, -40, 840)), ("奚", 0, 4, (435, 850, 690, 895)), ("尸", 0, 3, (270, 840, 45, 690)), ("止", 0, 4, (410, 590, 250, 480)),
          ("川", 1, 2, (600, 640, 295, 500)), ("川", 2, 3, (675, 715, 300, 510)), ("祀", 4, 7, (740, 935, 285, 515)), ("璦", 14, 17, (405, 960, -50, 275))],
    "靣": [("面", 0, 1, (275, 750, 680, 790)), ("面", 1, 2, (350, 490, 500, 695)), ("囗", 0, 2, (180, 850, 65, 570)), ("口", 0, 3, (370, 645, 210, 435)),
          ("囗", 2, 3, (290, 740, 95, 180))],
    "㚅": [("冬", 0, 3, (85, 945, 385, 885)), ("二", 0, 1, (305, 625, 395, 450)), ("生", 0, 5, (195, 795, 0, 400))],
    "𠂭": [("㐅", 0, 2, (150, 860, 80, 790)), ("兼", 0, 1, (400, 570, 620, 755)), ("兼", 0, 1, (200, 370, 320, 455)), ("兼", 0, 1, (700, 875, 360, 495)),
          ("兼", 0, 1, (440, 620, 55, 190))],
    "𤛉": [("舝", 0, 10, (200, 840, 365, 850)), ("牟", 2, 6, (255, 765, -25, 380))],
    "囧": _jiong((180, 870, -30, 800), (310, 485, 405, 680), (510, 765, 435, 705), (365, 685, 80, 345), (255, 770, 30, 110), "兄"),
    "朙": _jiong((90, 550, 50, 660), (165, 295, 340, 550), (315, 475, 360, 565), (180, 465, 150, 320), (135, 490, 110, 170), "兄") + [("明", 4, 8, (470, 945, -50, 735))],
    "莔": [("茵", 0, 3, (180, 830, 580, 850))] + _jiong((240, 810, -75, 585), (350, 475, 255, 480), (525, 715, 275, 520), (365, 655, 30, 240), (290, 700, 5, 70)),
    "㴄": [("溯", 0, 3, (144, 340, 60, 750))] + _jiong((370, 883, 20, 755), (465, 590, 420, 700), (645, 830, 460, 700), (510, 750, 100, 330), (430, 830, 60, 130)),
    "𤯳": [("㪅", 0, 5, (170, 510, 455, 780)), ("㪅", 5, 7, (290, 465, 355, 510)), ("㪅", 7, 9, (125, 900, 10, 365)), ("甥", 0, 5, (510, 895, 210, 780))],
    "𤢪": [("獵", 0, 3, (90, 400, 30, 800)), ("巢", 0, 3, (380, 830, 600, 825)), ("囗", 0, 2, (440, 825, 405, 590)), ("囟", 3, 5, (535, 700, 425, 560)),
          ("鼠", 6, 13, (430, 935, 0, 415))],
    "𠧢": [("卓", 0, 2, (397, 658, 640, 850)), ("卓", 2, 6, (240, 692, 360, 665)), ("尼", 3, 5, (274, 789, 5, 355))],
    "耉": [("考", 0, 4, (135, 890, 320, 870)), ("考", 4, 6, (360, 790, -60, 480)), ("口", 0, 3, (365, 645, 75, 270))],
    "鬛": [("髟", 0, 10, (138, 778, 490, 870)), ("囗", 0, 2, (230, 737, 320, 530)), ("囟", 3, 5, (365, 580, 350, 500)), ("囗", 2, 3, (310, 680, 345, 405)),
          ("鼠", 6, 13, (250, 895, -40, 335))],
    "𠂌": [("千", 0, 1, (250, 705, 690, 860)), ("千", 1, 2, (115, 910, 440, 570)), ("亅", 0, 1, (365, 570, -25, 735))],
    "乸": [("也", 0, 1, (30, 510, 165, 545)), ("也", 1, 2, (225, 345, 150, 780)), ("也", 2, 3, (115, 960, 5, 545)), ("姆", 3, 8, (501, 995, 180, 790))],
    "𠀔": [("亥", 1, 2, (180, 845, 700, 800)), ("亥", 2, 6, (225, 785, 30, 720))],
    "㴳": [("溯", 0, 3, (80, 360, 90, 780)), ("坞", 0, 3, (225, 452, 290, 615)), ("牻", 4, 11, (275, 948, 45, 815))],
    "𡿿": [("或", 0, 1, (215, 660, 605, 725)), ("或", 1, 4, (175, 455, 395, 590)), ("或", 4, 5, (155, 480, 310, 395)), ("或", 5, 8, (475, 910, -40, 880)),
          ("巢", 0, 3, (115, 490, -30, 285))],
    "屘": [("尾", 0, 3, (30, 545, 60, 765)), ("尾", 3, 7, (165, 945, -15, 535)), ("子", 0, 3, (520, 935, 125, 710))],
    "冎": [("骨", 0, 3, (315, 750, 510, 850)), ("同", 0, 2, (165, 840, 0, 560))],
    "𤩡": [("瑞", 0, 4, (95, 420, 145, 700)), ("卓", 0, 2, (620, 900, 530, 825)), ("同", 0, 2, (420, 935, -20, 615)), ("二", 0, 1, (530, 790, 435, 505)),
          ("谷", 0, 7, (485, 850, 70, 430))],
    "䡞": [("䡞", 0, 6, (110, 835, 410, 865)), ("䡞", 6, 8, (85, 955, 215, 540)), ("車", 0, 7, (115, 890, -70, 465))],
    "肰": [("月", 0, 4, (65, 410, 45, 775)), ("犬", 0, 4, (420, 960, 90, 820))],
    "録": [("錄", 0, 8, (80, 490, 70, 840)), ("录", 0, 8, (450, 960, -20, 790))],
    "臯": [("自", 0, 6, (310, 710, 380, 850)), ("冬", 3, 5, (310, 430, 200, 355)), ("冬", 3, 5, (560, 690, 220, 385)), ("十", 0, 1, (185, 845, 110, 230)),
          ("十", 1, 2, (455, 545, -90, 360))],
    "㐜": [("㐜", 0, 7, (55, 505, -20, 830)), ("㐜", 7, 9, (470, 970, 70, 775))],
    "㘝": [("囗", 0, 2, (200, 840, 25, 800)), ("又", 0, 2, (300, 710, 230, 630)), ("囗", 2, 3, (265, 745, 65, 135))],
    "㘞": [("囗", 0, 2, (200, 840, 25, 800)), ("力", 0, 2, (315, 700, 175, 690)), ("囗", 2, 3, (265, 745, 65, 135))],
    "𤱪": [("書", 0, 6, (85, 935, 250, 860)), ("田", 0, 5, (285, 750, -55, 270))],
    "㵮": [("溯", 0, 3, (120, 310, 80, 770)), ("大", 0, 3, (295, 915, 530, 865)), ("革", 0, 4, (430, 700, 485, 670)), ("革", 4, 7, (400, 760, 310, 475)),
          ("二", 0, 1, (420, 715, 235, 300)), ("二", 1, 2, (330, 820, 140, 225)), ("革", 8, 9, (538, 598, -25, 490))],
    "䮉": [("馬", 0, 10, (90, 470, 10, 780)), ("旅", 4, 10, (435, 940, 15, 820))],
    "𩫏": [("高", 0, 2, (250, 720, 725, 870)), ("高", 2, 5, (355, 635, 590, 730)), ("回", 0, 6, (260, 760, 340, 605)), ("口", 0, 3, (340, 655, 180, 350)),
          ("十", 0, 1, (215, 810, 95, 180)), ("十", 1, 2, (460, 530, -45, 215))],
    "𨤐": [("卓", 0, 2, (450, 650, 655, 850)), ("冠", 0, 2, (210, 815, 520, 725)), ("采", 0, 8, (155, 880, 5, 640))],
    "㣇": [("彘", 0, 3, (135, 925, 480, 870)), ("𠂝", 0, 1, (165, 370, 310, 495)), ("𠂝", 0, 1, (145, 480, 190, 505)), ("巾", 0, 3, (370, 785, -55, 485))],
    "𫡒": [("自", 0, 1, (310, 510, 690, 855)), ("同", 0, 2, (265, 780, -20, 715)), ("二", 1, 2, (115, 940, 280, 390)), ("二", 0, 1, (320, 720, 470, 545)),
          ("十", 1, 2, (495, 560, 335, 655))],
    "㓘": [("凤", 0, 2, (115, 905, 45, 785)), ("死", 0, 4, (325, 625, 360, 685)), ("玉", 0, 5, (290, 700, 70, 365))],
    "㕗": [("義", 0, 6, (125, 545, 400, 830)), ("久", 0, 3, (115, 905, -10, 430)), ("厶", 0, 2, (495, 870, 235, 695))],
    "寕": [("宀", 0, 3, (155, 895, 545, 875)), ("丆", 0, 2, (340, 650, 510, 655)), ("罩", 0, 5, (265, 755, 285, 550)), ("丁", 0, 2, (110, 930, -95, 300))],
    "𪟊": [("憂", 0, 2, (290, 725, 690, 855)), ("且", 0, 5, (145, 910, 320, 720)), ("分", 0, 2, (110, 935, 190, 385)), ("分", 2, 4, (205, 645, -30, 285))],
    "𡬙": [("宀", 0, 3, (140, 905, 570, 870)), ("爿", 0, 4, (130, 370, -15, 650)), ("艹", 0, 3, (400, 835, 555, 710)), ("罩", 0, 5, (415, 785, 400, 575)),
          ("冠", 0, 2, (380, 895, 250, 425)), ("則", 0, 9, (410, 775, -35, 345))],
    "鷰": [("燕", 0, 4, (200, 830, 635, 885)), ("燕", 7, 12, (120, 920, 425, 695)), ("燕", 4, 7, (405, 615, 500, 640)), ("鳥", 0, 11, (165, 840, -115, 500))],
    "𡨴": [("宀", 0, 3, (155, 900, 530, 875)), ("二", 0, 1, (320, 685, 595, 685)), ("血", 0, 6, (105, 945, 230, 600)), ("寧", 13, 14, (385, 560, -35, 255))],
    "㸏": [("靡", 0, 19, (115, 940, 215, 905)), ("火", 0, 4, (215, 935, -65, 270))],
    "虡": [("虚", 0, 11, (65, 870, 95, 875)), ("興", 14, 16, (260, 780, -70, 95))],
    "𠈇": [("仁", 0, 2, (105, 430, 30, 815)), ("二", 0, 1, (430, 865, 625, 705)), ("人", 0, 2, (470, 790, 250, 640)), ("囗", 0, 3, (390, 925, 50, 510))],
    "𦶲": [("艹", 0, 3, (200, 830, 650, 850)), ("完", 0, 3, (170, 575, 450, 665)), ("完", 3, 4, (235, 445, 410, 480)), ("完", 4, 7, (150, 875, 15, 390)), ("女", 0, 3, (490, 865, 110, 610))],
    "𢿹": [("仁", 0, 1, (40, 295, 600, 830)), ("𢿹", 1, 2, (30, 150, 100, 510)), ("𢿹", 2, 3, (160, 235, -55, 640)), ("𢿹", 3, 4, (270, 340, 160, 510)),
          ("𢿹", 4, 7, (300, 630, 540, 820)), ("𢿹", 7, 12, (255, 605, -45, 530)), ("𢿹", 12, 16, (545, 985, -30, 815))],
    "𪔾": [("鼠", 0, 6, (150, 510, 460, 815)), ("鼠", 6, 12, (150, 450, 80, 450)), ("鼠", 12, 13, (430, 875, 55, 460)), ("开", 0, 4, (500, 825, 165, 705))],
    "𥄗": [("目", 0, 5, (95, 345, 165, 725)), ("又", 0, 2, (300, 935, 70, 735)), ("兼", 0, 1, (500, 610, 500, 610)), ("兼", 0, 1, (365, 480, 335, 450))],
    "㯶": [("㯶", 0, 4, (50, 395, -25, 860)), ("㐅", 0, 2, (500, 725, 570, 870)), ("兼", 0, 1, (545, 615, 765, 840)), ("兼", 0, 1, (490, 555, 655, 725)),
          ("兼", 0, 1, (695, 770, 680, 755)), ("兼", 0, 1, (595, 660, 575, 645)), ("㚇", 2, 4, (425, 855, 480, 835)), ("㚇", 4, 6, (375, 890, 345, 530)),
          ("㚇", 6, 9, (350, 970, -15, 385))],
    "㬃": [("日", 0, 4, (295, 755, 650, 865)), ("去", 3, 5, (270, 745, 450, 660)), ("口", 0, 3, (320, 710, 280, 475)), ("火", 0, 4, (185, 885, -20, 300))],
    "羀": [("网", 0, 6, (240, 795, 605, 800)), ("羀", 6, 13, (280, 770, 275, 605)), ("田", 0, 5, (290, 770, 10, 305))],
    "㕻": [("㕻", 0, 1, (455, 550, 720, 830)), ("否", 0, 4, (190, 850, 300, 740)), ("口", 0, 3, (325, 745, 25, 310))],
    "澷": [("溯", 0, 3, (115, 335, 50, 800)), ("日", 0, 4, (420, 840, 610, 865)), ("罩", 0, 5, (380, 905, 390, 640)), ("方", 0, 4, (340, 925, -40, 430))],
    "㡢": [("㡢", 0, 3, (105, 415, -10, 855)), ("日", 0, 4, (450, 840, 600, 845)), ("罩", 0, 5, (415, 900, 380, 620)), ("方", 0, 4, (380, 910, -40, 425))],
    "㢴": [("弓", 0, 3, (235, 835, 15, 800)), ("囗", 0, 2, (215, 670, 105, 425)), ("㢴", 5, 8, (300, 545, 195, 360)), ("囗", 2, 3, (280, 575, 140, 185))],
    "曠": [("明", 0, 4, (112, 321, 170, 734)), ("嚝", 3, 18, (233, 932, -66, 872))],
    "𠗦": [("冯", 0, 1, (178, 325, 592, 723)), ("冯", 1, 2, (165, 385, 215, 610)), ("馮", 2, 8, (416, 858, -3, 812)), ("弄", 4, 7, (357, 741, 42, 388))],
    "𣸧": [("深", 0, 3, (82, 350, 5, 757)), ("深", 3, 5, (375, 927, 564, 781)), ("深", 5, 6, (366, 582, 398, 723)),
          ("四", 3, 4, (638, 854, 485, 730)), ("大", 0, 1, (360, 834, 325, 445)), ("大", 1, 2, (345, 653, -43, 515)), ("大", 2, 3, (593, 905, 10, 427)), ("夹", 1, 2, (395, 520, 160, 288)), ("夹", 2, 3, (673, 823, 158, 290))],
    "慿": [("冯", 0, 1, (188, 315, 633, 734)), ("冯", 1, 2, (190, 370, 300, 665)), ("馮", 2, 8, (386, 802, 273, 826)),
          ("弄", 4, 7, (338, 697, 296, 484)), ("心", 0, 4, (184, 849, 24, 258))],
    "玈": [("弦", 3, 8, (83, 470, 121, 645)), ("旅", 4, 6, (485, 826, 512, 818)), ("旅", 6, 10, (474, 962, 10, 573))],
    "𣪺": [("索", 0, 2, (120, 433, 576, 807)), ("索", 2, 4, (67, 536, 451, 624)), ("一", 0, 1, (148, 365, 457, 519)),
          ("索", 4, 10, (71, 455, 42, 476)), ("殳", 0, 4, (450, 993, 0, 768))],
    "𡝤": [("口", 0, 3, (268, 754, 627, 799)), ("一", 0, 1, (126, 908, 535, 637)), ("口", 0, 3, (275, 771, 376, 550)),
          ("中", 3, 4, (460, 525, 345, 871)), ("婁", 8, 11, (188, 849, 7, 334))],
    "鵖": [("皀", 0, 7, (140, 495, 90, 795)), ("鳥", 0, 11, (445, 970, -60, 840))],
    "𮩴": [("馮", 2, 8, (201, 887, -30, 850)), ("弄", 4, 7, (110, 705, 18, 392))],
    "𣽉": [("深", 0, 3, (155, 355, 50, 765)), ("專", 0, 6, (415, 825, 330, 830)), ("勺", 0, 1, (325, 495, 228, 385)),
          ("為", 7, 8, (455, 870, 10, 380)), ("為", 8, 12, (385, 755, 110, 285))],
    "𡿧": [("巛", 0, 3, (150, 850, 30, 790)), ("一", 0, 1, (45, 960, 370, 480))],
    "㞡": [("展", 0, 3, (65, 740, 75, 870)), ("㠭", 0, 12, (315, 805, 300, 680)), ("衣", 2, 6, (185, 955, -45, 345))],
    "匘": [("比", 0, 2, (75, 355, 0, 735)), ("腦", 4, 13, (405, 920, -50, 835))],
    "櫜": [("橐", 0, 5, (310, 700, 575, 865)), ("橐", 5, 7, (130, 890, 400, 630)), ("咎", 0, 3, (170, 985, 270, 555)),
          ("咎", 3, 5, (555, 755, 415, 580)), ("咎", 5, 8, (345, 640, 175, 350)), ("橐", 12, 16, (195, 820, -75, 200))],
    "逺": [("遠", 0, 3, (355, 805, 565, 870)), ("去", 3, 4, (365, 590, 412, 590)), ("遠", 6, 10, (315, 845, 150, 580)), ("遠", 10, 13, (75, 955, -30, 790))],
    "𡊮": [("遠", 0, 3, (140, 890, 480, 860)), ("去", 3, 4, (160, 535, 285, 510)), ("遠", 6, 10, (80, 955, -50, 495))],
    "㯱": [("𰀉", 0, 1, (330, 700, 780, 845)), ("𰀉", 1, 4, (322, 725, 630, 775)), ("𰀉", 4, 5, (475, 545, 600, 870)), ("㯱", 5, 7, (210, 845, 460, 640)),
          ("缶", 0, 6, (270, 757, 285, 575)), ("宋", 3, 7, (195, 858, -40, 295))],
    "𫲸": [("宇", 0, 3, (140, 902, 540, 859)), ("丰", 0, 4, (120, 925, -84, 650))],
    "𮥶": [("勧", 0, 11, (90, 900, -50, 850))],
    "𰀂": [("虐", 6, 9, (110, 890, 20, 800))],
    "𢍺": [("七", 0, 1, (145, 875, 425, 540)), ("七", 1, 2, (355, 830, 80, 780)), ("犬", 3, 4, (580, 700, 625, 750))],
    "鮺": [("差", 0, 6, (60, 845, 190, 895)), ("魚", 0, 11, (235, 835, -75, 470))],
    "𬶊": [("鱼", 0, 8, (30, 450, 90, 830)), ("互", 0, 2, (470, 900, 180, 780)), ("互", 2, 3, (560, 840, 80, 560)), ("犬", 3, 4, (585, 680, 280, 390)), ("互", 3, 4, (440, 980, 0, 90))],
    "𬸧": [("燕", 0, 4, (110, 900, 690, 870)), ("燕", 4, 12, (70, 950, 400, 690)), ("鸟", 0, 5, (190, 900, -70, 430))],
    "𭀖": [("兀", 0, 3, (60, 930, 0, 740)), ("犬", 3, 4, (650, 790, 340, 500))],
    "𱉝": [("即", 0, 5, (60, 450, -30, 760)), ("鸟", 0, 5, (430, 960, -50, 840))],
    "𬼽": [("干", 0, 1, (190, 800, 700, 810)), ("干", 1, 2, (80, 930, 430, 560)), ("干", 2, 3, (450, 560, -60, 500))],
    "𰀉": [("二", 1, 2, (70, 940, 590, 710)), ("中", 0, 3, (190, 810, 190, 510)), ("中", 3, 4, (445, 555, -60, 860))],
    "𱍸": [("氏", 0, 1, (120, 720, 680, 840)), ("氏", 1, 2, (120, 450, -20, 730)), ("旅", 9, 10, (430, 900, 0, 760))],
    "𦉪": [("四", 0, 2, (115, 915, 110, 675)), ("四", 2, 3, (285, 445, 305, 610)), ("四", 3, 4, (530, 760, 345, 625))],
    "𭁟": [("同", 0, 2, (90, 930, -70, 810)), ("同", 0, 1, (380, 470, -50, 560)), ("二", 0, 1, (400, 860, 490, 580))],
    "灋": [("溯", 0, 3, (70, 290, 25, 765)), ("廌", 0, 3, (188, 820, 10, 845)), ("廌", 3, 7, (450, 850, 495, 725)), ("廌", 7, 9, (450, 914, 215, 545)),
          ("廌", 9, 13, (365, 780, 250, 445)), ("去", 0, 5, (325, 910, -45, 295))],
    # headwords that are in no structure file: the simplified (or older) side of a character that is drawn
    "灡": [("瀾", 0, 3, (105, 310, 50, 755)), ("蘭", 0, 21, (315, 915, -35, 805))],
    "𧮛": [("讙", 0, 7, (30, 385, -5, 790)), ("離", 0, 18, (380, 940, -90, 855))],
    "𬨕": [("辙", 0, 4, (60, 400, 5, 815)), ("䡹", 7, 21, (355, 965, -15, 805))],
    "𱋧": [("麺", 0, 7, (45, 510, 10, 805)), ("䴾", 11, 20, (465, 960, 25, 790))],
    "𳇰": [("镁", 0, 5, (45, 425, 25, 820)), ("䥈", 8, 18, (400, 965, 10, 840))],
    "𳈗": [("阗", 0, 3, (145, 855, -45, 800)), ("闘", 8, 18, (260, 740, 10, 680))],
    "𳋨": [("饭", 0, 3, (40, 475, 30, 815)), ("䬦", 8, 12, (345, 985, 15, 760))],
    "𳋲": [("馐", 0, 3, (35, 415, 55, 810)), ("䭤", 8, 21, (385, 955, 10, 845))],
    "𳌗": [("驻", 0, 3, (40, 440, 0, 765)), ("䭷", 10, 14, (455, 960, 50, 800))],
    "𳎖": [("鸷", 0, 6, (150, 860, 450, 850)), ("鲨", 7, 15, (170, 835, -80, 480))],
    "𳐁": [("义", 0, 3, (35, 450, 90, 790)), ("鸧", 4, 9, (455, 920, -45, 830))],
    "𳐆": [("䳆", 0, 5, (50, 395, 140, 775)), ("鸪", 5, 10, (425, 945, -35, 835))],
    "𳐒": [("𪅶", 0, 12, (150, 860, 455, 850)), ("鸷", 6, 11, (170, 835, -80, 430))],
    "𳐔": [("䴀", 0, 12, (35, 535, 35, 755)), ("鹛", 9, 14, (485, 955, -15, 835))],
    "𳐕": [("䳾", 0, 12, (45, 535, 55, 770)), ("鹕", 9, 14, (530, 970, -30, 810))],
    "𳐜": [("鹾", 0, 7, (60, 425, 100, 845)), ("䴛", 11, 18, (475, 950, -20, 850))],
}


def wanted(rows, chars):
    """-> characters to draw, {compatibility code point: the character it stands for}"""
    todo, copies = [], {}
    for c in rows:
        if len(c) != 1 or c in chars:
            continue
        same = unicodedata.normalize("NFKC", c)
        if same != c and len(same) == 1 and not "\u2e80" <= c <= "\u2fdf":
            copies[c] = same
        else:
            todo.append(c)
    todo += [c for c in copies.values() if c not in chars and c not in todo]
    return sorted(set(todo)), copies


class Seeder:
    def __init__(self, state, rows):
        self.chars, self.rows = state["chars"], rows
        self.rec = {**state["extra"], **state["base"]}
        self.base, self.curves = state["base"], state["curves"]
        self.uses = collections.defaultdict(collections.Counter)      # (label, n) -> {(from, sidx): uses}
        self.slots = collections.defaultdict(collections.Counter)     # (label, n, op, i) -> the same
        self.hosts = collections.defaultdict(list)                    # label -> [(rank, char, subtree)]
        for ch, i in self.chars.items():
            for p in i["parts"]:
                d, k = (p["from"], tuple(p["sidx"])), (p["label"], len(p["idx"]))
                self.uses[k][d] += 1
                self.slots[(*k, *(p["slot"] or ("", 0)))][d] += 1
            rank = (ch not in self.base, not state["hsk"].get(ch), len(self.rec[ch]["strokes"]))
            for t, _ in walk(i["layout"]):
                if t[2] and t[2] != ch:
                    self.hosts[t[2]].append((rank, ch, t))
        self.owner = structure.Owner(state, structure.read_table())
        self.refs = {k: [shape(self.rec[c], list(i))[0] for c, i in v] for k, v in self.uses.items()}

    def count(self, c):
        if c in self.rec:
            return len(self.rec[c]["strokes"])
        return (self.rows.get(c) or (0, None))[1]

    def ids(self, c):
        return MISSING.get(c) or (self.rows.get(c) or (None,))[0]

    def fits(self, label, rec, idx):
        """The library drawings of a part, best first: [(cost, from, sidx)]."""
        s, d, _ = norm_shape(rec, idx)
        out = []
        for c, sidx in self.uses.get((label, len(idx)), {}):
            a, e, _ = norm_shape(self.rec[c], list(sidx))
            out.append((float(cost(a, e, s[None], d[None])[0]), c, list(sidx)))
        if label in self.base and len(self.base[label]["strokes"]) == len(idx):
            a, e, _ = norm_shape(self.base[label], list(range(len(idx))))
            out.append((float(cost(a, e, s[None], d[None])[0]) - 0.1, label, list(range(len(idx)))))
        return sorted(out, key=lambda t: t[0])

    def draft(self, ch, rec):
        """Structure of a draft: which strokes are which part."""
        n = len(rec["strokes"])
        known = {k[0] for k in self.uses}
        score = assign.leaf_score(self.refs, fit_error, shape, rec)
        tree = assign.from_ids(ch, self.ids, lambda c: n if c == ch else self.count(c), lambda c: c in known)
        if ch in self.owner.fixed or tree is None or not tree.children:
            return self.by_table(ch, rec)
        leaf = lambda node: (node.label, node.count) in self.refs or not node.children  # noqa: E731
        _, _, lay = assign.solve(tree, rec, leaf, lambda l, i: 0.0 if len(i) == n else score(l, i), lambda i: bbox(rec, i), with_layout=True)
        return lay

    def by_table(self, ch, rec):
        """Structure from structure.tsv, whose parts need not add up: the odd one gets the strokes left over."""
        n, table = len(rec["strokes"]), self.owner.table
        if not table.get(ch):
            return ("", [list(range(n))], ch)
        have = {k[0] for k in self.uses} | set(self.base)

        def expand(t, depth=0):
            if isinstance(t, str):
                return expand(structure.tree(table[t]), depth + 1) if t not in have and table.get(t) and depth < 5 else t
            return (t[0], [expand(k, depth) for k in t[1]])
        t = structure.tree(table[ch])
        self.owner.rec[ch] = rec
        if ch in self.owner.fixed:
            got = self.owner.fixed[ch]
        else:
            t = expand(t)
            got = self.owner.solve(ch, t)
            if not got:
                return ("", [list(range(n))], ch)
            got = got[0]
        it = iter(got)

        def lay(u):
            if isinstance(u, str):
                return ("", [sorted(next(it))], u)
            kids = [lay(k) for k in u[1]]
            sets = [leaves(k) for k in kids]
            whole = sorted(x for v in sets for x in v)
            at = {v: k for k, v in enumerate(whole)}
            flat_ = all(sorted(at[x] for x in v) == list(range(min(at[x] for x in v), min(at[x] for x in v) + len(v))) for v in sets)
            return (u[0] if flat_ else "~" + u[0], kids, structure.text(u))
        out = lay(t)
        return (out[0], out[1], ch)

    def host(self, ch, n):
        """The same part inside a finished character, preferring common hand-drawn ones where it is large."""
        best = None
        for rank, c, t in sorted(self.hosts.get(ch, ()), key=lambda r: r[0])[:60]:
            idx = sorted(leaves(t))
            b = bbox(self.rec[c], idx)
            size = min(b[1] - b[0], b[3] - b[2]) + 0.3 * max(b[1] - b[0], b[3] - b[2])
            score = size - 250 * rank[0] - 60 * rank[1] - (400 if n and len(idx) != n else 0)
            if best is None or score > best[0]:
                best = score, c, t, idx
        return best and best[1:]

    def assembled(self, ch):
        """From its IDS: [(label, slot, n, box)] in writing order and the layout tree."""
        known = {k[0] for k in self.uses} | set(self.base)
        n = self.count(ch)
        tree = assign.from_ids(ch, self.ids, self.count, lambda c: c in known and c != ch)
        if tree is None or not tree.children:
            tree = assign.from_ids(ch, self.ids, lambda c: None if c == ch else self.count(c), lambda c: c in known)
        if tree is None or not tree.children:                  # count unknown or unlike the parts: trust the parts
            try:
                tree = assign._build(assign.parse_ids(self.ids(ch)), self.ids, self.count, lambda c: c in known, 0)
            except (ValueError, TypeError):
                return None
            if tree is None or not tree.children:
                return None
            tree.label = ch
        parts, at = [], [0]

        def give(node, slot, box):
            if not node.children:
                idx = list(range(at[0], at[0] + node.count))
                at[0] += node.count
                parts.append([node.label, slot, idx, box])
                return ("", [idx], node.label)
            op, kids = node.op, node.children
            boxes = self.share(op, [k.count for k in kids], box)
            order = list(range(len(kids)))
            if op == "⿺" and kids[0].label in INNER_FIRST:
                order = [1, 0]
            done = {i: give(kids[i], (op, i), boxes[i]) for i in order}
            return (op, [done[i] for i in range(len(kids))], node.label)

        lay = give(tree, ("", 0), FULL)
        return parts, lay, n

    @staticmethod
    def share(op, counts, box):
        x0, x1, y0, y1 = box
        w = np.sqrt(np.array(counts, float) + 1)
        w = np.r_[0, np.cumsum(w / w.sum())]
        if op in "⿰⿲":
            return [np.array([x0 + (x1 - x0) * a, x0 + (x1 - x0) * b, y0, y1]) for a, b in zip(w, w[1:])]
        if op in "⿱⿳":
            return [np.array([x0, x1, y1 - (y1 - y0) * b, y1 - (y1 - y0) * a]) for a, b in zip(w, w[1:])]
        dx, dy = 0.26 * (x1 - x0), 0.26 * (y1 - y0)
        side = assign.SIDES.get(op, "LRTB")
        inner = np.array([x0 + dx * ("L" in side), x1 - dx * ("R" in side), y0 + dy * ("B" in side), y1 - dy * ("T" in side)])
        return [np.array(box), inner, *([inner] * (len(counts) - 2))]

    def entry(self, ch, lay, parts, how):
        """parts: [(label, slot, idx, box, from, sidx)] -> (record, state row): the drawing these make."""
        n = sum(len(p[2]) for p in parts)
        S, M = [None] * n, [None] * n
        rows = []
        for label, slot, idx, box, src, sidx in parts:
            r = self.rec[src]
            for i, (p, xy, med, _) in zip(idx, pen.draw(r, sidx, pen.box_of(r, sidx), np.asarray(box, float), n, self.curves.density, self.curves.target)):
                S[i], M[i] = p.text(xy), np.rint(med).astype(int).tolist()
            rows.append({"label": label, "slot": list(slot), "idx": list(idx), "box": [float(v) for v in box], "from": src,
                         "sidx": list(sidx), "kind": "base" if src == label else "variant", "drawing": 0, "err": 0.0})
        rows.sort(key=lambda p: p["idx"][0])
        return {"strokes": S, "medians": M}, {"source": how, "layout": lay, "parts": rows, "set": "added"}


def glyph(ch, pen_line, fonts):
    """A single stroke straight from an open Kai font: its outline, moved to where the font sits on our canvas."""
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.ttLib import TTFont
    f = next(f for f in fonts if ch in f.has)
    tt = TTFont(f.font.path, lazy=True)
    gs, k = tt.getGlyphSet(), 1024 / tt["head"].unitsPerEm
    rec = DecomposingRecordingPen(gs)
    # Font.loops: glyphs drawn at 512 px, then doubled, flipped and shifted onto the canvas
    box = np.vstack(f.loops(ch))
    lo, hi = box.min(0), box.max(0)
    gs[tt.getBestCmap()[ord(ch)]].draw(rec)
    pts = np.array([p for op, a in rec.value for p in a], float)
    a, b = pts.min(0), pts.max(0)
    sc = (hi - lo) / (b - a)
    text = []
    P = lambda p: "%d %d" % tuple(np.rint((np.array(p) - a) * sc + lo))  # noqa: E731
    for op, args in rec.value:
        if op == "moveTo":
            text.append("M " + P(args[0]))
        elif op == "lineTo":
            text.append("L " + P(args[0]))
        elif op == "curveTo":
            text.append("C " + " ".join(map(P, args)))
        elif op == "qCurveTo":
            off = list(args[:-1])
            for i, c in enumerate(off):
                end = args[-1] if i == len(off) - 1 else tuple((np.array(c) + off[i + 1]) / 2)
                text.append("Q " + P(c) + " " + P(end))
        else:
            text.append("Z")
    return {"strokes": [" ".join(text)], "medians": [[list(p) for p in pen_line]]}


def closing(parts, lay):
    """The last stroke of a full frame (囗) is written after what it holds."""
    if lay[0] != "⿴" or lay[1][0][0] or lay[1][0][2] != "囗":
        return parts, lay
    n = sum(len(p[2]) for p in parts)
    at = {0: 0, 1: 1, 2: n - 1, **{s: s - 1 for s in range(3, n)}}
    return [[l, s, sorted(at[i] for i in idx), b] for l, s, idx, b in parts], renumber(lay, at)


def display(ch, rec, info, rows, forms, chars):
    """Colour groups: the parts, and which strokes are the radical (looked up inside a part when needed)."""
    owner = [0] * len(rec["strokes"])
    for k, p in enumerate(info["parts"]):
        for i in p["idx"]:
            owner[i] = k
    radical = (rows.get(ch) or (None, None, None))[2]
    names = {radical} | forms.get(radical, set())
    found = [sorted(leaves(t)) for t, _ in walk(info["layout"]) if t[2] in names]
    if not found and radical:
        for t, _ in walk(info["layout"]):
            inside = chars.get(t[2])
            if t[0] or not inside:
                continue
            idx = sorted(leaves(t))
            found += [[idx[i] for i in sorted(leaves(u))] for u, _ in walk(inside["layout"]) if u[2] in names
                      and max(leaves(u)) < len(idx)]
    rad = min(found, key=lambda s: (s[0], len(s))) if found else []
    rad = rad if len({owner[i] for i in rad}) <= 1 else []
    return dict(rec, components=[p["label"] for p in info["parts"]], strokeComponents=owner, radStrokes=rad)


def small(s, ch, pieces):
    parts, at = [], 0
    for host, a, b, *box in pieces:
        idx, src = list(range(at, at + b - a)), list(range(a, b))
        at += b - a
        if box:
            box = np.array(box[0], float)
        else:
            q = np.array(pen.box_of(s.rec[host], src), float)
            w, h = q[1] - q[0], q[3] - q[2]
            k = min(800 / w, 800 / h, 2.2)
            box = np.array([510 - w * k / 2, 510 + w * k / 2, 390 - h * k / 2, 390 + h * k / 2])
        parts.append((ch, ("", 0), idx, box, host, src))
    if len(parts) > 1:                                          # one part, two strokes from different places
        parts = [(ch, ("⿱", k), *p[2:]) for k, p in enumerate(parts)]
    lay = ("", [list(range(at))], ch) if len(parts) == 1 else ("⿱", [("", [p[2]], ch) for p in parts], ch)
    rec, info = s.entry(ch, lay, parts, "host")
    info["host"] = pieces[0][0]
    return {"how": "host", "rec": rec, "info": info}


def seed(state):
    rows, forms = pack()
    todo, copies = wanted(rows, state["chars"])
    drafts = json.loads(gzip.decompress((DICT / "pipeline/out/stroke-coverage/drafts.json.gz").read_bytes()))
    ledger = json.loads(gzip.decompress((DICT / "pipeline/out/stroke-coverage/ledger.json.gz").read_bytes()))
    s = Seeder(state, rows)
    out, nothing = {}, []
    place.start()
    for ch in todo:
        if ch in FONT:
            rec = glyph(ch, FONT[ch], [f for v in place._G["fonts"].values() for f in v])
            out[ch] = {"how": "hand", "rec": rec, "layout": ("", [[0]], ch)}
            continue
        if ch in PIECES:
            continue
        if ch in drafts:
            d = drafts[ch]
            rec = {"strokes": d["strokes"], "medians": d["medians"]}
            hand = ledger[ch]["method"] in HAND
            out[ch] = {"how": "hand" if hand else "draft", "rec": rec, "layout": s.draft(ch, rec)}
            continue
        got = s.host(ch, s.count(ch))
        if got:
            c, tree, idx = got
            at = {v: k for k, v in enumerate(idx)}
            ps = [p for p in state["chars"][c]["parts"] if set(p["idx"]) <= set(idx)]
            if sum(len(p["idx"]) for p in ps) == len(idx):
                b = np.array([p["box"] for p in ps], float)
                lo, hi = b[:, [0, 2]].min(0), b[:, [1, 3]].max(0)
                k = min(900 / (hi - lo).max(), 2.4)
                f = lambda v: (np.array(v)[[0, 1, 2, 3]] - np.r_[[lo[0]] * 2, [lo[1]] * 2] - np.r_[[(hi - lo)[0] / 2] * 2, [(hi - lo)[1] / 2] * 2]) * k + [510, 510, 390, 390]  # noqa: E731
                slot = {tuple(sorted(leaves(t))): sl for t, sl in walk(tree)}
                parts = [(p["label"], slot.get(tuple(sorted(p["idx"])), ("", 0)), [at[i] for i in p["idx"]], f(p["box"]), p["from"], p["sidx"]) for p in ps]
                rec, info = s.entry(ch, renumber(tree, at), parts, "host")
                info["host"] = c
                out[ch] = {"how": "host", "rec": rec, "info": info}
                continue
        got = s.assembled(ch) if s.ids(ch) else None
        if got:
            parts, lay, n = got
            parts, lay = closing(parts, lay)
            full = []
            for label, slot, idx, box in parts:
                use = s.slots.get((label, len(idx), *slot)) or s.uses.get((label, len(idx)))
                if not use and label in s.rec and len(s.rec[label]["strokes"]) == len(idx):
                    use = {(label, tuple(range(len(idx)))): 1}
                if not use:
                    full = None
                    break
                src, sidx = max(use, key=lambda d: use[d])
                full.append((label, slot, idx, box, src, list(sidx)))
            if full:
                rec, info = s.entry(ch, (lay[0], lay[1], ch), full, "parts")
                out[ch] = {"how": "parts", "rec": rec, "info": info}
                continue
        nothing.append(ch)
    s.rec.update({c: v["rec"] for c, v in out.items() if c not in s.rec})
    for ch, pieces in PIECES.items():
        out[ch] = small(s, ch, pieces)
    (OUT / "seeds.pkl").write_bytes(pickle.dumps({"seeds": out, "copies": copies, "nothing": nothing}))
    print(collections.Counter(v["how"] for v in out.values()), "copies", len(copies), "nothing", len(nothing), "".join(nothing))
    whole = [c for c, v in out.items() if "layout" in v and not v["layout"][0]]
    print("one piece:", len(whole), "".join(whole))
    off = [(c, len(v["rec"]["strokes"]), rows[c][1]) for c, v in out.items() if v["how"] in ("host", "parts") and rows.get(c) and rows[c][1] and rows[c][1] != len(v["rec"]["strokes"])]
    print("strokes unlike the dictionary's count:", len(off), off[:40])


def _start(blob):
    from brush import Brushes
    from rebuild import Kai, Library, Rebuilder
    base, chars, curves, drawn, font = pickle.loads(Path(blob).read_bytes())
    place._G["r"] = Rebuilder(base, chars, curves, Kai(font, base), drawn, Library(base, chars), Brushes(base, curves.target))


def _one(a):
    ch, rec = a
    try:
        return ch, *place._G["r"].build(ch, rec)
    except Exception as e:                                      # one odd draft must not stop the rest
        return ch, None, {"trouble": 99, "error": repr(e)}


def draw(state, only=""):
    data = pickle.loads((OUT / "seeds.pkl").read_bytes())
    seeds, (rows, forms) = data["seeds"], pack()
    todo = [c for c, v in seeds.items() if v["how"] == "draft" and (not only or c in only)]
    chars = {**state["chars"], **{c: {"layout": seeds[c]["layout"], "parts": [], "set": "added"} for c in todo}}
    drawn = {}
    for name in ("Ja", "ZhHant", "ZhHans"):
        for line in (place.REFS / f"graphics{name}.txt").open():
            r = json.loads(line)
            if r["character"] in seeds:
                drawn[r["character"]] = r
    blob = OUT / "extend-work.pkl"
    blob.write_bytes(pickle.dumps((state["base"], chars, state["curves"], drawn, str(place.REFS / "usr/share/fonts/truetype/arphic/ukai.ttc"))))
    with mp.get_context("spawn").Pool(4, _start, (str(blob),)) as pool:
        got = {c: (r, rep) for c, r, rep in pool.imap_unordered(_one, [(c, seeds[c]["rec"]) for c in todo], chunksize=8)}
    blob.unlink()
    print("drawn:", collections.Counter(f"{r.get('how')}/{r.get('tries')}" for _, r in got.values()))
    print("errors:", [(c, r["error"]) for c, (_, r) in got.items() if "error" in r][:10])
    print("look at:", " ".join(f"{c}{r['trouble']:.1f}" for c, (_, r) in sorted(got.items(), key=lambda t: -t[1][1]["trouble"]) if r["trouble"] >= 0.3))
    s = Seeder(state, rows)
    kinds = collections.Counter()
    for ch, v in seeds.items():
        if only and ch not in only:
            continue
        if v["how"] in ("draft", "hand"):
            r = got[ch][0] if ch in got and got[ch][0] else v["rec"]
            v["drawn"] = r = {"strokes": r["strokes"], "medians": r["medians"]}
            v["trouble"] = got[ch][1]["trouble"] if ch in got else 0
            n, parts = len(r["strokes"]), []
            for t, slot in walk(v["layout"]):
                if t[0]:
                    continue
                idx = sorted(t[1][0])
                near = s.fits(t[2], r, idx) if len(idx) < n else []
                good = near and near[0][0] <= 1.0
                kinds["library" if good else "own"] += 1
                parts.append({"label": t[2], "slot": list(slot), "idx": idx, "box": [float(x) for x in pen.box_of(r, idx)],
                              "from": near[0][1] if good else ch, "sidx": near[0][2] if good else idx,
                              "kind": "variant" if good else "whole" if len(idx) == n else "own", "drawing": 0 if good else -1,
                              "err": near[0][0] if good else 0.0})
            parts.sort(key=lambda p: p["idx"][0])
            v["info"] = {"source": "ids", "layout": v["layout"], "parts": parts, "set": "added"}
        v["final"] = display(ch, v.get("drawn", v["rec"]), v["info"], rows, forms, state["chars"])
    print("parts:", dict(kinds))
    (OUT / "seeds.pkl").write_bytes(pickle.dumps(data))


def _pstart(path):
    place.start()
    seeds = pickle.loads(Path(path).read_bytes())["seeds"]
    for c, v in seeds.items():
        place._G["chars"][c], place._G["rec"][c] = v["info"], v["final"]


def _rstart(path, rivals):
    _pstart(path)
    for c, r in pickle.loads(Path(rivals).read_bytes()).items():
        place._G["chars"][c], place._G["rec"][c] = r["info"], r["final"]


def built(s, ch, strokes):
    """The character put together from finished library parts, or None when it cannot be."""
    try:
        got = s.assembled(ch)
    except (KeyError, ValueError, TypeError, IndexError):
        return None
    if not got:
        return None
    parts, lay = closing(*got[:2])
    if sum(len(p[2]) for p in parts) != strokes:
        return None
    full = []
    for label, slot, idx, box in parts:
        use = s.slots.get((label, len(idx), *slot)) or s.uses.get((label, len(idx)))
        if not use and label in s.rec and len(s.rec[label]["strokes"]) == len(idx):
            use = {(label, tuple(range(len(idx)))): 1}
        if not use:
            return None
        src, sidx = max(use, key=lambda d: use[d])
        full.append((label, slot, idx, box, src, list(sidx)))
    rec, info = s.entry(ch, (lay[0], lay[1], ch), full, "parts")
    return {"how": "parts", "rec": rec, "info": info}


def rival(state, only="", over=13.0):
    """Drawings the font does not confirm: build them again from library parts and keep whichever lies closer to the
    font. A draft whose strokes went to the wrong parts cannot be placed well, however long the fit runs."""
    data = pickle.loads((OUT / "seeds.pkl").read_bytes())
    seeds, (rows, forms) = data["seeds"], pack()
    s = Seeder(state, rows)
    todo = {}
    for c, v in seeds.items():
        r = v.get("placed")
        far = r is None or r["font"] in ("similar", "size") or r["after"] > over
        if v["how"] not in ("draft", "host") or (c not in only if only else not far):
            continue
        b = built(s, c, len(v["final"]["strokes"]))
        if b:
            b["final"] = display(c, b["rec"], b["info"], rows, forms, state["chars"])
            todo[c] = b
    blob = OUT / "extend-rivals.pkl"
    blob.write_bytes(pickle.dumps(todo))
    with mp.get_context("spawn").Pool(4, _rstart, (str(OUT / "seeds.pkl"), str(blob))) as pool:
        res = dict(pool.imap_unordered(place.one, list(todo), chunksize=4))
    blob.unlink()
    won = []
    for c, b in todo.items():
        r, v = res.get(c), seeds[c]
        if not r:
            continue
        old = v.get("placed")
        before = old["after"] if old and old["font"] not in ("similar", "size") else v["tried"] if v.get("tried") else 99
        if r[1] < before - 0.7:
            won.append((round(before - r[1], 1), c, round(r[1], 1)))
            seeds[c] = {**b, "placed": {**r[2]}, "tried": r[1], "drawn": b["final"], "was": v}
    print(len(todo), "built again,", len(won), "closer to the font:", " ".join(f"{c}{e}" for _, c, e in sorted(won, reverse=True)))
    (OUT / "seeds.pkl").write_bytes(pickle.dumps(data))


def place_all(state, only=""):
    data = pickle.loads((OUT / "seeds.pkl").read_bytes())
    seeds = data["seeds"]
    todo = [c for c, v in seeds.items() if v["how"] != "hand" and (not only or c in only)]
    with mp.get_context("spawn").Pool(4, _pstart, (str(OUT / "seeds.pkl"),)) as pool:
        res = dict(pool.imap_unordered(place.one, todo, chunksize=8))
    before = OUT / "placed.pkl.before"
    old = pickle.loads((before if before.exists() else OUT / "placed.pkl").read_bytes())["placed"]
    places, sizes = place.lend(state["chars"], old)
    how, kept = collections.Counter(), []
    place.start()
    fonts = [f for v in place._G["fonts"].values() for f in v]
    song = place.Font(place.REFS / "BabelStoneHan.ttf")
    song.calibrate({**state["extra"], **state["base"]}, [c for c in sorted(state["base"]) if "\u4e00" <= c <= "\u9fff"][200:9000:60])
    for c in todo:
        r = res.get(c)
        got = r[2] if r and not r[0] else None
        if got is None and len(seeds[c]["info"]["parts"]) > 1 and seeds[c]["info"]["layout"][0]:
            try:
                got = place.borrow(seeds[c]["info"], places, sizes)
            except (KeyError, IndexError):
                got = None
        if got is None:
            got = sized(c, seeds[c]["info"]["parts"], [p["box"] for p in seeds[c]["info"]["parts"]], fonts + [song])
        seeds[c]["placed"], seeds[c]["tried"] = got, r and r[1]
        how[got["font"] if got else "kept"] += 1
        if not got:
            kept.append(c)
    print(dict(how), "kept:", "".join(kept))
    (OUT / "seeds.pkl").write_bytes(pickle.dumps(data))


def sized(c, parts, boxes, fonts, slack=0):
    """The drawing as it is, moved and scaled to where an open font has the character; None if it already is there."""
    f = next((f for f in fonts if c in f.has and f.loops(c)), None)
    if not f:
        return None
    ink = np.vstack(f.loops(c))
    a, b = ink.min(0), ink.max(0)
    B = np.array(boxes, float)
    lo, hi = B[:, [0, 2]].min(0), B[:, [1, 3]].max(0)
    if max(np.abs(a - lo).max(), np.abs(b - hi).max()) < slack:
        return None
    k = (b - a) / np.maximum(hi - lo, 1)
    thin = hi - lo < 90                                          # a lone 一 or 丨 keeps its thickness
    k[thin] = 1
    mid = (a + b) / 2
    at = lambda v: (v - (lo + hi) / 2) * k + mid  # noqa: E731
    out = [[*np.stack([at(np.array([x0, y0])), at(np.array([x1, y1]))], 1).ravel().round(1).tolist()] for x0, x1, y0, y1 in B]
    return {"font": "size", "boxes": out, "err": 0.0, "after": 0.0, "refused": 0, "goals": {},
            "swap": {i: (p["from"], tuple(p["sidx"])) for i, p in enumerate(parts) if p["kind"] == "whole"}}


def resize(state, placed):
    """Characters drawn long ago as a piece of another one (斦 in the lower half) go where the fonts have them."""
    place.start()
    fonts = [f for v in place._G["fonts"].values() for f in v]
    seen = set()
    approved = json.loads((DICT / "work/stroke-marks/approved.json").read_text())
    for c, i in state["chars"].items():
        if c in approved or i["set"] == "added":
            continue
        old = placed.get(c)
        boxes = old["boxes"] if old else [p["box"] for p in i["parts"]]
        got = sized(c, i["parts"], boxes, fonts, slack=100)
        if got:
            if old:
                got = {**old, "boxes": got["boxes"], "swap": {**got["swap"], **old.get("swap", {})}}
            placed[c] = got
            seen.add(c)
    print("moved to where the fonts have them:", len(seen), "".join(sorted(seen)))


def merge(state):
    data = pickle.loads((OUT / "seeds.pkl").read_bytes())
    before = OUT / "placed.pkl.before"
    old = pickle.loads((before if before.exists() else OUT / "placed.pkl").read_bytes())
    for name in ("state", "placed"):
        if not (OUT / f"{name}.pkl.before").exists():
            (OUT / f"{name}.pkl.before").write_bytes((OUT / f"{name}.pkl").read_bytes())
    rows, forms = pack()
    added = (set(data["seeds"]) | set(data["copies"]) | set(READ_OFF)) - set(state["chars"])
    s = Seeder(state, rows)
    s.rec.update({c: v["final"] for c, v in data["seeds"].items()})
    for c, pieces in READ_OFF.items():
        v = small(s, c, pieces)
        v["final"] = display(c, v["rec"], v["info"], rows, forms, state["chars"])
        v["placed"] = {"font": "read off", "boxes": [p["box"] for p in v["info"]["parts"]], "err": 0.0, "after": 0.0, "refused": 0, "goals": {}}
        data["seeds"][c] = v
    for c, v in data["seeds"].items():
        state["chars"][c], state["extra"][c] = v["info"], v["final"]
        if c in state["base"]:                               # a drawing of the library with a wrong stroke
            state["base"][c] = v["final"]
        old["placed"].pop(c, None)
        if v.get("placed"):
            old["placed"][c] = v["placed"]
    records = {**state["extra"], **state["base"]}
    for c, info in state["chars"].items():                   # borrowed from a drawing whose strokes have since changed
        if c not in READ_OFF:
            info["parts"] = [{**p, "from": c, "sidx": p["idx"], "kind": "own"} if p["from"] in READ_OFF and
                             max(p["sidx"]) >= len(records[p["from"]]["strokes"]) else p for p in info["parts"]]
    state["copies"] = data["copies"]                         # compose.py repeats the finished drawing
    for c, same in data["copies"].items():
        state["extra"][c] = records[same]
    resize(state, old["placed"])
    (OUT / "state.pkl").write_bytes(pickle.dumps(state))
    (OUT / "placed.pkl").write_bytes(pickle.dumps(old))
    (OUT / "added.json").write_text(json.dumps(sorted(added), ensure_ascii=False))
    print(len(state["chars"]), "characters and", len(data["copies"]), "that share a drawing")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("seed", "draw", "place", "rival", "merge"))
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    f = OUT / "state.pkl.before"
    state = pickle.loads((f if f.exists() else OUT / "state.pkl").read_bytes())
    {"seed": lambda: seed(state), "draw": lambda: draw(state, a.only), "place": lambda: place_all(state, a.only), "rival": lambda: rival(state, a.only), "merge": lambda: merge(state)}[a.step]()


if __name__ == "__main__":
    main()
