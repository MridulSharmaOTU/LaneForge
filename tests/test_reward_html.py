"""Offline reward exports must preserve verified per-seat accounting."""

from base64 import b64decode
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from game.review_data import load_review
from game.reward_html import EXAMPLES, build, main
from game.rewards import DEFAULTS, review_units


def payload(page):
    marker = '<script type="application/octet-stream" id="data">'
    encoded = page.split(marker, 1)[1].split("</script>", 1)[0]
    return json.loads(gzip.decompress(b64decode(encoded, validate=True)))


class RewardHTMLTests(unittest.TestCase):
    def test_setup_and_excess_shortcuts_point_to_affected_decisions(self):
        learning = EXAMPLES.parents[1] / "learning"
        paths = [learning / "hold-v2/examples/kaisa-vs-annie.jsonl",
                 learning / "economy/replays/kaisa-vs-sett.jsonl",
                 EXAMPLES / "masteryi-vs-kaisa.jsonl"]
        loss, conquer, hold = payload(build(paths))["games"]
        setup = loss["setups"][0]
        self.assertEqual((setup["seat"], setup["cost"], setup["index"], setup["excess"]),
                         (1, 3., 134, [128]))
        self.assertEqual(loss["frames"][128]["units"][1]["overcommit"], -1)
        self.assertEqual(conquer["setups"][0]["result"], "Double conquest")
        self.assertTrue(hold["setups"][0]["threat"])
        self.assertEqual(hold["setups"][0]["result"], "Two holds")
        self.assertEqual(hold["setups"][0]["excess"], [])

    def test_verified_units_stay_aligned_with_every_choice(self):
        paths = [EXAMPLES / name for name in ("masteryi-vs-missfortune.jsonl", "annie-vs-kaisa.jsonl")]
        html = build(paths)
        self.assertNotRegex(html, r'<(?:script|link|img)\s[^>]*(?:src|href)=')
        self.assertNotIn("/*JS*/", html)
        data = payload(html)
        self.assertEqual(data["weights"], DEFAULTS)
        climb, arena = data["games"]
        self.assertEqual(climb["goal"], 10)
        self.assertEqual(climb["tiers"]["7"], "point_5")
        self.assertEqual(climb["tiers"]["8"], "point_6")
        self.assertNotIn("1", arena["tiers"])
        self.assertEqual(arena["tiers"]["2"], "point_1")
        for game, path in zip(data["games"], paths, strict=True):
            original = load_review(path)
            self.assertEqual(game["id"], original["id"])
            self.assertEqual(game["winner"], original["winner"])
            frames = original["frames"]
            for frame, source, units in zip(game["frames"], frames, review_units(frames), strict=True):
                self.assertEqual(tuple(frame["units"]), units)
                self.assertEqual(frame["actor"], source["actor"])
                self.assertEqual(frame["turn"], source["turn"])
                self.assertNotIn("legal", frame)
                for player in frame["state"]["players"]:
                    self.assertNotIn("deck", player)
                    self.assertNotIn("hand", player)

    def test_partial_config_and_truncation(self):
        header, first, *_ = map(json.loads, (EXAMPLES / "sett-vs-yasuo.jsonl").read_text().splitlines())
        header["max_steps"] = 1
        result = dict(winner=None, truncated=True, terminated=False)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            game = root / "tiny.jsonl"
            game.write_text("\n".join(map(json.dumps, (header, first, result))))
            config = root / "config.json"
            config.write_text('{"power": 3.25}')
            file = root / "rewards.html"
            main(["--replays", str(root), "--out", str(file), "--config", str(config)])
            data = payload(file.read_text())
            self.assertEqual(data["weights"], {**DEFAULTS, "power": 3.25})
            self.assertTrue(data["games"][0]["truncated"])
            self.assertEqual(len(data["games"][0]["frames"]), 2)
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                build([game, game])
            first["index"] = 999
            game.write_text("\n".join(map(json.dumps, (header, first, result))))
            with self.assertRaisesRegex(ValueError, "legal index"):
                build([game])

    def test_invalid_inputs(self):
        with self.assertRaisesRegex(ValueError, "No JSONL"):
            build([])
        for bad in ({"win": 0}, {"power": -1}, {"unknown": 1}, {"might": float("nan")}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                build([], config=bad)
