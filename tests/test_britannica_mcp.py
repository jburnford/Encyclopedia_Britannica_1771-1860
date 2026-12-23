"""Runs against the real index:
BRITANNICA_DB=corpus.sqlite python3 -m unittest tests.test_britannica_mcp"""
import os, unittest
from britannica_mcp.store import DB, Store


@unittest.skipUnless(os.path.exists(DB), "no index: set BRITANNICA_DB")
class Corpus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Store()

    def test_missing_editions_are_refused(self):
        for e in ("9", "9th", "10"):
            with self.assertRaisesRegex(ValueError, "not in the corpus yet"):
                self.s.search("wool", editions=e)

    def test_edition_names_not_shelfmarks(self):
        a = self.s.browse("4", 20, "tanning", 8)
        self.assertEqual(a["edition"], "4th ed. (1810)")
        self.assertTrue(any(x["id"].startswith("EB.9/") and x["headword"] == "TANNING" for x in a["articles"]))

    def test_compound_name(self):
        h = self.s.topic_history("New Brunswick")
        self.assertTrue(h["articles"])
        self.assertTrue(all("BRUNSWICK" in x["headword"].upper() for x in h["articles"]))

    def test_pointer_to_11th(self):
        self.assertEqual(self.s.topic_history("Tanning")["in_11th_edition"]["covered_inside"][0]["headword"], "LEATHER")

    def test_whole_text_is_kept(self):
        for i in ("EB.15/193819045/400", "ED11/ed11v16/580", "EB.10/191678897/1908"):
            a = self.s.art(i); t, at = "", 0
            while at is not None:
                r = self.s.read(i, at, 40000); self.assertEqual(r["start"], at); t += r["text"]; at = r.get("next_start")
            self.assertEqual(len(t), a["chars"])

    def test_find_shows_the_phrase(self):
        r = self.s.read("ED11/ed11v16/580", find="chrome tanning", max_chars=700)
        self.assertIn("chrome tanning", r["text"].lower())

    def test_count_agrees_with_text(self):
        n = self.s.count("chrome", "11", "LEATHER")["counts"][0]["occurrences"]
        import re
        t = "".join(self.s.text(self.s.art(a["id"])) for a in self.s.topic_history("LEATHER")["articles"] if a["edition"].startswith("11"))
        self.assertEqual(n, len(re.findall(r"\bchrome\b", t, re.I)))

    def test_plain_question_and_bad_syntax(self):
        for q in ("what is D'Alembert's principle?", '"unclosed', "wool AND", "cotton (india"):
            self.assertIn("results", self.s.search(q))
        with self.assertRaises(ValueError):
            self.s.search("???")

    def test_compare(self):
        same = self.s.compare("ED11/ed11v16/580", "ED11/ed11v16/580")
        self.assertEqual(same["newer_text_pct"]["word_for_word_from_older"] > 99, True)
        self.assertEqual(same["older_text_dropped_pct"] < 1, True)


if __name__ == "__main__":
    unittest.main()
