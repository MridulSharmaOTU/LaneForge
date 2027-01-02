"""Audit the 300-pair Phase 3 result and optionally run a fresh paired comparison."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import ExitStack
from dataclasses import asdict, replace
from hashlib import sha256
import json
from math import isclose
from multiprocessing import get_context
import os
from pathlib import Path
from zipfile import BadZipFile
import sys

for key in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[key] = "1"

from game import phase3, search_checks
from game.ismcts import Budget
from game.match_review import publish, verify
from game.overnight import awake
from game.overnight_state import exclusive, write_json
from game.search_archive import read_export, source_archive
from game.search_metrics import paired
from .duels import duel


def require(test, why):
    if not test:
        raise ValueError(why)


def schedule(n):
    return phase3._pairs(argparse.Namespace(matches=n, decks=None))


def deal(seed, index):
    return 8_000_000_000_000 + seed*1_000_000_000 + index


def check_pair(row, decks, seed, index):
    tag = f'Trial {index+1}'
    require(tuple(row['decks']) == decks and row['deal'] == deal(seed, index), tag+' has the wrong matchup or deal')
    outcomes = row['results']
    require(len(outcomes)==2 and {x['seat'] for x in outcomes}=={0,1}, tag+' requires one result per seat')
    for x in outcomes:
        seat, score = x['seat'], x['score']
        require(type(seat) is int and type(x['win']) is bool, tag+' has an invalid seat or outcome')
        require(len(score)==2 and all(type(n) is int for n in score) and sorted(score) in ([0,2],[1,2]),
                tag+' has an invalid BO3 score')
        require(x['win']==(score[seat]==2),tag+' has a score inconsistent with its candidate seat')


def describe(rows):
    stats = paired(rows)
    print(f"{stats['wins']}/{stats['matches']} BO3 wins ({stats['rate']:.2%})")
    print(f"Won both {stats['both']}  |  Split {stats['split']}  |  Lost both {stats['neither']}")
    if "approx_95" in stats:
        lo,hi = stats["approx_95"]
        print(f"Approximate 95% interval using deal pairs {lo:.2%} to {hi:.2%}")
    else:
        print("No normal interval for fewer than 30 pairs or a constant paired score.")
    for seat in (0,1):
        w = sum(x['win'] for row in rows for x in row['results'] if x['seat']==seat)
        print(f"Candidate in stable seat {seat} won {w}/{len(rows)}. Seat does not indicate play order.")
    for deck,values in sorted(stats['by_candidate_deck'].items()):
        print(f"{deck:14} {values['wins']:4}/{values['matches']} matches won")
    return stats


def audit(data):
    require(data['mode']=='benchmark' and data['seed']==402 and data.get('against_round') is None,
            'Expected the seed 402 search benchmark, not a checkpoint comparison')
    require(type(data['round']) is int and data['round']>0 and type(data['learn_fields']) is bool,
            'Invalid checkpoint metadata')
    require(data['trained_matches']==30*data['round'], 'Inconsistent training round')
    require(data['budget']==asdict(Budget(128,3,160)), 'Expected the original 128-path, 3-turn settings')
    rows = data['trials']
    require(len(rows)==300,'Expected 300 complete deal pairs')
    for i,decks in enumerate(schedule(300)):
        check_pair(rows[i],decks,402,i)
    stats = paired(rows)
    for k in ('wins','matches','pairs','both','split','neither','by_candidate_deck'):
        require(stats[k]==data['totals'][k],f'Stored totals disagree for {k}')
    require(isclose(stats['rate'],data['totals']['rate']), 'Stored rate disagrees')
    if 'approx_95' in stats:
        ci=data['totals']['approx_95']
        require(len(ci)==2 and all(isclose(a,b) for a,b in zip(ci, stats['approx_95'])), 'Inconsistent interval')
    print(f"Round {data['round']:,} | {data['trained_matches']:,} training matches | learned fields {data['learn_fields']}")
    print("PASS. 300 scheduled deals, both seats, all 30 ordered matchups. Scores agree with reported wins.")
    describe(rows)
    if stats['wins']!=555:
        print('CHECK FILE. This is different from the reported 555 wins.')
    if data['round']!=251925 or data['learn_fields']:
        print('CHECK MODEL. This differs from the supplied 7,557,750-match fixed-field snapshot.')
    return stats


def init_worker(model):
    global _model
    _model=model


def job(i, decks, seed, budget, other, fields):
    traces, outcomes = [], []
    for seat in (0,1):
        trace=duel(_model, decks, deal=deal(seed,i), salt=f'paired/{seed}/{i}', seat=seat,
                   candidate_budget=budget, other_budget=other, learn_fields=fields)
        verify(trace)
        outcomes.append(dict(seat=seat,score=trace['score'],win=trace['winner']==seat))
        if i in (0,2,4):
            traces.append(trace)
    return dict(decks=list(decks),deal=deal(seed,i),results=outcomes), traces


def fingerprint(model):
    h=sha256()
    for k, v in sorted(model.arrays().items()):
        h.update(k.encode())
        h.update(v.tobytes())
    return h.hexdigest()


def challenge(args, data, model, out):
    budget=Budget(**data['budget'])
    other=None if args.versus=='greedy' else replace(budget,simulations=32)
    plan=schedule(args.pairs)
    meta=dict(round=data['round'],trained_matches=data['trained_matches'],model=fingerprint(model),
              candidate=asdict(budget),opponent=args.versus,seed=args.seed,pairs=args.pairs,
              learn_fields=data['learn_fields'],code=source_hash())
    config=out/'config.json'
    if config.exists():
        require(json.loads(config.read_text())==meta,'Existing run uses different settings, model or source. Use a new seed.')
    else:
        require(not any(out.glob('pair-*.json')), 'Unidentified partial comparison. Select a new seed.')
        write_json(config,meta)
    found={}
    def accept(i, payload):
        check_pair(payload['row'],plan[i],args.seed,i)
        require(len(payload['traces'])==(2 if i in (0,2,4) else 0),'Missing sample replay')
        found[i]=payload

    paths=[out/f'pair-{i:05d}.json' for i in range(len(plan))]
    for i,path in enumerate(paths):
        if path.exists():
            accept(i,json.loads(path.read_text(encoding='utf-8')))
    print(f"128 vs {args.versus} | {args.pairs} pairs | {len(found)} already complete | {out}")
    print("Each pair requires two BO3s. A pair may take many minutes. Resume with the same command.",flush=True)
    if len(found)<len(plan):
        with ProcessPoolExecutor(max_workers=min(args.workers,len(plan)-len(found)),mp_context=get_context('spawn'),
                                 initializer=init_worker,initargs=(model,)) as pool:
            pending={pool.submit(job,i,decks,args.seed,budget,other,data['learn_fields']):i
                     for i,decks in enumerate(plan) if i not in found}
            for future in as_completed(pending):
                i=pending[future]
                row,traces=future.result()
                payload=dict(row=row,traces=traces)
                accept(i,payload)
                write_json(paths[i],payload)
                print(f"{len(found)}/{len(plan)} pairs saved. Finished {' vs '.join(plan[i])}",flush=True)
    rows=[found[i]['row'] for i in range(len(plan))]
    stats=describe(rows)
    write_json(out/'comparison.json', dict(**meta,totals=stats,trials=rows))
    traces=[trace for i in sorted(found) for trace in found[i]['traces']]
    publish(out,traces,data['round'])
    print(f"Results in {out/'comparison.json'}. Open {out/'review.html'} for six prespecified matches.")
    lines=[f"Match {j+1} | 128 paths: {t['players'][j%2]} | {args.versus}: {t['players'][1-j%2]}"
           for j,t in enumerate(traces)]
    (out/'review-key.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(*lines,sep='\n')


def source_hash():
    h=sha256()
    for folder in ('game','readiness'):
        for path in sorted(Path(folder).glob('*.py')):
            h.update(path.read_bytes())
    return h.hexdigest()


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--input',type=Path,default=Path('runs/benchmark128full/benchmark.json'))
    cli.add_argument('--versus',choices=['greedy','32'],help='run a fresh challenge after the audit')
    cli.add_argument('--seed',type=int,default=403)
    cli.add_argument('--pairs',type=int,default=30)
    cli.add_argument('--workers',type=int,default=10)
    source=cli.add_mutually_exclusive_group()
    source.add_argument('--run',type=Path)
    source.add_argument('--archive',type=Path)
    source.add_argument('--checkpoint',type=Path)
    args=cli.parse_args()
    require(args.pairs>=30 and args.pairs%30==0 and 1<=args.workers<=30, 'Use a multiple of 30 pairs and 1 to 30 workers')
    require(0<=args.seed<=1000000 and args.seed!=402,'Choose a fresh seed other than 402')
    audit_data=json.loads(args.input.read_text(encoding='utf-8-sig'))
    audit(audit_data)
    search_checks.main()
    if not args.versus:
        print('Read-only checks complete. No real games were replayed. This cannot certify the hidden-information boundary.')
        return
    args.pilot=False
    with ExitStack() as stack:
        archive=source_archive(args)
        if archive:
            args.run=stack.enter_context(read_export(archive))
        folder,model,state=phase3._load(args)
        require(state['round']==audit_data['round'] and state['learn_fields']==audit_data['learn_fields']
                and state['totals']['finished']==audit_data['trained_matches'],
                'Checkpoint mismatch. Select the original snapshot with --archive, --run or --checkpoint.')
        out=Path('runs')/f"check-128-vs-{args.versus}-s{args.seed}-n{args.pairs}"
        with exclusive(out),awake():
            challenge(args,audit_data,model,out)


if __name__=='__main__':
    try:
        main()
    except (OSError,BadZipFile,ValueError,KeyError,TypeError,RuntimeError,AssertionError,IndexError) as error:
        sys.exit(f'Check stopped. {error}')
