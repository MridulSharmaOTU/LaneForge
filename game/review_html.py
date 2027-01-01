"""Build a standalone, offline judge's replay viewer for verified JSONL duels."""

import argparse
from base64 import b64encode
from dataclasses import asdict
import gzip
from io import BytesIO
from itertools import permutations
import json
from pathlib import Path

from .decks import CARDS, DECK_ALIASES, SUPPORTED
from .review_data import load_review
from .review_checks import audit_frames, audit_setup
from .rules import TOKENS

ASSETS = Path(__file__).with_name("review")
EXAMPLES = ASSETS.parents[1] / "examples" / "replays"
DEMO = tuple(EXAMPLES / f"{a}-vs-{b}.jsonl" for a, b in permutations(DECK_ALIASES, 2))


def _landmarks(frames):
    """Pick review moments from this game, including any custom replay."""
    picks = {}
    for n, frame in enumerate(frames[1:], 1):
        action = frame["action"]
        state = frame["state"]
        previous = frames[n - 1]["state"]
        card = action.get("card")
        if action["kind"] == "play":
            if previous["chain"]:
                top = previous["chain"][-1]["name"]
                picks.setdefault("response", (n, f"{card} responds to {top}. Check priority and resolution order."))
            if action.get("source") == "hidden":
                picks.setdefault("hidden", (n, f"{card} is played from hiding. Check the targets and cost."))
            if action.get("source") == "champion":
                picks.setdefault("champion", (n, f"{card} leaves the champion zone. Check payment and entry."))
        if action["kind"] == "save":
            picks.setdefault("save", (n, f"{card} replaces a death. Compare both boards in Inspect."))
        if action["kind"] == "order":
            picks.setdefault("order", (n, "Multiple triggers await ordering. Follow their placement on the chain."))
        for e in frame["events"]:
            if e["kind"] == "move" and len(e["units"]) > 1:
                picks.setdefault("move", (n, "A group moves together. Check each unit’s route and exhaustion."))
            if e["kind"] == "score" and not e["points"]:
                picks.setdefault("draw", (n, "Check why this conquest gives a draw instead of the final point."))
            if e["kind"] == "combat_damage":
                # Prefer the most populated fight for assignment review.
                field = previous["showdown"]["field"]
                count = sum(u["location"] == field for u in previous["units"])
                if count > picks.get("damage", (None, None, 0))[2]:
                    name = state["fields"][field]["name"]
                    picks["damage"] = (n, f"Combat damage at {name}. Compare assignment and survivors.", count)
    return dict(sorted((n, text) for n, text, *_ in picks.values()))


def build(paths=DEMO, *, start=0) -> str:
    """Verify and bundle replay data and local assets. No browser network requests."""
    return build_games((load_review(path) for path in paths), start=start)


def build_games(games, *, start=0) -> str:
    """Package verified games in order, optionally with matching BO3 metadata.

    A full 30-match export can carry 90 games. Stream one game at a time
    to gzip so callers can free the previous game's private snapshots.
    """
    def encode(value):
        return json.dumps(value, ensure_ascii=False, allow_nan=False,
                          separators=(",", ":")).encode()

    ids = set()
    histories = {}
    buffer = BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", compresslevel=6, mtime=0) as stream:
        stream.write(b'{"games":[')
        for game in games:
            if game["id"] in ids:
                raise ValueError(f"Duplicate replay: {game['id']}")
            frames = game["frames"]
            if not ids and not 0 <= start < len(frames):
                raise ValueError("Select a valid starting decision in the first game")
            if ids:
                stream.write(b",")
            ids.add(game["id"])
            warnings = audit_frames(frames, mode=488 if game.get("match") else 487)
            if game.get("match"):
                history = histories.setdefault(game["match"]["id"], [])
                issues = audit_setup(game, history)
                if issues:
                    warnings.setdefault(0, []).extend(issues)
                history.append((game["match"], game["winner"]))
            stream.write(encode(dict(game, landmarks=_landmarks(frames), warnings=warnings)))
        if not ids:
            raise ValueError("Select a valid starting decision in the first game")
        stream.write(b'],"start":' + encode(start) + b',"cards":')
        stream.write(encode({n: asdict(CARDS[n]) for n in sorted(SUPPORTED | TOKENS)}))
        stream.write(b"}")
    payload = b64encode(buffer.getvalue()).decode("ascii")

    def resources(name):
        return (ASSETS / name).read_text(encoding="utf-8")

    scripts = "\n".join(resources(f"{part}.js") for part in ("crests", "terrain", "ledger", "matches", "review"))
    return (resources("page.html").replace("/*CSS*/", resources("style.css"))
            .replace("/*JS*/", scripts).replace("/*DATA*/", payload))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("traces", nargs="*", type=Path,
                        help="game.train trace files. Defaults to all 30 Origins matchups.")
    parser.add_argument("--out", type=Path, default=Path("runs/review.html"))
    parser.add_argument("--start", type=int, default=0,
                        help="Initial decision in game 1. Defaults to setup.")
    args = parser.parse_args(argv)
    try:
        if any(args.out.resolve() == path.resolve() for path in args.traces):
            parser.error("Choose an output separate from your traces")
        if args.out.suffix.lower() != ".html":
            parser.error("Choose an .html output file")
        page = build(args.traces or DEMO, start=args.start)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(page, encoding="utf-8")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Saved {args.out} with both players’ private cards. For offline review only.")


if __name__ == "__main__":
    main()
