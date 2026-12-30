# Learning from expert decisions

Use reviewed decisions from both players, including the eventual loser. For a broadcast, start with individual positions where the camera or overlay shows the acting player's full hand and the public board. Skip obscured decisions. For a complete game with recorded draw orders, replay every decision through the simulator.

This importer reads human annotations or instrumented records. It cannot establish professional status, infer missing hands, or extract labels from video. No tournament data ships with the project. Keep generated fixtures labeled `synthetic`.

## First annotation

Put one game per line in a UTF-8 JSONL file. This **synthetic** example has one labeled decision and one skipped frame.

```jsonl
{"origin":"synthetic","event":"Fixture","source":"scripted test","match_id":"fixture-1","game_id":"1","players":["A","B"],"split":"train","decks":["kaisa","yasuo"],"positions":[{"at":"frame-1","turn":1,"player":0,"seats":[{"points":0,"runes":[["Fury",true],["Mind",true]],"hand":["Ravenbloom Student","Pouty Poro","Cleave","Noxus Hopeful","Hextech Ray"]},{"points":0,"runes":[],"hand_size":4}],"action":{"kind":"play","card":"Pouty Poro","destination":-1}},{"at":"frame-2","skip":"hand off camera"}]}
```

Validate the file before training.

```sh
python -m game.demonstrations annotations.jsonl
```

The report separates eligible professional decision counts by split and gives each game's provenance, count of labeled decisions, forced choices and skipped positions. This fixture should have one sample, one skipped position and zero professional samples. To check its menu or experiment with the synthetic loader locally, use the following Python snippet.

```python
import json
from pathlib import Path
from game.demonstrations import choices_for_position, load_demonstrations

path = Path("annotations.jsonl")
game = json.loads(path.read_text().splitlines()[0])
position = game["positions"][0]
print(choices_for_position(game["decks"], position))
for observation, index in load_demonstrations(path, include_synthetic=True):
    print(observation["player"], observation["actions"][index])
```

## Provenance and split

- Set `origin` to `pro_vs_pro` only for verified professional play. Use `event` for the event and round, `source` for a recording URL or stable archive identifier, and `players` for two distinct player identifiers. All three fields are required. The validator never fetches the source.
- Use a globally unique `match_id` string and a `game_id` string unique within that match. Use the same match ID across camera angles, segments and side swaps. Combine clips for a game into one row. Deduplicate repeated footage during review.
- Assign each match to one of `train`, `validation` or `test` before annotation. Keep all splits in the same file so the validator can detect overlap. A match must keep its split, event, origin and player pair. Preserve the test split for final evaluation.
- Seat 0 goes first. Keep `players`, `decks`, `seats` and `orders` in that order. Deck aliases are `annie`, `kaisa`, `masteryi`, `missfortune`, `sett` and `yasuo`. Use an alias only if the list and selected battlefield match. An inline deck can instead specify `legend`, `champion`, `main`, `runes` and `battlefields`. Supply the three arrays as names repeated for each copy, exclude the chosen copy from `main`, and place the selected battlefield first. Engine deck validation applies. File paths are rejected.

## Labeling one position

Each object in `positions` needs a unique `at` string such as a timestamp plus frame number. A skipped position has only `at` and a nonempty `skip` reason. For a labeled position, include the following information **immediately before the decision**.

| Field | Meaning |
| --- | --- |
| `turn` | Individual turns starting at 1. Seat 0 takes odd turns. |
| `player` | Seat with priority, 0 or 1. In the open main phase this must be the turn player. |
| `seats` | Two seat objects described below. |
| `showdown` | Omit for open main phase. For open focus, supply e.g. `{"field":0,"attacker":0,"passes":1}`. Include the current number of consecutive passes, 0 or 1. The actor holds focus. |
| `action` | A unique legal menu entry or enough of its fields to identify exactly one entry. Include `kind`. |

For both seats, specify `points` and the array of in-play `runes`, each a domain and readiness pair such as `["Fury",true]`. For the deciding player specify `hand` as an array of names. For the opponent supply only `hand_size`.

Include the remaining fields whenever the defaults differ from the recording.

| Seat field | Default and representation |
| --- | --- |
| `champion`, `legend_ready` | Both true. A false champion flag means the chosen copy left its zone. Account for that copy wherever visible. |
| `played`, `scored`, `confront` | Zero cards played this turn, no battlefield indices scored this turn, false. |
| `energy`, `power` | Zero floating energy and an empty mapping of domains to power counts. `Any` and `Spell` are also accepted. |
| `trash` | Empty array of names. |
| `units`, `gear` | Empty arrays. Each object needs a unique positive integer `id`, `name` and Boolean `ready`. Units default to `location` −1 for base, or use 0 or 1 for the providing seat's battlefield. `damage`, `modifier` and `assault` default to zero. `buff`, `stunned` and `gained_ganking` default to false. |
| `hidden` | Empty array. Each entry needs `field` and the `turn` hidden. Include `name` only for the deciding player's cards. |

Use `choices_for_position(decks, position)` to inspect the menu before adding the action. Prefer explicit targets, destination, source and acceleration. Raw numeric indices are unstable across menus and are rejected as labels. The validator rejects unavailable cards, overdrawn zones, illegal actions and ambiguous choices.

Positions are independent. Unseen opponent cards occupy arbitrary compatible slots for card counting and remain masked. The simulator never takes a step from this reconstructed state. A position proves local menu legality only. Use a complete trace or skip decisions involving pending effects, delayed triggers, an active chain, a contested second field or control that cannot be inferred from occupying units. Skip any position with unknown relevant values. A skipped frame never becomes a pass.

## Complete game

Replace `positions` with the fields below and retain the same metadata.

- `orders` contains two objects with `main` and `runes` arrays in **next draw first** order before opening hands. The first four main cards are the opening hand. Each order must match the corresponding validated deck exactly.
- `shuffles` is a chronological array of arrays for all later shuffles of at least two distinct cards, including two different mulligan returns, simultaneous recycles and Burn Out. Give only the shuffled cards in their new draw order. Omit this field when there are no such shuffles.
- `actions` contains every decision, including both mulligans, forced choices, passes and target choices, in simulator order. Each entry needs `player` and `action` with optional `at`. For example, keeping an opening hand is `{"player":0,"action":{"kind":"mulligan","cards":[]}}`. Sort returned names alphabetically as in the legal menu. Resource payment uses the environment's automatic payment mode.
- `winner` is the actual winning seat, 0 or 1. Replay must reach victory within the environment's decision limit with the same winner. Use positions for incomplete games, concessions, or payments and random outcomes that cannot be reconstructed.

For simulator regression tests only, synthetic rows may replace `orders` and `shuffles` with a nonnegative integer `seed`. See [the synthetic round trip](tests/test_demonstrations.py) for a complete example.

## Training boundary

`load_demonstrations(path, split="train")` validates every row before yielding any sample. Each sample is the same player observation returned by `RiftboundEnv` paired with the legal index of the expert choice. Single-option menus are validated and then excluded. The network receives neither source metadata nor the eventual winner, full deck order or the opponent's private hand. Keep raw traces private. Use `inspect_demonstrations(path)` to check coverage and `split="validation"` or `split="test"` to evaluate separately. Synthetic data requires explicit opt-in and should stay separate from reported professional results.

A high held-out action agreement rate measures imitation. Evaluate actual playing strength separately over many games with both starting seats.

## Train and measure agreement

For annotated pro games, run the following from the project directory. Use a separate output folder for each experiment.

```bash
python -m game.demonstrations annotations.jsonl
python -m game.learn --expert annotations.jsonl --clone-epochs 12 --rounds 60 --out runs/expert
python -m game.demonstrations annotations.jsonl --model runs/expert/policy.npz --split test
```

Supervised updates minimize the negative log probability of the annotated choice. Self-play then starts with those weights. Use `--rounds 0` for imitation alone or `--init learning/economy/policy.npz` to start with the provided model. The optimizer starts fresh. The run log gives train and validation action agreement before imitation, after imitation, and after self-play. The separate test command compares the frozen model against untouched labels. Higher top-one agreement and lower mean negative log likelihood indicate a closer match to the annotated choices.

For a local check with the fixture above, add `--include-synthetic` to training and scoring and score the `train` split. Omit that switch on real runs. Protect the training report if the provenance contains identifying information.
