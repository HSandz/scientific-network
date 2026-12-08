"""Build the frozen W7 development suite from Ask development questions."""
from __future__ import annotations

import hashlib
import json

from ask_regression import SETS, jsonl


# Each follow-up points to the immediately preceding turn unless it is explicitly
# another page of the same ranking. No fixture contains expected graph IDs.
CONVERSATIONS = [
    ("org-pages", "rank-org-1", [("Show more", {"page": "more"}),
                                 ("Next 10", {"page": "next", "size": 10})]),
    ("researcher-page", "rank-res-1", [("Next 10", {"page": "next", "size": 10})]),
    ("partner-page", "collab-1", [("Show more", {"page": "more"})]),
    ("paper-page", "cite-1", [("Show more", {"page": "more"})]),
    ("all-ranked", "conv-A-1", [("Show all of them", {"page": "all"})]),
    ("conference-page", "rank-org-3", [("Next 10", {"page": "next", "size": 10})]),
    ("org-ordinal", "rank-org-1", [("Which papers did the second one publish?", {"position": 2})]),
    ("paper-ordinal", "cite-1", [("Who wrote the third paper?", {"position": 3})]),
    ("tied-researcher", "rank-res-1", [("Tell me about the second person, including any ties at that rank.",
                                       {"position": 2, "ties": True})]),
    ("method-ordinal", "trend-1", [("Who publishes the most on the first one?", {"position": 1})]),
    ("paper-scope", "rank-res-2", [("Show me their latest papers.", {"position": 1, "keep": ["venue", "year", "subject"]})]),
    ("venue-scope", "conv-A-1", [("Only AAAI in 2024, please.", {"set": {"venue": ["AAAI"], "year": [2024, 2024]}, "keep": ["subject"]}),
                                 ("And now only IJCAI.", {"set": {"venue": ["IJCAI"]}, "keep": ["year", "subject"]})]),
    ("keep-venue", "rank-org-3", [("How about 2023?", {"set": {"year": [2023, 2023]}, "keep": ["venue", "sector"]})]),
    ("keep-year", "informal-2", [("Now only IJCAI.", {"set": {"venue": ["IJCAI"]}, "keep": ["year", "subject", "organization_id"]})]),
    ("person-pronoun", "entity-3", [("Who are their top collaborators?", {"subject_ref": True})]),
    ("organization-pronoun", "entity-1", [("Who are their main research collaborators?", {"subject_ref": True})]),
]


def main() -> None:
    dev = {case["id"]: case for case in jsonl(SETS / "dev-v1.1.jsonl")}
    output = []
    for name, source, turns in CONVERSATIONS:
        first = dev[source]
        if first.get("conversation") and not source.endswith("-1"):
            raise ValueError("conversation seeds must be first turns")
        for turn, (question, expect) in enumerate([(first["question"], {}), *turns], 1):
            output.append({
                "id": f"{name}-{turn}", "conversation": name, "question": question,
                "mode": first.get("mode", "auto"), "dev_source": source, "expect": expect,
            })
    path = SETS / "conv-dev-v1.jsonl"
    content = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in output).encode()
    path.write_bytes(content)
    path.with_suffix(".sha256").write_text(f"{hashlib.sha256(content).hexdigest()}  {path.name}\n")


if __name__ == "__main__":
    main()
