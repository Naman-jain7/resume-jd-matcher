import unittest
from src.pipeline.metadata import describe


class MetadataTests(unittest.TestCase):
    def test_annotations(self):
        lines = ["Summary", "5+ years of professional experience in Python",
                 "Education", "B.Tech in Computer Science", "Skills", "Python"]
        resume, rows = describe(1, lines)
        self.assertEqual(resume, describe(1, lines)[0])
        self.assertNotEqual(resume, describe(2, lines)[0])
        self.assertEqual(rows[1]["experience_mentions"], [
            {"years": 5, "plus": True, "quote": "5+ years of professional experience"}])
        self.assertEqual(rows[3]["education_text"], lines[3])
        self.assertEqual(rows[5]["section"], "skills")
        self.assertNotIn("education_text", rows[5])

    def test_no_inferred_totals(self):
        _, rows = describe(2, ["2019–2024", "Built systems for 3 years", "Python"])
        self.assertTrue(all("experience_mentions" not in row for row in rows))
