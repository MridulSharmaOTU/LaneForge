"""Build a standalone, offline judge's replay viewer for verified JSONL duels."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path

from .decks import CARDS, SUPPORTED
from .review_data import load_review
from .review_checks import audit_frames
from .rules import TOKENS

ASSETS = Path(__file__).with_name("review")
EXAMPLES = ASSETS.parents[1] / "examples"
DEMO = tuple(EXAMPLES / f"{name}.jsonl" for name in ("rivalry", "duel", "showcase"))

# Anchor commentary to the exact verified trace. A different game with the
# same seed (or a re-trained model) must never inherit these annotations.
LANDMARKS = {
    "a1e37f3de1212b83e55086cc03ebd0bf0d54dc09e8a223eb66a3de1e4632efb7": {
        52: "Grove triggers on hold. Follow the extra draw before Channel.",
        91: "Discipline targets Lee Sin at base while Dune Drake’s attack trigger waits.",
        101: "Check assigned damage. Advance once to see four deaths, healing and control.",
    },
    "937e7c55dd9f0193526c86446f0cf48cd4465053849062489f0749b933907cd0": {
        56: "Check Tank assignment before damage goes to Legion Rearguard.",
        88: "Draven and Soaring Scout move together. Both exhaust on commitment.",
        93: "Soaring Scout’s Deathknell must finish before control changes.",
    },
    "b37572960b9e98b0551bf82fde5eb51fababe8a2c4d8885a6da4fd11725019a2": {
        136: "Pakaa Cub attacks alone. Check the Mask of Foresight trigger.",
        272: "A player at seven conquers a single field and draws instead of winning.",
        285: "Wind Wall responds to Hextech Ray. Follow the chain through the final conquest.",
    },
}


def build(paths=DEMO, *, start=0) -> str:
    """Verify and bundle replay data and local assets. No browser network requests."""
    games = []
    for path in paths:
        review = load_review(path)
        if any(other["id"] == review["id"] for other in games):
            raise ValueError(f"Duplicate replay: {path}")
        review["landmarks"] = LANDMARKS.get(review["id"], {})
        review["warnings"] = audit_frames(review["frames"])
        games.append(review)
    if not games or not 0 <= start < len(games[0]["frames"]):
        raise ValueError("Select a valid starting decision in the first game")
    data = {
        "games": games,
        "start": start,
        "cards": {n: asdict(CARDS[n]) for n in sorted(SUPPORTED | TOKENS)},
    }
    # Encode as inert script data, including when local file names contain HTML.
    payload = json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace("<", r"\u003c")

    def resources(name):
        return (ASSETS / name).read_text(encoding="utf-8")

    scripts = "\n".join(resources(f"{part}.js") for part in ("crests", "terrain", "ledger", "review"))
    return (resources("page.html").replace("/*CSS*/", resources("style.css"))
            .replace("/*JS*/", scripts).replace("/*DATA*/", payload))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("traces", nargs="*", type=Path,
                        help="game.train trace files. Defaults to three bundled examples.")
    parser.add_argument("--out", type=Path, default=Path("runs/review.html"))
    parser.add_argument("--start", type=int, help="Initial decision in game 1. Use 0 for setup.")
    args = parser.parse_args(argv)
    start = args.start if args.start is not None else (0 if args.traces else 91)
    try:
        if any(args.out.resolve() == path.resolve() for path in args.traces):
            parser.error("Choose an output separate from your traces")
        if args.out.suffix.lower() != ".html":
            parser.error("Choose an .html output file")
        page = build(args.traces or DEMO, start=start)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(page, encoding="utf-8")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Saved {args.out} with both players’ private cards. For offline review only.")


if __name__ == "__main__":
    main()
