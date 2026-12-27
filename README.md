# LaneForge · Riftbound Origins Duel

LaneForge plays a complete two-player, best-of-one Duel from setup through victory. The rules engine builds the current player's legal choices. A small reinforcement learning policy assigns probabilities to those choices. You can replace the model or start with random weights and keep the same legality checks.

**Scope.** The three included decks are custom training lists for Darius, Kai'Sa and Lee Sin, built from this repository's Origins catalog. They use 81 distinct entries plus the Recruit and Sprite tokens. The catalog has 298 entries. Deck loading rejects unsupported names and effects, including Equipment and Show Off. See [Rulings and scope](RULES.md) for the rules implemented and the decisions automated by the engine.

## Review games on a board

Open **LaneForge-Replays.html** from the download in a desktop browser. It includes three games, the board, the complete decision log and the inspection tools. It works offline. To generate the file from source, run `python -m game.review_html --out LaneForge-Replays.html`.

| Game | Seed | Decisions | Suggested review |
|---|---:|---:|---|
| [Lee Sin vs Darius](examples/rivalry.jsonl) | 1698 | 127 | Open on decision 91 with Discipline above Dune Drake's attack trigger. Step from 101 to 102 for simultaneous damage, four deaths, healing and control. |
| [Darius vs Kai'Sa](examples/duel.jsonl) | 1001 | 123 | Check the Tank assignment at 56 and Soaring Scout's Deathknell at 93–95. |
| [Lee Sin vs Kai'Sa](examples/showcase.jsonl) | 1288 | 289 | At 272 a conquest draws instead of winning. At 285–289 Wind Wall counters Hextech Ray before the deciding conquest. |

- **Game** opens the match picker. **Setup** returns to the opening deal, before either mulligan. **Moments** jumps to selected interactions and lists every showdown. Use the arrow keys for a decision, Shift with an arrow for a turn, or Space to play and pause.
- **Inspect** compares the board before and after the selected decision. It lists automatic events in order, the prior legal menu, core rule references and a raw record. A single step can cross turns. The turn above the board follows the displayed state. The log groups decisions by the turn they were made.
- Select a card or battlefield for printed text, current modifiers or control. A unit's number is its current Might. Select a player's name, hand, rune row, deck or trash to inspect that zone. The viewer exposes both hands, hidden cards and deck orders. Keep this information out of live agent observations.
- **Checks** summarizes independent checks of selected transitions in [review_checks.py](game/review_checks.py). The viewer also replays and verifies the trace against this engine before rendering it. A verified replay can still contain an incorrect ruling.
- **Flag decision** or **F** records a suspected issue. Write what you expected and save. Revisit the note under **Flags**. Use **Export flags** before closing or changing browsers, especially in private browsing. Local storage availability varies for downloaded files. The exported JSON includes your note, seed, decision, action indices, legal alternatives, ordered events, and before/after boards, including private cards. Attach the JSON when reporting a ruling.

### Review a new self-play trace

Run these commands from the project directory with the same engine, deck files and working directory used to record the trace. Use trusted traces because the header can refer to local deck files. Custom replays open at setup. You can provide several JSONL files to review them together.

```bash
python -m game.train evaluate --decks leesin darius --checkpoint examples/policy.json --seed 1700 --games 1 --trace runs/new.jsonl --debug
python -m game.review_html runs/new.jsonl examples/showcase.jsonl --out runs/my-review.html
```

The optional browser integration test, `python -m tests.browser_review`, uses Playwright and Chromium to click through the controls, export a flag and check every recorded board. The simulator, HTML generator and offline viewer have no third-party requirements.

## Run a game

Use Python 3.11 or newer from this directory. There are no third-party dependencies. The sample run used Python 3.12.

```bash
python -m game.train evaluate --checkpoint examples/policy.json --games 1 --seed 1001 --trace runs/duel.jsonl --debug
python -m game.replay runs/duel.jsonl
python -m unittest discover -v
```

The first command loads the trained policy into both seats and prints the result. The second rebuilds the game from its seed, verifies each decision and the final outcome, and prints a turn-by-turn log. You can also replay the [included game](examples/duel.jsonl) directly with `python -m game.replay examples/duel.jsonl`. In this [123-decision game](examples/duel.txt), Darius wins 8–4 by holding both fields on turn 14.

For a closer look at timing, read the [detailed Lee Sin vs Kai'Sa game](examples/showcase.txt) or run the commands below. This game was selected for its interactions. Turn 17 shows Confront followed by ready entry. Turn 21 starts tied 7–7. The first conquest draws a card, Wind Wall counters Hextech Ray, and the second conquest wins the game.

```bash
python -m game.replay --detailed examples/showcase.jsonl
python -m game.train evaluate --decks leesin kaisa --checkpoint examples/policy.json --games 1 --seed 1288 --trace runs/showcase.jsonl --debug
```

The seed, decks, and action order determine a trace. Keep the same deck files and engine version for replay. **Traces contain private choices from both seats.** Use them offline, outside a live player's observation.

## Train and evaluate

```bash
python -m game.train train --games 500 --seed 1 --checkpoint runs/policy.json --debug
python -m game.train evaluate --games 250 --seed 1001 --checkpoint runs/policy.json --debug --trace runs/evaluation.jsonl
```

Training starts with uniform probabilities and writes a new checkpoint. Evaluation freezes the weights. Each game uses the next consecutive seed. The game shuffle and policy sampling have separate random number generators. A trace records the first game only.

## Check that both seats play

The [included checkpoint](examples/policy.json) trained on **900 games** alternating three matchups, with 300 games each and seeds 1–900. All [training games](examples/train.json) reached a winner. The model then played **750 games** with frozen weights on new seeds. The same 750 starting positions were played again with both seats declining every optional play. These controls keep their opening hands, end each Main Phase, pass when allowed and complete mandatory decisions.

| Frozen model | Seeds | Decisions | Unit cards entered | Standard moves committed | Combats | Wins by seat |
|---|---|---:|---:|---:|---:|---:|
| [Darius vs Kai'Sa](examples/activity-darius-kaisa.json) | 1001–1250 | 34,143 | 4,422 | 5,167 | 1,478 | 168 / 82 |
| [Lee Sin vs Kai'Sa](examples/activity-leesin-kaisa.json) | 1251–1500 | 38,661 | 3,964 | 4,722 | 1,324 | 161 / 89 |
| [Lee Sin vs Darius](examples/activity-leesin-darius.json) | 1501–1750 | 37,060 | 3,911 | 5,458 | 1,436 | 136 / 114 |

Both seats played unit cards in all 750 games. Both committed at least one standard move in 748. In seeds 1309 and 1576, Lee Sin’s only unit entered exhausted on turn eight. The opponent won on turn nine before Lee Sin could move. No player went an entire game declining all available moves. All 750 games ended through battlefield scoring. The controls made zero plays and won only through Burn Out. Neither cohort reached the 3,000-decision limit.

Across 109,864 model decisions, the two seats played 19,201 cards and committed 15,347 moves involving 18,334 units. They initiated 4,238 combats and 4,417 non-combat showdowns. With Focus and a legal play available, players acted 1,845 times in 4,719 opportunities. During a showdown chain, they responded 166 times in 793 opportunities. A forced pass counts in neither ratio.

The [activity audit](game/activity.py) checks actual entries, unit locations, exhaustion and scores against the public board. A move counts once at commitment, including a one-unit move. Tokens, individual units moved, abilities, Focus choices, responses on the chain, forced passes and voluntary passes have separate counts. A spell can be countered after it is played. The policy is free to pass, waste resources or target a friendly unit when legal. These measurements describe participation under the implemented rules. They cannot establish optimal play or certify all possible interactions.

Run the full experiment or audit a single pair with the existing checkpoint.

```bash
python -m game.benchmark --out runs/benchmark --train 300 --test 250
python -m game.activity --decks leesin kaisa --checkpoint examples/policy.json --games 250 --seed 1251 --debug
```

## Connect another agent

```python
from random import Random
from game.env import RiftboundEnv
from game.policy import Policy

env = RiftboundEnv(decks=("darius", "kaisa"), debug=True)
policy = Policy.load("examples/policy.json")
rng = Random(42)
obs = env.reset(seed=42)
while True:
    seat = obs["player"]
    index = policy.choose(obs, rng)
    obs, rewards, terminated, truncated, info = env.step(index)
    if terminated or truncated:
        print(info, rewards)
        break
```

This is a turn-based, two-agent Python API. The following contracts also apply to a replacement model.

- **Acting seat.** Use `obs["player"]` to select the agent. A seat may act repeatedly. Priority, Focus and limited choices can hand a decision to the other seat mid-turn.
- **Observation.** `obs["state"]` is a copy of the board, resources, scores, public zones, pending decisions, and the acting player's private information. Opponent hands are represented by counts and opposing facedown identities are hidden. Neither deck order is exposed. Vision privately presents the top card in the two resolution choices. Keep any recurrent model state separate per seat. Never pass the full simulator to an agent.
- **Legal choices.** `obs["actions"][i]` describes exactly what `env.step(i)` will do. Recompute the index every decision. Each index is local to the current menu. The engine pays costs automatically. Pass `manual_add=True` when creating the environment to expose additional resource decisions. Invalid indices raise `ValueError` without consuming resources, RNG draws, or step budget. Stepping a finished episode raises `RuntimeError`.
- **Event log.** Each step returns `info["events"]` in order. This includes automatic phases, rune IDs exhausted and recycled, the opening of a showdown, changes to Focus and priority, assignment, damage, healing, combat result and scoring. A step may finish one turn and start the next. Use the turn on each event.
- **Features.** `obs["features"][i]` contains 64 floats for choice `i`. Column names are in [game/env.py](game/env.py) as `FEATURE_NAMES`. The model scores each row with shared linear weights and samples from a softmax over this menu. To batch variable-length menus, pad to the longest menu in the batch, call `env.action_mask(width)`, and set false entries to negative infinity before softmax. A width that would drop a legal choice is rejected.
- **Rewards.** Intermediate rewards are zero. A win pays +1 to the winning seat and −1 to the other, in seat order. `terminated` signals victory. `truncated` means the decision budget ran out (default 3,000). Truncation gives zero reward and skips the learning update. The returned last observation has no actor or actions.
- **Learning.** [game/train.py](game/train.py) implements undiscounted REINFORCE with separate log-probability gradient sums for each seat. It weights each seat's choices by that seat's return, combines the gradients, and caps the update norm. The policy learns preferences within the legal menu. The rules engine enforces legality from the first game.

## Choose decks

Pass two aliases, paths to JSON lists, or one of each. Mirror games are supported.

```bash
python -m game.train evaluate --decks kaisa kaisa --games 10 --checkpoint examples/policy.json
python -m game.train evaluate --decks resources/decks/darius.json kaisa --games 10 --checkpoint examples/policy.json
```

Copy [darius.json](resources/decks/darius.json), [kaisa.json](resources/decks/kaisa.json) or [leesin.json](resources/decks/leesin.json) to change quantities. The chosen champion is a separate entry and counts toward deck size and the three-copy limit. `main` contains the other cards. [game/decks.py](game/decks.py) lists the exact supported names in `SUPPORTED`. The engine uses the repository's card costs, stats, domains and spellings. It does not interpret arbitrary new rules text.

## Where to work

| File | Responsibility |
|---|---|
| [game/engine.py](game/engine.py) | Turn sequence, control, scoring, movement, priority, combat, cleanup and invariants |
| [game/rules.py](game/rules.py) | Card timing, placement, targets, modifiers, triggers, and resolution |
| [game/triggers.py](game/triggers.py) | Ordering simultaneous abilities and choosing rune targets |
| [game/payment.py](game/payment.py) | Affordability, resource generation and spending |
| [game/state.py](game/state.py) | State records, immutable choices and costs |
| [game/env.py](game/env.py) | Observation privacy, legal indices, features and rewards |
| [game/policy.py](game/policy.py) | Policy scoring, sampling and JSON checkpoints |
| [game/benchmark.py](game/benchmark.py) | Multi-deck training and matched activity checks |
| [game/replay.py](game/replay.py) | Seeded trace verification and play-by-play output |
| [game/review_html.py](game/review_html.py) | Standalone HTML generator and trace-specific review moments |
| [game/review](game/review) | Interactive board, landscape illustrations, log, inspection and flags |
| [tests](tests) | Judge scenarios, rollout checks, privacy, learning and replay regression tests |
