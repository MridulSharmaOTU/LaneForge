# LaneForge · Origins best of three

LaneForge plays Riftbound with the six submitted Origins tournament lists. The [Phase 2 guide](PHASE2.md) covers Windows setup, training, validation, checkpoints and replay review. The [rules guide](RULES.md) covers the match format, card effects and assumptions.

## Phase 3 search on Windows 11

With a trained Phase 2 model, start with [information-set search](PHASE3.md). Extract the ZIP in a separate folder, put `TrainingMetrics.zip` beside `search.cmd` if needed, and open PowerShell there. A local `runs\phase2` takes precedence.

```powershell
.\search.cmd --status
.\search.cmd
```

Use `--run "C:\LaneForge\runs\phase2"` to specify a save folder or `--archive` for a particular training ZIP. Run `.\search.cmd --check-search` for the hidden-card regression. Open **runs\phase3\review.html** and select **Search** or **Compare moves**. The Windows distribution includes six historical pilot examples in **LaneForge-Phase3-Replays.html**. In a personalized distribution, use **LaneForge-Phase3-Trained-Replays.html** for games from the supplied checkpoint. See the [Deep CFR study](CFR.md) for the separate hidden-response experiment.

## Start training on Windows 11

Extract the full ZIP to a new local folder. Open PowerShell there and run

```powershell
.\train.cmd
```

Training requires CUDA by default. Run `.\train.cmd --check-gpu` for a disposable training test. The default run starts with the bundled BO1 hold-v2 policy and trains new game and match win estimates. To start from the included 360-match BO3 pilot, use `.\train.cmd --continue-trial` on the first launch. To import your own BO1 checkpoint into a fresh folder, use `.\train.cmd --init "C:\my run\policy.npz"`. Press **Ctrl+C once** to finish a round and save. The next `.\train.cmd` resumes. There is no time limit.

## Review BO3 play

Open **LaneForge-BO3-Replays.html** for the pilot's 30 matches. Run `.\review.cmd` to export the latest save to **runs\phase2\review\review.html**. The deck named first starts Game 1. Open **Setup & sideboard** to see the starting decision, previous public cards, battlefield use and exchanges. The bottom player starts the current game. The win estimates refer to the acting player's position before each decision.

## Check the battlefield schedule

Game 1 uses the label in the submitted list. Game 2 uses each deck's preference for its actual play order. Game 3 uses the remaining field. A fresh run with `--learn-fields` lets the policy choose among unused fields. [The registration file](resources/bo3.json) also contains all six sideboards.

| Deck | Game 1 | First | Second |
|---|---|---|---|
| Annie | Zaun Warrens | The Arena's Greatest | The Dreaming Tree |
| Kai'Sa | The Candlelit Sanctum | Reaver's Row | Zaun Warrens |
| Master Yi | Sigil of the Storm | Obelisk of Power | Aspirant's Climb |
| Miss Fortune | Sigil of the Storm | Obelisk of Power | Aspirant's Climb |
| Sett | Monastery of Hirana | Grove of the God-Willow | Windswept Hillock |
| Yasuo | Zaun Warrens | Targon's Peak | Windswept Hillock |

## Earlier BO1 models and reward experiments

[The timed BO1 launcher](OVERNIGHT.md) remains available as `train-bo1.cmd`. The remaining sections describe the historical single-game experiments.

- Open **LaneForge-Point-Examples.html** to inspect five games under the current scoring rules. Select **Annie · Excess payment · #128** in the first game to see how spending on the seventh point is handled.
- Open **LaneForge-Results.html** for the matched experiments, performance by deck and alternative plays on the original deals.
- Open **LaneForge-Deep-Replays.html** to inspect the new model's decisions. The original viewer remains available for comparison.
- Open **LaneForge-Rewards.html** for those same games. Edit energy equivalents and inspect the difference for a game, turn or single decision. **Save weights** downloads a JSON preset for a new run.
- The [learning guide](LEARNING.md) gives the exact scoring schedule, experiments, limitations and commands. [Expert demonstrations](DEMONSTRATIONS.md) explains the optional match data format. These checkpoints used self-play only.

To train with your exported weights, place the JSON in the project directory and use a fresh output folder.

```bash
python -m pip install -r requirements.txt
python -m game.learn --config rewards.json --out runs/custom --rounds 60 --replay-seed 40000
python -m game.review_html runs/custom/replays/*.jsonl --out runs/custom/games.html
python -m game.reward_html --replays runs/custom/replays --config runs/custom/rewards.json --out runs/custom/rewards.html
```

## Review the original games

Open **LaneForge-Replays.html** from the download in a current browser. The file contains the board, log, card text, decisions and both players’ private zones. It uses native gzip decompression and works offline.

1. Click the matchup title, choose a starting deck, then choose an opponent. The first name is the starting player, shown in blue at the bottom. The double arrow beside the title switches to the other game in that pairing.
2. Each game opens at setup. Click a legend, card, field, hand, rune row, deck or trash to inspect it. Solid runes are ready. A unit’s number shows current Might.
3. Use **← / →** for decisions, **Shift + ← / →** for turns, **Space** to play or pause and **Home** to return to setup. **Moments** jumps to selected interactions and lists every showdown.
4. **Inspect** compares the positions before and after a decision. Check the available choices, payment, automatic events and rule references. A decision can end one turn and start the next. **Checks** reports selected consistency checks on the recorded transitions.
5. Press **F** to flag an issue and add a note. Use **Flags → Export flags** to save the JSON before closing the file. Local storage varies across browsers. The export includes the game, seed, decision, legal choices, before and after positions, and private cards.

| Suggested game | Decision | What to check |
|---|---:|---|
| [Yasuo vs Master Yi](examples/replays/yasuo-vs-masteryi.jsonl) | 124 | Defy responds to Discipline. Follow the counter and priority passes. |
| [Master Yi vs Yasuo](examples/replays/masteryi-vs-yasuo.jsonl) | 102 | Choose the order of simultaneous triggers. |
| [Sett vs Yasuo](examples/replays/sett-vs-yasuo.jsonl) | 187 | Inspect Yasuo’s attack target and Mask of Foresight on the same chain. |
| [Master Yi vs Miss Fortune](examples/replays/masteryi-vs-missfortune.jsonl) | 268 and 282 | Follow the final-point rule on two copies of Aspirant’s Climb, then a hidden Hourglass. |

## Registered decks and historical BO1 battlefields

Each list has 39 shuffled main cards, one face-up chosen champion, a face-up legend and a separately shuffled 12-rune deck. The three battlefield names are retained in submitted order. Only the older BO1 experiments use the first field in file order and omit sideboards. Identical fields occupy different slots, with separate control, hidden cards and scoring. Master Yi vs Miss Fortune has a victory score of 10 when both present Aspirant’s Climb.

| Deck file | Legend | Chosen champion | BO1 field | Runes |
|---|---|---|---|---|
| [annie](resources/decks/annie.json) | Annie, Dark Child | Annie, Stubborn | The Arena's Greatest | 6 Fury, 6 Chaos |
| [kaisa](resources/decks/kaisa.json) | Kai'Sa, Daughter of the Void | Kai'Sa, Survivor | Reaver's Row | 6 Fury, 6 Mind |
| [masteryi](resources/decks/masteryi.json) | Master Yi, Wuju Bladesman | Master Yi, Honed | Aspirant's Climb | 6 Calm, 6 Body |
| [missfortune](resources/decks/missfortune.json) | Miss Fortune, Bounty Hunter | Miss Fortune, Captain | Aspirant's Climb | 7 Body, 5 Chaos |
| [sett](resources/decks/sett.json) | Sett, The Boss | Sett, Kingpin | Grove of the God-Willow | 7 Body, 5 Order |
| [yasuo](resources/decks/yasuo.json) | Yasuo, Unforgiven | Yasuo, Remorseful | Targon's Peak | 6 Calm, 6 Chaos |

The [catalog](resources/cards.json) supplies costs, domains, stats and card text. It includes all 24 [Proving Grounds designs](https://github.com/LouisCourrian/riftbound-cards/releases/latest/download/cards.json) in collector order, OGS 001–024, including the corrected text for Annie, Dark Child and Highlander. The six tournament lists use five of these designs. The simulator enables cards separately when their effects are implemented. See [rulings and scope](RULES.md) for supported effects and limitations. Previous demonstration lists and traces survive only as isolated regression fixtures in tests.

## Original linear baseline

Six independent linear softmax policies were trained with REINFORCE. The same model follows its deck in both seats. The [schedule and starting preferences](game/benchmark.py) give a modest initial preference for participating, contesting fields and aiming effects at the appropriate side. These are trainable weights. Voluntary passes and early turn endings remain legal. Only winning and losing produce training rewards. No PyTorch, server or GPU is required.

| Run | Games | Decisions | Result |
|---|---:|---:|---|
| [Training](examples/train.json) | 1,800 | 327,484 | 60 per ordered matchup, 600 appearances per deck, all complete |
| [Frozen evaluation](examples/evaluation.json) | 300 | 52,217 | Both players active in 300. Both played units and made standard moves in 289. |
| Matched passive control | 300 | 32,500 | Both seats declined optional plays. Every game ended through Burn Out. |
| [Viewer](examples/manifest.json) | 30 | 5,464 | Every game had card plays and movement from each player and combat damage assignment. |

Evaluation covered 10 fresh seeds per starting order, shared with the passive controls. The policies made 8,039 ordinary card plays and 3,934 standard moves. All 300 wins came from battlefield scoring. A player sometimes had no need or opportunity to move. In three player-games a move was available but the player never made a standard move. These results measure activity and reproducibility. Playing strength and the correctness of every possible card interaction remain open to review.

Training used seeds 1–1800, evaluation used 1801–2100, and the viewer used 2101–2130. A replay must finish with at least two ordinary card plays and one standard move per side and a combat assignment. Each first attempt met that criterion. The selection ignores the winner. The [manifest](examples/manifest.json) contains outcomes and may spoil a game.

## Reproduce the baseline

Run from the project directory with Python 3.11 or newer. The shipped traces used Python 3.12. The simulator, linear baseline, replay and reward viewers run on the standard library. The deep trainer and its tests use NumPy. The optional browser check uses Playwright and Chromium.

```bash
python -m unittest discover
python -m game.replay --detailed examples/replays/yasuo-vs-masteryi.jsonl
python -m game.review_html --out LaneForge-Replays.html
python -m tests.browser_review --built LaneForge-Replays.html
```

To reproduce the two models’ decisions for Yasuo vs Master Yi and open a new review file, run the following commands. Change the seed for a fresh game. Supply trusted traces because the header may refer to local deck files.

```bash
python -m game.train evaluate --decks yasuo masteryi --games 1 --seed 2128 --debug \
  --checkpoint examples/models/yasuo.json --opponent-checkpoint examples/models/masteryi.json \
  --trace runs/duel.jsonl
python -m game.review_html runs/duel.jsonl --out runs/review.html
```

To train all six models again and build a separate viewer with the same schedule, use a new output folder.

```bash
python -m game.benchmark --out runs/league --train 60 --test 10 --seed 1
python -m game.review_html runs/league/replays/*.jsonl --out runs/league/review.html
python -m game.activity --decks masteryi yasuo --games 10 --seed 5000 --debug
```

The benchmark writes six JSON checkpoints, training counts, a replay manifest, 30 traces and matched activity reports. The activity command defaults to the shipped per-deck checkpoints. For a single shared policy experiment, use `python -m game.train train --decks sett annie --games 100 --checkpoint runs/shared.json`. Evaluation with one checkpoint uses the same weights in both seats.

## Connect another BO1 agent

```python
from random import Random
from game.env import RiftboundEnv
from game.policy import Policy

pair = ("yasuo", "masteryi")
env = RiftboundEnv(pair, debug=True)
policies = [Policy.load(f"examples/models/{d}.json") for d in pair]
rng = Random("policy/2128")
obs = env.reset(seed=2128)
while True:
    i = policies[obs["player"]].choose(obs, rng)
    obs, rewards, terminated, truncated, info = env.step(i)
    if terminated or truncated:
        print(info["winner"], info["points"], rewards)
        break
```

- **Observation.** Select the actor from `obs["player"]` each time. Priority, Focus, triggers and replacement choices can change the actor within a turn. The acting seat sees its hand, public information and the choices it may legally make. Reveals and looks are scoped to the appropriate choice. The offline viewer has both decks and hands. Keep it separate from agent input.
- **Action mask.** `obs["actions"][i]` describes the current meaning of `env.step(i)`. Indices change after every decision. Invalid indices raise before changing any state. Automatic payment is the default. Use `manual_add=True` to expose additional resource decisions.
- **Features.** Each legal choice has a row of 74 floats in `obs["features"]`. [FEATURE_NAMES](game/env.py) names the columns. To pad variable-length menus, use `env.action_mask(width)` and mask false entries before softmax. The adapter rejects widths that truncate legal choices.
- **Baseline learning.** [The linear trainer](game/train.py) accumulates separate log-probability gradients for each seat, weights them by that seat’s return and caps each model’s update norm. A win pays +1 and a loss −1 in seat order. A 3,000-decision time limit truncates without an update. The game and policy sampling use independent random streams.
- **Replay verification.** [The verifier](game/replay.py) reconstructs the game from the same seed and deck lists, checking every choice and result. [The policy tests](tests/test_league.py) additionally regenerate the exact traces from the saved models. [The viewer checks](game/review_checks.py) independently compare selected event and state transitions.
