"""Independent spot checks on recorded state transitions for an offline judge.

These read the event log and both sides of a decision. They neither ask the
engine to generate legal actions nor change the verdict or replay.
"""

from collections import Counter, defaultdict


_PHASES = ("awaken", "beginning", "scoring", "channel", "draw", "main", "ending", "expiration")
_NEXT = dict(zip(("setup", *_PHASES), (*_PHASES, "awaken")))


def audit_setup(game, history):
    """Check BO3 metadata against registration, prior results and the deal.

    Keep only prior setup records and local winners. The full private frames
    are not needed to follow play order or battlefield use between games.
    """
    from .match import registration

    issues = []
    m = game["match"]
    opening = game["frames"][0]["state"]
    # Seat zero starts each individual game, including when player one
    # starts several games in succession by choice of the previous loser.
    winners = [prev["starter"] ^ winner for prev, winner in history if winner is not None]
    tally = [winners.count(p) for p in (0, 1)]
    if (list(m["score"]) != tally or m["number"] != len(history) + 1 or 2 in tally
            or any(prev["players"] != m["players"] for prev, _ in history)):
        issues.append("CR 488.6 · Check the match score, players and game number.")
    starts = [(c["player"], c["action"]["kind"]) for c in m.get("choices", ())
              if c["phase"] == "start"]
    decision = "first" if m["chooser"] == m["starter"] else "second"
    if (opening["turn_player"] != 0 or (winners and m["chooser"] != 1 - winners[-1])
            or ("choices" in m and starts != [(m["chooser"], decision)])):
        issues.append("Check the starting player and who chose the order.")
    for p, name in enumerate(m["players"]):
        reg = registration(name)
        seat = p ^ m["starter"]
        player = opening["players"][seat]
        if (game["decks"][seat] != name or player["legend"] != reg.deck.legend
                or player["champion"] != reg.deck.champion
                or Counter(player["rune_deck"]) != Counter(reg.deck.runes)):
            issues.append(f"CR 103, 111–114 · Check {name}’s registered legend, champion and runes.")
        used = {prev["fields"][p] for prev, winner in history if winner is not None}
        remaining = set(reg.plan) - used
        if (m["fields"][p] not in remaining or set(m["unused"][p]) != remaining
                or opening["fields"][seat]["name"] != m["fields"][p]):
            issues.append(f"CR 488.5 · Check {name}’s choice of an unused battlefield.")
        changes = m["swaps"][p]
        added, removed = Counter(changes["in"]), Counter(changes["out"])
        main = Counter(reg.deck.main)
        dealt = Counter(player["hand"]) + Counter(player["deck"])
        if ((m["number"] == 1 and (added or removed)) or added.total() != removed.total()
                or not added <= Counter(reg.reserve) or not removed <= main
                or added & removed or dealt != main - removed + added):
            issues.append(f"Check {name}’s sideboard exchanges and opening main deck.")
    return issues


def _opening(state, warn, mode):
    if len(state["fields"]) != 2 or {f["provided_by"] for f in state["fields"]} != {0, 1}:
        warn(f"CR {mode} · Expected one battlefield from each player.")
    for p in state["players"]:
        if not p["champion"] or not p["legend"] or len(p["hand"]) != 4:
            warn("CR 111–116 · Check the opening hand, legend and chosen champion.")
        if len(p["deck"]) + len(p["hand"]) + 1 < 40 or len(p["rune_deck"]) != 12:
            warn("CR 103 · Check main or rune deck size.")


def _move(frame, before, warn):
    a, seat, after = frame["action"], frame["actor"], frame["state"]
    ids = list(before["moving"])
    if a["kind"] != "commit":
        ids.append(a["target"])
    dest = a["destination"]
    moves = [e for e in frame["events"] if e["kind"] == "move"]
    old = {u["id"]: u for u in before["units"]}
    new = {u["id"]: u for u in after["units"]}
    if (seat != before["turn_player"] or before["phase"] not in ("main", "group")
            or (before["moving"] and dest != before["destination"]) or len(set(ids)) != len(ids)):
        warn("CR 144 · Check standard move timing and group destination.")
    for uid in ids:
        u = old.get(uid)
        if not u or u["owner"] != seat or not u["ready"]:
            warn(f"CR 144.2 · Unit #{uid} was not a ready friendly mover.")
            continue
        loc = u["location"]
        if (loc == dest or (loc != -1 and dest != -1 and not u["ganking"])
                or (loc != -1 and dest == -1 and before["fields"][loc]["name"] == "Vilemaw's Lair")):
            warn(f"CR 144.4 · Check the route for unit #{uid}.")
    if after["moving"]:
        if moves or old != new or list(after["moving"]) != ids:
            warn("CR 144.3 · Check for movement or exhaustion before commitment.")
        return
    if (len(moves) != 1 or list(moves[0]["units"]) != ids or moves[0]["player"] != seat
            or moves[0]["destination"] != dest):
        warn("CR 144.3 · Committed move differs from the declared group.")
    for uid in ids:
        # A unit can lose a Might bonus on leaving and die during cleanup.
        if uid in new and (new[uid]["ready"] or new[uid]["location"] != dest):
            warn(f"CR 144 · Check exhaustion and destination for unit #{uid}.")


def _runes(before, after, events, warn):
    """Follow payment, readying and channels in event order, even across a turn."""
    for seat, p in enumerate(before["players"]):
        q = after["players"][seat]
        runes = {uid: tuple(pair) for uid, pair in zip(p["rune_ids"], p["runes"])}
        observed = {uid: tuple(pair) for uid, pair in zip(q["rune_ids"], q["runes"])}
        fresh = iter([uid for uid in q["rune_ids"] if uid not in runes])
        deck = list(p["rune_deck"])  # Top first.
        own = [e for e in events if e["player"] == seat]
        for i, e in enumerate(own):
            kind = e["kind"]
            if kind == "recycle_rune":
                # Sigil of the Storm returns the chosen rune without using its Add ability.
                entry = runes.pop(e["rune"], None)
                if not entry or entry[0] != e["domain"]:
                    warn("CR 417 · Check the rune chosen for recycling.")
                if entry:
                    deck.append(entry[0] + " Rune")
            elif kind == "payment" or (kind == "add" and e.get("rune") is not None):
                if kind == "payment":
                    spent, returned = e["exhausted"], e["recycled"]
                else:
                    spent, returned = ((e["rune"],), ()) if e["mode"] == "energy" else ((), (e["rune"],))
                for uid in spent:
                    if uid not in runes or not runes[uid][1]:
                        warn("CR 415 · Only ready runes can be exhausted for energy.")
                    else:
                        runes[uid] = (runes[uid][0], False)
                if returned:
                    # CR 417.5.a permits either order for simultaneous returns.
                    # A paid rune can be channeled again in this very frame.
                    future = [d + " Rune" for x in own[i+1:] if x["kind"] == "channel"
                              for d in x["domains"]] + list(q["rune_deck"])
                    batch = future[len(deck):len(deck) + len(returned)]
                    if len(set(returned)) != len(returned) or not set(returned) <= runes.keys():
                        warn("CR 417 · A recycled rune ID was missing or repeated.")
                    else:
                        recycled = [runes.pop(uid)[0] + " Rune" for uid in returned]
                        if Counter(recycled) != Counter(batch):
                            warn("CR 417 · Recycled runes should be on the bottom of the rune deck.")
                        deck.extend(batch)
            elif kind == "phase" and e["phase"] == "awaken":
                runes = {uid: (domain, True) for uid, (domain, _) in runes.items()}
            elif kind == "ready_rune":
                uid = e["rune"]
                if uid not in runes:
                    warn("CR 416 · Check the identity of the rune readied.")
                else:
                    runes[uid] = (runes[uid][0], True)
            elif kind == "channel":
                count = min(e["requested"], len(deck))
                if e["count"] != count or [d + " Rune" for d in e["domains"]] != deck[:count]:
                    warn("CR 431 · Check the number and order of runes channeled.")
                del deck[:count]
                for domain in e["domains"]:
                    uid = next(fresh, None)
                    if uid is None:
                        warn("CR 431 · Each channeled rune needs a fresh identity.")
                    else:
                        runes[uid] = (domain, e["ready"])
        if deck != list(q["rune_deck"]) or runes.keys() != observed.keys():
            warn("CR 417, 431 · Check which runes changed zones and in which order.")
        if any(runes[uid] != observed[uid] for uid in runes.keys() & observed.keys()):
            warn("CR 415, 416, 431 · Rune status differs from payment, readying or channel events.")


def _healing(before, after, events, kinds, warn):
    # Death replacements suspend cleanup after simultaneous combat damage.
    # Require the heal when the last replacement is settled, before the result.
    prior = before["showdown"]
    next_fight = after["showdown"]
    combat = prior and prior["combat"] and (
        prior["stage"] == "healing" or "combat_damage" in kinds or
        ("showdown_close" in kinds and after["phase"] != "assign")
    )
    pending = (after["phase"] == "replacement" and next_fight and next_fight["stage"] == "healing")
    expiry = any(e.get("phase") == "expiration" for e in events)
    if combat and not pending:
        end = next((i for i, e in enumerate(events)
                    if e["kind"] == "combat_result" or e.get("phase") == "expiration"), len(events))
        if "heal_all" not in kinds[:end]:
            warn("CR 317.2, 468.1 · Check healing across the whole board.")
    if (expiry or (combat and not pending)) and any(u["damage"] for u in after["units"]):
        warn("CR 317.2, 468.1 · Check healing across the whole board.")


def _first_turn(state, event):
    # An additional turn can postpone the second player's first regular turn.
    if "turns_taken" in state:
        return state["turns_taken"][event["player"]] == 1
    return event["turn"] in (1, 2)


def _timing(frame, before, warn, mode):
    phase = before["turn_phase"]
    events = frame["events"]
    extra = list(before.get("extra_turns", ()))
    after = frame["state"]
    for i, e in enumerate(events):
        if e["kind"] == "extra_turn":
            extra.insert(0, e["player"])
        if e["kind"] != "phase":
            continue
        if e["phase"] != _NEXT[phase]:
            warn(f"CR 315–317 · Unexpected transition from {phase} to {e['phase']}.")
        phase = e["phase"]
        remaining = events[i+1:]
        if phase == "awaken" and extra:
            if extra.pop(0) != e["player"]:
                warn("CR 734–738 · Check the next extra turn.")
        elif phase == "channel":
            amount = 3 if _first_turn(after, e) and e["turn"] != 1 else 2
            if not remaining or remaining[0]["kind"] != "channel" or (
                remaining[0]["requested"], remaining[0]["player"], remaining[0]["ready"]
            ) != (amount, e["player"], True):
                warn(f"CR 315.3, {mode}.7 · Check the regular Channel Phase.")
        elif phase == "draw":
            draw = next((x for x in remaining if x["kind"] != "burn_out"), {})
            if draw.get("kind") != "victory" and (
                draw.get("kind"), draw.get("player"), draw.get("count")
            ) != ("draw", e["player"], 1):
                warn("CR 315.4 · Check the regular Draw Phase.")
        elif phase == "expiration":
            cleanup = [x["kind"] for x in remaining if x["kind"] != "kill"]
            if cleanup[:3] != ["heal_all", "expire", "empty_pools"]:
                warn("CR 317.2 · Check healing, expiration and rune pool order.")
    if extra != list(after.get("extra_turns", ())):
        warn("CR 734–738 · Check the additional turn queue.")
    if phase != after["turn_phase"]:
        warn("CR 315–317 · A turn phase change is missing from the log.")


def audit_frames(frames: list[dict], *, mode=487) -> dict[int, list[str]]:
    """Return possible issues by frame index. Frame zero is the opening deal."""
    warnings = defaultdict(list)
    scored = set()
    arena_points = Counter()
    arenas = sum(f["name"] == "The Arena's Greatest" for f in frames[0]["state"]["fields"])
    _opening(frames[0]["state"], warnings[0].append, mode)
    for n, frame in enumerate(frames[1:], 1):
        before, after = frames[n-1]["state"], frame["state"]
        a, seat = frame["action"], frame["actor"]
        events = frame["events"]
        kinds = [e["kind"] for e in events]
        warn = warnings[n].append
        _timing(frame, before, warn, mode)
        if a["kind"] == "mulligan":
            p, q = before["players"][seat], after["players"][seat]
            m = len(a["cards"])
            hand = Counter(p["hand"]) - Counter(a["cards"]) + Counter(p["deck"][:m])
            if (m > 2 or Counter(q["hand"]) != hand or q["deck"][:len(p["deck"])-m] != p["deck"][m:]
                    or Counter(q["deck"][len(p["deck"])-m:]) != Counter(a["cards"])):
                warn("CR 117 · Check the redraw and cards returned to the bottom.")
        elif a["kind"] in ("move", "join", "commit"):
            _move(frame, before, warn)
        elif a["kind"] == "pass":
            fight = before["showdown"]
            second = before["passed_priority"] if before["chain"] else fight["passes"]
            if seat != before["priority"] or (not second and after["priority"] != 1 - seat):
                warn("CR 338–348 · Check priority transfer after passing.")
            if not before["chain"] and bool(second) != ("showdown_close" in kinds):
                warn("CR 348 · Check consecutive Focus passes.")
        _healing(before, after, events, kinds, warn)
        _runes(before, after, events, warn)
        scores = [p["points"] for p in before["players"]]
        for i, e in enumerate(events):
            s = e["player"]
            if e["kind"] == "showdown":
                focus = next((x for x in events[i+1:] if x["kind"] == "focus"), {})
                if focus.get("player") != s:
                    warn("CR 345 · Check who received opening Focus.")
            elif e["kind"] == "bonus_point":
                arena_points[e["turn"]] += 1
                if (e["card"] != "The Arena's Greatest" or e["points"] != 1
                        or not _first_turn(after, e) or arena_points[e["turn"]] > arenas
                        or s != before["turn_player"] or before["turn_phase"] != "beginning"):
                    warn("CR 315.2 · Check the recipient and timing of The Arena’s Greatest.")
                scores[s] += e["points"]
            elif e.get("phase") == "scoring" and _first_turn(after, e):
                if arena_points[e["turn"]] != arenas:
                    warn("CR 315.2 · Each copy of The Arena’s Greatest grants one point before scoring.")
            elif e["kind"] == "score":
                key = (e["turn"], s, e["field"])
                if key in scored:
                    warn("CR 472 · This player scored the same field twice this turn.")
                scored.add(key)
                final = scores[s] >= before["goal"] - 1
                both = (e["turn"], s, 1 - e["field"]) in scored
                if e["points"] != int(e["method"] == "hold" or not final or both):
                    warn("CR 473 · Check final-point scoring versus drawing a card.")
                scores[s] += e["points"]
            elif e["kind"] == "burn_out":
                scores[1-s] += e["points"]
        if scores != [p["points"] for p in after["players"]]:
            warn("CR 469–474 · Point changes differ from scoring, battlefield bonuses and Burn Out events.")
    return {n: list(dict.fromkeys(messages)) for n, messages in warnings.items() if messages}
