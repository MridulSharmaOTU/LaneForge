"""Publish an offline review of one frozen overnight checkpoint."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time_ns

from . import learn, review_html, reward_html
from .deep import DeepPolicy
from .env import RiftboundEnv
from .review_checks import audit_frames
from .review_data import load_review
from .rewards import load_config
from .train import run_games


def _unfiltered(folder, model, seed):
    """Prefer an honest quiet game to omitting a matchup that rarely sees combat."""
    folder.mkdir(exist_ok=True)
    for i, pair in enumerate(learn.PAIRS):
        env = RiftboundEnv(pair, debug=True)
        path = folder / ("-vs-".join(pair) + ".jsonl")
        for attempt in range(3):
            deal = seed + i + attempt * len(learn.PAIRS)
            with path.open("w", encoding="utf-8") as stream:
                print(json.dumps(dict(decks=pair, seed=deal, max_steps=env.max_steps)), file=stream)
                _, stats = run_games(env, games=1, seed=deal, policy=model, trace=stream)
            if not stats["truncated"]:
                break
        else:
            raise RuntimeError(f"Could not record a complete game for {pair}")


def _verified_entry(path, pair, first_seed):
    # Derive the published manifest from verified traces, including fallback games.
    game = load_review(path)
    frames = game["frames"]
    last = frames[-1]
    attempts, remainder = divmod(game["seed"] - first_seed, len(learn.PAIRS))
    if tuple(game["decks"]) != pair or game["truncated"] or attempts < 0 or remainder:
        raise ValueError(f"Unexpected matchup, seed or result in {path.name}")

    def counts(kind):
        return [sum(f["actor"] == seat and f["action"]["kind"] == kind
                    for f in frames[1:]) for seat in (0, 1)]

    return dict(file=path.name, decks=pair, id=game["id"], seed=game["seed"], attempts=attempts + 1,
                winner=game["winner"], scores=[p["points"] for p in last["state"]["players"]],
                battlefields=[f["name"] for f in last["state"]["fields"]],
                turns=last["turn"], decisions=len(frames) - 1, plays=counts("play"),
                moves=counts("move"), warnings=len(audit_frames(frames)))


def publish(out: Path, model: DeepPolicy, seed: int, weights: dict, round_number: int) -> dict:
    """Stage all artifacts together and preserve earlier reviews on regeneration."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    current, previous = out / "morning", out / "morning.previous"
    if not current.exists() and previous.exists():
        previous.rename(current)  # Recover if the process died between the two renames.

    weights = load_config(weights)
    with TemporaryDirectory(prefix=".morning-", dir=out) as temp:
        stage = Path(temp)
        model.save(stage / "policy.npz")
        frozen = DeepPolicy.load(stage / "policy.npz")
        unfiltered = False
        try:
            learn.record(frozen, stage, seed)
        except RuntimeError as exc:
            if not str(exc).startswith("No complete, active example for "):
                raise
            _unfiltered(stage / "replays", frozen, seed)
            unfiltered = True

        paths = [stage / "replays" / ("-vs-".join(pair) + ".jsonl") for pair in learn.PAIRS]
        entries = [_verified_entry(path, pair, seed + i)
                   for i, (path, pair) in enumerate(zip(paths, learn.PAIRS, strict=True))]
        summary = dict(round=round_number, seed=seed, unfiltered=unfiltered, games=len(entries),
                       decisions=sum(r["decisions"] for r in entries),
                       warnings=sum(r["warnings"] for r in entries))
        manifest = dict(**summary, weights=weights, replays=entries)
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n",
                                             encoding="utf-8")
        (stage / "review.html").write_text(review_html.build(paths), encoding="utf-8")
        (stage / "rewards.html").write_text(reward_html.build(paths, config=weights), encoding="utf-8")

        if previous.exists():
            previous.rename(out / f"morning.previous-{time_ns()}")
        if current.exists():
            current.rename(previous)
        try:
            stage.rename(current)
        except BaseException:
            if previous.exists() and not current.exists():
                previous.rename(current)
            raise
        return summary
