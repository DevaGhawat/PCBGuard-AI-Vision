#!/usr/bin/env python3
"""Reproduce Annotra image-level and class-level metrics from bundled inputs.

Dependencies: numpy, scipy
Usage:
  python reproduce_evaluation.py --input-dir inputs --output-dir output

The workbook in this package is the formatted deliverable. This script recreates
its core numeric tables as CSV files from the original ground truth, exports,
candidate image archives and HAR logs.
"""
import argparse, os, json, zipfile, glob, hashlib, csv, datetime, re
from collections import defaultdict
import numpy as np
from scipy.optimize import linear_sum_assignment

TRIALS = [
("01","Manual","Animals","000000189806.jpg","127.0.0.1 animal.har"),
("02","AI-assisted","Animals","000000241326.jpg","127.0.0.1 animal12.har"),
("03","AI-assisted","Indoor","000000297084.jpg","03-Indoor-AI-000000297084.har"),
("04","Manual","Indoor","000000356424.jpg","04-Indoor-Manual-000000356424.har"),
("05","Manual","Street","000000018059.jpg","05-Street-Manual-000000018059.har"),
("06","AI-assisted","Street","000000166474.jpg","06-Street-ai000000018059.har"),
("07","AI-assisted","Animals","000000229997.jpg","07-Animals-AI-000000229997.har"),
("08","Manual","Animals","000000041888.jpg","08-Animals-manual000000229997.har"),
("09","Manual","Indoor","000000473406.jpg","09-Indoor-Manual-000000473406.har"),
("10","AI-assisted","Indoor","000000578922.jpg","10-Indoor-AI-000000578922.har"),
("11","AI-assisted","Street","000000145538.jpg","11-Street-AI-000000145538.har"),
("12","Manual","Street","000000489107.jpg","12-Street-Manual-000000489107.har")]
MAP={"Animals":{"bird":"Bird","cat":"Cat","dog":"Dog"},
"Indoor":{"bottle":"Bottle","cup":"Cup","chair":"Chair"},
"Street":{"person":"Person","car":"Car","bus":"Bus","truck":"Truck","bicycle":"Bicycle","motorcycle":"Motorcycle","traffic light":"Traffic light"}}
# Timing totals are derived from the bundled HAR request intervals; no independent stopwatch source is bundled.

def iou(a,b):
    x,y,w,h=map(float,a); X,Y,W,H=map(float,b)
    ix=max(0,min(x+w,X+W)-max(x,X)); iy=max(0,min(y+h,Y+H)-max(y,Y))
    inter=ix*iy; union=w*h+W*H-inter
    return inter/union if union else 0.0
def match(gt,pred,threshold):
    if not gt or not pred: return []
    matrix=np.array([[iou(p,g) for g in gt] for p in pred],dtype=float)
    weights=np.where(matrix>=threshold,min(matrix.shape)+1.0+matrix,0.0)
    ri,ci=linear_sum_assignment(-weights)
    return [(int(r),int(c),float(matrix[r,c])) for r,c in zip(ri,ci) if matrix[r,c]>=threshold]
def load_har_interval(path, trial_id, har_filename, source_image_id):
    """Return a HAR request-interval proxy plus provenance metadata.

    The interval is selected GET start -> final annotation PUT response completion.
    Trial 02 uses the last annotation GET before prediction (post-reset state).
    Trial 03 uses the /tested GET after the image upload.
    These are request-timestamp proxies, not independent stopwatch measurements.
    """
    data=json.load(open(path,encoding="utf-8"))
    entries=data.get("log",{}).get("entries",[])
    gets=[e for e in entries if e.get("request",{}).get("method")=="GET" and "/annotations?" in e.get("request",{}).get("url","")]
    tested=[e for e in entries if e.get("request",{}).get("method")=="GET" and "/tested?" in e.get("request",{}).get("url","")]
    puts=[e for e in entries if e.get("request",{}).get("method")=="PUT" and "/annotations?" in e.get("request",{}).get("url","")]
    predicts=[e for e in entries if "/predict?" in e.get("request",{}).get("url","")]
    if not puts:
        return None
    if trial_id=="03" and tested:
        start_e=tested[0]
    elif trial_id=="02" and gets and predicts:
        pred_time=datetime.datetime.fromisoformat(predicts[0]["startedDateTime"].replace("Z","+00:00"))
        eligible=[e for e in gets if datetime.datetime.fromisoformat(e["startedDateTime"].replace("Z","+00:00"))<pred_time]
        start_e=eligible[-1] if eligible else gets[-1]
    elif gets:
        start_e=gets[0]
    else:
        return None
    end_e=puts[-1]
    start=datetime.datetime.fromisoformat(start_e["startedDateTime"].replace("Z","+00:00"))
    end=datetime.datetime.fromisoformat(end_e["startedDateTime"].replace("Z","+00:00"))+datetime.timedelta(milliseconds=float(end_e.get("time",0)))

    def event_label(entry):
        req=entry.get("request",{})
        url=req.get("url","")
        path=url.split("://",1)[-1]
        path="/" + path.split("/",1)[1] if "/" in path else path
        path=path.split("?",1)[0]
        return req.get("method","") + " " + path

    project_entry=next((e for e in entries if e.get("request",{}).get("method")=="GET" and "/api/projects/" in e.get("request",{}).get("url","")),None)
    project_id=""
    project_name=""
    if project_entry:
        pm=re.search(r"/api/projects/([0-9a-f-]{36})",project_entry["request"].get("url",""))
        if pm:
            project_id=pm.group(1)
        body=project_entry.get("response",{}).get("content",{}).get("text","")
        try:
            pobj=json.loads(body)
            project_id=pobj.get("id",project_id)
            project_name=pobj.get("name","")
        except Exception:
            pass
    image_uuids=[]
    for entry in entries:
        im=re.search(r"/api/images/([0-9a-f-]{36})/",entry.get("request",{}).get("url",""))
        if im:
            image_uuids.append(im.group(1))
    image_uuid=image_uuids[0] if image_uuids else ""

    suffix_match=re.search(r"(\d{12})",os.path.basename(har_filename))
    if not suffix_match:
        suffix_status="No image-ID suffix in original filename"
    elif suffix_match.group(1)==source_image_id:
        suffix_status="Matches verified source image ID"
    else:
        suffix_status=f"MISMATCH: filename says {suffix_match.group(1)}; verified image is {source_image_id}"

    return {
        "seconds":(end-start).total_seconds(),
        "start_event":event_label(start_e),
        "start_timestamp":start.isoformat(),
        "end_event":event_label(end_e),
        "end_timestamp":end.isoformat(),
        "project_name":project_name,
        "project_id":project_id,
        "predict_recorded":"Yes" if predicts else "No",
        "filename_suffix_status":suffix_status,
        "image_uuid":image_uuid,
    }
def write_csv(path, headers, rows):
    with open(path,"w",newline="",encoding="utf-8-sig") as f:
        w=csv.writer(f); w.writerow(headers); w.writerows(rows)
def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--input-dir",default="inputs"); ap.add_argument("--output-dir",default="output"); args=ap.parse_args()
    inp=os.path.abspath(args.input_dir); out=os.path.abspath(args.output_dir); os.makedirs(out,exist_ok=True)
    gtzip=os.path.join(inp,"Annotra-Ground-Truth.zip")
    with zipfile.ZipFile(gtzip) as z:
        coco=json.loads(z.read("instances_val2017.json"))
        street_train=json.loads(z.read("street_train_gt.json")); street_valid=json.loads(z.read("street_valid_gt.json"))
    ci={x["file_name"]:x for x in coco["images"]}; cc={x["id"]:x["name"] for x in coco["categories"]}
    ca=defaultdict(list)
    for a in coco["annotations"]: ca[a["image_id"]].append(a)
    si={x["file_name"]:x for x in street_train["images"]+street_valid["images"]}
    sa=defaultdict(list); sc={x["id"]:x["name"] for x in street_train["categories"]}
    for d in (street_train,street_valid):
        for a in d["annotations"]: sa[a["image_id"]].append(a)
    candidates={}
    for p in glob.glob(os.path.join(inp,"Annotra-*-Candidates-*.zip"))+glob.glob(os.path.join(inp,"Annotra-Street-Reserve-*.zip")):
        with zipfile.ZipFile(p) as z:
            for n in z.namelist():
                if n.lower().endswith((".jpg",".jpeg",".png")): candidates[hashlib.sha256(z.read(n)).hexdigest()]=os.path.basename(n)
    exports=defaultdict(list)
    for p in glob.glob(os.path.join(inp,"*.zip")):
        if os.path.basename(p).startswith("Annotra-"): continue
        with zipfile.ZipFile(p) as z:
            if "annotations.json" not in z.namelist(): continue
            d=json.loads(z.read("annotations.json")); cats={c["id"]:c["name"] for c in d["categories"]}
            for im in d["images"]:
                raw=z.read(im["file_name"]); sha=hashlib.sha256(raw).hexdigest()
                exports[sha].append((os.path.basename(p),im,[a for a in d["annotations"] if a["image_id"]==im["id"]],cats))
    image_rows=[]; class_rows=[]; match_rows=[]; proposal_rows=[]; timing_rows=[]
    for tid,cond,domain,filename,harfile in TRIALS:
        sha=None
        for p in glob.glob(os.path.join(inp,"Annotra-*-Candidates-*.zip"))+glob.glob(os.path.join(inp,"Annotra-Street-Reserve-*.zip")):
            with zipfile.ZipFile(p) as z:
                for n in z.namelist():
                    if os.path.basename(n)==filename: sha=hashlib.sha256(z.read(n)).hexdigest(); break
            if sha: break
        if not sha or sha not in exports: raise RuntimeError("Image/export hash mismatch: "+filename)
        har_info=load_har_interval(os.path.join(inp,harfile),tid,harfile,os.path.splitext(filename)[0])
        if har_info is None: raise RuntimeError("Missing HAR interval: "+tid)
        candidates_for_trial=[e for e in exports[sha] if os.path.splitext(os.path.basename(e[1]["file_name"]))[0]==har_info["image_uuid"]]
        if len(candidates_for_trial)!=1: raise RuntimeError("Ambiguous or missing export UUID/hash match: "+tid)
        expzip,im,pred_raw,predcats=candidates_for_trial[0]
        pred=[(predcats[a["category_id"]],a["bbox"]) for a in pred_raw]
        if domain in ("Animals","Indoor"):
            gi=ci[filename]; raw=ca[gi["id"]]
            gt=[(MAP[domain][cc[a["category_id"]]],a["bbox"]) for a in raw if cc[a["category_id"]] in MAP[domain]]
        else:
            gi=si[filename]; src=street_train if filename in {x["file_name"] for x in street_train["images"]} else street_valid
            cats={c["id"]:c["name"] for c in src["categories"]}
            raw=[a for a in src["annotations"] if a["image_id"]==gi["id"]]
            gt=[(MAP[domain][cats[a["category_id"]]],a["bbox"]) for a in raw if cats[a["category_id"]] in MAP[domain]]
        per=[]; total_ious=[]
        for cls in MAP[domain].values():
            g=[b for c,b in gt if c==cls]; p=[b for c,b in pred if c==cls]
            m50=match(g,p,.50); m75=match(g,p,.75)
            tp=len(m50); fp=len(p)-tp; fn=len(g)-tp
            pr=tp/(tp+fp) if tp+fp else ""; re=tp/(tp+fn) if tp+fn else ""
            f=2*tp/(len(p)+len(g)) if len(p)+len(g) else ""
            tp75=len(m75); fp75=len(p)-tp75; fn75=len(g)-tp75
            p75=tp75/(tp75+fp75) if tp75+fp75 else ""; r75=tp75/(tp75+fn75) if tp75+fn75 else ""
            f75=2*tp75/(len(p)+len(g)) if len(p)+len(g) else ""
            class_rows.append([tid,domain,cond,cls,len(g),len(p),tp,fp,fn,pr,re,f,tp75,fp75,fn75,f75])
            for r,c,v in m50:
                total_ious.append(v); match_rows.append([tid,domain,cond,filename,cls,"TP",c+1,r+1,v])
            per.append((tp,fp,fn,tp75,fp75,fn75))
        tp=sum(x[0] for x in per); fp=sum(x[1] for x in per); fn=sum(x[2] for x in per)
        tp75=sum(x[3] for x in per); fp75=sum(x[4] for x in per); fn75=sum(x[5] for x in per)
        pr=tp/(tp+fp) if tp+fp else 0; re=tp/(tp+fn) if tp+fn else 0; f=2*pr*re/(pr+re) if pr+re else 0
        p75=tp75/(tp75+fp75) if tp75+fp75 else 0; r75=tp75/(tp75+fn75) if tp75+fn75 else 0
        f75=2*p75*r75/(p75+r75) if p75+r75 else 0
        har_info=load_har_interval(os.path.join(inp,harfile),tid,harfile,os.path.splitext(filename)[0])
        har=har_info["seconds"] if har_info else None
        image_rows.append([tid,domain,cond,filename,expzip,len(gt),len(pred),tp,fp,fn,pr,re,f,tp75,fp75,fn75,f75,float(np.mean(total_ious)) if total_ious else "",har,sha])
        if har_info is not None:
            timing_rows.append([tid,domain,cond,filename,harfile,har_info["seconds"],har_info["start_event"],har_info["start_timestamp"],har_info["end_event"],har_info["end_timestamp"],har_info["project_name"],har_info["project_id"],har_info["predict_recorded"],har_info["filename_suffix_status"],har_info["image_uuid"]])
        if cond=="AI-assisted":
            hp=os.path.join(inp,harfile); hd=json.load(open(hp,encoding="utf-8"))
            pe=next(e for e in hd["log"]["entries"] if "/predict?" in e.get("request",{}).get("url",""))
            response=json.loads(pe["response"]["content"]["text"]); cats=response.get("categories",[])
            accepted=0; temp=[]; used=set()
            for idx,pr0 in enumerate(response.get("predictions",[]),1):
                cls=cats[int(pr0["class_id"])]
                bb=[pr0["x"],pr0["y"],pr0["width"],pr0["height"]]
                matched=next((k for k,(c,b) in enumerate(pred) if k not in used and c==cls and max(abs(float(bb[j])-float(b[j])) for j in range(4))<1e-4),None)
                exact=matched is not None
                if exact: used.add(matched)
                accepted+=int(exact)
                temp.append([tid,domain,filename,idx,cls,pr0["confidence"],*bb,exact,response.get("inference_ms",""),response.get("model_sha256","")])
            extra=max(0,len(pred)-accepted)
            for row in temp: row.extend([accepted,len(temp)-accepted,extra])
            proposal_rows.extend(temp)
    # Pooled summaries.
    cond_rows=[]
    for cond in ("Manual","AI-assisted"):
        rr=[r for r in image_rows if r[2]==cond]
        tp=sum(r[7] for r in rr); fp=sum(r[8] for r in rr); fn=sum(r[9] for r in rr)
        p=tp/(tp+fp); r=tp/(tp+fn); f=2*p*r/(p+r)
        total_time=sum(float(r[18]) for r in rr if r[18] is not None)
        cond_rows.append([cond,len(rr),sum(x[5] for x in rr),sum(x[6] for x in rr),tp,fp,fn,p,r,f,total_time])
    domain_rows=[]
    for dom in ("Animals","Indoor","Street"):
        for cond in ("Manual","AI-assisted"):
            rr=[r for r in image_rows if r[1]==dom and r[2]==cond]
            tp=sum(r[7] for r in rr); fp=sum(r[8] for r in rr); fn=sum(r[9] for r in rr)
            p=tp/(tp+fp); r=tp/(tp+fn); f=2*p*r/(p+r); t=sum(float(x[18]) for x in rr if x[18] is not None)
            domain_rows.append([dom,cond,len(rr),sum(x[5] for x in rr),sum(x[6] for x in rr),tp,fp,fn,p,r,f,t,t/sum(x[5] for x in rr)])
    write_csv(os.path.join(out,"image_results.csv"),["trial","domain","condition","image","export","gt","saved","tp50","fp50","fn50","precision50","recall50","f150","tp75","fp75","fn75","f175","mean_matched_iou50","har_seconds_proxy","sha256"],image_rows)
    write_csv(os.path.join(out,"per_trial_class.csv"),["trial","domain","condition","class","gt","saved","tp50","fp50","fn50","precision50","recall50","f150","tp75","fp75","fn75","f175"],class_rows)
    write_csv(os.path.join(out,"match_details.csv"),["trial","domain","condition","image","class","status","gt_index","saved_index","iou50"],match_rows)
    write_csv(os.path.join(out,"ai_proposals.csv"),["trial","domain","image","proposal","class","confidence","x","y","width","height","exact_saved_copy","inference_ms","model_sha256","accepted_in_trial","rejected_in_trial","extra_manual_boxes"],proposal_rows)
    write_csv(os.path.join(out,"timing_audit.csv"),["trial","domain","condition","image","har_file_as_received","har_proxy_seconds","start_event","start_timestamp","end_event","end_timestamp","project_name","project_id","predict_request_recorded","filename_suffix_check","har_image_uuid"],timing_rows)
    write_csv(os.path.join(out,"condition_summary.csv"),["condition","images","gt_objects","saved_boxes","tp50","fp50","fn50","precision50","recall50","f150","har_proxy_seconds"],cond_rows)
    write_csv(os.path.join(out,"domain_summary.csv"),["domain","condition","images","gt_objects","saved_boxes","tp50","fp50","fn50","precision50","recall50","f150","har_proxy_seconds","har_proxy_seconds_per_gt_object"],domain_rows)
    manual=[r for r in image_rows if r[2]=="Manual"]
    manual_without_08=[r for r in manual if r[0]!="08"]
    ai_rows=[r for r in image_rows if r[2]=="AI-assisted"]
    def scenario_row(label, rr):
        tp=sum(r[7] for r in rr); fp=sum(r[8] for r in rr); fn=sum(r[9] for r in rr)
        p=tp/(tp+fp) if tp+fp else 0; re=tp/(tp+fn) if tp+fn else 0
        f=2*p*re/(p+re) if p+re else 0
        return [label,len(rr),sum(r[5] for r in rr),sum(r[6] for r in rr),tp,fp,fn,p,re,f]
    write_csv(os.path.join(out,"trial08_sensitivity.csv"),
        ["scenario","images","gt_objects","saved_boxes","tp50","fp50","fn50","precision50","recall50","f150"],
        [scenario_row("Manual primary (includes Trial 08)",manual),
         scenario_row("Manual sensitivity (excludes Trial 08)",manual_without_08),
         scenario_row("AI-assisted reference",ai_rows)])
    import statistics as stats
    sensitivity=[]; distributions=[]
    for scenario, excluded in [("All trials",set()),("Exclude 08",{"08"}),("Exclude pair 07-08",{"07","08"}),("Exclude pairs 01-02 and 03-04",{"01","02","03","04"})]:
        for condition in ("Manual","AI-assisted"):
            rr=[r for r in image_rows if r[2]==condition and r[0] not in excluded]
            gt=sum(r[5] for r in rr); saved=sum(r[6] for r in rr); tp=sum(r[7] for r in rr); tp75=sum(r[13] for r in rr)
            tt=[r[18] for r in rr]; io=[r[17] for r in rr if r[17]!=""]
            sensitivity.append([scenario,condition,len(rr),gt,saved,tp,saved-tp,gt-tp,2*tp/(gt+saved),2*tp75/(gt+saved),sum(r[7]*r[17] for r in rr if r[17]!="")/tp,stats.mean(io),sum(tt),stats.mean(tt),stats.median(tt)])
            if not excluded:
                q=stats.quantiles(tt,n=4,method="inclusive")
                distributions.append(["Generic",condition,len(tt),sum(tt),stats.mean(tt),stats.median(tt),stats.stdev(tt),min(tt),max(tt),q[2]-q[0]])
    write_csv(os.path.join(out,"protocol_sensitivity.csv"),["scenario","condition","images","gt","saved","tp50","fp50","fn50","f150","f175","pooled_iou50","macro_iou50","har_total_s","har_mean_s","har_median_s"],sensitivity)
    write_csv(os.path.join(out,"timing_distribution.csv"),["study","condition","n","total_s","mean_s","median_s","sample_sd_s","min_s","max_s","iqr_s"],distributions)
    print("Wrote evaluation CSVs to",out)
if __name__=="__main__": main()
