import unittest
from acjk import parse, total, strokes, radical_units, radical_strokes

# README examples and known stroke counts.
CASES = {
    "村⿰木.4寸3": 7,
    "可⿹丁:1口.3丁:1": 5,
    "眔⿱⺫.5⿻丨1⿱八:a1八:b1八:a1八:b1": 10,
    "臼.⿱𠀉:3彐:2𠀉::彐:1": 6,
    "舎⿱𠆢2舌~𠮷.6": 8,
    "四⿴囗.:2儿2囗.:1": 5,
    "命⿱亼3叩⿰口.3卩2": 8,
    "年⿻午⿰丿1干.:1⿱一1丨1干.:2": 6,
    "世⿻廿:一.1廿:3𠃊1": 5,
    "也⿻乜:𠃌1丨1乜:乚.1": 3,
    "干.⿱一1十2": 3,
    "举⿱兴⿳𭕄⿲丶.1丶1丶1一1八2⿻一1十2": 9,
}


class AcjkTest(unittest.TestCase):
    def test_totals(self):
        for s, n in CASES.items():
            with self.subTest(s=s):
                self.assertEqual(total(parse(s)), n)

    def test_split_parts_share_identity(self):
        chains = strokes(parse("可⿹丁:1口.3丁:1"))
        first, last = chains[0][-1], chains[-1][-1]
        self.assertEqual(first.identity(), last.identity())
        self.assertTrue(chains[1][-1].radical)

    def test_split_continuation_attaches_where_opened(self):
        chains = strokes(parse("年⿻午⿰丿1干.:1⿱一1丨1干.:2"))
        self.assertEqual([n.label for n in chains[4]], ["干"])
        self.assertEqual([n.label for n in chains[2]], [None, "一"])

    def test_root_radical(self):
        self.assertTrue(parse("干.⿱一1十2").radical)

    def test_similar_mark(self):
        n = parse("舎⿱𠆢2舌~𠮷.6").children[1]
        self.assertEqual((n.alt, n.label, n.radical), ("舌", "𠮷", True))


RADICALS = set("干十口木月女子丿土厶一人亻讠言心")
ONE_STROKE = lambda label: label in set("一丨丶丿乙亅乚乛𠃌") or ("\u31c0" <= label <= "\u31ef")


def cut(acjk):
    return [(label, idx) for label, idx in radical_units(parse(acjk), RADICALS, ONE_STROKE)]


class RadicalUnitsTest(unittest.TestCase):
    def test_a_radical_is_one_piece(self):
        self.assertEqual(cut("干.⿱一1十2"), [("干", [0, 1, 2])])
        self.assertEqual(cut("木.⿻十2人2"), [("木", [0, 1, 2, 3])])

    def test_radical_isolated_other_components_whole(self):
        self.assertEqual(cut("村⿰木.4寸3"), [("木", [0, 1, 2, 3]), ("寸", [4, 5, 6])])
        self.assertEqual(cut("命⿱亼3叩⿰口.3卩2"), [("亼", [0, 1, 2]), ("口", [3, 4, 5]), ("卩", [6, 7])])

    def test_single_stroke_radical_stays_inside_its_component(self):
        self.assertEqual(cut("丢⿱丿1去⿱土⿱十2一.1厶2"), [("丿", [0]), ("去", [1, 2, 3, 4, 5])])

    def test_split_radical_keeps_all_its_strokes(self):
        self.assertEqual(cut("可⿹丁:1口.3丁:1"), [("丁", [0, 4]), ("口", [1, 2, 3])])

    def test_loose_strokes_beside_the_radical_are_one_piece(self):
        self.assertEqual(cut("今⿱亽⿱𠆢.2丶1㇇1"), [("𠆢", [0, 1]), ("亽", [2]), ("㇇", [3])])

    def test_piece_without_a_character_is_labelled_by_its_shape(self):
        self.assertEqual(cut("年⿻午⿰丿1干.:1⿱一1丨1干.:2"), [("午", [0]), ("干", [1, 4, 5]), ("⿱一丨", [2, 3])])

    def test_radical_strokes(self):
        self.assertEqual(radical_strokes(parse("干.⿱一1十2")), [0, 1, 2])
        self.assertEqual(radical_strokes(parse("可⿹丁:1口.3丁:1")), [1, 2, 3])


if __name__ == "__main__":
    unittest.main()
