"""Build an offline BO3 validation and activity report from Phase 2 logs."""

import argparse
from collections import Counter
import json
import math
from pathlib import Path

from .search_progress import HEADS, _valid, _window


def _history(run, state):
    """Reconstruct the active branch through status.json without loading policies."""
    end = state["round"]
    latest = state.get("validation")
    if _valid(latest):
        end = min(end, latest["round"])
    rows = []
    partial = False

    def rewind(n):
        while rows and rows[-1]["round"] >= n:
            rows.pop()

    try:
        with (run / "progress.jsonl").open("rb") as history:
            for raw in history:
                try:
                    row = json.loads(raw)
                except ValueError:
                    partial = True
                    continue
                n = row.get("round") if isinstance(row, dict) else None
                if type(n) is not int or n <= 0:
                    partial = True
                    continue
                if n > end:
                    continue
                if row.get("stage") == "training":
                    rewind(n)
                if "validation" in row:
                    v = row["validation"]
                    if _valid(v) and v["round"] == n:
                        rewind(n)
                        rows.append(row)
                    else:
                        partial = True
    except FileNotFoundError:
        partial = True
    # The latest validation may have been written before the final log line.
    # The status totals only describe the status round.
    if _valid(latest) and latest["round"] == end:
        totals = state["totals"] if end == state["round"] else (
            rows[-1].get("totals") if rows and rows[-1]["round"] == end else None)
        rewind(end)
        rows.append(dict(round=end, validation=latest, totals=totals))
    elif latest is not None:
        partial = True
    if not rows:
        raise ValueError("No completed validation batches in this run")
    return rows, partial


def _calibration(checks, head):
    """Pool by probability band. Phase 2 omits empty bins in each check."""
    groups = [[0, 0., 0.] for _ in range(10)]
    for check in checks:
        total = 0
        for b in check[head].get("calibration", []):
            n, p, y = b["count"], b["predicted"], b["observed"]
            if type(n) is not int or n <= 0 or not (0 <= p <= 1 and 0 <= y <= 1):
                raise ValueError("Invalid calibration data")
            group = groups[min(9, int(p*10))]
            group[0] += n
            group[1] += p*n
            group[2] += y*n
            total += n
        if total != check["decisions"]:
            return None
    bands = [dict(band=i, count=n, predicted=p/n, observed=y/n)
             for i, (n, p, y) in enumerate(groups) if n]
    return dict(bands=bands, gap=sum(abs(p-y) for _, p, y in groups)/sum(n for n, _, _ in groups))


def _activity(end, start):
    if not end or start is None:
        return None
    delta = Counter(end)
    delta.subtract(start)
    games, matches = delta["games"], delta["matches"]
    # The trainer retains partial counters on a time limit. There is no
    # reliable denominator for per-game activity in that case.
    if games <= matches or matches <= 0 or delta["truncated"] or min(delta.values()) < 0:
        return None
    return dict(matches=matches, plays=delta["plays"]/games, moves=delta["moves"]/games,
                choices=delta["choices"]/games, second=delta["chose_second"]/games,
                swaps=delta["swaps"]/(2*(games-matches)), sweeps=delta["sweeps"]/matches)


def summarize(run: Path, window=200):
    if type(window) is not int or window < 1:
        raise ValueError("Choose a positive number of checks per window")
    state = json.loads((run / "status.json").read_text(encoding="utf-8"))
    rows, partial = _history(run, state)
    count = len(rows)
    window = min(window, max(1, count//2))
    # Align to the end so the last two windows have equal sample budgets.
    windows = []
    for end in reversed(range(count, 0, -window)):
        start = max(0, end-window)
        block = rows[start:end]
        w = _window([r["validation"] for r in block])
        totals = block[-1].get("totals")
        w["activity"] = _activity(totals, rows[start-1].get("totals") if start else {})
        windows.append(w)

    recent = [r["validation"] for r in rows[-window:]]
    best = state.get("best")
    saved = None
    if best:
        for i, row in enumerate(rows):
            if row["round"] == best["round"]:
                checks = [r["validation"] for r in rows[max(0, i+1-window):i+1]]
                saved = dict(round=row["round"], matches=checks[-1]["matches"],
                             brier=checks[-1]["match"]["brier"], window=_window(checks))
                break
    return dict(round=state["round"], totals=state["totals"], partial=partial,
                live=state.get("saved_round", state["round"]) != state["round"],
                fields=state.get("learn_fields"), windows=windows, saved=saved,
                calibration={h: _calibration(recent, h) for h in HEADS})


def _chart(windows):
    """Evenly spaced batches. The partially filled first window has its own point."""
    values = [w[h]["brier"] for w in windows for h in HEADS]
    low, high = math.floor(min(values)*100)/100, math.ceil(max(values)*100)/100
    high = max(high, low + .02)

    def x(i):
        return 58 + 738*i/max(1, len(windows)-1)

    def y(v):
        return 200 - (v-low)*180/(high-low)

    parts = ['<svg role="img" aria-label="Game and match prediction error by validation window" '
             'viewBox="0 0 812 248">']
    for j in range(5):
        v = low + j*(high-low)/4
        parts.append(f'<path d="M58 {y(v):.1f}h738" stroke="#dbe2de"/>'
                     f'<text x="0" y="{y(v)+5:.1f}">{v:.3f}</text>')
    for head in HEADS:
        pts = ' '.join(f'{x(i):.1f},{y(w[head]["brier"]):.1f}' for i,w in enumerate(windows))
        parts.append(f'<polyline points="{pts}" stroke="var(--{head})" stroke-width="3" '
                     'stroke-linejoin="round" fill="none"/>')
        for i, w in enumerate(windows):
            brier = w[head]["brier"]
            parts.append(f'<circle cx="{x(i):.1f}" cy="{y(brier):.1f}" r="3" fill="var(--{head})">'
                         f'<title>Round {w["last_round"]:,} · {head} {brier:.5f}</title></circle>')
    for i in sorted({0, len(windows)//2, len(windows)-1}):
        align = "start" if i == 0 else ("end" if i == len(windows)-1 else "middle")
        parts.append(f'<text x="{x(i):.1f}" y="232" text-anchor="{align}">'
                     f'Round {windows[i]["last_round"]:,}</text>')
    return ''.join(parts) + '</svg>'


def _calibration_table(head, data):
    if data is None:
        return '<p>Incomplete calibration counts.</p>'
    rows = []
    for band in data["bands"]:
        diff = band["observed"] - band["predicted"]
        rows.append(f'<tr><td>{band["count"]:,}</td><td>{band["predicted"]:.1%}</td>'
                    f'<td>{band["observed"]:.1%}</td><td>{100*diff:+.2f}</td></tr>')
    return f"""<div><h3 class="{head}">{head.title()} · {100*data['gap']:.2f} pp average gap</h3>
    <table><thead><tr><th>Choices</th><th>Forecast</th><th>Won</th><th>Gap (pp)</th></tr></thead>
    <tbody>{''.join(rows)}</tbody></table></div>"""


_STYLE = """
:root{--game:#96510d;--match:#046960;color:#172d34;background:#f4f2ec;font:16px/1.55 system-ui,sans-serif;
font-variant-numeric:tabular-nums}*{box-sizing:border-box}body{max-width:1070px;margin:0 auto;padding:4vw 3vw}
header{border-top:5px solid var(--match);padding-top:18px}h1,h2,h3,p{margin:0 0 12px}
h1{font-size:clamp(30px,5vw,56px);letter-spacing:-.04em;line-height:1.1;margin:12px 0 20px}
p,small{color:#4c6065}small{display:block}header>b{letter-spacing:.12em;font-size:13px;text-transform:uppercase}
section{padding:clamp(14px,3vw,32px);background:white;border:1px solid #dbe2de;border-radius:14px;margin:20px 0}
strong{font-size:clamp(24px,3vw,32px);display:block;letter-spacing:-.03em}
.grid,.stats{display:grid;grid-template-columns:1fr 1fr;gap:20px}.stats{grid-template-columns:repeat(4,1fr)}
.match{color:var(--match)}.game{color:var(--game)}svg{width:100%;display:block;min-width:540px}
text{fill:#4c6065;font-size:15px}circle:hover{r:6}.scroll{overflow:auto}
table{border-collapse:collapse;width:100%;font-size:14px}
td,th{text-align:right;white-space:nowrap;padding:7px 5px;border-bottom:1px solid #e0e8e5}
td:first-child,th:first-child{text-align:left}th{color:#4c6065}tr:hover td{background:#eff7f5}
aside{background:#f8f3e7;padding:16px;border-left:4px solid var(--game);margin-top:16px}
summary{cursor:pointer;color:var(--match);font-weight:600}details{margin-top:15px}
@media(max-width:840px){.stats{grid-template-columns:1fr 1fr}.grid{grid-template-columns:1fr}}
@media(max-width:480px){table{font-size:12px}td,th{padding:6px 3px}.stats{font-size:14px}}
@media print{body{background:white;padding:0}section{break-inside:avoid}details{display:none}}
"""


def _score_row(label, w):
    return (f'<tr><td>{label}</td><td>{w["first_round"]:,} – {w["last_round"]:,}</td>'
            f'<td>{w["matches"]:,}</td><td>{w["match"]["brier"]:.5f}</td>'
            f'<td>{w["match"]["reference_brier"]:.5f}</td><td>{w["game"]["brier"]:.5f}</td></tr>')


def _table(headings, rows):
    header = ''.join(f'<th>{h}</th>' for h in headings)
    return (f'<div class="scroll"><table><thead><tr>{header}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def _comparison(test, data):
    from .search_metrics import paired
    names = dict(annie="Annie", kaisa="Kai’Sa", masteryi="Master Yi",
                 missfortune="Miss Fortune", sett="Sett", yasuo="Yasuo")
    if (test.get("mode") != "checkpoints" or test.get("round") != data["round"]
            or test.get("learn_fields") != data["fields"] or type(test.get("against_round")) is not int):
        raise ValueError("Expected checkpoint trials for this round and battlefield mode")
    trials = test["trials"]
    if not trials or len({r["deal"] for r in trials}) != len(trials):
        raise ValueError("Expected distinct paired deals")
    opposite = Counter()
    for row in trials:
        if (len(row["decks"]) != 2 or not set(row["decks"]) <= names.keys()
                or sorted(o["seat"] for o in row["results"]) != [0, 1]):
            raise ValueError("Expected both seats on each registered matchup")
        for o in row["results"]:
            if type(o["win"]) is not bool:
                raise ValueError("Expected a match result for each trial")
            opposite[row["decks"][1-o["seat"]]] += not o["win"]
    stats = paired(trials)
    interval = ""
    if "approx_95" in stats:
        lo, hi = stats["approx_95"]
        interval = f"Approximate 95% interval {lo:.1%} – {hi:.1%}, treating each deal as one sample."
        if lo <= .5 <= hi:
            interval += " These trials leave the stronger policy unresolved."
    opponent = f'Round {test["against_round"]:,}'
    rows = []
    for key, counts in sorted(stats["by_candidate_deck"].items()):
        n, w = counts["matches"], counts["wins"]
        rows.append(f'<tr><td>{names[key]}</td><td>{n:,}</td><td>{w/n:.1%}</td>'
                    f'<td>{opposite[key]/n:.1%}</td><td>{100*(w-opposite[key])/n:+.1f}</td></tr>')
    scores = ""
    if "brier" in stats:
        values = stats["brier"]
        value_rows = [f'<tr><td>{h.title()}</td><td>{values["candidate"][h]:.5f}</td>'
                      f'<td>{values["opponent"][h]:.5f}</td><td>{values["reference"][h]:.5f}</td></tr>'
                      for h in HEADS]
        scores = f"""<h3>Same-position evaluation</h3>
        <p>Both models scored the same {stats['decisions']:,} non-forced decisions on these deals.
        The outcomes reflect the mixed play of these two policies. Each forecast used the
        information available to the acting player. Lower Brier scores are better.</p>
        {_table(["Outcome", "Current", opponent, "Reference"], value_rows)}"""
    return f"""<section><h2>Frozen policies on paired deals</h2>
    <p>Round {data['round']:,} won <b>{stats['wins']:,} of {stats['matches']:,} matches
    ({stats['rate']:.1%})</b> against round {test['against_round']:,}. The policies exchanged
    seats on each deal and used their own action probabilities without tree search. The current
    policy won twice on {stats['both']:,} deals, split {stats['split']:,} and lost twice on
    {stats['neither']:,}. {interval}</p>
    {_table(["Deck", "BO3s each", "Current", opponent, "Gap (pp)"], rows)}
    <p><small>Compare across each row. Both columns use the same deck and deal schedule.
    Matchups affect individual deck win rates. Small gaps can arise by chance.</small></p>
    {scores}</section>"""


def render(data, comparison=None):
    totals = data["totals"]
    windows = data["windows"]
    recent = windows[-1]
    n = recent["checks"]
    checks = sum(w["checks"] for w in windows)
    matches = sum(w["matches"] for w in windows)
    rows = []
    if len(windows) >= 2:
        rows.append(_score_row("Previous", windows[-2]))
    rows.append(_score_row("Latest", recent))
    saved = data["saved"]
    note = ""
    if saved:
        rows.append(_score_row("Through best.npz", saved["window"]))
        note = f"""<aside><b>What the best file measures</b><br>Round {saved['round']:,}
        earned a {saved['brier']:.5f} match Brier score on one batch of {saved['matches']:,} matches.
        Choosing the lowest error from many batches favors lucky samples. The row above pools
        {saved['window']['checks']:,} checks ending at that round. Comparing frozen policies
        on new deals with seats exchanged tests playing strength more directly.</aside>"""
    warnings = ""
    if data["partial"]:
        warnings += "<aside>Some records are missing or invalid. Only complete checks are shown.</aside>"
    if data["live"]:
        warnings += "<aside>These live totals differ from the last saved training round.</aside>"
    headings = ["Window", "Rounds", "BO3s", "Match", "Match ref.", "Game"]
    all_rows = [_score_row(f"{i} · {w['checks']:,} checks", w) for i,w in enumerate(windows, 1)]
    activity = []
    for i in sorted({0, max(0, len(windows)-2), len(windows)-1}):
        w = windows[i]
        a = w["activity"]
        if a:
            activity.append(f'<tr><td>{w["last_round"]:,}</td><td>{a["matches"]:,}</td>'
                            f'<td>{a["plays"]:.2f}</td><td>{a["moves"]:.2f}</td>'
                            f'<td>{a["choices"]:.1f}</td><td>{a["second"]:.2%}</td>'
                            f'<td>{a["swaps"]:.2f}</td><td>{a["sweeps"]:.1%}</td></tr>')
    actions = _table(["To round", "BO3s", "Plays", "Moves", "Choices", "Chose 2nd", "Swaps", "2–0"],
                     activity) if activity else "<p>No complete activity intervals.</p>"
    field_mode = {True: "Learned battlefields", False: "Fixed battlefield plans"}.get(data["fields"], "")
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>LaneForge · BO3 training report</title><style>{_STYLE}</style>
    <header><b>LaneForge &nbsp; / &nbsp; Phase 2 &nbsp; / &nbsp; Round {data['round']:,}</b>
    <h1>How well did the model<br>predict wins?</h1>
    <p>{field_mode} · {checks:,} validation batches · {matches:,} fresh BO3s outside training</p></header>
    {warnings}
    <section class="stats"><div><strong>{totals['finished']:,}</strong>Completed matches</div>
    <div><strong>{totals['games']:,}</strong>Training games</div>
    <div><strong class="match">{recent['match']['brier']:.5f}</strong>Recent match error</div>
    <div><strong class="game">{recent['game']['brier']:.5f}</strong>Recent game error</div></section>
    <section><h2>Prediction error over time</h2>
    <p>Each point pools up to {n:,} consecutive validation batches.
    Lower Brier scores mean more accurate win probabilities.
    The latest point covers {recent['matches']:,} matches and {recent['decisions']:,} choices.</p>
    <b class="match">● Match</b> &nbsp; <b class="game">● Game</b>
    <div class="scroll">{_chart(windows)}</div>
    {_table(headings, rows)}
    <p><small>The game reference always predicts 50% for an error of 0.25000.
    The match reference uses the current score to predict 25%, 50% or 75%.</small></p>
    {note}
    <details><summary>Inspect all {len(windows)} windows</summary>{_table(headings, all_rows)}</details>
    </section>{_comparison(comparison, data) if comparison is not None else ''}
    <section><h2>Calibration in the latest window</h2>
    <p>Each row pools a ten-point probability band. Positive gaps mean the acting player won
    more often than predicted. The average gap weights absolute differences by the number
    of choices in each band. Gaps are in percentage points (pp).</p>
    <div class="grid">{''.join(_calibration_table(h, data['calibration'][h]) for h in ('match','game'))}</div>
    </section><section><h2>Training behavior</h2>
    <p>{totals['choices']:,} non-forced choices · {totals['plays']:,} play actions ·
    {totals['moves']:,} movement actions · {totals['truncated']:,} truncated matches</p>{actions}
    <small>Training intervals end at the corresponding validation window.
    Plays, moves and choices count both players per game. One player chooses the starting order
    each game. Swaps count cards brought in per player per game after game one.
    The 2–0 column measures sweeps per match. Intervals with truncations are omitted.</small></section>
    <footer><p><b>Limits of this evidence.</b> Each non-forced decision carries equal weight.
    Longer matches contribute more predictions, and decisions from one match are correlated.
    The self-play opponent changes with the model. Pooled averages can hide mistakes in particular
    openings and matchups. These logs cannot establish optimal play or the strength of tree search.</p></footer></html>"""


def write_report(run: Path, out: Path, window=200, comparison=None):
    trials = json.loads(comparison.read_text(encoding="utf-8")) if comparison else None
    report = render(summarize(run, window), trials)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=Path("runs/phase2"))
    parser.add_argument("--out", type=Path, default=Path("training-report.html"))
    parser.add_argument("--window", type=int, default=200, help="validation batches per point")
    parser.add_argument("--comparison", type=Path, help="Phase 3 checkpoints.json for this round")
    args = parser.parse_args()
    write_report(args.run, args.out, args.window, args.comparison)
    print(f"Open {args.out}")
