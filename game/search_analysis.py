"""Standalone comparison of the legal choices at one or more replay decisions."""

from html import escape
import json

from .training_report import _STYLE, _table

_NAMES = dict(annie="Annie", kaisa="Kai’Sa", masteryi="Master Yi",
              missfortune="Miss Fortune", sett="Sett", yasuo="Yasuo")


def _label(i, row):
    action = row["action"]
    kind = action["kind"].replace("_"," ").capitalize()
    name = action.get("card") or ", ".join(map(str, action.get("cards", ())))
    return escape(f'#{i} · {kind} {name}'.strip())


def _panel(data):
    rows, trees = data["search"]["actions"], data["trees"]
    title = " vs ".join(_NAMES[d] for d in data["decks"])
    top = data["index"]
    order = sorted(range(len(rows)), key=lambda i: (-rows[i]["value"], -rows[i]["prior"]))
    options = []
    for i in order:
        row = rows[i]
        label = _label(i,row)
        if i == top:
            label = f'<b class="match">{label}</b>'
        wins = sum(t["index"] == i for t in trees)
        options.append(f'<tr><td>{label}</td><td>{row["prior"]:.1%}</td>'
                       f'<td>{row["visits"]:,}</td><td>{row["value"]:.2%}</td>'
                       f'<td>{wins}/{len(trees)}</td></tr>')
    detail = ""
    gap = data["sensitivity"]
    if gap:
        second = gap["runner_up"]
        differences = [100*(t["values"][top]-t["values"][second]) for t in trees]
        scale = max(.5, max(map(abs, differences)))
        bars = []
        for tree, value in zip(trees, differences, strict=True):
            width = abs(value)*50/scale
            color = "var(--match)" if value >= 0 else "var(--game)"
            left = 50 if value >= 0 else 50-width
            bars.append(f'<div class="line"><span>Seed {tree["seed"]}</span>'
                        f'<div class="axis"><i style="width:{width:.3f}%;left:{left:.3f}%;'
                        f'background:{color}"></i></div><b>{value:+.2f}</b></div>')
        warning = ("The same move led in every tree." if gap["unanimous"] else
                   "The leading move changed across seeds. Treat this ranking as uncertain.")
        detail = f"""<h3>Did the lead hold across seeds?</h3>
        <p>Estimated match-win gap in percentage points for <b>{_label(top,rows[top])}</b>
        over <b>{_label(second,rows[second])}</b>. Bars to the left favor the runner-up.</p>
        <div class="bars">{''.join(bars)}</div>
        <aside>Mean gap <b>{gap['mean_gap']*100:+.2f} points</b>. {warning}</aside>"""
    menu = escape(json.dumps([r["action"] for r in rows], ensure_ascii=False, indent=2))
    return f"""<section><h2>{title}</h2>
    <p>{_NAMES[data['player']]} to act · Game {data['game']} · Decision {data['decision']} ·
    {data['search']['simulations']:,} paths · {data['budget']['turns']} turn transitions</p>
    {_table(["Legal move", "Policy prior", "Visits", "Est. match win", "Trees led"], options)}
    {detail}<details><summary>Inspect exact actions by menu index</summary><pre>{menu}</pre></details>
    <small>Round {data['round']:,} · {data['trained_matches']:,} training matches</small></section>"""


def render(analyses):
    styles = """
    .bars{max-height:30rem;overflow:auto}.line{display:grid;grid-template-columns:7rem 1fr 4rem;
    align-items:center;gap:.7rem;padding:.2rem;font-size:14px}.line b{text-align:right}
    .axis{height:22px;background:linear-gradient(90deg,#f8f5ef 49.8%,#425a5d 50%,#eef7f4 50.2%);
    position:relative}.axis i{position:absolute;top:4px;height:14px;border-radius:3px}
    pre{max-height:22rem;overflow:auto}section h3{margin-top:1.4rem}details+small{margin-top:1rem}
    """
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>LaneForge · Compare moves</title><style>{_STYLE}{styles}</style>
    <header><b>LaneForge &nbsp; / &nbsp; Phase 3 &nbsp; / &nbsp; Replay analysis</b>
    <h1>Compare moves</h1>
    <p>The prior is how often the frozen policy would choose a move. The match estimate
    averages simulated outcomes and position evaluations after that move. The two columns
    answer different questions.</p></header>
    {''.join(_panel(data) for data in analyses)}
    <footer><p>Each tree gives all legal moves equal visits with matched hidden worlds.
    The highest mean is highlighted. Seed variation measures sampling sensitivity.
    The model and the horizon can bias all trees in the same direction.
    These estimates describe the specific position and depend on the modeled opponent.</p></footer></html>"""
