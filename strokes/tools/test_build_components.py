import unittest

import build_components as bc


class ComponentLayerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layer, _ = bc.build()
        cls.chars = cls.layer["characters"]
        cls.corpus, _ = bc.load_corpus()

    def test_committed_layer_is_up_to_date(self):
        self.assertEqual(bc.OUTPUT.read_bytes(), bc.serialize(self.layer), "run strokes/tools/build_components.py")

    def test_every_character_is_covered_and_every_stroke_mapped(self):
        self.assertEqual(set(self.corpus), set(self.chars))
        for char, record in self.chars.items():
            count = len(self.corpus[char]["strokes"])
            self.assertEqual(count, len(record["strokeComponents"]), char)
            self.assertEqual(set(range(len(record["components"]))), set(record["strokeComponents"]), char)
            self.assertTrue(all(0 <= i < count for i in record["radStrokes"]), char)
            self.assertIn(record["tier"], ("reviewed", "verified", "proposed", "animcjk", "fallback", "whole"))
            self.assertLessEqual(len(record["components"]), 6, f"{char}: more pieces than palette colours")

    def test_indexing_and_first_stroke_order(self):
        for char, r in self.chars.items():
            self.assertEqual(1, len({r["strokeComponents"][s] for s in r["radStrokes"]}), char)
            self.assertEqual(list(range(len(r["components"]))), list(dict.fromkeys(r["strokeComponents"])), char)

    def test_drawing_order_exceptions(self):
        for char, (label, ids) in {
            "乘": ("禾", [1, 2, 3, 9, 10]), "亾": ("人", [1, 2]), "啟": ("攵", [5, 6, 7, 8]),
            "夾": ("大", [1, 2, 3]), "衙": ("行", [1, 2, 3, 4, 5, 6]), "忒": ("心", [2, 3, 4, 5]),
            "臧": ("臣", [6, 7, 8, 9, 10, 11]), "衮": ("公", [3, 4, 5, 6]), "袤": ("矛", [3, 4, 5, 6, 7]),
            "觳": ("角", [7, 8, 9, 10, 11, 12, 13]), "奭": ("大", [1, 14, 15]),
            "戌": ("一", [3]), "戍": ("丶", [3]), "翰": ("羽", [9, 10, 11, 13, 14, 16]),
            "巿": ("巾", [2, 3, 4]), "哥": ("口", [2, 3, 4]), "嗇": ("口", [10, 11, 12]),
            "螞": ("虫", [1, 2, 3, 4, 5, 13]),
        }.items():
            r = self.chars[char]
            k = r["components"].index(label)
            self.assertEqual(ids, [i for i, x in enumerate(r["strokeComponents"], 1) if x == k], char)
            if char not in "乘戌戍衮袤":
                self.assertEqual(ids, [i + 1 for i in r["radStrokes"]], char)
        for char in "辦辩辫":
            self.assertEqual(["辛", "辛"], self.chars[char]["components"][::2], char)

    def test_radicals_are_never_split(self):
        for char in "干十口木日月人心水火土女子":
            self.assertEqual([char], self.chars[char]["components"], char)

    def test_known_characters(self):
        expected = {"林": ["木", "木"], "有": ["𠂇", "月"], "后": ["𠂋", "口"], "丢": ["丿", "去"],
                    "姐": ["女", "且"], "複": ["衤", "复"], "語": ["言", "吾"], "语": ["讠", "吾"],
                    "森": ["木", "林"], "学": ["𰃮", "子"]}
        for char, components in expected.items():
            self.assertEqual(components, self.chars[char]["components"], char)


if __name__ == "__main__":
    unittest.main()
