"""Frozen checkpoints, balanced replay analysis and paired attribution."""

from contextlib import redirect_stdout
from importlib.util import find_spec
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

if find_spec("numpy"):
    from game import phase3
    from game.match_review import verify
    from game.phase2 import PILOT, _read
    from game.search_play import play
    from game.ismcts import Budget

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(find_spec("numpy"), "Phase 2 inference")
class CommandTests(unittest.TestCase):
    def test_default_uses_local_run_and_refuses_silent_fallback(self):
        args = phase3.parse([])
        self.assertFalse(args.pilot)
        self.assertEqual(phase3._pairs(args), [("sett","yasuo"),("yasuo","sett")])
        self.assertEqual(len(set(phase3._pairs(phase3.parse(["--matches","30"])))),30)
        with TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,"No Phase 2 checkpoint"):
                phase3.main(["--run",d])
            self.assertFalse(list(Path(d).iterdir()))

    def test_analyze_prefix_read_only_with_matched_visits(self):
        src = ROOT/"examples/phase3/openings.jsonl"
        original, original_weights = src.read_bytes(), PILOT.read_bytes()
        with TemporaryDirectory() as d, redirect_stdout(StringIO()):
            phase3.main(["--checkpoint",str(PILOT),"--analyze",str(src),"--decision","3",
                         "--match","2","--simulations","7","--turns","1","--steps","4",
                         "--out",d])
            report = json.loads((Path(d)/"analysis.json").read_text())
            self.assertEqual(report["search"]["simulations"],9)
            actions = report["search"]["actions"]
            self.assertTrue(all(a["visits"]==3 for a in actions))
            self.assertEqual(report["player"],"annie")
            self.assertEqual(len(actions),3)
            self.assertFalse({"hand","seed","hidden"} & set(report["search"]))
            self.assertEqual(original,src.read_bytes())
            self.assertEqual(original_weights,PILOT.read_bytes())

    def test_paired_scores_use_the_candidate_seat(self):
        args = phase3.parse(["--pilot","--against",str(PILOT),"--matches","1"])
        _, m, _ = phase3._load(args)
        phase3._init(m,m)
        result = phase3._job((0,("sett","yasuo"),1,"checkpoints",False,Budget()))
        self.assertEqual(phase3._paired([result])["rate"],.5)
        self.assertEqual(phase3._paired([result])["split"],1)

    def test_play_trace_is_complete_and_every_branch_is_annotated(self):
        m, _, _ = _read(PILOT,resume=False)
        trace, stats = play(m,("annie","kaisa"),deal=10,salt=12,budget=Budget(1,1,1))
        games = verify(trace)
        self.assertEqual(len(games),sum(trace["score"]))
        frames = [f for g in games for f in g["frames"][1:]]
        self.assertTrue(all(("search" in f)==(len(f["legal"])>1) for f in frames))
        self.assertEqual(sum("search" in f for f in frames),stats["searched"])
        self.assertTrue(stats["simulations"] >= stats["searched"]*2)

    def test_windows_entry_points(self):
        cmd = (ROOT/"search.cmd").read_text()
        self.assertIn("LF_SEARCH=1",cmd)
        self.assertIn("train.cmd",cmd)
        content = (ROOT/"train.cmd").read_text()
        self.assertIn("-m game.phase3 %*",content)
        self.assertIn("-m game.phase2 %*",content)
