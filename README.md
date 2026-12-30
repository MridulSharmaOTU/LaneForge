# LaneForge · Origins Duel

LaneForge plays best-of-one Riftbound with six Origins decks. The new [deep learning experiment](LEARNING.md) shares one actor and critic across the decks, using six older deck policies as starting preferences. The two full replay viewers each include **30 complete games**. Each deck starts against each of the other five decks once. For example, **Yasuo vs Master Yi** and **Master Yi vs Yasuo** are different games.

## Train overnight on Windows

Extract the full ZIP and double-click **train.cmd** or open PowerShell in that folder and run the following command.

```powershell
.\train.cmd
```

To check the RTX 4070 first, run `.\train.cmd --check-gpu`. The command tests a CUDA training update and exits. Look for **GPU check passed**. Use `.\train.cmd --device cuda` to require CUDA during training.

The [overnight launcher](OVERNIGHT.md) installs its private dependencies, starts eight hours of parallel self-play and resumes saved progress on subsequent launches. The resulting games are in `runs\overnight\morning\review.html`. To continue the additional 1,800-game trial with the revised rewards, use `.\train.cmd --continue-trial --device cuda`. Its results are in `runs\hold-trial`.

## Review the trained model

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

## Tournament lists

Each list has 39 shuffled main cards, one face-up chosen champion, a face-up legend and a separately shuffled 12-rune deck. The three battlefield names are retained in submitted order. Only the first enters these games. Sideboards are excluded. Identical fields occupy different slots, with separate control, hidden cards and scoring. Master Yi vs Miss Fortune has a victory score of 10.

| Deck file | Legend | Chosen champion | Battlefield | Runes |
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

## Connect another agent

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
