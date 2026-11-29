"""Publication attribution from the per-paper author–paper–organization triples.

A paper is an organization's publication only when an author listed that organization on that
paper (``affiliation_observations`` of the frozen release graph; graph v5 carries them
unchanged). The researcher-level ``AFFILIATED_WITH`` edge answers a different question, "has
this researcher ever listed this organization", and must never be used to count publications:
it credits an organization with every paper of anyone ever affiliated with it.

Neo4j does not hold the triples, so they are read from a small derived index
(``apps/research-explorer/backend/scripts/build_affiliation_index.py``). When the index is
missing, callers report the question as unavailable; there is no broader fallback.
"""

from __future__ import annotations

from collections import defaultdict
import gzip
import json
from pathlib import Path
from typing import Any, Iterable

#: Core papers of the release (D040), the denominator of the attribution coverage figure.
CORE_PAPERS = 13_617

ATTRIBUTION_BASIS = "paper_affiliation"
ATTRIBUTION_NOTE = (
    "A paper counts for an organization only when an author listed it on that paper; "
    "a paper with several organizations counts once for each."
)


class AffiliationIndex:
    """Organization ↔ paper attribution, and who listed which organization on which paper."""

    def __init__(
        self,
        organizations: dict[str, Iterable[str]],
        authorships: dict[str, dict[str, Iterable[str]]] | None = None,
    ) -> None:
        self._papers: dict[str, frozenset[str]] = {org: frozenset(pids) for org, pids in organizations.items()}
        # organization -> paper -> researchers who listed it there. Absent in the first index format.
        self._authorships: dict[str, dict[str, frozenset[str]]] | None = (
            None
            if authorships is None
            else {org: {pid: frozenset(rs) for pid, rs in papers.items()} for org, papers in authorships.items()}
        )
        paper_orgs: dict[str, set[str]] = defaultdict(set)
        for org, pids in self._papers.items():
            for pid in pids:
                paper_orgs[pid].add(org)
        self._paper_orgs: dict[str, frozenset[str]] = {p: frozenset(o) for p, o in paper_orgs.items()}

    @classmethod
    def from_graph(cls, graph: dict[str, Any]) -> "AffiliationIndex":
        organizations: dict[str, set[str]] = defaultdict(set)
        authorships: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        for obs in graph.get("affiliation_observations") or []:
            organizations[obs["organization_id"]].add(obs["paper_id"])
            authorships[obs["organization_id"]][obs["paper_id"]].add(obs["researcher_id"])
        return cls(organizations, authorships)

    @classmethod
    def load(cls, path: Path | str | None) -> "AffiliationIndex | None":
        if path is None or not Path(path).is_file():
            return None
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            data = json.load(handle)
        return cls(data["organizations"], data.get("authorships"))

    @property
    def has_authorships(self) -> bool:
        return self._authorships is not None

    @property
    def covered_papers(self) -> int:
        """Papers with at least one recorded affiliation."""
        return len(self._paper_orgs)

    def coverage_note(self) -> str:
        return (
            f"{self.covered_papers:,} of {CORE_PAPERS:,} papers have a recorded affiliation, "
            "so organization counts are lower bounds."
        )

    def papers_of(self, organization_id: str) -> frozenset[str]:
        return self._papers.get(organization_id, frozenset())

    def paper_count(self, organization_id: str) -> int:
        return len(self._papers.get(organization_id, ()))

    def organizations_of(self, paper_id: str) -> frozenset[str]:
        return self._paper_orgs.get(paper_id, frozenset())

    def group_by_organization(self, paper_ids: Iterable[str] | None) -> dict[str, list[str]]:
        """organization -> its papers within ``paper_ids`` (all papers when None)."""
        if paper_ids is None:
            return {org: sorted(pids) for org, pids in self._papers.items() if pids}
        grouped: dict[str, list[str]] = defaultdict(list)
        for pid in set(paper_ids):
            for org in self._paper_orgs.get(pid, ()):
                grouped[org].append(pid)
        return {org: sorted(pids) for org, pids in grouped.items()}

    def researchers_at(self, organization_ids: Iterable[str], paper_ids: Iterable[str]) -> dict[str, list[str]]:
        """researcher -> papers (within ``paper_ids``) on which they listed one of the organizations."""
        if self._authorships is None:
            raise ValueError("authorship triples are not available in this affiliation index")
        wanted = set(paper_ids)
        grouped: dict[str, set[str]] = defaultdict(set)
        for org in organization_ids:
            for pid, researchers in self._authorships.get(org, {}).items():
                if pid in wanted:
                    for rid in researchers:
                        grouped[rid].add(pid)
        return {rid: sorted(pids) for rid, pids in grouped.items()}

    def collaborators(self, organization_id: str, paper_ids: Iterable[str] | None = None) -> dict[str, list[str]]:
        """partner -> shared papers within ``paper_ids``.

        The rule of the derived ``COLLABORATED_WITH`` edge: the two organizations need two distinct
        researchers on the paper, so one author with two affiliations is not a collaboration.
        """
        if self._authorships is None:
            raise ValueError("authorship triples are not available in this affiliation index")
        own = self._authorships.get(organization_id, {})
        wanted = None if paper_ids is None else set(paper_ids)
        grouped: dict[str, list[str]] = defaultdict(list)
        for pid, researchers in own.items():
            if wanted is not None and pid not in wanted:
                continue
            for other in self._paper_orgs.get(pid, ()):
                if other == organization_id:
                    continue
                others = self._authorships.get(other, {}).get(pid, frozenset())
                if len(researchers | others) >= 2:
                    grouped[other].append(pid)
        return {org: sorted(pids) for org, pids in grouped.items()}
