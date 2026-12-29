"""Test the standalone package and its boundary with offline trace data."""

from base64 import b64decode
import gzip
from itertools import permutations
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from game.decks import DECK_ALIASES, load_deck
from game.review_html import DEMO, build


def payload(html):
    marker = '<script type="application/octet-stream" id="replays">'
    raw = html.split(marker, 1)[1].split("</script>", 1)[0]
    return json.loads(gzip.decompress(b64decode(raw, validate=True)))


class ReviewHTMLTests(unittest.TestCase):
    def test_all_ordered_matchups_and_landmarks(self):
        html = build()
        data = payload(html)
        self.assertEqual(data["start"], 0)
        self.assertFalse(re.search(r'<(?:script|link|img)\s[^>]*(?:src|href)=', html))
        self.assertNotIn("/*JS*/", html)
        self.assertEqual(len(data["games"]), 30)
        self.assertEqual([tuple(g["decks"]) for g in data["games"]],
                         list(permutations(DECK_ALIASES, 2)))
        self.assertEqual(len(set(g["id"] for g in data["games"])), 30)
        for game in data["games"]:
            with self.subTest(decks=game["decks"]):
                frames = game["frames"]
                self.assertTrue(game["landmarks"])
                self.assertFalse(game["warnings"])
                self.assertIn(game["winner"], (0, 1))
                self.assertFalse(game["truncated"])
                self.assertEqual(frames[0]["state"]["turn_player"], 0)
                self.assertEqual(next(f for f in frames if f["turn"])["state"]["turn_player"], 0)
                decks = [load_deck(alias) for alias in game["decks"]]
                for seat, deck in enumerate(decks):
                    self.assertEqual(frames[0]["state"]["players"][seat]["legend"], deck.legend)
                    self.assertEqual(frames[0]["state"]["players"][seat]["champion"], deck.champion)
                for n in game["landmarks"]:
                    frame = frames[int(n)]
                    self.assertEqual(frame["action"], frame["legal"][frame["index"]])
                for frame in frames:
                    self.assertEqual([f["name"] for f in frame["state"]["fields"]],
                                     [deck.battlefields[0] for deck in decks])
                    for unit in frame["state"]["units"]:
                        self.assertIn(unit["name"], data["cards"])

    def test_no_stale_highlights_on_custom_trace(self):
        # A valid prefix under a different step limit must have its own moments.
        header, first, *_ = map(json.loads, DEMO[0].read_text().splitlines())
        header["max_steps"] = 1
        result = dict(winner=None, truncated=True, terminated=False)
        with TemporaryDirectory() as work:
            path = Path(work) / "small.jsonl"
            path.write_text("\n".join(map(json.dumps, (header, first, result))))
            data = payload(build([path], start=1))
            self.assertEqual(data["start"], 1)
            self.assertEqual(data["games"][0]["landmarks"], {})
            with self.assertRaises(ValueError):
                build([path], start=2)
            with self.assertRaises(ValueError):
                build([path, path])
