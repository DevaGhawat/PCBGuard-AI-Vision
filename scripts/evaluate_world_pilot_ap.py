"""Retrospective AP of saved, confidence-filtered YOLO-World pilot proposals.
Usage: python scripts/evaluate_world_pilot_ap.py evaluation/world_pilot_ap_inputs.json
No inference; not a standard unfiltered COCO benchmark.
"""
import argparse, json, hashlib
from pathlib import Path

def iou(a,b):
    ax,ay,aw,ah=a; bx,by,bw,bh=b
    inter=max(0,min(ax+aw,bx+bw)-max(ax,bx))*max(0,min(ay+ah,by+bh)-max(ay,by))
    return inter/(aw*ah+bw*bh-inter) if aw*ah+bw*bh-inter else 0.0

def evaluate(data):
    thresholds=[i/100 for i in range(50,96,5)]
    rows=[]
    for domain, ds in data['datasets'].items():
        images=[x for x in data['instances'] if x['domain']==domain]
        for cat in ds['categories']:
            cid=cat['id']; gt={i:[t['bbox'] for t in im['truth'] if t['category_id']==cid] for i,im in enumerate(images)}
            assert all(t.get('iscrowd',0)==0 for im in images for t in im['truth'])
            n=sum(map(len,gt.values())); preds=[(p['confidence'],i,p['bbox']) for i,im in enumerate(images) for p in im['predictions'] if p['category_id']==cid]
            preds.sort(key=lambda p:-p[0]); aps=[]
            if not n: continue
            for threshold in thresholds:
                used={i:set() for i in gt}; pr=[]; tp=0
                for rank,(_,i,b) in enumerate(preds,1):
                    options=[(iou(b,t),j) for j,t in enumerate(gt[i]) if j not in used[i]]
                    if options:
                        v,j=max(options,key=lambda x:x[0])
                        if v>=threshold: used[i].add(j); tp+=1
                    pr.append((tp/n,tp/rank))
                aps.append(sum(max((p for r,p in pr if r>=k/100),default=0.0) for k in range(101))/101)
            rows.append({'domain':domain,'class':cat['name'],'gt':n,'predictions':len(preds),'ap50':aps[0],'ap50_95':sum(aps)/len(aps)})
    return {'protocol':'101-point interpolated AP; confidence-descending one-to-one same-class IoU matching; macro-average of nine domain-specific classes; archived predictions only (confidence > 0.25); no new inference; not standard COCO evaluation','images':len(data['instances']),'gt':sum(r['gt'] for r in rows),'predictions':sum(r['predictions'] for r in rows),'classes':len(rows),'map50':sum(r['ap50'] for r in rows)/len(rows),'map50_95':sum(r['ap50_95'] for r in rows)/len(rows),'per_class':rows}

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='De-identified pilot scoring records')
    args = parser.parse_args()
    raw = args.input.read_bytes()
    out = evaluate(json.loads(raw))
    out['input_json_sha256'] = hashlib.sha256(raw).hexdigest()
    print(json.dumps(out, indent=2))
