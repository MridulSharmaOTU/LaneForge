"""Check overnight publication, including recovery after an interrupted swap."""

from importlib.util import find_spec
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tests.test_review_html import payload as review_data
from tests.test_reward_html import payload as reward_data

if find_spec("numpy"):
    from game import morning
    from game.deep import DeepPolicy


@unittest.skipUnless(find_spec("numpy"), "Requires the learning dependencies")
class MorningTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)
        self.current = self.out / "morning"
        self.previous = self.out / "morning.previous"
        self.model = DeepPolicy(6)
        # Use one actual matchup to test the assertion paths quickly.
        pairs = patch.object(morning.learn, "PAIRS", (("annie", "kaisa"),))
        pairs.start()
        self.addCleanup(pairs.stop)

    def publish(self):
        return morning.publish(self.out, self.model, 1400000000, {"energy": 1.35}, 84)

    def test_verified_publication_matches_both_viewers_and_preserves_prior_files(self):
        self.current.mkdir()
        (self.current / "notes").write_text("review")
        (self.out / "policy.npz").write_bytes(b"training state")
        summary = self.publish()
        self.assertEqual((self.previous / "notes").read_text(), "review")
        self.assertEqual((self.out / "policy.npz").read_bytes(), b"training state")
        manifest = json.loads((self.current / "manifest.json").read_text(encoding="utf-8"))
        for key, value in summary.items():
            self.assertEqual(manifest[key], value)
        self.assertEqual(summary["round"], 84)
        self.assertEqual(summary["games"], 1)
        self.assertFalse(summary["unfiltered"])
        item, = manifest["replays"]
        self.assertTrue((self.current / "replays" / item["file"]).is_file())
        game, = review_data((self.current / "review.html").read_text(encoding="utf-8"))["games"]
        tuner = reward_data((self.current / "rewards.html").read_text(encoding="utf-8"))
        self.assertEqual(game["id"], item["id"])
        self.assertEqual(tuner["games"][0]["id"], item["id"])
        self.assertEqual(tuner["weights"]["energy"], 1.35)
        self.assertEqual(item["decisions"], len(game["frames"]) - 1)
        self.assertEqual(summary["warnings"], len(game["warnings"]))
        for key, value in DeepPolicy.load(self.current / "policy.npz").params.items():
            self.assertTrue((value == self.model.params[key]).all())

    def test_active_selection_failure_falls_back_and_reports_flags(self):
        failure = RuntimeError("No complete, active example for ... after 100 games")
        with patch.object(morning.learn, "record", side_effect=failure), \
                patch.object(morning, "audit_frames", return_value={45: ["check"]}):
            summary = self.publish()
        self.assertTrue(summary["unfiltered"])
        self.assertEqual(summary["warnings"], 1)
        self.assertTrue((self.current / "review.html").is_file())

    def test_recovery_precedes_generation_and_unrelated_errors_propagate(self):
        self.previous.mkdir()
        (self.previous / "notes").write_text("earlier")
        with patch.object(morning.learn, "record", side_effect=RuntimeError("simulator failure")):
            with self.assertRaisesRegex(RuntimeError, "simulator failure"):
                self.publish()
        self.assertEqual((self.current / "notes").read_text(), "earlier")
        self.assertEqual(list(self.out.iterdir()), [self.current])

    def test_windows_rename_failure_restores_old_review(self):
        self.current.mkdir()
        (self.current / "notes").write_text("earlier")
        rename = Path.rename

        def fail_at_publish(source, target):
            if target == self.current and source != self.previous:
                raise PermissionError("destination locked")
            return rename(source, target)

        with patch.object(Path, "rename", fail_at_publish):
            with self.assertRaises(PermissionError):
                self.publish()
        self.assertEqual((self.current / "notes").read_text(), "earlier")
        self.assertEqual(list(self.out.iterdir()), [self.current])
