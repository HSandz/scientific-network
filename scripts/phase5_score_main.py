#!/usr/bin/env python3
"""Offline aggregate scoring of completed Phase 5 main run against frozen v5 design."""
from pathlib import Path
from collections import Counter
from itertools import combinations
import hashlib, json, math, sqlite3, argparse, os, tempfile
from scientific_network.evaluation import phase5_metrics as m
from scientific_network.evaluation.phase5_parallel import verify_run_integrity

F=("gpt","claude","gemini")
L=("CORRECT","INCORRECT","UNVERIFIABLE")
B=Path("data/processed/data-quality-phase5-v5")
R=Path("reports/runs/phase5-main-parallel-v1").resolve()
C=Path("reports/data-quality-phase5-v5")
O=Path("reports/data-quality-phase5-main-parallel-v1")
REL=("uses_method","uses_dataset","addresses_task","part_of","member_of","applied_to","evaluated_on","related_to")
def read(p): return json.loads(p.read_text())
def jl(p): return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def idx(rows,k):
    d={x[k]:x for x in rows}
    assert len(d)==len(rows)
    return d
def divide(a,b): return a/b if b else None
def write(p,x,mode=0o600):
    data=x if isinstance(x,str) else json.dumps(x,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n"
    fd,tmp=tempfile.mkstemp(dir=p.parent,prefix=".score-")
    try:
        with os.fdopen(fd,"w") as f:
            f.write(data);f.flush();os.fsync(f.fileno())
        os.chmod(tmp,mode);os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def fleiss(rows,labels=L):
    assert rows and all(len(r)==3 and set(r)<=set(labels) for r in rows)
    count=Counter(x for r in rows for x in r)
    po=sum(sum(n*(n-1) for n in Counter(r).values())/6 for r in rows)/len(rows)
    pe=sum((count[x]/(len(rows)*3))**2 for x in labels)
    return {"n":len(rows),"observed_pair_agreement":po,"chance_agreement":pe,"kappa":None if math.isclose(pe,1) else (po-pe)/(1-pe),"unanimous_n":sum(len(set(r))==1 for r in rows),"two_to_one_n":sum(len(set(r))==2 for r in rows),"all_distinct_n":sum(len(set(r))==3 for r in rows)}
def agreement(ids,votes):
    return {"fleiss":fleiss([[votes[f][u]["verdict"] for f in F] for u in ids]),
            "reviewer_distributions":{f:dict(Counter(votes[f][u]["verdict"] for u in ids)) for f in F},
            "pairwise":{a+"__"+b:m.compute_reviewer_agreement([votes[a][u] for u in ids],[votes[b][u] for u in ids]) for a,b in combinations(F,2)}}
def claim_stats(rows):
    counts=Counter(r["verdict"] for r in rows)
    e=[r for r in rows if not r["unknown_sector"]]
    c=lambda r:int(r["verdict"]=="CORRECT")
    d=lambda r:int(r["verdict"] in ("CORRECT","INCORRECT"))
    w={}
    for name,num,den in [
        ("decided_precision",c,d),("verified_correct_fraction",c,lambda r:1),
        ("unverifiable_rate",lambda r:int(r["verdict"]=="UNVERIFIABLE"),lambda r:1),
        ("unresolved_rate",lambda r:int(r["verdict"]=="UNRESOLVED"),lambda r:1),
        ("decided_coverage",d,lambda r:1)]:
        w[name]=m._stratified_srswor_ratio_estimate(e,num,den)
    return {"sample_n":len(rows),"counts":{l:counts[l] for l in (*L,"UNRESOLVED")},
            "scorable_sample_n":len(e),"scorable_frame_n":round(sum(r["design_weight"] for r in e)),
            "unknown_sector_abstentions":len(rows)-len(e),"weighted":w,
            "sample_decided_precision":divide(sum(c(r) for r in e),sum(d(r) for r in e)),
            "correctness_bounds":[w["verified_correct_fraction"]["estimate"],1-sum(r["design_weight"] for r in e if r["verdict"]=="INCORRECT")/sum(r["design_weight"] for r in e)]}
def ek(e):return (e["type"],e["start"],e["end"],e["text"])
def er(k):return dict(zip(("type","start","end","text"),k))
def surf(records,field="entities",txt="text"):
    return {p:[{"type":e["type"],"span":e[txt]} for e in r[field]] for p,r in records.items()}
def papers_iaa(votes,texts,hashes,leaves):
    out={"reviewers":{},"pairwise":{}}
    for f in F:
        out["reviewers"][f]={"complete_papers":len(votes[f]),"entity_occurrences":sum(len(r["entities"]) for r in votes[f].values()),"topic_assignments":sum(len(r["topics"]) for r in votes[f].values())}
    for a,b in combinations(F,2):
        ea={p:r["entities"] for p,r in votes[a].items()};eb={p:r["entities"] for p,r in votes[b].items()}
        occ=m.score_occurrence_entity_mentions(ea,eb,texts,text_hashes_by_paper=hashes,expected_text_hashes_by_paper=hashes,require_text_hashes=True)
        ta={p:set(r["topics"]) for p,r in votes[a].items()};tb={p:set(r["topics"]) for p,r in votes[b].items()}
        out["pairwise"][a+"__"+b]={"entity_exact":occ["exact_occurrence"]["micro"],"entity_relaxed":occ["relaxed_one_to_one"]["micro"],"entity_normalized":m.score_entity_mentions(surf(votes[a]),surf(votes[b]))["micro"],"entity_exact_set_matches":sum(set(map(ek,ea[p]))==set(map(ek,eb[p])) for p in ea),"topic_micro":m.score_multilabel_topics(ta,tb,leaves)["micro"],"topic_exact_set_matches":sum(ta[p]==tb[p] for p in ta),"topic_mean_jaccard":sum(len(ta[p]&tb[p])/len(ta[p]|tb[p]) if ta[p]|tb[p] else 1 for p in ta)/len(ta)}
    binary={t:[[int(t in votes[f][p]["topics"]) for f in F] for p in texts] for t in leaves}
    out["topic_binary_fleiss_by_leaf"]={t:fleiss(rows,(0,1)) for t,rows in binary.items()}
    out["topic_binary_fleiss_pooled"]=fleiss([r for rows in binary.values() for r in rows],(0,1))
    return out
def score_papers(design,refs,pred,texts,hashes,leaves,secondary=True):
    out={}
    for n in ("raw_encoder_mentions","slm_verified_mentions"):
        pp={p:r[n] for p,r in pred.items()}
        out[n]={"exact":m.score_weighted_paper_entities(design,refs,pp,texts,expected_text_hashes_by_paper=hashes)}
        assert out[n]["exact"]["publishable"],out[n]["exact"]["diagnostics"]
        if secondary:
            out[n]["relaxed"]=m.score_weighted_paper_entities(design,refs,pp,texts,mode="occurrence_relaxed",expected_text_hashes_by_paper=hashes)
            out[n]["unique_normalized_surface_sample"]=m.score_entity_mentions(surf(refs),surf(pp,"mentions"))
    out["graph_topics"]=m.score_weighted_paper_topics(design,refs,{p:r["graph_topics"] for p,r in pred.items()},leaves,texts_by_paper=texts,expected_text_hashes_by_paper=hashes)
    assert out["graph_topics"]["publishable"],out["graph_topics"]["diagnostics"]
    if secondary:
        graph=surf({p:r["graph_admitted_entities"] for p,r in pred.items()},txt="name")
        out["graph_admission"]=m.score_entity_mentions(surf(refs),surf({p:r["slm_verified_mentions"] for p,r in pred.items()},"mentions"),graph_admitted_by_paper=graph)["graph_admission_separation"]
    return out
def primary(s):
    return {n:s[n]["exact"]["micro"]["weighted"] for n in ("raw_encoder_mentions","slm_verified_mentions")}|{"graph_topics":s["graph_topics"]["micro"]["weighted"]}
def pct(v):return "N/A" if v is None else f"{v*100:.2f}%"
def interval(v):
    ci=v["ci_95"]
    return f"{pct(ci[0])} – {pct(ci[1])}" if ci is not None else "N/A ("+str(v["ci_withheld_reason"])+")"
def report(s):
    c,p,g=s["claims"],s["papers"],s["graph_snapshot"]
    a=c["agreement"]["all"]["fleiss"]
    lines=["# Phase 5 — Main evaluation results","","**Completed three-family LLM-reference evaluation, not human-verified gold.**","",
        "Frozen v5: 527 claims, 100 papers, 1,881 accepted Low-effort blind reviews, three distinct model-family roles. No additional inference, web acquisition, graph changes, or E4 sample expansion during scoring.","",
        f"Majority: {c['majority_counts']['CORRECT']} correct, {c['majority_counts']['INCORRECT']} incorrect, {c['majority_counts']['UNVERIFIABLE']} unverifiable, {c['majority_counts']['UNRESOLVED']} unresolved. Decided-sample correctness: {pct(c['sample_decided_precision'])}, not all-graph accuracy.",
        f"Agreement: {a['unanimous_n']}/527 unanimous, Fleiss kappa {a['kappa']:.4f}.",
        f"Paper reference: {p['majority_entity_occurrences']} exact entity occurrences and {p['majority_topic_assignments']} leaf-topic assignments.","",
        "## Claim-level support and linking","",
        "Design-weighted decided precision is C/(C+I). Verified fraction includes unverifiable/unresolved in the denominator. Unknown-sector abstentions excluded from the sector estimand. Counts are unweighted. Eight relation tasks measure accepted-edge evidence support, not global recall or independent factual correctness.","",
        "| Task | N | C | I | U | Unresolved | Weighted decided precision | 95% CI | Weighted verified fraction |",
        "|---|---:|---:|---:|---:|---:|---:|---|---:|"]
    for t,x in c["by_task"].items():
        d,w=x["counts"],x["weighted"]
        lines.append(f"| {t} | {x['sample_n']} | {d['CORRECT']} | {d['INCORRECT']} | {d['UNVERIFIABLE']} | {d['UNRESOLVED']} | {pct(w['decided_precision']['estimate'])} | {interval(w['decided_precision'])} | {pct(w['verified_correct_fraction']['estimate'])} |")
    r=c["relation_support_8_frames"]
    lines+=["",f"Combined eight relation frames: {r['counts']['CORRECT']}/{r['sample_n']} sample support ({pct(r['sample_decided_precision'])}), design-weighted decided support {pct(r['weighted']['decided_precision']['estimate'])}. Pool uses task-prefixed strata and population weights.",
        "", "Independent factual accuracy is not estimable: all 240 factual claims abstained; eight of them are unknown-sector abstentions. Do not interpret this as 0% factual accuracy. Correctness bounds are retained in JSON. Census intervals have zero sampling variance; singleton noncensus strata withhold intervals. Boundary-degenerate linearization intervals do not imply perfect truth.",
        "","## Reviewer agreement","","| Scope | N | Unanimous | Split | All distinct | Fleiss kappa |","|---|---:|---:|---:|---:|---:|"]
    for n,x in c["agreement"].items():
        v=x["fleiss"];k="Undefined" if v["kappa"] is None else f"{v['kappa']:.4f}"
        lines.append(f"| {n} | {v['n']} | {v['unanimous_n']} | {v['two_to_one_n']} | {v['all_distinct_n']} | {k} |")
    lines+=["","| Pair | Claim agreement | Cohen kappa | Exact entity F1 | Relaxed entity F1 | Topic F1 | Topic exact sets |","|---|---:|---:|---:|---:|---:|---:|"]
    for n,x in p["agreement"]["pairwise"].items():
        v=c["agreement"]["all"]["pairwise"][n]
        lines.append(f"| {n} | {pct(v['raw_agreement'])} | {v['cohens_kappa_3label']:.4f} | {pct(x['entity_exact']['f1'])} | {pct(x['entity_relaxed']['f1'])} | {pct(x['topic_micro']['f1'])} | {x['topic_exact_set_matches']}/100 |")
    lines+=["","## Paper extraction and topic classification","",
        "Primary: exact occurrence-level spans and design-weighted micro ratio-of-totals. Topic classification uses 16 assignable leaves. Relaxed one-to-one span matching and normalized unique surfaces are secondary.","",
        "| Comparator | Weighted precision | Weighted recall | Weighted micro F1 | Sample F1 |","|---|---:|---:|---:|---:|"]
    for n,label in (("raw_encoder_mentions","Encoder-only"),("slm_verified_mentions","Encoder+SLM"),("graph_topics","Graph topics")):
        r=p["comparators"][n];v=r["micro"] if n=="graph_topics" else r["exact"]["micro"];w=v["weighted"]
        lines.append(f"| {label} | {pct(w['precision'])} | {pct(w['recall'])} | {pct(w['f1'])} | {pct(v['unweighted_sample_descriptive']['f1'])} |")
    lines+=["","| Entity type | Encoder P | R | F1 | Encoder+SLM P | R | F1 |","|---|---:|---:|---:|---:|---:|---:|"]
    for t in m.ALLOWED_ENTITY_TYPES:
        xs=[p["comparators"][n]["exact"]["per_type"][t]["weighted"] for n in ("raw_encoder_mentions","slm_verified_mentions")]
        lines.append("| "+t+" | "+" | ".join(pct(x[k]) for x in xs for k in ("precision","recall","f1"))+" |")
    lines+=["",f"Graph topic macro-F1: {pct(p['comparators']['graph_topics']['macro']['f1_defined_mean'])}; weighted coverage: {pct(p['comparators']['graph_topics']['prediction_coverage']['weighted'])}.",
        f"Normalized unique-surface graph admission coverage (sample diagnostic): {pct(p['comparators']['graph_admission']['paper_level_graph_admission_coverage'])}; not global KG recall.",
        "Encoder+SLM minus encoder-only (paired point estimates): "+", ".join(f"{k} {v*100:+.2f} pp" for k,v in p["encoder_plus_slm_minus_encoder_only"].items())+". This is not a statistical significance claim.",
        "","| Reference sensitivity | Encoder F1 | Encoder+SLM F1 | Topic F1 |","|---|---:|---:|---:|"]
    for n,x in p["reference_sensitivity"].items():
        lines.append("| "+n+" | "+" | ".join(pct(x[k]["f1"]) for k in ("raw_encoder_mentions","slm_verified_mentions","graph_topics"))+" |")
    lines+=["","Full per-type/per-leaf metrics, CIs and withholding reasons, reference sensitivity, and claim-task agreement are in main-summary.json.","",
        "## Frozen graph structural quality","",f"{g['reconciled_totals']['official_papers']:,} papers; {g['reconciled_totals']['application_nodes']:,} nodes; {g['reconciled_totals']['application_relations']:,} edges; {g['reconciled_totals']['evidence_records']:,} evidence records. Unique IDs; zero dangling endpoints and evidence references. Structural integrity is distinct from semantic accuracy.",
        "","## Methodological notes","",
        "- Model-majority reference, not human gold. Agreement includes easy factual abstentions; in-source agreement reported separately. GPT is configured through 9router; upstream model identity is not independently exposed. Gemini isolation waived; no detected tool use.",
        "- Sampling intervals condition on fixed reviewer labels and do not include model error. Reference sensitivity is descriptive.",
        "- SLM-only excluded (2/100 overlapping papers, no occurrence offsets); no complete three-way ablation. E4 extension not executed; exact E4 requirements not claimed met.",
        "- No graph promotion/deployment or new inference.",
        "","## Reproduction","","Run .venv/bin/python scripts/phase5_score_main.py after strict majority export. Report manifest binds frozen inputs, script and results. Detailed evidence and references remain private in the run directory.",""]
    return "\n".join(lines)
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--self-test",action="store_true");args=ap.parse_args()
    if args.self_test:
        assert fleiss([["CORRECT"]*3])["kappa"] is None
        assert fleiss([["CORRECT"]*3,["INCORRECT"]*3])["kappa"]==1
        assert fleiss([list(L)])["all_distinct_n"]==1
        rows=[{"stratum":"a","stratum_population_n":10,"stratum_sample_n":2,"design_weight":5.0,"unknown_sector":False,"verdict":x} for x in ("CORRECT","INCORRECT")]
        assert claim_stats(rows)["weighted"]["decided_precision"]["estimate"]==.5
        assert claim_stats(rows)["correctness_bounds"]==[.5,.5]
        rows[1]["verdict"]="UNRESOLVED";assert claim_stats(rows)["correctness_bounds"]==[.5,1.]
        print("6 focused scoring assertions passed");return
    integrity=verify_run_integrity(run_dir=R,repo_root=Path.cwd());assert integrity["valid"] and integrity["all_completed"],integrity
    samples=read(B/"frozen-sample-ids.json");cm=idx(read(R/"majority/claims_majority.json"),"unit_id");pm=idx(read(R/"majority/papers_majority.json"),"paper_id")
    assert len(cm)==527 and len(pm)==100
    cv={f:{} for f in F};pv={f:{} for f in F};cp={};pp={};sessions=set();pins=[];prov=Counter()
    with sqlite3.connect(f"file:{R/'state.sqlite'}?mode=ro",uri=True) as db:
        db.row_factory=sqlite3.Row;db.execute("BEGIN")
        assert db.execute("select global_state from runs").fetchone()[0]=="COMPLETED" and db.execute("select count(*) from worker_slots").fetchone()[0]==0
        attempts=[dict(x) for x in db.execute("select reviewer_family,state,count(*) n from attempts group by reviewer_family,state")]
        for x in db.execute("select * from frozen_items"):
            p=Path(x["packet_path"]);p=p if p.is_absolute() else R/p;assert sha(p)==x["packet_sha256"]
            (cp if x["item_type"]=="claim" else pp)[x["item_id"]]=read(p)["packet"]
        for x in db.execute("select * from provider_items order by reviewer_family,item_id"):
            assert x["state"]=="COMPLETED";f,u=x["reviewer_family"],x["item_id"]
            p=Path(x["accepted_result_path"]);p=p if p.is_absolute() else R/p;assert sha(p)==x["accepted_result_sha256"]
            r=read(p);meta=r.get("reviewer_metadata") or r["annotator_provenance"]
            assert meta["configured_effort"]=="low" and meta["model_family"]==f and meta["session_id"]==x["accepted_session_id"] and meta["session_id"] not in sessions
            sessions.add(meta["session_id"]);prov[(f,meta["model_id"],meta.get("model_verification_status"))]+=1;pins.append([f,u,x["accepted_result_sha256"],x["accepted_raw_sha256"]])
            if u in cp:
                v=m.validate_verdict_records([cp[u]],[r],strict=True)
                assert v["is_complete"],v["errors"]
                cv[f][u]=r
            else:
                assert r["annotation_status"]=="complete";pv[f][u]=r
    assert len(sessions)==1881 and all(set(cv[f])==set(cm) and set(pv[f])==set(pm) for f in F)
    rows=[];detailc=[]
    for t,d in samples["claim_tasks"].items():
        for item in d["items"]:
            u=item["unit_id"];pkt=cp[u];votes={f:cv[f][u]["verdict"] for f in F};assert cm[u]["votes"]==votes and pkt["task"]==t==cm[u]["task"]
            for k in ("design_weight","stratum","stratum_population_n","stratum_sample_n","inclusion_probability"):assert item[k]==pkt[k]
            v,n=Counter(votes.values()).most_common(1)[0];v=v if n>=2 else "UNRESOLVED"
            assert cm[u]["majority_verdict"]==v
            if t in m.FACTUAL_CORRECTNESS_TASKS:assert set(votes.values())=={"UNVERIFIABLE"}
            rows.append({**item,"task":t,"stratum":t+"::"+item["stratum"],"verdict":v,"unknown_sector":t=="organization_sector" and pkt["claim"].get("stated_sector")=="unknown"})
            detailc.append({**cm[u],"supporting_reviewers":[f for f in F if votes[f]==v],"evidence_refs_by_reviewer":{f:cv[f][u]["evidence_refs"] for f in F}})
    assert len(rows)==527
    counts=Counter(r["verdict"] for r in rows);bytask={t:claim_stats([r for r in rows if r["task"]==t]) for t in sorted(samples["claim_tasks"])}
    scopes={"all":[r["unit_id"] for r in rows],"in_source":[r["unit_id"] for r in rows if r["task"] not in m.FACTUAL_CORRECTNESS_TASKS],"independent_factual":[r["unit_id"] for r in rows if r["task"] in m.FACTUAL_CORRECTNESS_TASKS]}
    claims={"majority_counts":{l:counts[l] for l in (*L,"UNRESOLVED")},"sample_decided_precision":divide(counts["CORRECT"],counts["CORRECT"]+counts["INCORRECT"]),"by_task":bytask,"relation_support_8_frames":claim_stats([r for r in rows if r["task"] in REL]),"agreement":{k:agreement(us,cv) for k,us in scopes.items()},"agreement_by_task":{t:agreement([r["unit_id"] for r in rows if r["task"]==t],cv) for t in bytask},"reviewer_sensitivity_by_task":{f:{t:claim_stats([{**r,"verdict":cv[f][r["unit_id"]]["verdict"]} for r in rows if r["task"]==t]) for t in bytask} for f in F}}
    blind=idx(jl(B/"packets/paper_reference/blind_reference_packets.jsonl"),"paper_id");assert set(blind)==set(pp)==set(pm)
    texts={p:r["annotation_text"] for p,r in blind.items()};hashes={p:r["annotation_text_sha256"] for p,r in blind.items()};leaves=[r["id"] for r in next(iter(blind.values()))["taxonomy_leaves"]];assert len(leaves)==len(set(leaves))==16
    refs={i:{} for i in (1,2,3)};detailp=[];ecount=Counter();tcount=Counter()
    for p,pkt in blind.items():
        assert pkt["annotation_text"]==pp[p]["annotation_text"] and hashlib.sha256(texts[p].encode()).hexdigest()==hashes[p]
        for f in F:
            r=pv[f][p];assert r["annotation_text_sha256"]==hashes[p] and r["text_scope"]==pkt["text_scope"] and set(r["topics"])<=set(leaves)
            m._validate_paper_mentions({p:r["entities"]},texts,role=f,text_hashes_by_paper=hashes,expected_text_hashes_by_paper=hashes)
            assert len(r["topics"])==len(set(r["topics"])) and set(r["topic_support_spans"])==set(r["topics"])
            for spans in r["topic_support_spans"].values():
                assert spans
                for sp in spans:assert 0<=sp["start"]<sp["end"]<=len(texts[p]) and texts[p][sp["start"]:sp["end"]]==sp["text"]
        ec=Counter(k for f in F for k in set(map(ek,pv[f][p]["entities"])));tc=Counter(t for f in F for t in set(pv[f][p]["topics"]));ecount.update(ec.values());tcount.update(tc.values())
        assert {ek(e):e["votes"] for e in pm[p]["entities"]}=={k:n for k,n in ec.items() if n>=2}
        assert {t["topic_id"]:t["votes"] for t in pm[p]["topic_votes"]}=={k:n for k,n in tc.items() if n>=2}
        for i in refs:refs[i][p]={"paper_id":p,"annotation_status":"complete","annotation_text_sha256":hashes[p],"text_scope":pkt["text_scope"],"entities":[er(k) for k,n in sorted(ec.items()) if n>=i],"topics":sorted(k for k,n in tc.items() if n>=i)}
        detailp.append({**refs[2][p],"entities":pm[p]["entities"],"topic_votes":pm[p]["topic_votes"],"topic_support_by_reviewer":{f:pv[f][p]["topic_support_spans"] for f in F}})
    pred=idx(jl(B/"packets/paper_reference/prediction_comparator_inputs.jsonl"),"paper_id");assert set(pred)==set(blind) and all(r["annotation_text_sha256"]==hashes[p] for p,r in pred.items())
    design=samples["paper_reference"]["items"];assert set(m.validate_paper_sample_design(design))==set(blind)
    scored=score_papers(design,refs[2],pred,texts,hashes,leaves)
    sens={"majority_2_of_3":primary(scored)}
    for n,r in [("unanimous_3_of_3",refs[3]),("union_1_of_3",refs[1]),*((f,pv[f]) for f in F)]:
        sens[n]=primary(score_papers(design,r,pred,texts,hashes,leaves,False))
    p0=primary(scored);diff={k:p0["slm_verified_mentions"][k]-p0["raw_encoder_mentions"][k] for k in ("precision","recall","f1")}
    papers={"sample_n":100,"paper_frame_n":samples["paper_reference"]["population_n"],"majority_entity_occurrences":sum(len(r["entities"]) for r in refs[2].values()),"majority_topic_assignments":sum(len(r["topics"]) for r in refs[2].values()),"entity_occurrences_by_votes":dict(ecount),"topic_assignments_by_votes":dict(tcount),"agreement":papers_iaa(pv,texts,hashes,leaves),"comparators":scored,"reference_sensitivity":sens,"encoder_plus_slm_minus_encoder_only":diff,"slm_only":{"status":"not_measured","reason":"2/100 overlap and no occurrence offsets"},"text_scope_counts":dict(Counter(r["text_scope"] for r in blind.values()))}
    graph=read(C/"scorecard.json")
    result={"run_id":"phase5-main-parallel-v1","protocol_version":"phase5-eval-v5","status":"COMPLETED_AGGREGATE_SCORED","reference_status":"three_llm_majority_vote_reference_not_human_verified","human_validation":"not_performed","accepted_reviews":1881,"attempts":attempts,"reviewer_provenance":[{"family":f,"model":model,"verification_status":status,"n":n,"effort":"low"} for (f,model,status),n in sorted(prov.items())],"claims":claims,"papers":papers,"graph_snapshot":{k:graph[k] for k in ("graph_binding","reconciled_totals","integrity_checks","reconciliation_passed")},"methodology":{"new_model_calls":0,"factual_accuracy":"not_estimable","gpt_routing":"configured 9router; upstream model not independently exposed","gemini_isolation":"waived; no detected tools","e4_extension":"not_executed","global_kg_recall":"not_measurable"}}
    private=R/"scoring";private.mkdir(mode=0o700,exist_ok=True);O.mkdir(mode=0o700,exist_ok=True)
    assert not any((O/n).exists() for n in ("main-summary.json","main-report.md","report-manifest.json")),"existing output; refusing overwrite"
    write(private/"claim-majority-reference-with-evidence.json",detailc);write(private/"paper-majority-reference-with-support.json",detailp);write(private/"accepted-hash-index.json",pins)
    write(O/"main-summary.json",result,0o644);write(O/"main-report.md",report(result),0o644)
    root=Path.cwd().resolve();inputs=[R/"run-manifest.json",R/"majority/claims_majority.json",R/"majority/papers_majority.json",B/"frozen-sample-ids.json",B/"packets/paper_reference/blind_reference_packets.jsonl",B/"packets/paper_reference/prediction_comparator_inputs.jsonl",C/"scorecard.json",C/"artifact-manifest.json",Path("src/scientific_network/evaluation/phase5_metrics.py"),Path(__file__),private/"accepted-hash-index.json",private/"claim-majority-reference-with-evidence.json",private/"paper-majority-reference-with-support.json"]
    write(O/"report-manifest.json",{"run_id":result["run_id"],"input_sha256":{str(p.resolve().relative_to(root)):sha(p) for p in inputs},"output_sha256":{n:sha(O/n) for n in ("main-summary.json","main-report.md")},"new_model_calls":0},0o644)
    print(json.dumps({"report_dir":str(O),"claim_counts":claims["majority_counts"],"agreement":claims["agreement"]["all"]["fleiss"],"paper_metrics":p0,"delta":diff},sort_keys=True))
if __name__=="__main__":main()
