"""Reconstruct recorded match decisions before exporting omniscient, offline reviews."""

from hashlib import sha256
import json
from pathlib import Path

from .benchmark import PAIRS
from .match import Match
from .overnight_state import _replace, write_json
from .phase_play import rollout
from .review_data import _snapshot
from .review_html import build_games


def _json(o):
    return json.dumps(o, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _frame(env, obs, actor=None, action=None, index=None, legal=()):
    return dict(turn=obs["turn"], player=obs["player"], state=_snapshot(env.game, obs),
                action=action, actor=actor, index=index, legal=legal, events=env.game.events.copy())


def _check_search(search, legal):
    """Certify the menu and counts, never embed sampled hands or rollout paths.

    As with the evaluator, estimates are reported by the model. Replaying the
    chosen action checks its legality, not the accuracy of the estimates.
    """
    def probability(q):
        return type(q) in (int, float) and 0 <= q <= 1

    counters = ("simulations", "turns", "max_depth")
    if (not isinstance(search, dict) or set(search) != {*counters, "actions"}
            or any(type(search[k]) is not int or search[k] < 1 for k in counters)
            or not isinstance(search["actions"], list) or len(search["actions"]) != len(legal)):
        raise ValueError("Invalid search summary")
    visits = prior = 0
    for item, action in zip(search["actions"], legal, strict=True):
        if (not isinstance(item, dict) or set(item) != {"action", "prior", "visits", "value"}
                or _json(item["action"]) != _json(action)):
            raise ValueError("Search alternatives do not match the legal menu")
        count, value = item["visits"], item["value"]
        if (type(count) is not int or count < 0 or not probability(item["prior"])
                or (not probability(value) if count else value is not None)):
            raise ValueError("Invalid visits, match estimate or prior in search results")
        visits += count
        prior += item["prior"]
    if visits != search["simulations"] or abs(prior - 1) > 1e-4:
        raise ValueError("Inconsistent search totals")


def verify(trace):
    """Never trust a stored swap, starter, score, legal index, or position."""
    analysis = trace.get("analysis")
    if analysis is not None:
        keys = ("round", "trained_matches", "simulations", "turns")
        if (not isinstance(analysis, dict) or set(analysis) != {*keys, "search_mode"}
                or analysis["search_mode"] != "tree"
                or any(type(analysis[k]) is not int or analysis[k] < 1 for k in keys)):
            raise ValueError("Invalid analysis metadata")
    players = trace["players"]
    seed = trace["seed"]
    if type(trace["learn_fields"]) is not bool:
        raise ValueError("Expected Boolean field mode")
    m = Match(players, learn_fields=trace["learn_fields"], debug=True)
    obs = m.reset(seed)
    uid = sha256(_json(trace).encode()).hexdigest()
    games = []
    choices = []
    frames = None
    for step, row in enumerate(trace["steps"], 1):
        a, i = obs["actions"], row["index"]
        if (type(i) is not int or not 0 <= i < len(a) or row["phase"] != obs["phase"]
                or type(row["player"]) is not int or row["player"] != obs["player"]
                or _json(row["action"]) != _json(a[i])):
            raise ValueError(f"Decision {step} does not match the legal menu")
        estimate = row["evaluation"]
        if len(estimate) != 2 or any(type(q) not in (int, float) or not 0 <= q <= 1 for q in estimate):
            raise ValueError("Invalid win estimate")
        if "search" in row:
            if obs["phase"] != "play":
                raise ValueError("Search results require an in-game decision")
            _check_search(row["search"], a)
        if obs["phase"] == "play":
            if frames is None:
                order = (m.starter, 1 - m.starter)
                meta = dict(id=uid, number=m.number, players=players, score=list(m.wins),
                            starter=m.starter, chooser=m.chooser, fields=list(m.fields),
                            swaps=[{"in": dict(m.ins[s]), "out": dict(m.outs[s])} for s in (0, 1)],
                            choices=choices, learn_fields=m.learn_fields,
                            seen=obs["prior_seen"], unused=[list(fs) for fs in m.available])
                if analysis is not None:
                    meta["analysis"] = analysis
                choices = []
                frames = [_frame(m.duel, obs["duel"])]
                game = dict(id=sha256(f"{uid}/{m.number}".encode()).hexdigest(),
                            seed=m.deal, decks=[players[p] for p in order], match=meta,
                            truncated=False, frames=frames)
            duel = m.duel
            actor = obs["duel"]["player"]
            after, _, _, cut, info = m.step(i)
            if cut:
                raise ValueError("Incomplete game in review")
            # The match may already have moved to setup. The completed game
            # still owns its private zones and terminal frame.
            end = "game_winner" in info
            final = duel.observe() if end else after["duel"]
            frame = _frame(duel, final, actor, a[i], i, a)
            frame["evaluation"] = dict(actor=actor, game=estimate[0], match=estimate[1])
            if "search" in row:
                frame["search"] = row["search"]
            frames.append(frame)
            if end:
                game["winner"] = duel.game.winner
                games.append(game)
                frames = None
            obs = after
        else:
            choices.append(dict(phase=obs["phase"], player=obs["player"],
                                action=a[i], evaluation=estimate))
            obs, *_ = m.step(i)
    if m.winner is None or _json(m.winner) != _json(trace["winner"]) or _json(m.wins) != _json(trace["score"]):
        raise ValueError("Missing or incorrect match result")
    return games


def export(folder, model, seed, learn_fields=False, *, count=30, opponent=None, round_number=0):
    """Build from frozen policies, separate from optimization and held-out metrics."""
    out = Path(folder)
    out.mkdir(exist_ok=True, parents=True)
    if not 1 <= count <= len(PAIRS):
        raise ValueError("Choose 1 to 30 matches")
    games = []
    for j, pair in enumerate(PAIRS[:count]):
        # No filtering on who wins, combat, number of swaps, or match length.
        for attempt in range(128):
            trace, _ = rollout(pair, seed+j+30*attempt, model, learn_fields,
                               record=True, opponent=opponent, require_opener=0)
            if trace:
                break
        if trace is None:
            raise RuntimeError(f"Could not record a complete match for {pair}")
        games.append(trace)
    return publish(out, games, round_number)


def publish(out, traces, round_number=0):
    html = build_games(g for t in traces for g in verify(t))
    manifest = dict(round=round_number, matches=len(traces),
                    games=sum(sum(t["score"]) for t in traces),
                    sweeps=sum(sum(t["score"]) == 2 for t in traces))
    # No unbounded accumulation of trace directories in an unattended session.
    payload = "".join(_json(t)+"\n" for t in traces).encode()
    _replace(out/"matches.jsonl", lambda f: f.write(payload))
    _replace(out/"review.html", lambda f: f.write(html.encode("utf-8")))
    write_json(out/"manifest.json", manifest)
    return manifest
