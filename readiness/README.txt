LaneForge | Phase 4 readiness checks
For the updated Phase 3 Windows package, with the 300-pair benchmark on seed 402

Extract the ZIP into the project folder. phase4-check.cmd, the readiness
directory, search.cmd and the game directory should all be side by side.
This adds a separate utility. It leaves the engine and models unchanged.
Run commands from PowerShell in the project folder.

1. Check the original result before starting a new run.

   .\phase4-check.cmd

Reads runs\benchmark128full\benchmark.json. Use --input "other\benchmark.json"
if the original file was moved. This check reads the original 300-pair file,
confirms the 128-path, three-transition settings, recomputes wins from BO3
scores, checks the schedule and seat swaps, and runs the synthetic hidden-card
tests. The synthetic test uses the engine's search with known payoffs.
It does not replay the original matches or prove that no information leaks exist.
The command should show 555/600 if this is the result you reported. Confirm the
round and field mode correspond to the model you intended to test. The supplied
snapshot had 7,557,750 BO3s, round 251,925, with fixed battlefield plans.

2. Measure whether 128 paths are worth using instead of 32.

   .\phase4-check.cmd --versus 32 --pairs 30 --workers 10 --seed 403

This plays 60 new BO3s. Both sides use the frozen checkpoint and the same
stochastic setup, including sideboarding. From mulligans onward the candidate
searches at least 128 paths per non-forced choice. The other seat searches
at least 32. The search horizon and all other settings match the source run.
Each deal appears twice, swapping the search budgets between stable match
seats. Neither stable seat is guaranteed to start Game 1.

The default resolves the checkpoint like search.cmd. To choose the checkpoint
that produced the old result, add one of the following options.

   --archive "C:\Models\TrainingMetrics.zip"
   --run "C:\LaneForge\runs\phase2"
   --checkpoint "C:\Models\policy.npz"

The old file has no model hash. Checking its round, trained matches and field
mode cannot distinguish two different saves at the same round. Ensure you
select the original checkpoint. The new comparison records a weight fingerprint
to detect changes if resumed. The helper uses the previously installed LaneForge
Python environment and CPU workers. Allow time for a full pair before progress
appears. To resume, repeat the same command. Only completed pairs are reused.

3. Inspect the new results under runs\check-128-vs-32-s403-n30.

   comparison.json     All paired scores, summary and approximate 95% interval
   review.html         Six preselected BO3s, with both budgets playing each deck
   review-key.txt      Which deck used which budget for each match
   matches.jsonl       Replay records for the six samples
   pair-*.json         Saved pairs for resumption
   config.json         Frozen settings and model fingerprint

In the viewer, look for missed wins, unnecessary resource spending, or choices
that appear to exploit private cards. Inspect the actor's legal information.
The offline viewer itself can display private zones. Do not train on these
evaluation matches. Preserve them for later comparisons.

A lower interval endpoint above 50% favors 128 over 32. An interval covering
50% is inconclusive. It does not establish equality. If budget selection still
matters, choose a larger fresh trial before looking at further results, for
example --pairs 150 --seed 405. A smaller budget winning convincingly calls
for investigation. Use a separate fresh seed for final student evaluation.

Optional direct comparison with the frozen policy choosing its highest-probability
in-game move, with no search on that side

   .\phase4-check.cmd --versus greedy --pairs 30 --workers 10 --seed 404

These are evaluation commands only. Starting Phase 4 requires a separate
training pipeline and separate training positions. Keep runs and checkpoints
private. The original benchmark contains scores, not full decisions.
