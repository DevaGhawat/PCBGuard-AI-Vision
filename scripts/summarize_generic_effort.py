#!/usr/bin/env python3
"""Recalculate public summary statistics from derived per-trial metrics.

This does not rerun inference, IoU matching, or HAR extraction.
"""
import argparse
import csv
import statistics as stats
from pathlib import Path


def summarize(rows):
    n = len(rows)
    gt = sum(int(r['gt']) for r in rows)
    saved = sum(int(r['saved']) for r in rows)
    tp = sum(int(r['tp50']) for r in rows)
    tp75 = sum(int(r['tp75']) for r in rows)
    times = [float(r['har_seconds_proxy']) for r in rows]
    matched = [(int(r['tp50']), float(r['mean_matched_iou50']))
               for r in rows if int(r['tp50'])]
    return dict(n=n, gt=gt, saved=saved, tp=tp, fp=saved-tp, fn=gt-tp,
                precision=tp/saved, recall=tp/gt, f1=2*tp/(gt+saved),
                f1_75=2*tp75/(gt+saved),
                pooled_iou=sum(k*v for k,v in matched)/tp,
                total=sum(times), mean=stats.mean(times), median=stats.median(times))


def main():
    default = Path(__file__).resolve().parents[1] / 'evaluation' / 'generic_effort_trials.csv'
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--csv', type=Path, default=default)
    args = parser.parse_args()
    with args.csv.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 12 or len({r['trial'] for r in rows}) != 12:
        raise ValueError('Expected 12 unique trial records')
    for r in rows:
        for threshold in ('50','75'):
            tp,fp,fn = (int(r[k+threshold]) for k in ('tp','fp','fn'))
            if min(tp,fp,fn)<0 or tp+fp!=int(r['saved']) or tp+fn!=int(r['gt']):
                raise ValueError(f"Inconsistent counts: {r['trial']}")
    scenarios = [('All trials', set()), ('Exclude pair 07-08', {'07','08'}),
                 ('Exclude pairs 01-02 and 03-04', {'01','02','03','04'})]
    for title, excluded in scenarios:
        print('\n'+title)
        results = []
        for arm in ('Manual','AI-assisted'):
            s = summarize([r for r in rows if r['condition']==arm and r['trial'] not in excluded])
            results.append(s)
            print(f"{arm}: n={s['n']} GT={s['gt']} saved={s['saved']} "
                  f"TP={s['tp']} FP={s['fp']} FN={s['fn']} "
                  f"P={s['precision']:.4f} R={s['recall']:.4f} "
                  f"F1@.50={s['f1']:.4f} F1@.75={s['f1_75']:.4f} "
                  f"matched IoU={s['pooled_iou']:.4f} "
                  f"total={s['total']:.3f}s median={s['median']:.3f}s")
        print(f"HAR proxy reduction: {100*(1-results[1]['total']/results[0]['total']):.2f}%")
    print('\nDomain summaries (all trials)')
    for domain in ('Animals','Indoor','Street'):
        for arm in ('Manual','AI-assisted'):
            s=summarize([r for r in rows if r['domain']==domain and r['condition']==arm])
            print(f"{domain} / {arm}: F1={s['f1']:.4f}, total={s['total']:.3f}s")


if __name__ == '__main__':
    main()
