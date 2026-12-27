"""Independent spot checks on recorded state transitions for an offline judge.

These read the event log and both sides of a decision. They neither ask the
engine to generate legal actions nor change the verdict or replay.
"""

from collections import Counter, defaultdict


_PHASES = ("awaken", "beginning", "scoring", "channel", "draw", "main", "ending", "expiration")
_NEXT = dict(zip(("setup", *_PHASES), (*_PHASES, "awaken")))


def _opening(state, warn):
    if len(state["fields"]) != 2 or {f["provided_by"] for f in state["fields"]} != {0, 1}:
        warn("CR 487 · Expected one battlefield from each player.")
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


def _payment(e, before, after, warn):
    seat = e["player"]
    p, q = before["players"][seat], after["players"][seat]
    old = dict(zip(p["rune_ids"], p["runes"]))
    new = dict(zip(q["rune_ids"], q["runes"]))
    spent, returned = set(e["exhausted"]), set(e["recycled"])
    if (len(spent) != len(e["exhausted"]) or any(uid not in old or not old[uid][1] for uid in spent)
            or any(new[uid][1] != (old[uid][1] and uid not in spent) for uid in old.keys() & new.keys())):
        warn("CR 415 · Rune exhaustion differs from the payment record.")
    if returned != old.keys() - new.keys() or len(returned) != len(e["recycled"]):
        warn("CR 417 · Recycled rune IDs differ from the runes that left play.")
    else:
        n = len(p["rune_deck"])
        if (q["rune_deck"][:n] != p["rune_deck"] or
                Counter(q["rune_deck"][n:]) != Counter(old[i][0] + " Rune" for i in returned)):
            warn("CR 417 · Recycled runes should be on the bottom of the rune deck.")


def _timing(frame, before, warn):
    phase = before["turn_phase"]
    events = frame["events"]
    for i, e in enumerate(events):
        if e["kind"] != "phase":
            continue
        if e["phase"] != _NEXT[phase]:
            warn(f"CR 315–317 · Unexpected transition from {phase} to {e['phase']}.")
        phase = e["phase"]
        remaining = events[i+1:]
        if phase == "channel":
            amount = 3 if e["turn"] == 2 else 2
            if not remaining or remaining[0]["kind"] != "channel" or (
                remaining[0]["requested"], remaining[0]["player"], remaining[0]["ready"]
            ) != (amount, e["player"], True):
                warn("CR 315.3, 487.7 · Check the regular Channel Phase.")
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
    if phase != frame["state"]["turn_phase"]:
        warn("CR 315–317 · A turn phase change is missing from the log.")


def audit_frames(frames: list[dict]) -> dict[int, list[str]]:
    """Return possible issues by frame index. Frame zero is the opening deal."""
    warnings = defaultdict(list)
    scored = set()
    _opening(frames[0]["state"], warnings[0].append)
    for n, frame in enumerate(frames[1:], 1):
        before, after = frames[n-1]["state"], frame["state"]
        a, seat = frame["action"], frame["actor"]
        events = frame["events"]
        kinds = [e["kind"] for e in events]
        warn = warnings[n].append
        _timing(frame, before, warn)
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
        ends_combat = ("showdown_close" in kinds and before["showdown"]["combat"]
                       and after["phase"] != "assign")
        if ends_combat or "combat_damage" in kinds or any(e.get("phase") == "expiration" for e in events):
            if "heal_all" not in kinds or any(u["damage"] for u in after["units"]):
                warn("CR 317.2, 468.1 · Check healing across the whole board.")
        scores = [p["points"] for p in before["players"]]
        rune_decks = [list(p["rune_deck"]) for p in before["players"]]
        for i, e in enumerate(events):
            s = e["player"]
            if e["kind"] == "payment":
                _payment(e, before, after, warn)
            elif e["kind"] == "showdown":
                focus = next((x for x in events[i+1:] if x["kind"] == "focus"), {})
                if focus.get("player") != s:
                    warn("CR 345 · Check who received opening Focus.")
            elif e["kind"] == "channel":
                deck = rune_decks[s]
                count = min(e["requested"], len(deck))
                if e["count"] != count or [d + " Rune" for d in e["domains"]] != deck[:count]:
                    warn("CR 431 · Check the number and order of runes channeled.")
                del deck[:count]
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
            warn("CR 469–474 · Point changes differ from scoring and Burn Out events.")
    return {n: list(dict.fromkeys(messages)) for n, messages in warnings.items() if messages}
