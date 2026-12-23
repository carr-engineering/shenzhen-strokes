"""Keep occurrence identity independent of writing order and of the geometry optimizer."""
from assign import ARITY, _strokes
from ownership import pieces

# Nested or interleaved shapes the block solver cannot represent. Numbers start at 1.
DETAIL = {
    "为": "丶:1 力:2-3 丶:4",
    "噩": "王:1-2,9,16 㗊:3-8,10-15",
    "蘁": "艹:1-3 王:4-5,12,19 㗊:6-11,13-18",
    "蠹": "一:1 口:2,4,6 丨:3 冖:5,7 石:8-12 虫:13-18 虫:19-24",
    "縉": "糹:1-6 一:7 厶:8,10 厶:9,11 一:12 日:13-16",
    "㦪": "忄:1-3 燮:4-20",
    "㰔": "木:1-4 燮:5-21",
    "劚": "屬:1-21 刂:22-23",
}
# Children in spatial order. Each element references one or more first-stroke occurrences.
ROOTS = {
    "哥": ("⿱", ((0, 1), (2,))), "棠": ("⿱", ((0, 1), (2,))),
    "丧": ("⿱", ((0, 1), (2,))), "卅": ("⿻", ((0,), (1, 2))),
    **dict.fromkeys("党常喾嗇", ("⿱", ((0,), (1, 2)))),
    **dict.fromkeys("衮袤", ("⿻", ((0,), (1,)))),
    **dict.fromkeys("采黎觳", ("⿻", ((0,), (1,)))),
    "为": ("⿽", ((0, 1), (2,))), "蘁": ("⿱", ((0,), (1, 2))),
    "蠹": ("⿳", ((0, 1, 2, 3), (4,), (5, 6))),
    "縉": ("⿰", ((0,), (1, 2, 3, 4, 5))),
    "奭": ("⿻", ((0,), (1, 2))), "亾": ("⿺", ((1,), (0,))),
    "戌": ("⿵", ((0, 1), (2,))), "戍": ("⿵", ((0, 1), (2,))),
    "舒": ("⿰", ((0, 1), (2,))), "畿": ("⿹", ((0, 1), (2,))),
}
NAMES = {"哥": ["可", "可"], "棠": ["𫩠", "木"], "丧": ["⿻土丷", "𧘇"],
         "卅": ["十", "⿰丿丨"], "党": ["龸", "兄"], "常": ["龸", "吊"],
         "喾": ["𰃮", "告"], "嗇": ["⿻土从", "回"],
         "为": ["⿵力丶", "丶"], "蘁": ["艹", "噩"], "蠹": ["⿱⿻⿱一口冖丨", "石", "䖵"],
         "縉": ["糹", "晉"], "奭": ["大", "皕"], "戌": ["戊", "一"], "戍": ["戊", "丶"],
         "舒": ["舍", "予"], "畿": ["⿻𢆶戈", "田"]}


def leaf(idx, label):
    return ("", [sorted(idx)], label)


def layout_for(ch, groups, ids):
    """A known root or one justified by the pinned IDS. No invented spatial relations."""
    if ch in ROOTS:
        op, slots = ROOTS[ch]
        labels = NAMES.get(ch) or [groups[slot[0]][0] for slot in slots]
        return ("~" + op, [leaf([s for i in slot for s in groups[i][1]], label)
                           for slot, label in zip(slots, labels, strict=True)], ch)
    if ch == "亟":
        return ("~⿱", [leaf(range(7), "⿻了叹"), leaf([7], "一")], ch)
    op = (ids or "")[:1]
    if ARITY.get(op) != len(groups):
        return leaf([s for _, idx in groups for s in idx], ch)
    kids = [leaf(idx, label) for label, idx in groups]
    if len(kids) == 2 and ids == op + kids[1][2] + kids[0][2] and kids[0][2] != kids[1][2]:
        kids.reverse()
    if any(idx != list(range(idx[0], idx[-1] + 1)) for _, idx in groups):
        op = "~" + op
    return (op, kids, ch)


def constrain(ch, rec, mapping, ids, leaves, tree):
    n = len(rec["strokes"])
    supplied = [(label, [i for i, owner in enumerate(mapping["strokeComponents"]) if owner == k])
                for k, label in enumerate(mapping.get("components") or [])]
    groups = None
    if ch in DETAIL:
        groups = pieces(DETAIL[ch])
    elif supplied:
        # A donor can be drawn by one template and still need multiple independently coloured parts.
        if (mapping.get("tier") == "verified" or ch == "𠈌" or (len(leaves) == 1 and len(supplied) > 1)
                or any(any(set(idx) & set(sel) and not set(idx) <= set(sel) for _, sel in supplied)
                       for _, _, idx in leaves)):
            groups = supplied
    if groups is not None:
        if ch in ROOTS or not tree[0] or mapping.get("tier") == "verified" or ch in DETAIL or ch == "𠈌":
            tree = layout_for(ch, groups, ids)
        leaves = [(l, (tree[0].lstrip("~"), i), idx) for i, (l, idx) in enumerate(groups)]
    # Prefer the spatial axis over a conflicting writing-order operator.
    op, kids, name = tree
    expected = (ids or "")[:1]
    if (op.lstrip("~") in ("⿰", "⿱") and expected in ("⿰", "⿱")
            and expected != op.lstrip("~") and len(kids) == 2):
        tree = (op.replace(op[-1], expected), kids, name)
    leaves = sorted(leaves, key=lambda v: v[2][0])
    tree = spatial(ch, leaves, normalize(tree))
    check_tree(ch, tree)
    if sorted(s for _, _, idx in leaves for s in idx) != list(range(n)) or sorted(_strokes(tree)) != list(range(n)):
        raise ValueError(f"{ch}: incomplete partition")
    return leaves, tree


# Spatial children in the explorer can be composites of several coloured pieces.
# Each digit is a zero-based occurrence in drawing order. These are the cases
# where a stroke-count-only IDS walk cannot resolve the composite's children.
COMPOSITES = {
    "淵": "⿰ 氵:0 𣶒:123", "㐄": "⿻ ⿱一𠃋:01 丨:2", "㔺": "⿱ 十:0 ⿺⿻一乚十:123",
    "㝱": "⿱ 宀:0 ⿰爿夢:12", "㡀": "⿻ 巾:1 ⿱丷八:02",
    "㨲": "⿰ 扌:0 𦯕:12", "㩰": "⿰ 扌:0 𦾈:12", "㮱": "⿰ 木:0 𦭶:12",
    "㵹": "⿰ 氵:0 𡻟:12", "㸃": "⿱ ⿰&U-i068;占:01 灬:2", "䄏": "⿰ 礻:0 芺:12",
    "䉚": "⿳ 𥫗:0 罒:1 𤬦:23", "䓨": "⿱ 𫇦:01 缶:2", "䕃": "⿱ 艹:0 隂:123",
    "䜭": "⿳ ⿱⺊冖:01 一:2 谷:3", "䦇": "⿰ 镸:0 ⿱八㇉:12",
    "䪠": "⿱ ⿰𠂔欠:01 韭:2", "䪡": "⿱ ⿰𠂔次:01 韭:2", "䪢": "⿰ 𠂔:0 ⿱次韭:12",
    "儵": "⿲ 亻:0 丨:1 ⿱夂黑:23", "兎": "⿷ ⿱⿻⿱㇒口丨儿:012 丶:3",
    "夐": "⿱ ⿱⺈𦉪:01 𡕥:23", "樧": "⿰ 木:0 殺:123", "熈": "⿱ ⿰𱼧巳:012 灬:3",
    "眞": "⿳ 匕:0 ⿺𠃊目:12 八:3", "舃": "⿱ 臼:0 ⿹⿺㇉一灬:123",
    "𠃓": "⿹ 𠄎:0 ⿰丿丿:12", "𠩺": "⿱ ⿰未攵:01 厂:2", "𡭴": "⿱ 𡭔:0 ⿱日小:12",
    "𢀖": "⿱ ⿰㇇丶:01 工:2", "𣎆": "⿱ 吂:0 䏎:12", "𦥯": "⿱ ⿴𦥑爻:01 冖:2",
    "𪇜": "⿰ 𦵯:01 鳥:2", "𫮜": "⿱ 𪺽:01 土:2",
    **{c: f"⿱ 𫇦:01 {v}:2" for c, v in zip("𰌀𰘓𰥞𰦷", "女林目石", strict=True)},
    "州": "⿻ 川:1 ⿲丿丶丶:023", "龺": "⿳ 十:0 日:1 十:2", "斉": "⿱ 文:0 ⿰丿⿱二丨:1",
    "楱": "⿰ 木:0 奏:1", "毄": "⿰ 軎:0 殳:1", "舯": "⿰ 舟:0 中:1",
    "竜": "⿱ 立:0 电:1", "及": "⿻ 丿:0 又:1", "豖": "⿻ 豕:0 丶:1", "翅": "⿺ 支:0 羽:1",
    "䜌": "⿲ 糹:1 言:0 糹:2", "戊": "⿰ 丿:1 戈:0",
}

# Sub-stroke shapes of atomic radicals. The input notation follows writing
# order, which can be different from left-to-right order even inside a radical.
SPATIAL = {
    "卩": "⿰ 丨:2 𠃌:1", "阝": "⿰ 丨:2 ㇌:1", "尸": "⿰ 丿:3 ⿱𠃍一:1-2",
    "疒": "⿰ 冫:4-5 广:1-3", "水": "⿲ ㇇:2 亅:1 ⿱丿㇏:3-4",
    "万": "⿸ 丆:1,3 𠃌:2", "镸": "⿱ ⿰丨三:1-4 𠫔:5-7",
    "非": "⿰ ⿰三丨:1-4 ⿰丨三:5-8", "艮": "⿸ ⿰𠄌𫜹:1-4 ⿺丿㇏:5-6",
    "齊": "⿱ ⿱亠⿲刀丫𱍸:1-10 ⿲丿二丨:11-14", "止": "⿱ ⿰丨⺊:1-3 一:4",
    "叚": "⿰ &U-i005;:1-5 ⿱&U-i050;又:6-9", "丱": "⿰ 𠂈:1-2 ⿰丨𠃎:3-5",
    "侌": "⿱ 今:1-4 云:5-8",
}


def spatial(ch, leaves, tree):
    if ch in COMPOSITES:
        op, *spec = COMPOSITES[ch].split()
        kids = []
        for token in spec:
            label, seq = token.split(":")
            kids.append(leaf([s for i in seq for s in leaves[int(i)][2]], label))
        tree = ("~" + op, kids, ch)
    elif ch in SPATIAL:
        op, spec = SPATIAL[ch].split(" ", 1)
        tree = ("~" + op, [leaf(ix, label) for label, ix in pieces(spec)], ch)
    elif ch in ("成", "戚"):
        # The enclosing 戊 has 丿 on the left and 戈 on the right.
        op, kids, name = tree
        frame, inner = kids
        frame = ("~⿰", sorted(frame[1], key=lambda k: k[2] != "丿"), "戊")
        tree = ("~" + op.lstrip("~"), [frame, inner], name)
    return tree


def normalize(tree):
    # A named compound without a spatial operator (乜 inside 也) is one
    # opaque leaf. It must not be encoded as an operator with an empty name.
    op, kids, name = tree
    if not op:
        return leaf(_strokes(tree), name)
    return (op, [normalize(k) for k in kids], name)


def check_tree(ch, tree):
    op, kids, _ = tree
    if op:
        if ARITY.get(op.lstrip("~")) != len(kids):
            raise ValueError(f"{ch}: invalid layout arity for {op}")
        for child in kids:
            check_tree(ch, child)
    elif len(kids) != 1 or not kids[0]:
        raise ValueError(f"{ch}: empty layout leaf")
