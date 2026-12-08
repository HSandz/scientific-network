"""Generate and freeze the 12-question ``global-dev-v2`` confirmation set from L1 community reports."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import random
import re

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_REPORTS = ROOT / "reports/final-exam/rag-v1/community-reports.json"
DEFAULT_COMMUNITIES = ROOT / "reports/final-exam/rag-v1/research-communities.json"
DEFAULT_V1_SUITE = ROOT / "data/manifests/global-dev-v1/ask-suite.jsonl"
DEFAULT_OUT = ROOT / "data/manifests/global-dev-v2"

WHOLE_CORPUS_QUESTIONS_V2 = [
    ("gdev2-corpus-1", "Across all corpus communities, which research topics dominate the 2021 to 2025 papers?"),
    ("gdev2-corpus-2", "What overview of research themes emerges across the full AAAI and IJCAI community hierarchy?"),
    ("gdev2-corpus-3", "Which AI subfields show noticeable shifts or expansion across communities from 2021 to 2025?"),
    ("gdev2-corpus-4", "Summarize the primary research focus of each major community in the collection."),
]


def _short_l1_label(report: dict) -> str:
    title = str(report.get("title") or report["community_id"]).strip().rstrip(".")
    title = re.sub(r"^(?:Research\s+)?[Cc]ommunity\s+(?:research:)?L1:\d+\s*[-:]\s*", "", title)
    title = re.sub(r"^(?:Research\s+)?[Cc]ommunity\s+(?:research:)?L1:\d+\s+focuses\s+on\s+", "", title)
    title = re.sub(r"\s*\(L1\)\s*$", "", title)
    title = re.sub(r"\s+Research\s+Community$", "", title, flags=re.I)
    title = re.sub(r"\s+in China\s*\(2021-2025\)$", "", title, flags=re.I)
    title = re.sub(r"\s+with\s+.*$", "", title)
    title = re.sub(r"\s+from\s+2024-2025$", "", title)
    return title[:80].strip()


def build_global_dev_v2_suite(
    reports_path: Path,
    communities_path: Path,
    v1_suite_path: Path = DEFAULT_V1_SUITE,
    seed: int = 1702,
) -> list[dict]:
    rng = random.Random(seed)
    reports_doc = json.loads(reports_path.read_text(encoding="utf-8"))["reports"]
    comm_doc = json.loads(communities_path.read_text(encoding="utf-8"))["communities"]
    rep_ids = {r["community_id"] for r in reports_doc}
    l1_reports = sorted(
        [r for r in reports_doc if r.get("network") == "research" and r.get("level") == 1],
        key=lambda r: (-int(r.get("paper_count") or 0), r["community_id"]),
    )

    v1_cases = [json.loads(line) for line in v1_suite_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    v1_subjects = {str(c.get("subject_id") or "") for c in v1_cases if c.get("subject_id")}
    v1_parent_l1s = {str(c.get("parent_l1") or "") for c in v1_cases if c.get("parent_l1")}
    v1_pairs = {frozenset(c.get("community_ids") or []) for c in v1_cases if c.get("community_ids")}

    cases: list[dict] = [
        {"id": cid, "question": q, "mode": "global", "scope_type": "whole_corpus", "expect": {}}
        for cid, q in WHOLE_CORPUS_QUESTIONS_V2
    ]

    # 4 single-subject questions drawn with seed 1702 from L1 communities with >= 3 L0 children not used as v1 parent_l1s.
    subj_candidates: list[tuple[str, str, str]] = []
    for rep in l1_reports:
        cid = rep["community_id"]
        if cid in v1_parent_l1s:
            continue
        comm = comm_doc.get(cid) or {}
        l0_reps = [ch for ch in (comm.get("children") or []) if ch in rep_ids]
        if len(l0_reps) < 3:
            continue
        for ent in comm.get("top_entities") or []:
            if ent.get("label") not in ("Topic", "Method", "Task"):
                continue
            sid = str(ent.get("id") or "")
            name = str(ent.get("name") or "").strip()
            if not name or not sid or sid in v1_subjects or int(ent.get("papers") or 0) < 50:
                continue
            clean_name = re.sub(r"\s*\([^)]*\)\s*", "", name).strip()
            subj_candidates.append((cid, sid, clean_name))
            break

    if len(subj_candidates) < 4:
        raise RuntimeError(f"Expected >= 4 subject candidates for v2, found {len(subj_candidates)}")
    chosen_subjs = rng.sample(subj_candidates, 4)
    for idx, (parent_cid, sid, sname) in enumerate(chosen_subjs, 1):
        cases.append({
            "id": f"gdev2-subj-{idx}",
            "question": f"What key research themes characterize {sname} across communities?",
            "mode": "global",
            "scope_type": "subject",
            "subject_id": sid,
            "subject_name": sname,
            "parent_l1": parent_cid,
            "expect": {},
        })

    # 4 cross-community L1 comparison questions from L1s with >= 2 L0 children, disjoint from v1 pairs and favoring fresh L1s.
    eligible_l1 = [
        r for r in l1_reports
        if len([ch for ch in ((comm_doc.get(r["community_id"]) or {}).get("children") or []) if ch in rep_ids]) >= 2
    ]
    fresh_l1 = [r for r in eligible_l1 if r["community_id"] in {"research:L1:9", "research:L1:10", "research:L1:11", "research:L1:12"}]
    older_l1 = [r for r in eligible_l1 if r not in fresh_l1]
    rng.shuffle(fresh_l1)
    rng.shuffle(older_l1)
    used_in_cmp: set[str] = set()
    cmp_pairs: list[tuple[dict, dict]] = []
    # Pair each fresh L1 (L1:9..L1:12) with an eligible partner not used in v1 pairs.
    for ra in fresh_l1:
        partners = [
            rb for rb in (older_l1 + fresh_l1)
            if rb["community_id"] != ra["community_id"]
            and rb["community_id"] not in used_in_cmp
            and frozenset((ra["community_id"], rb["community_id"])) not in v1_pairs
        ]
        if not partners or ra["community_id"] in used_in_cmp:
            continue
        rb = partners[0]
        cmp_pairs.append((ra, rb))
        used_in_cmp.update((ra["community_id"], rb["community_id"]))
        if len(cmp_pairs) == 4:
            break

    if len(cmp_pairs) < 4:
        raise RuntimeError(f"Expected 4 fresh comparison pairs for v2, built {len(cmp_pairs)}")
    for idx, (ra, rb) in enumerate(cmp_pairs, 1):
        la, lb = _short_l1_label(ra), _short_l1_label(rb)
        cases.append({
            "id": f"gdev2-cmp-{idx}",
            "question": f"Compare the research themes of {la} versus {lb}.",
            "mode": "global",
            "scope_type": "compare_l1",
            "community_ids": [ra["community_id"], rb["community_id"]],
            "expect": {},
        })

    if len(cases) != 12:
        raise RuntimeError(f"Expected 12 global-dev-v2 questions, built {len(cases)}")
    return cases


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, default=DEFAULT_REPORTS)
    parser.add_argument("--communities", type=Path, default=DEFAULT_COMMUNITIES)
    parser.add_argument("--v1-suite", type=Path, default=DEFAULT_V1_SUITE)
    parser.add_argument("--seed", type=int, default=1702)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)

    cases = build_global_dev_v2_suite(args.reports, args.communities, args.v1_suite, args.seed)
    args.out.mkdir(parents=True, exist_ok=True)
    suite_path = args.out / "ask-suite.jsonl"
    suite_path.write_text(
        "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases),
        encoding="utf-8",
    )
    digest = hashlib.sha256(suite_path.read_bytes()).hexdigest()
    manifest = {
        "suite": "global-dev-v2",
        "seed": args.seed,
        "count": len(cases),
        "ask-suite.jsonl": digest,
        "scope_counts": {
            "whole_corpus": sum(1 for c in cases if c["scope_type"] == "whole_corpus"),
            "subject": sum(1 for c in cases if c["scope_type"] == "subject"),
            "compare_l1": sum(1 for c in cases if c["scope_type"] == "compare_l1"),
        },
        "source_reports": str(args.reports.relative_to(ROOT)),
        "source_communities": str(args.communities.relative_to(ROOT)),
    }
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    for c in cases:
        print(f"  {c['id']:14s}: {c['question']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
