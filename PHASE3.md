# Phase 3 · Search with hidden information

## Use the model on your Windows PC

Extract the ZIP to a separate folder. Open the folder in File Explorer, type `powershell` in the address bar and press Enter. When your Phase 2 export is beside `search.cmd`, start with

```powershell
.\search.cmd --status
.\search.cmd
```

The first command identifies your exact saved round, completed matches and validation trend. The second runs two BO3 matches in opposite starting orders, verifies the recorded actions and writes **runs\phase3\review.html**. It loads one frozen BO3 policy, including its game and match evaluators. The search keeps a temporary tree for the current decision. It never updates, combines or replaces the saved weights.

- The default checks `runs\phase2` first. Otherwise it looks beside the launcher for `TrainingMetrics.zip` or `training-metrics.zip`. With both exports present, select one explicitly.
- A training export should contain `policy.npz` and optionally `best.npz`, `progress.jsonl` and `status.json` at the ZIP root. Only those names are supported. Search reads a temporary copy, then removes it when the command exits. Use trusted local saves.
- Use `--run` for the original Phase 2 directory or `--checkpoint` to select one file. A lone checkpoint has limited history. Only `--pilot` opts into the short bundled example. The launcher manages Python and NumPy.
- When training continues, wait for a completed save before exporting the four files. Press **Ctrl+C once** for a consistent final save. Keep the original directory for training. `train.cmd` resumes from a local training directory and does not read a ZIP.

```powershell
.\search.cmd --archive "C:\Models\TrainingMetrics.zip" --status
.\search.cmd --run "C:\LaneForge\runs\phase2" --status
.\search.cmd --checkpoint "C:\Models\best.npz" --status
```

Search is CPU-intensive. Each hypothetical line runs the same rules engine as a live game. The small network evaluates individual positions in NumPy. The RTX 4070 remains useful for batched [Phase 2 training](PHASE2.md). The Ryzen 9 9900 defaults to up to ten independent match workers, limited by the number of match jobs. Two matches use two workers. One replay position uses one worker. A full match at the new default of 128 paths per choice can take tens of minutes or longer. For a quick pipeline check use `--simulations 12`. Use larger budgets to judge a close move.

## What to look at

If your package contains **LaneForge-Phase3-Trained-Replays.html**, open that file for the trained examples. The separate **LaneForge-Phase3-Replays.html** in the Windows distribution has six historical sample matches with the pilot, one in each direction for Sett/Yasuo, Annie/Kai’Sa and Miss Fortune/Master Yi. There are 15 games, including three 2–1s. In Sett vs Yasuo, try Game 1, decision 40. The acting player has twelve legal options.

- Select **Search** to jump to a searched decision, then **Compare moves**. The highlighted row is the actual move. New replays identify the round, completed matches and search settings. The table distinguishes the played move, most visits and highest estimate. Flags for fewer than 8 visits and gaps of at most 2 percentage points are prompts to investigate. They have no statistical confidence level. The log also has a **Searched moves** filter.
- **Prior** is the frozen policy's initial probability of choosing the move. **Visits** counts sampled lines starting with that move. **Match win** averages the backed-up estimates for those lines. Short lines can end at an actual match win or loss. Other lines end in an evaluation.
- The board's game and match estimates describe the position before the decision. Their perspective changes with the actor. Compare alternative actions within one table.
- Low visit counts can be misleading. A single high estimate can come from one favorable hypothetical hand. The default live search prioritizes moves by visits. Use the balanced replay analysis below to compare a close decision.
- The offline viewer can inspect private zones. The planner never receives that omniscient view. The exported search table contains only actions the actor could take and aggregate statistics. It does not show invented hands as if they were real.

The included [decision traces](examples/phase3/matches.jsonl) had 1,293 searched choices and 14,022 sampled lines, comprising 533,264 simulated decisions. They included 7,663 opposing plays or activations in showdown or chain windows, 33,207 damage assignments and 26,398 changes of battlefield control. The [counts](examples/phase3/search.json) refer to simulations. The 15 live games contained 3,092 decisions after setup. These tests measure coverage, not playing strength.

## Reanalyze one decision

Set `$run` once in the current PowerShell window to the location of your Phase 2 folder.

```powershell
$run = "C:\LaneForge\runs\phase2"
.\search.cmd --run $run --analyze ".\runs\phase3\matches.jsonl" --match 1 --game 1 --decision 40 --simulations 384 --turns 4
```

Use a match file from either Phase 2 or Phase 3. Match lines, game numbers and in-game decisions start at 1. The command rebuilds the position through the **preceding** decision. It never reads the chosen move or future actions into the planner. It can even operate on a record that ends immediately before the choice. Use the matching viewer to check the decision number. The first match in your generated set can differ from the bundled example.

Analysis uses equal visits for all root moves, rounding up to complete sets. In each set the moves face the same sampled deal and initial random stream. After the first action the lines can diverge. The star marks the highest estimated mean, with the policy prior as a tiebreak. The console prints the comparison. Open `runs\phase3\analysis.html` for a visual comparison. The underlying numbers are in `runs\phase3\analysis.json`. Use `--repeats 6` to build six independent trees using consecutive seeds, with the requested budget in each tree. The table pools equal-sized trees and shows how often each move led. The recorded gap range compares the same two moves across seeds. Dispersion measures sampling sensitivity within this model. A stable estimate may still be biased. The new analysis uses the checkpoint you selected, even if another model played the replay.

### Annie's Pouty Poro versus Traveling Merchant decision

These two [opening records](examples/phase3/openings.jsonl) use a normal shuffled deal where Annie starts, both sides keep four, and Annie draws for turn. Her five cards are two Darius, Trifarian, Sneaky Deckhand, Pouty Poro and Traveling Merchant. Both opponents have their registered Game 1 battlefield. Run the two comparisons against your own weights.

```powershell
.\search.cmd --run $run --analyze examples\phase3\openings.jsonl --match 1 --decision 3 --simulations 384 --turns 4 --repeats 6 --out runs\poro-kaisa
.\search.cmd --run $run --analyze examples\phase3\openings.jsonl --match 2 --decision 3 --simulations 384 --turns 4 --repeats 6 --out runs\poro-mf
```

| Opponent | Pouty Poro | Traveling Merchant | End turn |
|---|---:|---:|---:|
| [Kai’Sa](examples/phase3/annie-kaisa.json) | 17.0% | 17.2% | 15.1% |
| [Miss Fortune](examples/phase3/annie-missfortune.json) | 48.5% | 48.2% | 40.1% |

These are historical **pilot estimates** from the earlier search implementation, using one tree and 128 paired samples per move. The commands above run the updated algorithm with your own saved weights. The two unit choices were separated by less than half a percentage point in both examples. This is too close to support either recommendation. Repeat with your longer-trained checkpoint, multiple seeds and larger budgets before trusting a ranking. No matchup rule forces either card.

## Check the hidden-information boundary

```powershell
.\search.cmd --check-search
```

This runs the actual tree algorithm with synthetic payoffs and known probabilities. It needs no checkpoint. A safe 75% win should beat a 50% blind guess. A public reveal before the guess should make waiting best. A reveal after the choice or a private peek by the opponent should leave the guess blind. The test checks that the future guess has exactly one information set while hidden and two after a public reveal. It exercises both match seats and includes a policy that puts 99.9% on the wrong root action. Finite exploration can still choose wrongly. The test requires at least 90% correct choices in each case, alongside checks on balanced values and identical hidden histories. This diagnoses one form of strategy fusion. It cannot prove perfect play.

## Decide whether to continue Phase 2

```powershell
.\search.cmd --run $run --status
.\search.cmd --run $run --against-best --matches 300 --seed 771 --compare-values
.\search.cmd --run $run --report --comparison runs\phase3\checkpoints.json
```

`--status` reads the saved round and up to 40 complete validation checks from `progress.jsonl`. It compares two adjacent, equally sized windows of up to 20 checks each. At the default cadence these are up to 600 held-out matches per window. Brier score measures the mean squared error of the win estimate, weighted by the number of non-forced decisions. Lower is better. A negative change indicates improvement on that window. Look at the reference scores too, since the distribution of positions changes with training.

`--against` tests the current and earlier Phase 2 policies without tree search. Each pair uses the same match seed twice, swapping which policy controls each deck. Subsequent shuffles and actions can diverge as the policies choose differently. The initial roll is unrestricted. With 300 pairs the test plays 600 matches. The report is `checkpoints.json`. If you lack an older version, save a copy of today's `policy.npz` for the next comparison. `previous.npz` is normally too close to the latest save to measure long-run change. `best.npz` was selected by a noisy validation score.

`--against-best` selects `best.npz` in the run or archive. To compare a specific version, use `--against "C:\models\earlier-policy.npz"`. With `--compare-values` both evaluators score every non-forced decision on the same recorded trajectories, each from the acting player's perspective. The mixed policies produced the outcomes. This comparison measures forecast accuracy on those positions. The approximate 95% interval for match wins uses the sample standard deviation of paired scores (0, 0.5 or 1) and treats distinct deals as independent. It is shown for at least 30 pairs with nonzero variation.

`--report` produces **runs\phase3\training-report.html** with activity, calibration and validation history pooled into windows of up to 200 checks. The shorter `--status` windows can fluctuate more. Supply `--comparison` to include head-to-head results. Ensure the run and the comparison use the same checkpoint. The command checks the round and field mode. Omit `--run $run` throughout these examples to use the default training export.

A practical stopping rule is to move compute to search once recent validation scores flatten and newer checkpoints repeatedly fail to beat older checkpoints on fresh paired sets. If both measures still improve, preserve the current snapshot for search and keep training a separate copy. Check more than one seed. Decisions within a game and the two games of a paired trial are correlated. A single batch or a narrow win-rate margin is weak evidence. There is no established optimum in hours.

## Compare search with the policy

```powershell
.\search.cmd --run $run --benchmark --matches 30 --simulations 128 --turns 3
.\search.cmd --run $run --matches 30 --workers 10 --simulations 32 --turns 4
.\search.cmd --run $run --decks annie kaisa --simulations 64 --turns 4 --out runs\annie-study
```

The first command runs 30 paired trials, 60 matches total, against the frozen policy. It records both outcomes per deal in `benchmark.json`. The candidate runs search and the baseline samples the same checkpoint's policy directly. Both use the same setup policy. There is no opening-order filter in a benchmark. Small tests are useful for verifying the pipeline. Use larger paired sets and vary `--seed` for strength estimates.

The second command creates a review across the 30 ordered non-mirror pairings. The third creates a single directed matchup. Reviews alone resample setup before mulligans until the first listed deck starts. The aliases are `annie`, `kaisa`, `masteryi`, `missfortune`, `sett` and `yasuo`. Review files are replaced in the selected output folder. Use distinct `--out` folders to keep different experiments. New output is published after all matches finish. Keep the window open until the verification message.

## How a decision works

1. **Remember legitimate evidence.** Two independent [knowledge trackers](game/search_memory.py) record each player's own choices and the public consequences of actions. They track hand reveals and subsequent card movements, possible facedown identities, known top cards, ordered rune recycling and simultaneously recycled card groups. Fresh games retain the public match history but reset private zones. A sighting in Game 1 is evidence, never proof of Game 2 sideboarding.
2. **Sample the unknown.** [The position boundary](game/search_world.py) constructs a new rules continuation from public timing and board state plus the actor's observation. It discards the dealer's random state. It never clones the original hidden zones. The six registered lists are the assumed archetype pool indexed by public legend and chosen champion. Game 1 uses the corresponding stock list. For games 2 and 3 the frozen policy generates 48 hypothetical legal sideboards per opponent and game from the public match history, registered archetypes and starting order. Proposals incompatible with proven copies are removed. To allow deviations from that policy, 15% of draws use a generic exchange sampler with 25% initial inclusion per optional reserve copy and random compatible cuts. The generic sampler also handles cases where every proposal contradicts a reveal. These are modeling assumptions. No actual opposing submission enters the tree. Hands, facedown cards, unseen main and rune draws are sampled without replacement. Inconsistent evidence stops the search.
3. **Search legal lines.** [Single-observer ISMCTS](game/ismcts.py) samples a fresh possible world for each trajectory. The root covers every legal move at least once, even if the menu exceeds the requested budget. At the 128-path default, about half the samples go to complete cycles of matched worlds across all root moves. The remaining visits use an exploration bonus whose root prior is 15% policy and 85% uniform. Deeper nodes split the two equally. This gives alternatives time to challenge a confident policy. Later decisions share statistics only along matching observer histories with the same visible state and menu. Each line expands at most one new observer node, then continues with sampled policy choices. Opposing moves always use the opponent's own filtered observation of the sampled world. A small uniform component gives low-probability responses a chance to appear.
4. **Run actual rules forward.** The engine applies the full chain, priority, focus, group movement, target selection, combat damage, scoring, end-of-turn effects, extra turns and next-turn draws. The opening mulligans count toward turn one. The normal horizon is the next branching decision after three turn transitions, with a hard cap of 160 decisions per line. Pass `--turns` and `--steps` to adjust these. The search may follow forced actions across a boundary. A game ending earlier stops the line.
5. **Back up value.** A completed match gives an exact 0 or 1 for the searching player. At a live-game cutoff the estimate combines 75% of the Phase 2 match prediction and 25% of the game prediction converted to match equity assuming even future games. At an intermediate game win it blends the next setup estimate equally with score-based equity. Predictions are converted from the current actor's perspective. Live play picks the most visited root move, then breaks ties by value and prior. A new decision starts a fresh tree.

## Limits and what was checked

This is bounded search against a modeled stochastic opponent. Setup choices through sideboarding use the Phase 2 policy and configured field mode. Search begins at mulligan. It does not enumerate the entire game, play out every later BO3 game, solve equilibrium strategies, learn deck lists or retrain the checkpoint. The six-list prior cannot represent an unknown tournament metagame. The current sampler enforces known card constraints but does not compute a posterior from an opponent's tendencies to pass or bluff. Partially observed shuffled groups can lose positional detail. The [existing card and payment scope](RULES.md) applies.

The [privacy tests](tests/test_search_world.py) replace live secrets with inaccessible objects. [Tree tests](tests/test_ismcts.py) vary the real hand, deck orders and RNG, check identical recommendations and statistics for identical observations, and exercise alternate moves, assignments and a win by holding on a later turn. [Replay tests](tests/test_search_viewer.py) validate move ordering and reject hidden data inside comparison annotations. The [Deep CFR study](CFR.md) compares exact, sampled and neural regret minimization in one restricted showdown. Its conclusions are local to that game.
