"""Verified, omniscient snapshots for offline review only. Never feed these to a policy."""

from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

from .engine import Duel
from .env import RiftboundEnv
from .replay import replay


def _snapshot(game: Duel, obs: dict) -> dict:
    """Copy both seats' private zones. The next card to draw is first in each list."""
    state = obs["state"]
    players = [
        dict(view, hand=p.hand.copy(), deck=p.deck[::-1], rune_deck=p.rune_deck[::-1])
        for view, p in zip(state["players"], game.players, strict=True)
    ]
    fields = [
        dict(view, hidden=field.hidden.copy())
        for view, field in zip(state["fields"], game.fields, strict=True)
    ]
    return dict(state, players=players, fields=fields)


def load_review(path: str | Path) -> dict:
    """Return setup followed by one frame after each verified decision.

    A frame's actor, legal menu, index and action refer to the preceding board.
    Its events are the effects of that choice in execution order. Its player
    is the next decision maker, or None once the episode ends.
    """
    raw = Path(path).read_text(encoding="utf-8")
    replay(StringIO(raw))  # Reject altered or incomplete traces before revealing any data.
    rows = [json.loads(line) for line in StringIO(raw)]
    header, result = rows[0], rows[-1]
    # Keep bookmarks stable across changes in JSON whitespace and key order.
    canonical = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
    env = RiftboundEnv(decks=header["decks"], max_steps=header["max_steps"], debug=True)
    obs = env.reset(header["seed"])
    frames = [dict(turn=obs["turn"], player=obs["player"], state=_snapshot(env.game, obs),
                   action=None, actor=None, index=None, legal=[], events=env.game.events.copy())]
    for row in rows[1:-1]:
        actor, legal, index = obs["player"], list(obs["actions"]), row["index"]
        obs, _, _, _, info = env.step(index)
        frames.append(dict(turn=obs["turn"], player=obs["player"], state=_snapshot(env.game, obs),
                           action=legal[index], actor=actor, index=index, legal=legal,
                           events=list(info["events"])))
    return dict(id=sha256(canonical).hexdigest(), seed=header["seed"], decks=header["decks"],
                winner=result["winner"], truncated=result["truncated"], frames=frames)
