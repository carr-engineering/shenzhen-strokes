import datetime
import unittest

from version import following


class Following(unittest.TestCase):
    def check(self, tags, day, want):
        self.assertEqual(following(tags, datetime.date(*day)), want)

    def test_first(self):
        self.check([], (2026, 12, 23), ("2026.1223.1", ""))

    def test_same_day_counts_as_numbers(self):
        self.check([f"v2026.1223.{n}" for n in range(1, 11)], (2026, 12, 23), ("2026.1223.11", "v2026.1223.10"))

    def test_new_year_is_newer(self):
        self.check(["v2026.1231.2", "stroke-source-d6db1e36", "v1.0"], (2027, 1, 5), ("2027.105.1", "v2026.1231.2"))

    def test_october_after_january(self):
        self.check(["v2027.1005.1", "v2027.105.3"], (2027, 10, 5), ("2027.1005.2", "v2027.1005.1"))


if __name__ == "__main__":
    unittest.main()
