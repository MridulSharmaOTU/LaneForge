"""Read-only validation summaries for the Phase 2 save used by search."""

from collections import deque
import json
from pathlib import Path


WINDOW = 20  # checks per window, 600 fresh matches at the default batch size
HEADS = ("game", "match")


def _valid(v):
    if not isinstance(v, dict) or v.get("truncated", 0) != 0:
        return False
    if any(type(v.get(k)) is not int or v[k] <= 0 for k in ("round", "matches", "decisions")):
        return False
    return all(isinstance(v.get(head), dict) and all(
        type(v[head].get(k)) in (float, int) and 0 <= v[head][k] <= 1
        for k in ("brier", "reference_brier")) for head in HEADS)


def _window(checks):
    if not checks:
        return None
    decisions = sum(v["decisions"] for v in checks)
    result = dict(first_round=checks[0]["round"], last_round=checks[-1]["round"],
                  checks=len(checks), matches=sum(v["matches"] for v in checks),
                  decisions=decisions)
    for head in HEADS:
        # Reconstruct the per-decision score. Longer matches supply more rows.
        result[head] = {k: sum(v[head][k] * v["decisions"] for v in checks) / decisions
                        for k in ("brier", "reference_brier")}
    return result


def summary(run: Path, state: dict) -> dict:
    """Use checkpoint counts. Ignore progress ahead of this exact save."""
    saved = state["round"]
    totals = state["totals"]
    latest = state.get("validation")
    limit = saved
    if isinstance(latest, dict) and type(latest.get("round")) is int:
        limit = min(saved, latest["round"])
    checks = deque(maxlen=2 * WINDOW)
    incomplete = False

    def rewind(n):
        # A resumed branch supersedes its earlier version, including any
        # validations later on the abandoned branch.
        while checks and checks[-1]["round"] >= n:
            checks.pop()

    try:
        with (run / "progress.jsonl").open("rb") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:
                    incomplete = True
                    continue
                n = row.get("round") if isinstance(row, dict) else None
                if type(n) is not int or n <= 0:
                    incomplete = True
                    continue
                if n > limit:
                    continue
                if row.get("stage") == "training":
                    rewind(n)
                if "validation" in row:
                    v = row["validation"]
                    if _valid(v) and v["round"] == n:
                        rewind(n)
                        checks.append(v)
                    else:
                        incomplete = True
    except OSError:
        incomplete = True

    # A crash may have occurred between the atomic save and logging the check.
    if _valid(latest) and latest["round"] <= saved:
        rewind(latest["round"])
        checks.append(latest)
    elif latest is not None:
        incomplete = True
    rows = list(checks)
    size = max(1, len(rows) // 2)
    recent, previous = _window(rows[-size:]), _window(rows[-2*size:-size])
    delta = None
    if previous:
        delta = {h: recent[h]["brier"] - previous[h]["brier"] for h in HEADS}
    finished = totals.get("finished", totals.get("matches", 0) - totals.get("truncated", 0))
    return dict(round=saved, matches=finished,
                games=totals.get("games"), truncated=totals.get("truncated", 0),
                partial_history=incomplete, previous=previous, recent=recent, brier_change=delta)


def describe(run: Path, state: dict) -> str:
    result = summary(run, state)
    games = "" if result["games"] is None else f", {result['games']:,} games"
    lines = [f"Phase 2 round {result['round']:,} | {result['matches']:,} completed matches{games}"
             f" | {result['truncated']:,} truncated matches"]
    if result["partial_history"]:
        lines.append("Some history is missing or incomplete. Using available complete checks.")
    if not result["recent"]:
        lines.append("No complete validation at this save. Playing strength is unknown.")
    else:
        lines.append("Validation Brier scores per decision (lower is better, reference in parentheses)")
        for key in ("previous", "recent"):
            w = result[key]
            if w:
                lines.append(f"{key.title()} through round {w['last_round']:,} | {w['matches']:,} matches | "
                             + " | ".join(f"{h} {w[h]['brier']:.4f} ({w[h]['reference_brier']:.4f})"
                                          for h in HEADS))
        if result["brier_change"]:
            lines.append("Change " + " | ".join(f"{h} {d:+.4f}" for h, d in result["brier_change"].items()))
        else:
            lines.append("Only one validation is available. There is no trend yet.")
    lines.append("Validation scores alone cannot establish playing strength. Compare frozen checkpoints on paired deals.")
    return "\n".join(lines)
