import json
import tempfile
import unittest
from pathlib import Path

from tools import build_site, watch
from tools.common import Fetched, FetchError

SOURCES = [{"id": "a", "country": "DE", "url": "https://a.example/"},
           {"id": "b", "country": "AT", "url": "https://b.example/"}]


class Unreachable(unittest.TestCase):
    def run_with(self, answers):
        calls = []

        def fetch(url):
            calls.append(url)
            answer = answers[url].pop(0)
            if isinstance(answer, Exception):
                raise answer
            return Fetched(**{**{f: None for f in Fetched.__dataclass_fields__}, "text": answer, "status": 200,
                              "raw_bytes": 1, "content_type": "text/html"})

        folder = Path(tempfile.mkdtemp())
        return calls, watch.run(SOURCES, folder, fetch=fetch), folder

    def test_second_pass_after_the_others(self):
        calls, summary, folder = self.run_with({"https://a.example/": [FetchError("URLError: timed out"), "x" * 900],
                                                "https://b.example/": ["y" * 900]})
        self.assertEqual(calls, ["https://a.example/", "https://b.example/", "https://a.example/"])
        self.assertEqual((summary["ok"], summary["errors"]), (2, []))
        self.assertEqual(build_site.failing_since(folder / "index.json"), {})

    def test_gives_up_after_the_second_pass(self):
        down = [FetchError("URLError: timed out"), FetchError("URLError: timed out")]
        calls, summary, folder = self.run_with({"https://a.example/": down, "https://b.example/": ["y" * 900]})
        self.assertEqual((len(calls), summary["ok"], summary["errors"]), (3, 1, ["a"]))
        self.assertEqual(json.loads((folder / "index.json").read_text())["a"]["consecutive_failures"], 1)
        self.assertEqual(list(build_site.failing_since(folder / "index.json")), ["a"])

    def test_http_answer_is_final(self):
        calls, summary, _ = self.run_with({"https://a.example/": [FetchError("HTTP 404")],
                                           "https://b.example/": ["y" * 900]})
        self.assertEqual((len(calls), summary["errors"]), (2, ["a"]))

    def test_reordered_list_is_no_change(self):
        self.assertEqual(watch.in_any_order("b\n  a\n\n"), watch.in_any_order("a\nb\n"))
        self.assertNotEqual(watch.in_any_order("a\nb\n"), watch.in_any_order("a\nb\nc\n"))


if __name__ == "__main__":
    unittest.main()
