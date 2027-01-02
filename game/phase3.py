"""Analyze an earlier decision or generate BO3 matches with information-set search."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
from dataclasses import asdict
import json
from multiprocessing import get_context
import os
from pathlib import Path
from statistics import mean, stdev
import subprocess
import time
from zipfile import BadZipFile

if __name__ in ("__main__", "__mp_main__"):
    for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS",
                "NUMEXPR_NUM_THREADS", "BLIS_NUM_THREADS"):
        os.environ[key] = "1"

from .benchmark import PAIRS
from .decks import DECK_ALIASES
from .ismcts import Budget, search
from .match_review import publish
from .overnight import awake, worker_count
from .overnight_state import _replace, exclusive, write_json
from .phase2 import PILOT, _read, load_saved
from .phase_play import rollout
from .search_archive import read_export, source_archive
from .search_board import condition
from .search_metrics import paired as _paired, score_positions
from .search_play import from_prefix, play
from .search_progress import describe


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--run", type=Path, help="Phase 2 run directory (default runs/phase2)")
    source.add_argument("--checkpoint", type=Path, help="specific Phase 2 .npz snapshot")
    source.add_argument("--archive", type=Path, help="read a Phase 2 training ZIP in a temporary folder")
    source.add_argument("--pilot", action="store_true", help="explicitly use the included short pilot")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--status", action="store_true", help="show recent validation trend and exit")
    mode.add_argument("--report", action="store_true", help="export validation history to training-report.html")
    parser.add_argument("--comparison", type=Path, help="checkpoints.json for --report")
    mode.add_argument("--analyze", type=Path, metavar="MATCHES.JSONL", help="search a historical decision")
    mode.add_argument("--benchmark", action="store_true", help="pair search against frozen Phase 2")
    mode.add_argument("--against-best", action="store_true", help="pair against best.npz from the same run")
    mode.add_argument("--check-search", action="store_true", help="test hidden information without a checkpoint")
    mode.add_argument("--against", type=Path, help="pair two Phase 2 checkpoints without search")
    parser.add_argument("--compare-values", action="store_true", help="also score both models on identical positions")
    parser.add_argument("--repeats", type=int, default=1, help="independent trees per --analyze, with consecutive seeds")
    parser.add_argument("--out", type=Path, default=Path("runs/phase3"))
    parser.add_argument("--match", type=int, default=1, help="1-based match line for --analyze")
    parser.add_argument("--game", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--decision", type=int, default=1, help="1-based in-game viewer decision")
    parser.add_argument("--matches", type=int, help="review count or number of paired trials")
    parser.add_argument("--decks", choices=DECK_ALIASES, nargs=2, help="one specific matchup")
    parser.add_argument("--workers", type=int, default=worker_count())
    parser.add_argument("--seed", type=int, default=17, help="change to generate new deals")
    parser.add_argument("--simulations", type=int, default=Budget().simulations, help="minimum paths per non-forced decision")
    parser.add_argument("--turns", type=int, default=3, help="turn transitions per path")
    parser.add_argument("--steps", type=int, default=160, help="hard cap on decisions per path")
    a = parser.parse_args(argv)
    comparing = a.against is not None or a.against_best
    paired = a.benchmark or comparing
    if a.comparison and not a.report:
        parser.error("--comparison requires --report")
    if a.compare_values and not comparing:
        parser.error("--compare-values requires --against or --against-best")
    if a.repeats < 1 or (a.repeats != 1 and not a.analyze):
        parser.error("--repeats requires --analyze and a positive count")
    if a.matches is None:
        a.matches = (1 if a.decks else 30) if comparing else (1 if a.decks else 2)
    if a.seed < 0 or not 1 <= a.workers <= 30 or min(a.matches, a.decision, a.match) < 1:
        parser.error("Use positive counts, a nonnegative seed and 1–30 workers")
    if (a.decks and a.decks[0] == a.decks[1]) or (not paired and a.matches > (1 if a.decks else 30)):
        parser.error("Use distinct decks, one review per ordered pair and at most 30 reviews")
    if not 1 <= a.steps <= 2500 or min(a.turns, a.simulations) < 1:
        parser.error("Use a positive search budget and a 1–2500 step cap")
    return a


def _load(a):
    if a.pilot or a.checkpoint:
        path = PILOT if a.pilot else a.checkpoint
        model, state, _ = _read(path, resume=False)
        return path.parent, model, state
    folder = a.run or Path("runs/phase2")
    if not any((folder/f).exists() for f in ("policy.npz", "previous.npz")):
        raise ValueError(f"No Phase 2 checkpoint in {folder}. Supply --run \"C:\\path to run\" "
                         "or explicitly use --pilot for the bundled example.")
    model, state, _, _ = load_saved(folder, resume=False)
    return folder, model, state


def _analyze(a, model, state, budget):
    with a.analyze.open(encoding="utf-8") as lines:
        line = next((l for i, l in enumerate(lines, 1) if i == a.match), None)
    if not line:
        raise ValueError("No such replay match")
    pos = from_prefix(json.loads(line), a.game, a.decision)
    condition(pos, model, {})
    print("Each tree uses matched samples across all legal moves.", flush=True)
    trials = []
    stats = Counter()
    deepest = 0
    for seed in range(a.seed, a.seed + a.repeats):
        result = search(pos, model, seed=f"analysis/{seed}", budget=budget, balanced=True)
        summary = result.summary
        trials.append(dict(seed=seed, index=result.index, values=[q["value"] for q in summary["actions"]]))
        furthest = max(stats["furthest_turn"], result.stats["furthest_turn"])
        stats.update(result.stats)
        stats["furthest_turn"] = furthest
        deepest = max(deepest, summary["max_depth"])
    rows = summary["actions"]
    for i, row in enumerate(rows):
        values = [trial["values"][i] for trial in trials]
        row["visits"] *= a.repeats
        row["value"] = mean(values)
    summary["max_depth"] = deepest
    summary["simulations"] *= a.repeats
    ranking = sorted(range(len(rows)), key=lambda i: (rows[i]["value"], rows[i]["prior"]), reverse=True)
    top = ranking[0]
    print(f"Game {a.game} | decision {a.decision} | {pos.aliases[pos.actor]} | "
          f"{summary['simulations']} paths over {a.repeats} trees, up to {deepest} decisions")
    for i in ranking:
        row = rows[i]
        action = {k: v for k, v in row["action"].items() if k != "cost"}
        votes = sum(t["index"] == i for t in trials)
        print(f"{'*' if i == top else ' '} {i:3} | visits {row['visits']:4} | "
              f"estimated match win {row['value']:6.1%} | prior {row['prior']:6.1%} | "
              f"led {votes}/{a.repeats} trees | {action}")
    sensitivity = None
    if len(rows) > 1 and a.repeats > 1:
        gaps = [t["values"][top]-t["values"][ranking[1]] for t in trials]
        sensitivity = dict(leader=top, runner_up=ranking[1], mean_gap=mean(gaps),
                           gap_std=stdev(gaps), min_gap=min(gaps), max_gap=max(gaps),
                           unanimous=all(t["index"] == top for t in trials))
        print(f"Leader vs runner-up across seeds: {min(gaps):+.2%} to {max(gaps):+.2%}.")
        if not sensitivity["unanimous"]:
            print("Different trees selected different moves. Treat the ranking as uncertain.")
    print("* Highest mean. These estimates have sampling and model error.")
    output = a.out/"analysis.json"
    from .search_analysis import render
    data = dict(round=state["round"], trained_matches=state["totals"]["finished"],
                match=a.match, game=a.game, decision=a.decision, decks=pos.aliases,
                player=pos.aliases[pos.actor], index=top, balanced=True, seed=a.seed,
                budget=asdict(budget), trees=trials, sensitivity=sensitivity,
                search=summary, stats=dict(stats))
    write_json(output, data)
    page = output.with_suffix(".html")
    _replace(page, lambda f: f.write(render([data]).encode("utf-8")))
    print(f"Saved {output}. Open {page}")


def _init(model, other, compare_values=False):
    global _model, _other, _compare_values
    _compare_values = compare_values
    _model, _other = model, other


def _job(job):
    index, decks, seed, mode, fields, budget = job
    # Distinct namespaces for the simulator's private deal and planner.
    deal = 8_000_000_000_000 + seed * 1_000_000_000 + index
    if mode == "review":
        for a in range(128):
            result = play(_model, decks, deal=deal+30*a, salt=f"review/{seed}/{index}/{a}",
                          budget=budget, learn_fields=fields, opener=0, progress=budget.simulations >= 64)
            if result:
                return result
        raise RuntimeError(f"Could not obtain requested opening order for {decks}")
    outcomes = []
    for p in (0, 1):
        if mode == "checkpoints":
            policies = (_model, _other) if p == 0 else (_other, _model)
            t, _ = rollout(decks, deal, policies[0], fields, opponent=policies[1], record=True)
            if t is None:
                raise RuntimeError("Truncated paired trial. No winner assigned.")
        else:
            t, _ = play(_model, decks, deal=deal, salt=f"paired/{seed}/{index}",
                        budget=budget, learn_fields=fields, seats=(p,), progress=budget.simulations >= 64)
        outcomes.append(dict(seat=p, win=t["winner"] == p, score=t["score"]))
        if mode == "checkpoints" and _compare_values:
            outcomes[-1]["values"] = score_positions(t, _model, _other)
    return dict(decks=decks, deal=deal, results=outcomes)


def _pairs(a):
    # Present a familiar matchup and its reverse first, then cover the league.
    initial = [("sett","yasuo"), ("yasuo","sett"), ("annie","kaisa"), ("kaisa","annie"),
               ("missfortune","masteryi"), ("masteryi","missfortune")]
    options = [tuple(a.decks)] if a.decks else initial + [p for p in PAIRS if p not in initial]
    return [options[i % len(options)] for i in range(a.matches)]


def _run(a, model, state, budget):
    other, other_round = None, None
    mode = "review"
    if a.against:
        other, meta, _ = _read(a.against, resume=False)
        if meta["learn_fields"] != state["learn_fields"]:
            raise ValueError("Compare checkpoints with the same battlefield mode")
        other_round, mode = meta["round"], "checkpoints"
    elif a.benchmark:
        mode = "benchmark"
    jobs = [(i, decks, a.seed, mode, state["learn_fields"], budget)
            for i, decks in enumerate(_pairs(a))]
    workers = min(len(jobs), a.workers)
    print(f"Phase 3 {mode} | {workers} CPU workers | {len(jobs)} "
          f"{'matches' if mode=='review' else 'paired trials'}", flush=True)
    if mode != "checkpoints":
        print(f"At least {budget.simulations} paths per choice | {budget.turns} turn transitions "
              f"| {budget.steps} decisions maximum per path. A full match may take minutes.", flush=True)
    start = time.monotonic()
    rows = []
    def collect(results):
        for i, result in enumerate(results, 1):
            rows.append(result)
            suffix = (f"{result[1]['searched']} choices searched" if mode == "review"
                      else f"{sum(z['win'] for z in result['results'])}/2 wins")
            print(f"{i}/{len(jobs)} | {' vs '.join(jobs[i-1][1])} | {suffix} | "
                  f"{time.monotonic()-start:.1f}s elapsed", flush=True)
    if workers > 1:
        with ProcessPoolExecutor(workers, mp_context=get_context("spawn"),
                                 initializer=_init, initargs=(model, other, a.compare_values)) as pool:
            collect(pool.map(_job, jobs))
    else:
        _init(model, other, a.compare_values)
        collect(map(_job, jobs))
    run = dict(mode=mode, round=state["round"], seed=a.seed, learn_fields=state["learn_fields"],
               trained_matches=state["totals"]["finished"])
    if mode == "review":
        for trace, _ in rows:
            trace["analysis"] = dict(round=run["round"], trained_matches=run["trained_matches"],
                                     simulations=budget.simulations, turns=budget.turns, search_mode="tree")
        report = publish(a.out, [r[0] for r in rows], state["round"])
        write_json(a.out/"search.json", dict(**run, budget=asdict(budget), stats=[r[1] for r in rows]))
        print(f"Verified {report['games']} games. Open {a.out/'review.html'}")
    else:
        stats = _paired(rows)
        path = a.out/(mode+".json")
        write_json(path, dict(**run, against_round=other_round, totals=stats, trials=rows,
                              budget=asdict(budget) if mode == "benchmark" else None))
        print(f"Candidate won {stats['wins']}/{stats['matches']} ({stats['rate']:.1%}) | "
              f"{stats['both']} pairs won twice, {stats['split']} split, {stats['neither']} lost twice. "
              f"Small samples are noisy. See {path}")
        if "approx_95" in stats:
            lo, hi = stats["approx_95"]
            print(f"Approximate 95% interval using pairs: {lo:.1%} to {hi:.1%}")
        if "brier" in stats:
            print(f"On {stats['decisions']:,} shared decisions (lower Brier is better)")
            for name, score in stats["brier"].items():
                print(f"{name}: game {score['game']:.5f} | match {score['match']:.5f}")


def main(argv=None):
    a = parse(argv)
    if a.check_search:
        from .search_checks import main as check
        return check()
    with ExitStack() as temp:
        archive = source_archive(a)
        if archive:
            print(f"Reading frozen Phase 2 export {archive}", flush=True)
            a.archive = archive
            a.run = temp.enter_context(read_export(archive))
        return _dispatch(a)


def _dispatch(a):
    folder, model, state = _load(a)
    if a.against_best:
        a.against = folder/"best.npz"
        if not a.against.is_file():
            raise ValueError("No best.npz in this run. Use --against with an earlier checkpoint.")
    if not a.archive:
        if a.checkpoint or a.pilot:
            print(f"Frozen checkpoint: {PILOT if a.pilot else a.checkpoint}")
        else:
            print(f"Phase 2 run: {folder}")
    print(describe(folder, state), flush=True)
    if a.status:
        return
    if folder.resolve() == a.out.resolve():
        raise ValueError("Use a separate Phase 3 output folder")
    budget = Budget(a.simulations, a.turns, a.steps)
    with exclusive(a.out), awake():
        if a.report:
            from .training_report import write_report
            status = json.loads((folder/"status.json").read_text(encoding="utf-8"))
            if status["round"] != state["round"] or status["totals"] != state["totals"]:
                raise ValueError("The status and checkpoint differ. Export a saved run.")
            path = a.out/"training-report.html"
            write_report(folder, path, comparison=a.comparison)
            print(f"Open {path}")
        elif a.analyze:
            _analyze(a, model, state, budget)
        else:
            _run(a, model, state, budget)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, ArithmeticError, KeyError, TypeError,
            EOFError, BadZipFile, subprocess.SubprocessError) as e:
        raise SystemExit(f"Phase 3 stopped: {e}") from e
    except KeyboardInterrupt:
        raise SystemExit("Search interrupted. Phase 2 files are unchanged.")
