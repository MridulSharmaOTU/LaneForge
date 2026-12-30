"""Summarize the three-way training experiment and matched comparisons offline."""

import argparse
from html import escape
import json
from pathlib import Path


GROUPS = {
    "initial": ("Before self-play", "Same tactical preferences, with zero learned adjustment"),
    "legacy": ("Original policies", "Six original deck models, without the new tactical preferences"),
    "tempered": ("Reduced spending", "Same training with 20% of the energy and power rewards"),
    "outcome": ("Wins only", "Same training with only the match outcome rewarded"),
}
NAMES = {"annie": "Annie", "kaisa": "Kai’Sa", "masteryi": "Master Yi",
         "missfortune": "Miss Fortune", "sett": "Sett", "yasuo": "Yasuo"}
LINES = [
    ("yi_win", "Master Yi completes the immediate win", "full_line_probability"),
    ("bullet_time", "Bullet Time pays exactly 10 Power", "minimum_power_probability"),
    ("yasuo_attack", "Yasuo targets Qiyana through Deflect", "preferred_probability"),
    ("kaisa_win", "Kai’Sa completes the immediate win", "full_line_probability"),
    ("yasuo_win", "Yasuo completes the immediate win", "full_line_probability"),
    ("empty_bullet_time", "Bullet Time pays zero on an empty field", "preferred_probability"),
]


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def build(root):
    stats = _read(root / "economy/train.json")["totals"]
    cards = []
    schedule = set()
    for key, (title, note) in GROUPS.items():
        r = _read(root / f"vs-{key}.json")
        schedule.add((r["deals"], r["seed"]))
        lo, hi = r["ci95"]
        bars = []
        for d, name in NAMES.items():
            deck = r["by_deck"][d]
            bars.append(f"""<div class="bar">{name}<div class="track">
              <i style="width:{deck['win_rate']:.3%}"></i></div>
              <b>{deck['wins']}/{deck['games']}</b></div>""")
        cards.append(f"""<article><h3>{title}</h3><div class="note">{note}</div>
          <p><strong>{r['win_rate']:.1%}</strong> {r['wins']} of {r['games']} wins</p>
          Approx. 95% interval &nbsp; {lo:.1%} – {hi:.1%}
          <details><summary>By deck and starting seat</summary>
          {''.join(bars)}
          <p>First {r['by_seat']['0']['win_rate']:.1%} · Second {r['by_seat']['1']['win_rate']:.1%}</p>
          {r['card_plays']:,} plays · {r['committed_moves']:,} moves<br>
          Active in {r['active_games']}/{r['games']} games · {r['truncated']} timeouts
          </details></article>""")
    initial = _read(root / "initial-positions.json")
    final = _read(root / "economy/positions.json")
    probes = []
    for key, title, metric in LINES:
        row = final[key]
        a, b, c = (row["baseline_" + metric.removeprefix("preferred_")], initial[key][metric], row[metric])
        probes.append(f"""<tr><td>{title}<small>#{row['decision']} ·
        {' vs '.join(NAMES[n] for n in row['trace'].split('-vs-'))}</small></td>
        <td>{a:.2%}</td><td>{b:.2%}</td><td>{c:.2%}</td>
        <td class="{'down' if c < b else 'up'}">{100*(c-b):+.2f}</td></tr>""")
    branches = []
    samples = set()
    for n in (269, 286, 187):
        r = _read(root / f"economy/branches-{n}.json")
        samples.add(r["samples_per_action"])
        labels = []
        for option in r["options"]:
            a = option["action"]
            if a["kind"] == "pay":
                choice = f"Pay {a['cost']['any_power']} Power"
            elif a["kind"] == "move":
                choice = f"Move Drake to field {a['destination']}"
            elif a["kind"] == "target":
                target = a["target"]
                choice = ("Qiyana" if target == 9 else "First Mate") + f" #{target}"
            else:
                choice = a.get("card", a["kind"].capitalize())
            if r["recorded"] == option["index"]:
                choice += " · recorded"
            lo, hi = option["ci95"]
            labels.append(f"""<tr><td>{escape(choice)}</td>
              <td>{option['policy_probability']:.2%}</td>
              <td>{option['wins']}/{option['completed']}</td>
              <td>{lo:.1%} – {hi:.1%}</td></tr>""")
        branches.append(f"""<details class="line"><summary>#{n} · {NAMES[r['decks'][r['player']]]}
          on turn {r['turn']}</summary><div class="scroll"><table><thead><tr><th>Action</th>
          <th>Model choice</th><th>Wins</th><th>95% interval</th></tr></thead>
          <tbody>{''.join(labels)}</tbody></table></div></details>""")
    if len(samples) != 1 or len(schedule) != 1:
        raise ValueError("Use matching evaluation schedules and equal branch sample sizes")
    page = (Path(__file__).with_name("review") / "learning.html").read_text(encoding="utf-8")
    return (page.replace("{{games}}", f"{stats['games']:,}")
            .replace("{{choices}}", f"{stats['choices']:,}")
            .replace("{{samples}}", str(samples.pop())).replace("{{deals}}", str(schedule.pop()[0]))
            .replace("{{comparisons}}", "".join(cards))
            .replace("{{probes}}", "".join(probes)).replace("{{branches}}", "".join(branches)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("learning"))
    parser.add_argument("--out", type=Path, default=Path("runs/report.html"))
    args = parser.parse_args()
    if args.out.suffix != ".html":
        parser.error("Expected a separate .html output")
    page = build(args.root)
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_text(page, encoding="utf-8")


if __name__ == "__main__":
    main()
