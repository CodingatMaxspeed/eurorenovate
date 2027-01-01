import unittest

from tools.scope import MAX_ENTRIES, problems

ENTRY = "data/entries/2027/2027-01-01-de-example.yaml"


class ScopeTest(unittest.TestCase):
    def test_normal_review_passes(self):
        changes = [("A", ENTRY), ("M", "data/snapshots/reviewed/eu-nbrp.txt"), ("M", "JOURNAL.md")]
        self.assertEqual(problems(changes, 0), [])

    def test_published_entry_is_protected(self):
        self.assertTrue(problems([("M", ENTRY)], 0))
        self.assertTrue(problems([("D", ENTRY)], 0))

    def test_rules_code_and_raw_snapshots_are_protected(self):
        for path in ("tools/gates.py", "data/domains.yaml", "data/sources.yaml", "data/site.yaml",
                     "docs/RUNBOOK.md", ".github/workflows/checks.yml", "data/snapshots/eu-nbrp.txt"):
            self.assertTrue(problems([("M", path)], 0), path)

    def test_journal_is_append_only(self):
        self.assertTrue(problems([("M", "JOURNAL.md")], 1))

    def test_too_many_entries(self):
        many = [("A", f"data/entries/2027/2027-01-01-de-n{i}.yaml") for i in range(MAX_ENTRIES + 1)]
        self.assertTrue(problems(many, 0))


if __name__ == "__main__":
    unittest.main()
