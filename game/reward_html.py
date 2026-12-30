"""Build an offline reward tuner for a folder of verified LaneForge JSONL games."""

import argparse
from base64 import b64encode
import gzip
import json
from pathlib import Path

from . import rewards
from .review_data import load_review
from .review_html import ASSETS, DEMO, EXAMPLES

# Keep the inputs to the replay viewer's action descriptions and relevant
# outcomes, without embedding full private snapshots or the legal menus.
EVENTS = {
    "move", "assign", "bonus_point", "burn_out", "score", "victory",
    "draw", "recover", "return", "discard", "damage", "kill", "combat_result",
    "expire", "resolve", "counter", "enter",
}


def _frame(frame, units):
    state = frame["state"]
    return dict(
        turn=frame["turn"], actor=frame["actor"], action=frame["action"], units=units,
        events=[event for event in frame["events"] if event["kind"] in EVENTS],
        state=dict(
            turn_player=state["turn_player"], moving=state["moving"],
            fields=[dict(name=f["name"]) for f in state["fields"]],
            players=[dict(legend=p["legend"], points=p["points"], gear=p["gear"])
                     for p in state["players"]],
            units=[dict(name=u["name"], id=u["id"]) for u in state["units"]],
            chain=[dict(name=c["name"], spell_id=c.get("spell_id")) for c in state["chain"]],
        ),
    )


def _setups(game, ledger):
    """Shortcuts to each score and any affected spending in a verified game."""
    frames = game["frames"]
    for seat, setup in enumerate(ledger.pending):
        if not setup:
            continue
        won = seat == game["winner"]
        turn = frames[-1]["turn"]
        if ledger.confirmed == (seat, setup.index):
            result = "Decisive hold"
        elif won and turn == setup.turn:
            result = "Same-turn win"
        elif won and turn == setup.next_turn and setup.holds == 2:
            result = "Two holds"
        elif won and turn == setup.next_turn and len({
                e["field"] for f in frames[setup.index + 1:] for e in f["events"]
                if e["turn"] == turn and e["player"] == seat and e.get("method") == "conquer"
        }) == 2:
            result = "Double conquest"
        elif game["truncated"]:
            result = "Unfinished"
        else:
            result = "No decisive hold"
        yield dict(seat=seat, index=setup.index, result=result, threat=setup.double_threat,
                   cost=sum(amount for _, amount in setup.payments),
                   excess=sorted({i for s, i, _ in ledger.excess if s == seat}))


def _game(path):
    game = load_review(path)
    frames = game["frames"]
    game["goal"] = frames[0]["state"]["goal"]
    arenas = sum(f["name"] == "The Arena's Greatest" for f in frames[0]["state"]["fields"])
    game["tiers"] = {point: rewards.point_key(point, game["goal"], arenas)
                     for point in range(arenas + 1, game["goal"] - 1)}
    ledger = rewards.review_ledger(frames)
    game["setups"] = sorted(_setups(game, ledger), key=lambda item: item["index"])
    game["frames"] = [_frame(f, units)
                      for f, units in zip(frames, ledger.settled(), strict=True)]
    return game


def build(paths=DEMO, *, config=None) -> str:
    """Verify games and attach the same raw units used by the Python trainer."""
    weights = rewards.load_config(config)
    games = [_game(path) for path in paths]
    if not games:
        raise ValueError("No JSONL replays found")
    if len({game["id"] for game in games}) != len(games):
        raise ValueError("Duplicate replay")
    raw = json.dumps(dict(games=games, weights=weights), ensure_ascii=False,
                     separators=(",", ":"), allow_nan=False).encode()
    payload = b64encode(gzip.compress(raw, compresslevel=6, mtime=0)).decode("ascii")

    def read(name):
        return (ASSETS / name).read_text(encoding="utf-8")

    scripts = "\n".join(read(f"{part}.js") for part in ("crests", "ledger", "rewards"))
    return (read("rewards.html").replace("/*CSS*/", read("rewards.css"))
            .replace("/*JS*/", scripts).replace("/*DATA*/", payload))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replays", type=Path, default=EXAMPLES,
                        help="Directory of JSONL games or a single trace")
    parser.add_argument("--config", type=Path, help="Initial reward weights in JSON")
    parser.add_argument("--out", type=Path, default=Path("runs/rewards.html"))
    args = parser.parse_args(argv)
    try:
        paths = (sorted(args.replays.glob("*.jsonl")) if args.replays.is_dir()
                 else [args.replays])
        if args.out.suffix.lower() != ".html" or any(
            args.out.resolve() == src.resolve() for src in [*paths, args.config] if src
        ):
            parser.error("Choose a separate .html output file")
        page = build(paths, config=args.config)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(page, encoding="utf-8")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Saved {len(paths)} verified games to {args.out}. Offline review only.")


if __name__ == "__main__":
    main()
