"""Test the standalone package and its boundary with offline trace data."""

import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from game.review_html import DEMO, build


def payload(html):
    marker = '<script type="application/json" id="replays">'
    return json.loads(html.split(marker, 1)[1].split("</script>", 1)[0])


class ReviewHTMLTests(unittest.TestCase):
    def test_three_bundled_games_and_landmarks(self):
        html = build(start=91)
        data = payload(html)
        self.assertEqual(data["start"], 91)
        self.assertFalse(re.search(r'<(?:script|link|img)\s[^>]*(?:src|href)=', html))
        self.assertNotIn("/*JS*/", html)
        self.assertEqual([g["seed"] for g in data["games"]], [1698, 1001, 1288])
        self.assertEqual(sum(len(g["frames"]) - 1 for g in data["games"]), 539)
        for game in data["games"]:
            self.assertEqual(len(game["landmarks"]), 3)
            self.assertFalse(game["warnings"])
            for frame in game["frames"]:
                for unit in frame["state"]["units"]:
                    self.assertIn(unit["name"], data["cards"])
        play = data["games"][0]["frames"][91]
        self.assertEqual([x["name"] for x in play["state"]["chain"]], ["Dune Drake", "Discipline"])
        self.assertEqual(play["action"], play["legal"][play["index"]])

    def test_no_stale_highlights_on_custom_trace(self):
        # A valid prefix that ends under a different step limit has a distinct ID.
        header, first, *_ = map(json.loads, DEMO[0].read_text().splitlines())
        header["max_steps"] = 1
        result = dict(winner=None, truncated=True, terminated=False)
        with TemporaryDirectory() as work:
            path = Path(work) / "small.jsonl"
            path.write_text("\n".join(map(json.dumps, (header, first, result))))
            data = payload(build([path]))
            self.assertEqual(data["start"], 0)
            self.assertEqual(data["games"][0]["landmarks"], {})
            with self.assertRaises(ValueError):
                build([path], start=2)
            with self.assertRaises(ValueError):
                build([path, path])
