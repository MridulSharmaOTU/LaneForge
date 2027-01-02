"""Checkpoint selection, common-position scoring and diagnostics with a portable export."""

from contextlib import chdir, redirect_stdout
from importlib.util import find_spec
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from game.search_archive import read_export, source_archive
from game.search_metrics import paired

if find_spec("numpy"):
    from game import phase3
    from game.phase2 import PILOT
    from game.match_review import verify


class ExportTests(unittest.TestCase):
    def test_skip_unexpected_paths_and_fail_closed(self):
        with TemporaryDirectory() as directory:
            archive = Path(directory)/"training.zip"
            for name in ["../policy.npz", "private/../policy.npz", "/status.json", "junk.txt", "status.json"]:
                with ZipFile(archive, "w") as z:
                    z.writestr(name, b"")
                with self.assertRaises(ValueError), read_export(archive):
                    self.fail("Unsupported export loaded")

    def test_interval_uses_independent_pairs(self):
        def row(a,b):
            return dict(decks=("annie","kaisa"),results=[dict(seat=0,win=a),dict(seat=1,win=b)])
        stats = paired([row(True, True), row(False, False)]*15)
        self.assertAlmostEqual(stats["approx_95"][1], .5+.98/(29**.5))
        self.assertEqual(stats["by_candidate_deck"]["annie"], dict(matches=30, wins=15))
        self.assertNotIn("approx_95",paired([row(True, False)]*100))


@unittest.skipUnless(find_spec("numpy"), "Phase 2 checkpoints")
class CommandTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="Lane Forge ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.archive = self.root/"TrainingMetrics.zip"
        with ZipFile(self.archive, "w") as z:
            z.write(PILOT,"policy.npz")
            z.write(PILOT,"best.npz")
            for name in ("progress.jsonl","status.json"):
                z.write(PILOT.parent/name,name)

    def test_export_fallback_and_explicit_precedence(self):
        with chdir(self.root), redirect_stdout(StringIO()) as log:
            self.assertEqual(source_archive(phase3.parse([])),Path("TrainingMetrics.zip"))
            self.assertIsNone(source_archive(phase3.parse(["--pilot"])))
            self.assertIsNone(source_archive(phase3.parse(["--run","elsewhere"])))
            self.assertEqual(phase3.parse([]).simulations,128)
            phase3.main(["--status"])
            self.assertIn("360 completed matches",log.getvalue())
            (self.root/"runs/phase2").mkdir(parents=True)
            (self.root/"runs/phase2/policy.npz").touch()
            self.assertIsNone(source_archive(phase3.parse([])))
            self.assertEqual(source_archive(phase3.parse(["--archive","x.zip"])),Path("x.zip"))
        with read_export(self.archive) as folder:
            self.assertEqual((folder/"policy.npz").read_bytes(),PILOT.read_bytes())
        self.assertFalse(folder.exists())

    def test_shared_positions_and_report_from_read_only_archive(self):
        original = self.archive.read_bytes()
        out = self.root/"out"
        args = ["--archive",str(self.archive),"--out",str(out)]
        with redirect_stdout(StringIO()):
            phase3.main([*args,"--against-best","--matches","1","--compare-values"])
            path = out/"checkpoints.json"
            scores = json.loads(path.read_text())["totals"]
            self.assertEqual(scores["rate"],.5)
            self.assertGreater(scores["decisions"],10)
            self.assertEqual(scores["brier"]["candidate"],scores["brier"]["opponent"])
            self.assertEqual(scores["brier"]["reference"]["game"],.25)
            phase3.main([*args,"--report","--comparison",str(path)])
            self.assertIn("Same-position evaluation",(out/"training-report.html").read_text(encoding="utf-8"))
        self.assertEqual(original,self.archive.read_bytes())

    def test_multi_seed_comparison_and_annotation_whitelist(self):
        with redirect_stdout(StringIO()):
            phase3.main(["--pilot","--analyze","examples/phase3/openings.jsonl","--decision","3",
                         "--simulations","7","--steps","2","--repeats","3","--out",str(self.root)])
        result = json.loads((self.root/"analysis.json").read_text())
        page = (self.root/"analysis.html").read_text(encoding="utf-8")
        self.assertIn("Annie vs Kai’Sa",page)
        self.assertIn("Seed 19",page)
        self.assertEqual([r["seed"] for r in result["trees"]],[17,18,19])
        self.assertEqual(result["search"]["simulations"],27)
        self.assertEqual(result["sensitivity"]["leader"],result["index"])
        self.assertTrue(all(r["visits"]==9 for r in result["search"]["actions"]))
        with (PILOT.parent/"matches.jsonl").open() as traces:
            trace = json.loads(next(traces))
        trace["analysis"] = dict(round=12,trained_matches=360,search_mode="tree",simulations=8,turns=3)
        self.assertEqual(verify(trace)[0]["match"]["analysis"],trace["analysis"])
        trace["analysis"]["hidden"] = "forbidden"
        with self.assertRaises(ValueError):
            verify(trace)
