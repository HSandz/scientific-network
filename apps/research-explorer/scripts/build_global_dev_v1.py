"""Generate and freeze the 12-question ``global-dev-v1`` evaluation set from L1 community reports."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_REPORTS = ROOT / "reports/final-exam/rag-v1/community-reports.json"
DEFAULT_COMMUNITIES = ROOT / "reports/final-exam/rag-v1/research-communities.json"
DEFAULT_OUT = ROOT / "data/manifests/global-dev-v1"

WHOLE_CORPUS_QUESTIONS = [
    ("gdev-corpus-1", "What are the main research themes across the AAAI and IJCAI paper collection?"),
    ("gdev-corpus-2", "Which broad research areas appear across different communities in this collection?"),
    ("gdev-corpus-3", "What emerging or fast-growing research directions span the corpus from 2021 to 2025?"),
    ("gdev-corpus-4", "How are major AI research themes distributed across the corpus communities?"),
]


def _short_l1_label(report: dict) -> str:
    title = str(report.get("title") or report["community_id"]).strip().rstrip(".")
    title = re.sub(r"^(?:Research\s+)?[Cc]ommunity\s+(?:research:)?L1:\d+\s*[-:]\s*", "", title)
    title = re.sub(r"^(?:Research\s+)?[Cc]ommunity\s+L1:\d+\s+focuses\s+on\s+", "", title)
    title = re.sub(r"\s*\(L1\)\s*$", "", title)
    title = re.sub(r"\s+Research\s+Community$", "", title, flags=re.I)
    title = re.sub(r"\s+in China\s*\(2021-2025\)$", "", title, flags=re.I)
    title = re.sub(r"\s+with\s+.*$", "", title)
    return title[:80].strip()


def build_global_dev_suite(reports_path: Path, communities_path: Path) -> list[dict]:
    reports_doc = json.loads(reports_path.read_text(encoding="utf-8"))["reports"]
    comm_doc = json.loads(communities_path.read_text(encoding="utf-8"))["communities"]
    rep_ids = {r["community_id"] for r in reports_doc}
    l1_reports = sorted(
        [r for r in reports_doc if r.get("network") == "research" and r.get("level") == 1],
        key=lambda r: (-int(r.get("paper_count") or 0), r["community_id"]),
    )

    cases: list[dict] = [
        {"id": cid, "question": q, "mode": "global", "scope_type": "whole_corpus", "expect": {}}
        for cid, q in WHOLE_CORPUS_QUESTIONS
    ]

    # 4 single-subject global questions drawn deterministically from distinct L1 communities with L0 children.
    used_subjects: set[str] = set()
    subject_idx = 0
    for rep in l1_reports:
        cid = rep["community_id"]
        comm = comm_doc.get(cid) or {}
        l0_reps = [ch for ch in (comm.get("children") or []) if ch in rep_ids]
        if len(l0_reps) < 3:
            continue
        chosen = None
        for ent in comm.get("top_entities") or []:
            if ent.get("label") not in ("Topic", "Method", "Task"):
                continue
            name = str(ent.get("name") or "").strip()
            if not name or name.lower() in used_subjects or int(ent.get("papers") or 0) < 100:
                continue
            # Avoid parenthetical abbreviations in question wording for cleaner linking/readability.
            clean_name = re.sub(r"\s*\([^)]*\)\s*", "", name).strip()
            chosen = (ent["id"], clean_name)
            used_subjects.add(name.lower())
            break
        if chosen is None:
            continue
        subject_idx += 1
        cases.append({
            "id": f"gdev-subj-{subject_idx}",
            "question": f"What are the main themes in {chosen[1]} research?",
            "mode": "global",
            "scope_type": "subject",
            "subject_id": chosen[0],
            "subject_name": chosen[1],
            "parent_l1": cid,
            "expect": {},
        })
        if subject_idx == 4:
            break

    # 4 cross-community comparison questions across top distinct L1 labels.
    pairs = [(0, 1), (2, 3), (4, 5), (6, 7)]
    for pair_idx, (i, j) in enumerate(pairs, 1):
        ra, rb = l1_reports[i], l1_reports[j]
        la, lb = _short_l1_label(ra), _short_l1_label(rb)
        cases.append({
            "id": f"gdev-cmp-{pair_idx}",
            "question": f"How do the themes of {la} and {lb} differ?",
            "mode": "global",
            "scope_type": "compare_l1",
            "community_ids": [ra["community_id"], rb["community_id"]],
            "expect": {},
        })

    if len(cases) != 12:
        raise RuntimeError(f"Expected 12 global-dev-v1 questions, built {len(cases)}")
    return cases


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, default=DEFAULT_REPORTS)
    parser.add_argument("--communities", type=Path, default=DEFAULT_COMMUNITIES)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)

    cases = build_global_dev_suite(args.reports, args.communities)
    args.out.mkdir(parents=True, exist_ok=True)
    suite_path = args.out / "ask-suite.jsonl"
    suite_path.write_text(
        "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases),
        encoding="utf-8",
    )
    digest = hashlib.sha256(suite_path.read_bytes()).hexdigest()
    manifest = {
        "suite": "global-dev-v1",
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
