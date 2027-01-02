"""Exercise the bundled replay JS without loading a browser or installing packages."""

from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "Optional replay checks require Node.js")
class SearchDiagnosticsUI(unittest.TestCase):
    def test_checkpoint_and_move_signals(self):
        script = Path(__file__).resolve().parents[1] / "game/review/matches.js"
        prelude = """
            const assert=require("assert").strict;
            const games=[{id:1}], icon=()=>"", esc=String;
        """
        checks = """
            assert.equal(searchCheckpoint(undefined),"");
            const model={search_mode:"tree",round:1000,trained_matches:30000,simulations:128,turns:3};
            assert.match(searchCheckpoint(model),/Round 1,000/);
            assert.match(searchCheckpoint(model,true),/30,000 training matches/);
            const actions=[{visits:0,value:null},{visits:7,value:.62},{visits:10,value:.60}];
            const d=searchDiagnostics({actions});
            assert.equal(d.top,actions[1]);
            assert.equal(d.popular,actions[2]);
            assert.equal(d.split,true);
            assert.equal(d.low,true);
            assert.equal(d.unvisited,1);
            assert.match(searchCautions(d),/too close/);
            assert.equal(searchDiagnostics({actions:actions.slice(0,2)}).top,null);
            // Equal visits and means that round identically should give no leader badge.
            const tied=searchDiagnostics({actions:[{visits:8,value:.60},{visits:8,value:.60001}]});
            assert.equal(tied.top,null);
            assert.equal(tied.popular,null);
            assert.equal(tied.low,false);
            assert.match(searchCautions(tied),/too close/);
            assert.equal(searchCautions(searchDiagnostics({actions:[
                {visits:53,value:.71},{visits:11,value:.60}]})),"");
        """
        code = prelude + script.read_text(encoding="utf-8") + checks
        result = subprocess.run(["node", "-"], input=code.encode(), capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
