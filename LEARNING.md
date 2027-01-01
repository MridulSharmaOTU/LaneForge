# LaneForge · Learning from play

This guide covers the earlier BO1 experiment. For continuous best-of-three training with `train.cmd`, use [the Phase 2 guide](PHASE2.md).

Open **LaneForge-Results.html** for the experiment, **LaneForge-Deep-Replays.html** for the boards and **LaneForge-Rewards.html** to adjust the economy. All three work offline. The original and deep replay viewers can reveal private zones. During play the network receives only the acting player's observation.

## The current hold and conquest experiment

The Windows trainer uses the revised point rule below. The [trial checkpoint](learning/hold-v2/policy.npz) started from the original economy policy and played [1,800 additional games](learning/hold-v2/status.json) on CPU, using seeds 100000–101799. It recorded 680 decisive single holds, 682 instances of a two-field threat and 10 costly captures subject to an excess spending charge. A two-field threat can later convert into a decisive single hold, so these counts overlap. All games finished.

The trial won [302 of 600 games](learning/hold-v2/vs-economy.json) against its starting policy on 300 separate deals with seats exchanged (seeds 200000–200299). The paired 95% interval is 47.2–53.5%. This comparison cannot establish a win-rate improvement or isolate the effect of the new rule from additional training. The small number of excess charges also limits what we can conclude about conserving resources.

Use `.\train-bo1.cmd --continue-trial` to train from the saved trial in its own folder, or `.\train-bo1.cmd` for your usual run. Both use the new rule. [Windows commands and GPU checks](OVERNIGHT.md) explain how to require CUDA.

## Original matched games

The table and **LaneForge-Results.html** describe the previous experiment. Its economy and tempered policies used the broader condition of any win on the player's next turn. The reward tuner rescores those same recorded decisions under the current rules.

| Opponent | Economy model wins | Win rate | Paired 95% interval |
|---|---:|---:|---:|
| [Original six deck models](learning/vs-legacy.json) | 428/600 | 71.3% | 68.2–74.5% |
| [Same starting preferences before PPO](learning/vs-initial.json) | 386/600 | 64.3% | 61.0–67.6% |
| [Reduced spending rewards](learning/vs-tempered.json) | 299/600 | 49.8% | 46.5–53.2% |
| [Outcome alone](learning/vs-outcome.json) | 283/600 | 47.2% | 43.9–50.4% |

Self-play improved the policy over its starting preferences. Neither comparison with another trained policy established an advantage for the default weights. The win-only opponent had a higher observed win rate in the last comparison. Keep it as a control when tuning rewards.

The [original Miss Fortune decision](learning/economy/branches-286.json) makes the difference between a play and a result concrete. Paying 10 Power to clear both opposing units won 100 of 100 continuations. Paying 0 won none. At [Yi’s earlier decision](learning/economy/branches-269.json) the recorded movement won 82 of 100 continuations. Moving to the open field won all 100. These are conditional samples from a specific deal. Starting tactical preferences already favor these lines.

## What to try

Select a matchup in the reward tuner. Click a turn on the graph or jump to the same decision number as in the new replay viewer. Choose a row to see which resources changed on that step. One decision can resolve several triggers or even open the next turn. The tuner groups the effects with the decision that caused them. Edits rescore the recorded games immediately. Select **Save weights** to train a fresh policy with those values.

The [default preset](resources/rewards.json) uses energy as the unit of account. The columns show signed changes since the start of the selected interval. The net column subtracts the second player's total from the first player's total.

| Resource | Energy | Accounting |
|---|---:|---|
| Energy paid | 1 | Final payment after reductions, including abilities. Generating resources earns nothing. |
| Power paid | 1.5 | Matching plus unrestricted Power actually spent, including Deflect and X payments. |
| Lasting Might | 1 | Change in total Might across both battlefields and base, separately for each side at expiration. Removing enemy Might improves the differential. |
| Damage | 1 | Change in damage marked on opposing units, capped at lethal. Removed marks reverse. A permanent loss appears in the board measurement. |
| Card in hand | 1 | Net hand changes after the initial four. Draws, recoveries and returns add cards. Playing from hand, discarding and losing cards subtract them. |
| Combat win | 2 | A default assumption. Only a combat result naming a winner earns this. An uncontested capture or a combat with no result earns no combat bonus. |
| Points 1–3, 4–5, 6 | 1, 2, 3 | Per point on an ordinary eight-point board. A conquest that awards a draw instead gets the card. |
| Excess spending | −2 per excess unit | Cost of an expensive capture that fails the tests below. The editable weight is positive and the quantity is negative. |
| One short of victory | 0 or 50 | A single hold must win on that player's immediately following turn. |
| Victory | 100 | A finite scale for the terminal outcome. The bounded training formula below makes winning dominate every ordinary resource combined. |

Board measurement happens in the engine after healing and temporary modifiers expire, before the next beginning. It includes ongoing effects and surviving tokens. A unit worth five Might that survives three more turns still contributes five. If it dies later, the next expiration subtracts five. A temporary combat boost never enters that total. There is no synthetic end step after a winning play. Damage that heals in the same step nets to zero. This treatment avoids paying repeatedly for the same board or counting the same permanent loss twice.

### Why a seventh point can be worth zero

From six on an eight-point board, conquering both battlefields on your next turn scores twice. From seven, your first conquest awards a draw and your second wins. Two holds can also win from six. Neither route earns setup credit. A single winning hold from seven qualifies. Control of both fields when the turn changes still counts as a double threat even if the opponent takes one back. If one hold then wins, the seventh point was needed for that finish.

For a conquest taking the player to one short, the initial budget is **2 energy equivalents**. Count the scoring player's actual Energy and Power payments (including unrestricted Power) from the chain that opens that showdown and the showdown itself. Each Power costs 1.5 for this test. Unrelated earlier actions, opponent payments and later defense are excluded. Cards in hand and lasting board value remain separate. This is a local spending estimate. It cannot measure the opportunity cost of moving a unit or prove an alternative would have won.

A same-turn win, a decisive single hold or control of both fields at handoff preserves the usual payment reward. Otherwise, excess cost is `max(0, Energy + 1.5 × Power − 2)`. With default weights, each excess unit earns 1 for spending and incurs 2 for overcommitting, net −1. This applies even on a loss or a subsequent double conquest. The live environment confirms the adjustment at victory. Before computing advantages, the trainer assigns it to the original payments in order, after the budget runs out. Live action selection never receives future information.

**LaneForge-Point-Examples.html** includes five verified games from prior policies. The links below its graph jump to the relevant decisions.

| Game | Decision | What to inspect |
|---|---|---|
| Kai’Sa vs Annie | 128, 134 | [Annie’s Cleave and Flash](learning/hold-v2/examples/kaisa-vs-annie.jsonl) spent three Energy to reach seven. One unit was over budget. Flash gets a −2 adjustment. Annie lost 8–7. |
| Kai’Sa vs Sett | 165, 195, 200 | Sett took seven for free, then won by double conquest. No setup credit or excess charge. |
| Annie vs Sett | 246, 330 | Sett got to seven and won with a single hold. The earlier score gets setup credit. |
| Yasuo vs Annie | 237, 244 | Annie took both fields and won on the same turn. The win carries full credit. |
| Master Yi vs Kai’Sa | 85, 101 | Yi paid 11 equivalents to reach eight of nine, ended with both fields and held both. The double threat is exempt from the charge. |

### Fields that change the race

Each Aspirant’s Climb raises the goal by one. The Arena’s Greatest grants an automatic point to each player, excluded from earned rewards. The following provisional schedule keeps the last three thresholds relative to the actual goal. The tuner labels the tiers with the numbers for the current board.

| Fields | 1 energy each | 2 energy each | 3 energy | Conditional | Victory |
|---|---|---|---|---|---|
| Ordinary | 1–3 | 4–5 | 6 | 7 | 8 |
| Arena | 2–4 | 5 | 6 | 7 | 8 |
| One Climb | 1–3 | 4–6 | 7 | 8 | 9 |
| Arena and Climb | 2–4 | 5–6 | 7 | 8 | 9 |
| Two Climbs | 1–3 | 4–7 | 8 | 9 | 10 |

For custom weights each extra middle point repeats the fifth tier. A Burn Out credits the opponent. Scores are tracked by engine event, including multiple holds in a single step. The test uses the actual win route. It does not predict how an opponent would have played on another line.

### From the ledger to learning

The raw energy totals help inspect a preset. Training separately tracks the cumulative difference B in ordinary energy equivalents, excluding victory and setup. For a win weight W, the potential is `0.25 × tanh(4 × B / W)`. The change in potential pays both players with opposite signs. The actual result pays +1 to the winner and −1 to the loser. Summed over a completed game, the winner always earns between 0.75 and 1.25. Costs and extra moves can never turn a loss into a positive total. This still permits a preference for one resource mix over another. The matched win-rate experiments check whether that preference helps.

The tuner’s **Attributed return** retrospectively assigns part of the victory to the setup step. The share is `min(0.75, setup weight / win weight)`, normally half. The live environment waits until victory to confirm it. The critic receives the entire remaining return. For the actor, the confirmed setup restores that fraction of the terminal signal lost through trace decay at the setup and earlier choices. Later actions retain the full incentive to finish immediately. The transfer adds no extra victory reward. The tuner displays a breakdown of the completed return, not a prediction or the gradient used for each move.

## How the model learns

- **One network for six decks.** The [encoder](game/encoding.py) combines the actor's hand, public resource and board summaries, both legends and the current legal menu. It uses card, target and field features. Deck order, opponent hand identities and opponent face-down cards are excluded except for legal reveals. This is a compressed observation. Some strategically different positions or targets can still share features.
- **Starting preferences.** Each deck keeps its original linear model. Public tactical features also favor potential winning captures, spending efficiently on variable damage, removing threats and winning combat. These hand-written preferences already solve much of the original tactical examples. The results report shows the starting policy separately. All legal options remain available.
- **Deep reinforcement learning.** A [NumPy actor and critic](game/deep.py) each use two nonlinear layers of width 48. The actor learns adjustments to the starting scores, then applies a separate softmax over each legal menu. The critic estimates shaped return from the actor's viewpoint. Its output is not a calibrated win probability. Training uses clipped PPO with a 0.2 clip range, Adam, three passes per batch, minibatches of 192 and entropy regularization of 0.003.
- **Credit assignment.** Each seat has a separate history of choices. Forced choices contribute effects but no policy gradient. The interval between two choices includes the opponent’s actions and automatic triggers. With no discount on outcomes, the actor uses 80% generalized advantage estimation with trace parameter 0.94 and 20% full return minus predicted value. A good play in a losing game can get a positive advantage. Feedback from a single loss remains noisy.
- **Training schedule.** Every round plays all 30 ordered matchups on fresh deals before an update. Both seats use the same frozen weights for that round. Truncations are excluded. All three runs used only self-play. Optional [professional demonstrations](DEMONSTRATIONS.md) can train the same policy with supervised action labels before self-play.

## Train with the current scoring rules

Use Python 3.11 or newer. These runs used Python 3.12 and NumPy 2.3.5 on CPU. Run these commands in the project directory and choose a new output folder for each run. Results can vary across numerical libraries and versions.

```bash
python -m pip install -r requirements.txt
python -m game.learn --rounds 60 --out runs/economy --replay-seed 40000
python -m game.learn --rounds 60 --out runs/tempered --config resources/rewards-tempered.json
python -m game.learn --rounds 60 --out runs/outcome --config resources/rewards-outcome.json
python -m game.compare --model runs/economy/policy.npz --against initial --rounds 10 --out runs/vs-initial.json
python -m game.compare --model runs/economy/policy.npz --against legacy --rounds 10 --out runs/vs-legacy.json
python -m game.compare --model runs/economy/policy.npz --against runs/tempered/policy.npz --rounds 10 --out runs/vs-tempered.json
python -m game.compare --model runs/economy/policy.npz --against runs/outcome/policy.npz --rounds 10 --out runs/vs-outcome.json
```

`--init learning/economy/policy.npz` starts from the supplied weights with a fresh optimizer. Choose fresh seeds for additional learning. A partial config overrides only the supplied keys. The [reduced-spending preset](resources/rewards-tempered.json) lowers energy to 0.2, power to 0.3 and the excess charge to 0.4, one fifth of each default. This tests whether simply encouraging spending is distracting the policy from winning. The [outcome control](resources/rewards-outcome.json) removes all ordinary shaping and setup credit while retaining the same architecture and starting preferences.

To inspect shaping directly, replace `RiftboundEnv` with `EconomyEnv(config="resources/rewards.json")` from [game.env](game/env.py). Each step returns two zero-sum rewards. `info["reward_units"]` reports both players’ raw increments. `info["confirmed_setup"]` records a seat and one-based step when the setup condition is confirmed. The original environment still exposes sparse win and loss rewards.

### Original evaluation

Each original training run used seeds 10000–11799. The [matched evaluation](game/compare.py) used seeds 30000–30299. For each deal the decks and starting seat stay fixed while the policies exchange seats. Sampling streams are independent of the deal and reset by seat for the second game. The approximate interval uses the standard error of the 300 paired win fractions. Each model was trained once. Repeating training with independent seeds is necessary to quantify variation in learning. No single result establishes the best possible weights or guarantees optimal play.

The shipped economy policy recorded 47,870 plays and 19,110 movement declarations in 1,800 training games. Of its 311,885 total decision steps, 135,087 offered a choice. There were 1,022 confirmed next-turn setups and zero training timeouts. The three final training runs each used the same 1,800 seeds. A preliminary run was discarded after fixing action features and ensuring that backdating credit cannot reduce the return for taking an immediate win.

The [viewer manifest](learning/economy/manifest.json) records actual deal seeds, beginning at 40000. These illustrative games must include two card plays and one standard move per player and at least one combat assignment. The sampler retries with a new deal if needed, independent of winner. The evaluation games are unfiltered. Three of the 30 viewer games needed a second deal. The resulting 5,342 decisions can be reproduced from the saved model.

The separate [position checks](game/decisions.py) verify specific tactical outcomes on the original deals. These are known examples used to design the starting features. They are outside the training data and should be treated as regression checks. [Branch analysis](game/branches.py) fixes the original hidden zones and samples both players with the frozen policy after forcing a chosen move. It answers what tended to happen on that deal. It does not average over other possible hidden hands. Never feed branch results or the offline review snapshots to a live policy.

```bash
python -m game.branches examples/replays/masteryi-vs-missfortune.jsonl --decision 286 --samples 100 --model learning/economy/policy.npz
python -m game.learning_report --out runs/report.html
python -m unittest discover
```

Use the original viewer for the report’s decisions 187, 269 and 286. Use the deep viewer to follow the reward tuner. The [engine scope](RULES.md) still applies. Only the implemented Origins pool, BO1 and the submitted first battlefields are used in this experiment.
