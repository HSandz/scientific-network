"""Bounded read-only independent evidence acquisition and two-level offline packager for Phase 5.2."""

from __future__ import annotations

import hashlib
import html as html_lib
import json
import os
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from scientific_network.quality.provenance import sha256_file

ALLOWED_ACQUISITION_DOMAINS = frozenset({
    "api.ror.org",
    "www.wikidata.org",
    "ojs.aaai.org",
    "www.ijcai.org",
    "ijcai.org",
    "api.crossref.org",
})

MAX_HTTP_REQUESTS = 350
MAX_RESPONSE_BYTES = 8_000_000
REQUEST_TIMEOUT_SECONDS = 15
DOMAIN_SLEEP_SECONDS = 0.35
DOMAIN_BLOCK_THRESHOLD = 3


def _chmod_tree_private(root: Path) -> None:
    """Enforce mode 0700 on all directories and mode 0600 on all regular files under root."""
    if not root.exists():
        return
    if root.is_dir():
        os.chmod(root, 0o700)
        for p in root.rglob("*"):
            if p.is_symlink():
                raise ValueError(f"Symlink not permitted in private directory: {p}")
            if p.is_dir():
                os.chmod(p, 0o700)
            elif p.is_file():
                os.chmod(p, 0o600)


def _norm_ror_id(ror: str | None) -> str | None:
    if not ror:
        return None
    val = ror.strip()
    if val.startswith("https://ror.org/"):
        val = val[len("https://ror.org/"):]
    elif val.startswith("http://ror.org/"):
        val = val[len("http://ror.org/"):]
    return val.strip("/") or None


def _norm_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    val = doi.strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if val.startswith(prefix):
            val = val[len(prefix):]
    return val.strip() or None


def _norm_text_simple(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _scan_existing_phase2_caches(repo_root: Path) -> dict[str, dict[str, Any]]:
    """Index existing Phase 2 raw request caches for zero-HTTP reuse."""
    cached: dict[str, dict[str, Any]] = {}
    raw_dir = repo_root / "data" / "raw"
    if not raw_dir.is_dir():
        return cached
    for req_file in sorted(raw_dir.glob("data-quality-phase2-*/requests.jsonl")):
        obj_dir = req_file.parent / "objects"
        if not obj_dir.is_dir():
            continue
        with req_file.open("r", encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                row = json.loads(line)
                url = row.get("url") or row.get("canonical_url")
                sha = row.get("sha256") or row.get("raw_sha256")
                status = row.get("status") or row.get("http_status")
                if url and sha and status == 200 and (obj_dir / sha).is_file():
                    cached[url] = {
                        "object_path": obj_dir / sha,
                        "raw_sha256": sha,
                        "retrieved_at": row.get("retrieved_at"),
                        "http_status": 200,
                        "source_cache": str(req_file.relative_to(repo_root)),
                    }
    return cached


def plan_acquisition_targets(
    samples: dict[str, Any],
    enriched_graph: dict[str, Any],
    org_wikidata_matches: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build deterministic deduplicated list of public URLs for the frozen main+pilot sample units."""
    nodes_by_id = {n["id"]: n for n in enriched_graph["nodes"]}
    edges_by_id = {e["edge_id"]: e for e in enriched_graph["edges"]}
    aff_by_id = {a["id"]: a for a in enriched_graph.get("affiliation_observations", [])}

    targets_by_url: dict[str, dict[str, Any]] = {}

    def _add(url: str, source_role: str, dependency_group: str, unit_id: str) -> None:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.username or parsed.password:
            raise ValueError(f"Unsafe or non-HTTPS URL: {url}")
        if parsed.netloc not in ALLOWED_ACQUISITION_DOMAINS:
            raise ValueError(f"Domain not in predeclared allowlist: {parsed.netloc} ({url})")
        if url not in targets_by_url:
            targets_by_url[url] = {
                "canonical_url": url,
                "domain": parsed.netloc,
                "source_role": source_role,
                "dependency_group": dependency_group,
                "unit_ids": [],
            }
        if unit_id not in targets_by_url[url]["unit_ids"]:
            targets_by_url[url]["unit_ids"].append(unit_id)

    # 1. organization_sector (40 main + 2 pilot) -> ROR v2 + Wikidata EntityData
    org_items = (
        samples["claim_tasks"]["organization_sector"]["items"]
        + samples["pilot"]["claim_tasks"]["organization_sector"]["items"]
    )
    for item in org_items:
        oid = item["unit_id"]
        org = nodes_by_id[oid]
        ror_id = _norm_ror_id(org.get("properties", {}).get("ror"))
        if ror_id:
            _add(f"https://api.ror.org/v2/organizations/{ror_id}", "ror_v2_record", "ror", oid)
        wd = org_wikidata_matches.get(oid, {})
        qid = wd.get("qid")
        if qid:
            _add(f"https://www.wikidata.org/wiki/Special:EntityData/{qid}.json", "wikidata_entity_record", "wikidata", oid)

    # 2. author_identity_assignment (80+2), affiliation_observation (80+2), cites (40+2) -> official proceedings
    for item in (
        samples["claim_tasks"]["author_identity_assignment"]["items"]
        + samples["pilot"]["claim_tasks"]["author_identity_assignment"]["items"]
    ):
        uid = item["unit_id"]
        pid = edges_by_id[uid]["target_id"]
        url = nodes_by_id[pid].get("properties", {}).get("official_url")
        if url:
            _add(url, "official_proceedings_page", "official_proceedings", uid)

    for item in (
        samples["claim_tasks"]["affiliation_observation"]["items"]
        + samples["pilot"]["claim_tasks"]["affiliation_observation"]["items"]
    ):
        uid = item["unit_id"]
        pid = aff_by_id[uid]["paper_id"]
        url = nodes_by_id[pid].get("properties", {}).get("official_url")
        if url:
            _add(url, "official_proceedings_page", "official_proceedings", uid)

    for item in (
        samples["claim_tasks"]["cites"]["items"]
        + samples["pilot"]["claim_tasks"]["cites"]["items"]
    ):
        uid = item["unit_id"]
        pid = edges_by_id[uid]["source_id"]
        props = nodes_by_id[pid].get("properties", {})
        if props.get("official_url"):
            _add(props["official_url"], "official_proceedings_page", "official_proceedings", uid)
        doi = _norm_doi(props.get("doi"))
        if doi:
            _add(f"https://api.crossref.org/works/{quote(doi, safe='/')}", "crossref_work_record", "crossref", uid)

    return sorted(targets_by_url.values(), key=lambda r: r["canonical_url"])


def acquire_independent_evidence(
    protocol: dict[str, Any],
    samples: dict[str, Any],
    evidence_cache_dir: Path,
    repo_root: Path = Path("."),
    *,
    max_requests: int = MAX_HTTP_REQUESTS,
) -> dict[str, Any]:
    """Bounded, read-only HTTP acquisition of public independent sources for frozen sample units."""
    if evidence_cache_dir.exists():
        raise FileExistsError(f"Evidence cache already exists (refusing overwrite): {evidence_cache_dir}")
    if max_requests > MAX_HTTP_REQUESTS:
        raise ValueError(f"Requested budget {max_requests} exceeds hard cap {MAX_HTTP_REQUESTS}")

    cand = protocol["candidate"]
    enriched_graph = json.loads((repo_root / cand["enriched_graph_path"]).read_text(encoding="utf-8"))
    org_wd = json.loads((repo_root / cand["org_wikidata_path"]).read_text(encoding="utf-8")).get("matches", {})

    targets = plan_acquisition_targets(samples, enriched_graph, org_wd)
    local_cache = _scan_existing_phase2_caches(repo_root)

    evidence_cache_dir.mkdir(parents=True, exist_ok=False)
    obj_dir = evidence_cache_dir / "objects"
    obj_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(evidence_cache_dir, 0o700)
    os.chmod(obj_dir, 0o700)

    http_count = 0
    last_domain_ts: dict[str, float] = {}
    domain_consec_blocks: dict[str, int] = defaultdict(int)
    blocked_domains: set[str] = set()
    status_counts: Counter[str] = Counter()
    domain_counts: Counter[str] = Counter()

    req_path = evidence_cache_dir / "requests.jsonl"
    with req_path.open("w", encoding="utf-8") as stream:
        for row in targets:
            url = row["canonical_url"]
            domain = row["domain"]
            domain_counts[domain] += 1

            # 1. Reuse existing local Phase 2 cache when available
            if url in local_cache:
                hit = local_cache[url]
                body = hit["object_path"].read_bytes()
                sha = hashlib.sha256(body).hexdigest()
                dest = obj_dir / sha
                if not dest.exists():
                    dest.write_bytes(body)
                    os.chmod(dest, 0o600)
                rec = {
                    **row,
                    "retrieval_status": "cached_ok",
                    "http_status": 200,
                    "retrieved_at": hit["retrieved_at"],
                    "raw_sha256": sha,
                    "byte_length": len(body),
                    "error": None,
                    "reused_from_cache": hit["source_cache"],
                }
                status_counts["cached_ok"] += 1
                stream.write(json.dumps(rec, sort_keys=True) + "\n")
                continue

            # 2. Respect domain circuit breaker & hard request budget
            if domain in blocked_domains:
                rec = {
                    **row,
                    "retrieval_status": "blocked",
                    "http_status": None,
                    "retrieved_at": datetime.now(timezone.utc).isoformat(),
                    "raw_sha256": None,
                    "byte_length": 0,
                    "error": "domain_circuit_breaker_tripped",
                    "reused_from_cache": None,
                }
                status_counts["blocked"] += 1
                stream.write(json.dumps(rec, sort_keys=True) + "\n")
                continue

            if http_count >= max_requests:
                rec = {
                    **row,
                    "retrieval_status": "budget_exhausted",
                    "http_status": None,
                    "retrieved_at": datetime.now(timezone.utc).isoformat(),
                    "raw_sha256": None,
                    "byte_length": 0,
                    "error": "http_request_budget_exhausted",
                    "reused_from_cache": None,
                }
                status_counts["budget_exhausted"] += 1
                stream.write(json.dumps(rec, sort_keys=True) + "\n")
                continue

            prev_ts = last_domain_ts.get(domain)
            if prev_ts is not None:
                elapsed = time.monotonic() - prev_ts
                if elapsed < DOMAIN_SLEEP_SECONDS:
                    time.sleep(DOMAIN_SLEEP_SECONDS - elapsed)

            http_count += 1
            last_domain_ts[domain] = time.monotonic()
            timestamp = datetime.now(timezone.utc).isoformat()
            http_status: int | None = None
            sha: str | None = None
            byte_len = 0
            error: str | None = None
            ret_status = "unavailable"

            try:
                req = Request(
                    url,
                    headers={
                        "User-Agent": "ScientificNetworkCoursework/1.0 (mailto:research-eval@local)",
                        "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
                    },
                )
                with urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
                    http_status = int(resp.status)
                    body = resp.read(MAX_RESPONSE_BYTES + 1)
                if len(body) > MAX_RESPONSE_BYTES:
                    error = "response_exceeds_byte_budget"
                    ret_status = "unavailable"
                else:
                    lower_head = body[:4096].decode("utf-8", errors="ignore").lower()
                    if any(tok in lower_head for tok in ("cf-browser-verification", "g-recaptcha", "hcaptcha", "verify you are human")):
                        error = "anti_bot_or_captcha_challenge"
                        ret_status = "blocked"
                        domain_consec_blocks[domain] += 1
                    else:
                        sha = hashlib.sha256(body).hexdigest()
                        byte_len = len(body)
                        dest = obj_dir / sha
                        if not dest.exists():
                            dest.write_bytes(body)
                            os.chmod(dest, 0o600)
                        ret_status = "ok"
                        domain_consec_blocks[domain] = 0
            except HTTPError as exc:
                http_status = int(exc.code)
                error = f"HTTPError:{http_status}"
                if http_status in (403, 429):
                    ret_status = "blocked"
                    domain_consec_blocks[domain] += 1
                else:
                    ret_status = "unavailable"
                    domain_consec_blocks[domain] = 0
            except (URLError, TimeoutError, ValueError, OSError) as exc:
                error = f"{type(exc).__name__}"
                ret_status = "unavailable"
                domain_consec_blocks[domain] = 0

            if domain_consec_blocks[domain] >= DOMAIN_BLOCK_THRESHOLD:
                blocked_domains.add(domain)

            status_counts[ret_status] += 1
            rec = {
                **row,
                "retrieval_status": ret_status,
                "http_status": http_status,
                "retrieved_at": timestamp,
                "raw_sha256": sha,
                "byte_length": byte_len,
                "error": error,
                "reused_from_cache": None,
            }
            stream.write(json.dumps(rec, sort_keys=True) + "\n")

    receipt = {
        "receipt_version": "phase5-acquisition-receipt-v1",
        "policy": {
            "allowed_domains": sorted(ALLOWED_ACQUISITION_DOMAINS),
            "max_http_requests": max_requests,
            "max_retries": 0,
            "timeout_seconds": REQUEST_TIMEOUT_SECONDS,
            "domain_sleep_seconds": DOMAIN_SLEEP_SECONDS,
            "max_response_bytes": MAX_RESPONSE_BYTES,
            "domain_block_threshold": DOMAIN_BLOCK_THRESHOLD,
        },
        "planned_unique_urls": len(targets),
        "new_http_requests": http_count,
        "status_counts": dict(sorted(status_counts.items())),
        "domain_counts": dict(sorted(domain_counts.items())),
        "blocked_domains": sorted(blocked_domains),
        "requests_jsonl_sha256": sha256_file(req_path),
    }
    receipt_path = evidence_cache_dir / "acquisition-receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _chmod_tree_private(evidence_cache_dir)
    return receipt


# ---------------------------------------------------------------------------
# Offline Evidence Parsers (deterministic, zero network calls)
# ---------------------------------------------------------------------------

def _parse_ror_v2(raw_bytes: bytes) -> dict[str, Any]:
    data = json.loads(raw_bytes.decode("utf-8"))
    names = [
        {"value": n.get("value"), "types": n.get("types", []), "lang": n.get("lang")}
        for n in data.get("names", [])
    ]
    locs = [
        {
            "country_code": (loc.get("geonames_details") or {}).get("country_code"),
            "country_name": (loc.get("geonames_details") or {}).get("country_name"),
            "name": (loc.get("geonames_details") or {}).get("name"),
        }
        for loc in data.get("locations", [])
    ]
    return {
        "ror_id": data.get("id"),
        "names": names[:6],
        "types": data.get("types", []),
        "status": data.get("status"),
        "established": data.get("established"),
        "domains": data.get("domains", []),
        "links": data.get("links", [])[:4],
        "locations": locs[:3],
        "last_modified": (data.get("admin") or {}).get("last_modified", {}).get("date"),
    }


def _parse_wikidata_entity(raw_bytes: bytes, qid: str) -> dict[str, Any]:
    data = json.loads(raw_bytes.decode("utf-8"))
    ent = (data.get("entities") or {}).get(qid, {})
    claims = ent.get("claims") or {}

    p31_claims = []
    for cl in claims.get("P31", []):
        mainsnak = cl.get("mainsnak") or {}
        val = ((mainsnak.get("datavalue") or {}).get("value") or {})
        refs = []
        for ref in cl.get("references", []):
            snaks = ref.get("snaks") or {}
            ref_urls = []
            for prop_snaks in snaks.values():
                for s in prop_snaks:
                    u = (s.get("datavalue") or {}).get("value")
                    if isinstance(u, str) and u.startswith("http"):
                        ref_urls.append(u)
            refs.append({"snak_properties": sorted(snaks.keys()), "urls": ref_urls[:3]})
        p31_claims.append({
            "qid": val.get("id"),
            "rank": cl.get("rank"),
            "references_count": len(cl.get("references", [])),
            "references": refs[:3],
        })

    websites = [
        ((cl.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        for cl in claims.get("P856", [])
    ]
    ror_ids = [
        ((cl.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        for cl in claims.get("P6782", [])
    ]
    return {
        "qid": qid,
        "label": ((ent.get("labels") or {}).get("en") or {}).get("value"),
        "description": ((ent.get("descriptions") or {}).get("en") or {}).get("value"),
        "p31_claims": p31_claims,
        "official_websites": [w for w in websites if isinstance(w, str)][:3],
        "ror_ids": [r for r in ror_ids if isinstance(r, str)],
        "lastrevid": ent.get("lastrevid"),
        "modified": ent.get("modified"),
    }


_META_TAG_RE = re.compile(r"<meta\s+([^>]+?)/?>", re.IGNORECASE | re.DOTALL)
_ATTR_RE = re.compile(r"""(name|content)\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE)


def _parse_proceedings_html(raw_bytes: bytes, url: str) -> dict[str, Any]:
    text = raw_bytes.decode("utf-8", errors="replace")
    meta_authors: list[dict[str, Any]] = []
    meta_title: str | None = None
    meta_doi: str | None = None
    meta_refs: list[str] = []

    current_author: dict[str, Any] | None = None
    for m in _META_TAG_RE.finditer(text):
        attrs = {}
        for am in _ATTR_RE.finditer(m.group(1)):
            val = am.group(2) if am.group(2) is not None else am.group(3)
            attrs[am.group(1).lower()] = html_lib.unescape(val or "").strip()
        name = attrs.get("name", "").lower()
        content = attrs.get("content", "")
        if not name or not content:
            continue
        if name == "citation_title":
            meta_title = content
        elif name == "citation_doi":
            meta_doi = content
        elif name == "citation_author":
            current_author = {"name": content, "institutions": [], "orcid": None}
            meta_authors.append(current_author)
        elif name == "citation_author_institution" and current_author is not None:
            current_author["institutions"].append(content)
        elif name == "citation_author_orcid" and current_author is not None:
            current_author["orcid"] = content
        elif name == "citation_reference":
            meta_refs.append(content)

    # IJCAI pages often use <div class="authors"> or <meta name="citation_author">
    ijcai_authors_text: str | None = None
    if not meta_authors and "ijcai.org" in url:
        m_auth = re.search(r"<div[^>]*class=[\"'][^\"']*authors[^\"']*[\"'][^>]*>(.*?)</div>", text, re.IGNORECASE | re.DOTALL)
        if m_auth:
            ijcai_authors_text = html_lib.unescape(re.sub(r"<[^>]+>", " ", m_auth.group(1)))
            ijcai_authors_text = re.sub(r"\s+", " ", ijcai_authors_text).strip()

    return {
        "meta_title": meta_title,
        "meta_doi": meta_doi,
        "authors": meta_authors,
        "ijcai_authors_text": ijcai_authors_text,
        "meta_references_count": len(meta_refs),
        "meta_references": meta_refs,
    }


def _parse_crossref_work(raw_bytes: bytes, target_doi: str | None, target_title: str | None) -> dict[str, Any]:
    data = json.loads(raw_bytes.decode("utf-8"))
    msg = data.get("message") or {}
    refs = msg.get("reference") or []
    norm_t_doi = _norm_doi(target_doi)
    norm_t_title = _norm_text_simple(target_title)

    matched_refs = []
    for idx, ref in enumerate(refs):
        r_doi = _norm_doi(ref.get("DOI"))
        r_title = _norm_text_simple(ref.get("article-title") or ref.get("volume-title") or ref.get("unstructured"))
        if norm_t_doi and r_doi and r_doi == norm_t_doi:
            matched_refs.append({"index": idx, "match_type": "doi_exact", "reference": ref})
        elif norm_t_title and len(norm_t_title) >= 12 and norm_t_title in r_title:
            matched_refs.append({"index": idx, "match_type": "title_substring", "reference": ref})

    return {
        "crossref_doi": msg.get("DOI"),
        "reference_count": len(refs),
        "reference_list_present": len(refs) > 0,
        "matched_target_references": matched_refs[:3],
        "target_found_in_reference_list": len(matched_refs) > 0,
        "deposited_timestamp": (msg.get("deposited") or {}).get("date-time"),
    }


class EvidenceBundleBuilder:
    """Offline two-level evidence enricher reading only pinned local files and frozen HTTP cache."""

    def __init__(self, protocol: dict[str, Any], repo_root: Path = Path(".")) -> None:
        cand = protocol["candidate"]
        self.repo_root = repo_root

        # Pinned local construction files
        self.works_by_paper: dict[str, dict[str, Any]] = {}
        works_path = repo_root / cand["works_jsonl_path"]
        with works_path.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    self.works_by_paper[r["paper_id"]] = r

        self.org_wikidata = json.loads((repo_root / cand["org_wikidata_path"]).read_text(encoding="utf-8")).get("matches", {})
        self.org_wikipedia = json.loads((repo_root / cand["org_wikipedia_path"]).read_text(encoding="utf-8"))

        self.sector_decisions: dict[str, dict[str, Any]] = {}
        with (repo_root / cand["phase2_org_sector_decisions_path"]).open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    self.sector_decisions[r["organization_id"]] = r

        self.pos_ledger: dict[tuple[str, int], dict[str, Any]] = {}
        with (repo_root / cand["position_ledger_path"]).open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    self.pos_ledger[(r["paper_id"], int(r["official_position"]))] = r

        # Frozen independent acquisition cache (optional if not yet acquired, but pinned when configured)
        self.cache_dir: Path | None = None
        self.requests_by_url: dict[str, dict[str, Any]] = {}
        self.acquisition_receipt: dict[str, Any] | None = None
        ev_dir_rel = cand.get("evidence_cache_dir")
        if ev_dir_rel:
            cdir = repo_root / ev_dir_rel
            if cdir.is_dir() and (cdir / "requests.jsonl").is_file():
                self.cache_dir = cdir
                with (cdir / "requests.jsonl").open("r", encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            rec = json.loads(line)
                            self.requests_by_url[rec["canonical_url"]] = rec
                if (cdir / "acquisition-receipt.json").is_file():
                    self.acquisition_receipt = json.loads((cdir / "acquisition-receipt.json").read_text(encoding="utf-8"))

    def _read_cached_bytes(self, url: str) -> tuple[dict[str, Any] | None, bytes | None]:
        rec = self.requests_by_url.get(url)
        if not rec or not self.cache_dir:
            return rec, None
        sha = rec.get("raw_sha256")
        if not sha:
            return rec, None
        obj_path = self.cache_dir / "objects" / sha
        if not obj_path.is_file():
            return rec, None
        data = obj_path.read_bytes()
        if hashlib.sha256(data).hexdigest() != sha:
            raise ValueError(f"Corrupted cached object {sha} for {url}")
        return rec, data

    def enrich_claim_packet(
        self,
        task: str,
        packet: dict[str, Any],
        nodes_by_id: dict[str, dict[str, Any]],
        edges_by_id: dict[str, dict[str, Any]],
        aff_by_id: dict[str, dict[str, Any]],
        reader: Any,
    ) -> None:
        """Enrich packet['evidence'] with two-level evidence items and availability metadata."""
        uid = packet["unit_id"]

        # Tag existing ledger evidence items with full contract fields
        for ev in packet.get("evidence", []):
            has_content = bool(ev.get("literal_surface") or ev.get("excerpt") or ev.get("wikidata") or ev.get("wikipedia"))
            ev.setdefault("evidence_level", "construction_source_fidelity")
            ev.setdefault("source_role", ev.get("source") or ev.get("kind") or "ledger_evidence")
            ev.setdefault("dependency_group", ev.get("source") or ev.get("kind") or "ledger")
            ev.setdefault("canonical_url", ev.get("source_url"))
            ev.setdefault("retrieval_status", "ok" if has_content else "locator_only")
            ev.setdefault("text_sha256", (ev.get("literal_surface") or {}).get("text_sha256"))
            ev.setdefault("document_version_or_date", ev.get("retrieved_at"))
            ev.setdefault("has_accessible_content", has_content)
            ev["construction_source_overlap"] = True

        if task == "organization_sector":
            self._enrich_org_sector(uid, packet, nodes_by_id)
        elif task == "author_identity_assignment":
            self._enrich_author_identity(uid, packet, nodes_by_id, edges_by_id)
        elif task == "affiliation_observation":
            self._enrich_affiliation(uid, packet, nodes_by_id, aff_by_id)
        elif task == "cites":
            self._enrich_cites(uid, packet, nodes_by_id, edges_by_id)
        elif task in {"part_of", "member_of"}:
            self._enrich_org_hierarchy(uid, packet, edges_by_id)
        elif task == "related_to":
            self._enrich_related_to(uid, packet, edges_by_id, nodes_by_id, reader)

        # Compute packet-level availability summary
        const_ok = any(
            ev.get("evidence_level") == "construction_source_fidelity" and ev.get("has_accessible_content")
            for ev in packet["evidence"]
        )
        indep_evs = [ev for ev in packet["evidence"] if ev.get("evidence_level") == "independent_corroboration"]
        indep_ok = any(ev.get("has_accessible_content") for ev in indep_evs)
        if indep_ok:
            indep_status = "available"
        elif any(ev.get("retrieval_status") == "blocked" for ev in indep_evs):
            indep_status = "blocked"
        elif task in {"uses_method", "uses_dataset", "addresses_task", "applied_to", "evaluated_on", "entity_linking", "part_of", "member_of", "related_to"}:
            indep_status = "not_applicable_local_frame"
        else:
            indep_status = "unavailable"

        packet["evidence_availability"] = {
            "construction_source_fidelity": "available" if const_ok else "unavailable",
            "independent_corroboration": indep_status,
            "evidence_count_total": len(packet["evidence"]),
            "accessible_content_count": sum(1 for ev in packet["evidence"] if ev.get("has_accessible_content")),
        }

    def _enrich_org_sector(self, oid: str, packet: dict[str, Any], nodes_by_id: dict[str, dict[str, Any]]) -> None:
        org = nodes_by_id[oid]
        props = org.get("properties", {})
        sec_dec = self.sector_decisions.get(oid)
        if sec_dec:
            excerpt_obj = {
                "original_sector": sec_dec.get("original_sector"),
                "proposed_sector": sec_dec.get("proposed_sector"),
                "decision_reason": sec_dec.get("decision_reason"),
                "source_metadata": sec_dec.get("source_metadata"),
            }
            excerpt_str = json.dumps(excerpt_obj, sort_keys=True, ensure_ascii=False)
            packet["evidence"].append({
                "evidence_id": f"const:phase2-sector:{oid}",
                "kind": "construction_source_decision",
                "evidence_level": "construction_source_fidelity",
                "source_role": "phase2_sector_decision",
                "dependency_group": "openalex",
                "canonical_url": props.get("ror"),
                "retrieval_status": "ok",
                "retrieved_at": "2026-12-09T23:14:00+07:00",
                "raw_sha256": _text_sha256(excerpt_str),
                "text_sha256": _text_sha256(excerpt_str),
                "document_version_or_date": "data-quality-phase2-v1",
                "source_locator": f"organization-sector-decisions.jsonl:organization_id={oid}",
                "excerpt": excerpt_str,
                "has_accessible_content": True,
                "construction_source_overlap": True,
            })

        wd = self.org_wikidata.get(oid)
        if wd:
            wd_str = json.dumps(wd, sort_keys=True, ensure_ascii=False)
            packet["evidence"].append({
                "evidence_id": f"const:org-wikidata:{oid}",
                "kind": "construction_source_wikidata",
                "evidence_level": "construction_source_fidelity",
                "source_role": "local_org_wikidata_snapshot",
                "dependency_group": "wikidata",
                "canonical_url": f"https://www.wikidata.org/wiki/{wd.get('qid')}" if wd.get("qid") else None,
                "retrieval_status": "ok",
                "retrieved_at": "2026-11-24T12:58:00+07:00",
                "raw_sha256": _text_sha256(wd_str),
                "text_sha256": _text_sha256(wd_str),
                "document_version_or_date": "enrichment-v1",
                "source_locator": f"org-wikidata.json:matches.{oid}",
                "excerpt": wd_str,
                "has_accessible_content": True,
                "construction_source_overlap": True,
            })

        ror_id = _norm_ror_id(props.get("ror"))
        if ror_id:
            ror_url = f"https://api.ror.org/v2/organizations/{ror_id}"
            rec, raw = self._read_cached_bytes(ror_url)
            if raw is not None and rec is not None:
                parsed = _parse_ror_v2(raw)
                p_str = json.dumps(parsed, sort_keys=True, ensure_ascii=False)
                packet["evidence"].append({
                    "evidence_id": f"indep:ror:{ror_id}",
                    "kind": "independent_ror_v2",
                    "evidence_level": "independent_corroboration",
                    "source_role": "ror_v2_record",
                    "dependency_group": "ror",
                    "canonical_url": ror_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "raw_sha256": rec["raw_sha256"],
                    "text_sha256": _text_sha256(p_str),
                    "document_version_or_date": parsed.get("last_modified"),
                    "source_locator": f"api.ror.org/v2/organizations/{ror_id}",
                    "excerpt": p_str,
                    "has_accessible_content": True,
                    "construction_source_overlap": False,
                })
            elif rec is not None:
                packet["evidence"].append({
                    "evidence_id": f"indep:ror:{ror_id}",
                    "kind": "independent_ror_v2",
                    "evidence_level": "independent_corroboration",
                    "source_role": "ror_v2_record",
                    "dependency_group": "ror",
                    "canonical_url": ror_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "raw_sha256": None,
                    "text_sha256": None,
                    "document_version_or_date": None,
                    "source_locator": f"api.ror.org/v2/organizations/{ror_id}",
                    "excerpt": None,
                    "error": rec.get("error"),
                    "has_accessible_content": False,
                    "construction_source_overlap": False,
                })

        qid = (wd or {}).get("qid")
        if qid:
            wd_url = f"https://www.wikidata.org/wiki/Special:EntityData/{qid}.json"
            rec, raw = self._read_cached_bytes(wd_url)
            if raw is not None and rec is not None:
                parsed = _parse_wikidata_entity(raw, qid)
                p_str = json.dumps(parsed, sort_keys=True, ensure_ascii=False)
                packet["evidence"].append({
                    "evidence_id": f"indep:wikidata:{qid}",
                    "kind": "independent_wikidata_entity",
                    "evidence_level": "independent_corroboration",
                    "source_role": "wikidata_entity_record",
                    "dependency_group": "wikidata",
                    "canonical_url": wd_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "raw_sha256": rec["raw_sha256"],
                    "text_sha256": _text_sha256(p_str),
                    "document_version_or_date": parsed.get("modified"),
                    "source_locator": f"Special:EntityData/{qid}.json#claims.P31",
                    "excerpt": p_str,
                    "has_accessible_content": True,
                    "construction_source_overlap": False,
                })
            elif rec is not None:
                packet["evidence"].append({
                    "evidence_id": f"indep:wikidata:{qid}",
                    "kind": "independent_wikidata_entity",
                    "evidence_level": "independent_corroboration",
                    "source_role": "wikidata_entity_record",
                    "dependency_group": "wikidata",
                    "canonical_url": wd_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "raw_sha256": None,
                    "text_sha256": None,
                    "document_version_or_date": None,
                    "source_locator": f"Special:EntityData/{qid}.json",
                    "excerpt": None,
                    "error": rec.get("error"),
                    "has_accessible_content": False,
                    "construction_source_overlap": False,
                })

        packet["sector_crosswalk_notes"] = (
            "Graph sector ontology: academia, industry, government, research_institute, unknown. "
            "ROR v2 types (education, company, government, facility, nonprofit, healthcare, other, archive, funder) "
            "may map ambiguously (e.g., facility/nonprofit/healthcare); unknown is treated as abstention, never corrected during preparation."
        )

    def _enrich_author_identity(
        self,
        uid: str,
        packet: dict[str, Any],
        nodes_by_id: dict[str, dict[str, Any]],
        edges_by_id: dict[str, dict[str, Any]],
    ) -> None:
        edge = edges_by_id[uid]
        pid = edge["target_id"]
        rid = edge["source_id"]
        pos = int(edge.get("properties", {}).get("byline_position", -1))
        work = self.works_by_paper.get(pid)
        authorships = ((work or {}).get("openalex") or {}).get("authorships", [])
        # OpenAlex authorships are 0-indexed while official_position in AUTHORED is 1-indexed
        idx = pos - 1 if 1 <= pos <= len(authorships) else None
        auth_rec = authorships[idx] if idx is not None else None
        if auth_rec:
            a_str = json.dumps(auth_rec, sort_keys=True, ensure_ascii=False)
            packet["evidence"].append({
                "evidence_id": f"const:oa-authorship:{uid}",
                "kind": "construction_source_authorship",
                "evidence_level": "construction_source_fidelity",
                "source_role": "openalex_authorship_record",
                "dependency_group": "openalex",
                "canonical_url": (work.get("openalex") or {}).get("id"),
                "retrieval_status": "ok",
                "retrieved_at": "2026-11-08T03:22:00+07:00",
                "raw_sha256": _text_sha256(a_str),
                "text_sha256": _text_sha256(a_str),
                "document_version_or_date": str(work.get("year")),
                "source_locator": f"works.jsonl:paper_id={pid}.openalex.authorships[{idx}]",
                "excerpt": a_str,
                "has_accessible_content": True,
                "construction_source_overlap": True,
            })

        pos_row = self.pos_ledger.get((pid, pos))
        if pos_row:
            p_str = json.dumps(pos_row, sort_keys=True, ensure_ascii=False)
            packet["evidence"].append({
                "evidence_id": f"const:pos-ledger:{uid}",
                "kind": "construction_source_position_ledger",
                "evidence_level": "construction_source_fidelity",
                "source_role": "position_ledger_record",
                "dependency_group": "position_ledger",
                "canonical_url": None,
                "retrieval_status": "ok",
                "retrieved_at": "2026-12-10T00:18:00+07:00",
                "raw_sha256": _text_sha256(p_str),
                "text_sha256": _text_sha256(p_str),
                "document_version_or_date": "data-quality-phase3-v1",
                "source_locator": f"projected-position-ledger.jsonl:paper_id={pid},official_position={pos}",
                "excerpt": p_str,
                "has_accessible_content": True,
                "construction_source_overlap": True,
            })

        official_url = nodes_by_id[pid].get("properties", {}).get("official_url")
        byline_corroborated = False
        identity_corroborated = False
        if official_url:
            rec, raw = self._read_cached_bytes(official_url)
            if raw is not None and rec is not None:
                parsed = _parse_proceedings_html(raw, official_url)
                authors = parsed.get("authors", [])
                matched_author = authors[idx] if (idx is not None and idx < len(authors)) else None
                excerpt_obj = {
                    "meta_title": parsed.get("meta_title"),
                    "meta_doi": parsed.get("meta_doi"),
                    "byline_position_1based": pos,
                    "matched_byline_author": matched_author,
                    "all_byline_authors_count": len(authors),
                    "ijcai_authors_text": parsed.get("ijcai_authors_text"),
                }
                e_str = json.dumps(excerpt_obj, sort_keys=True, ensure_ascii=False)
                byline_corroborated = bool(matched_author or parsed.get("ijcai_authors_text"))
                identity_corroborated = bool(matched_author and matched_author.get("orcid"))
                packet["evidence"].append({
                    "evidence_id": f"indep:proceedings:{pid}",
                    "kind": "independent_official_proceedings",
                    "evidence_level": "independent_corroboration",
                    "source_role": "official_proceedings_page",
                    "dependency_group": "official_proceedings",
                    "canonical_url": official_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "raw_sha256": rec["raw_sha256"],
                    "text_sha256": _text_sha256(e_str),
                    "document_version_or_date": str(nodes_by_id[pid].get("properties", {}).get("year")),
                    "source_locator": f"{official_url}#citation_author[{pos}]",
                    "excerpt": e_str,
                    "has_accessible_content": True,
                    "construction_source_overlap": False,
                })
            elif rec is not None:
                packet["evidence"].append({
                    "evidence_id": f"indep:proceedings:{pid}",
                    "kind": "independent_official_proceedings",
                    "evidence_level": "independent_corroboration",
                    "source_role": "official_proceedings_page",
                    "dependency_group": "official_proceedings",
                    "canonical_url": official_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "raw_sha256": None,
                    "text_sha256": None,
                    "document_version_or_date": None,
                    "source_locator": official_url,
                    "excerpt": None,
                    "error": rec.get("error"),
                    "has_accessible_content": False,
                    "construction_source_overlap": False,
                })

        packet["identity_evidence_dimensions"] = {
            "researcher_id": rid,
            "researcher_orcid": nodes_by_id[rid].get("properties", {}).get("orcid"),
            "byline_position": pos,
            "byline_corroboration_present": byline_corroborated,
            "independent_identity_corroboration_present": identity_corroborated,
            "note": "Names alone are not evidence for unique researcher identity; separate byline match from unique identity evidence.",
        }

    def _enrich_affiliation(
        self,
        uid: str,
        packet: dict[str, Any],
        nodes_by_id: dict[str, dict[str, Any]],
        aff_by_id: dict[str, dict[str, Any]],
    ) -> None:
        obs = aff_by_id[uid]
        pid = obs["paper_id"]
        rid = obs["researcher_id"]
        oid = obs["organization_id"]
        oa_auth_id = rid.split(":")[-1]
        oa_org_id = oid.split(":")[-1]

        work = self.works_by_paper.get(pid)
        authorships = ((work or {}).get("openalex") or {}).get("authorships", [])
        matched_auth = None
        matched_idx = None
        for idx, a in enumerate(authorships):
            aid = ((a.get("author") or {}).get("id") or "").split("/")[-1]
            if aid == oa_auth_id:
                matched_auth = a
                matched_idx = idx
                break

        if matched_auth is not None:
            matched_insts = [
                inst for inst in matched_auth.get("institutions", [])
                if (inst.get("id") or "").split("/")[-1] == oa_org_id
            ]
            # Strictly include ONLY this author's raw_affiliation_strings & matched institution, never the whole paper's institutions
            excerpt_obj = {
                "paper_id": pid,
                "paper_year": work.get("year"),
                "author_position_1based": (matched_idx + 1) if matched_idx is not None else None,
                "author_display_name": (matched_auth.get("author") or {}).get("display_name"),
                "raw_affiliation_strings": matched_auth.get("raw_affiliation_strings", []),
                "matched_institutions": matched_insts,
            }
            a_str = json.dumps(excerpt_obj, sort_keys=True, ensure_ascii=False)
            packet["evidence"].append({
                "evidence_id": f"const:oa-affil:{uid}",
                "kind": "construction_source_affiliation",
                "evidence_level": "construction_source_fidelity",
                "source_role": "openalex_authorship_affiliation",
                "dependency_group": "openalex",
                "canonical_url": (work.get("openalex") or {}).get("id"),
                "retrieval_status": "ok",
                "retrieved_at": "2026-11-08T03:22:00+07:00",
                "raw_sha256": _text_sha256(a_str),
                "text_sha256": _text_sha256(a_str),
                "document_version_or_date": str(work.get("year")),
                "source_locator": f"works.jsonl:paper_id={pid}.openalex.authorships[{matched_idx}]",
                "excerpt": a_str,
                "has_accessible_content": True,
                "construction_source_overlap": True,
            })

        official_url = nodes_by_id[pid].get("properties", {}).get("official_url")
        if official_url:
            rec, raw = self._read_cached_bytes(official_url)
            if raw is not None and rec is not None:
                parsed = _parse_proceedings_html(raw, official_url)
                authors = parsed.get("authors", [])
                matched_byline = authors[matched_idx] if (matched_idx is not None and matched_idx < len(authors)) else None
                excerpt_obj = {
                    "meta_title": parsed.get("meta_title"),
                    "paper_year": nodes_by_id[pid].get("properties", {}).get("year"),
                    "matched_byline_author": matched_byline,
                    "ijcai_authors_text": parsed.get("ijcai_authors_text"),
                }
                e_str = json.dumps(excerpt_obj, sort_keys=True, ensure_ascii=False)
                packet["evidence"].append({
                    "evidence_id": f"indep:proceedings:{pid}",
                    "kind": "independent_official_proceedings",
                    "evidence_level": "independent_corroboration",
                    "source_role": "official_proceedings_page",
                    "dependency_group": "official_proceedings",
                    "canonical_url": official_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "raw_sha256": rec["raw_sha256"],
                    "text_sha256": _text_sha256(e_str),
                    "document_version_or_date": str(nodes_by_id[pid].get("properties", {}).get("year")),
                    "source_locator": f"{official_url}#citation_author_institution",
                    "excerpt": e_str,
                    "has_accessible_content": True,
                    "construction_source_overlap": False,
                })
            elif rec is not None:
                packet["evidence"].append({
                    "evidence_id": f"indep:proceedings:{pid}",
                    "kind": "independent_official_proceedings",
                    "evidence_level": "independent_corroboration",
                    "source_role": "official_proceedings_page",
                    "dependency_group": "official_proceedings",
                    "canonical_url": official_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "raw_sha256": None,
                    "text_sha256": None,
                    "document_version_or_date": None,
                    "source_locator": official_url,
                    "excerpt": None,
                    "error": rec.get("error"),
                    "has_accessible_content": False,
                    "construction_source_overlap": False,
                })

    def _enrich_cites(
        self,
        uid: str,
        packet: dict[str, Any],
        nodes_by_id: dict[str, dict[str, Any]],
        edges_by_id: dict[str, dict[str, Any]],
    ) -> None:
        edge = edges_by_id[uid]
        src_id = edge["source_id"]
        tgt_id = edge["target_id"]
        src_props = nodes_by_id[src_id].get("properties", {})
        tgt_props = nodes_by_id[tgt_id].get("properties", {})

        src_work = self.works_by_paper.get(src_id)
        tgt_work = self.works_by_paper.get(tgt_id)
        tgt_oa_id = ((tgt_work or {}).get("openalex") or {}).get("id")
        ref_works = ((src_work or {}).get("openalex") or {}).get("referenced_works", [])
        ref_idx = ref_works.index(tgt_oa_id) if (tgt_oa_id and tgt_oa_id in ref_works) else None

        if src_work:
            c_obj = {
                "citing_paper_id": src_id,
                "citing_doi": src_props.get("doi"),
                "citing_openalex_id": (src_work.get("openalex") or {}).get("id"),
                "cited_paper_id": tgt_id,
                "cited_doi": tgt_props.get("doi"),
                "cited_openalex_id": tgt_oa_id,
                "referenced_works_count": len(ref_works),
                "target_in_referenced_works": ref_idx is not None,
                "referenced_works_index": ref_idx,
            }
            c_str = json.dumps(c_obj, sort_keys=True, ensure_ascii=False)
            packet["evidence"].append({
                "evidence_id": f"const:oa-reflist:{uid}",
                "kind": "construction_source_reference_list",
                "evidence_level": "construction_source_fidelity",
                "source_role": "openalex_referenced_works",
                "dependency_group": "openalex",
                "canonical_url": (src_work.get("openalex") or {}).get("id"),
                "retrieval_status": "ok",
                "retrieved_at": "2026-11-08T03:22:00+07:00",
                "raw_sha256": _text_sha256(c_str),
                "text_sha256": _text_sha256(c_str),
                "document_version_or_date": str(src_work.get("year")),
                "source_locator": f"works.jsonl:paper_id={src_id}.openalex.referenced_works[{ref_idx}]",
                "excerpt": c_str,
                "has_accessible_content": True,
                "construction_source_overlap": True,
            })

        doi = _norm_doi(src_props.get("doi"))
        if doi:
            cr_url = f"https://api.crossref.org/works/{quote(doi, safe='/')}"
            rec, raw = self._read_cached_bytes(cr_url)
            if raw is not None and rec is not None:
                parsed = _parse_crossref_work(raw, tgt_props.get("doi"), nodes_by_id[tgt_id]["name"])
                p_str = json.dumps(parsed, sort_keys=True, ensure_ascii=False)
                packet["evidence"].append({
                    "evidence_id": f"indep:crossref:{doi}",
                    "kind": "independent_crossref_references",
                    "evidence_level": "independent_corroboration",
                    "source_role": "crossref_work_record",
                    "dependency_group": "crossref",
                    "canonical_url": cr_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "raw_sha256": rec["raw_sha256"],
                    "text_sha256": _text_sha256(p_str),
                    "document_version_or_date": parsed.get("deposited_timestamp"),
                    "source_locator": f"api.crossref.org/works/{doi}#message.reference",
                    "excerpt": p_str,
                    "has_accessible_content": True,
                    "construction_source_overlap": False,
                })
            elif rec is not None:
                packet["evidence"].append({
                    "evidence_id": f"indep:crossref:{doi}",
                    "kind": "independent_crossref_references",
                    "evidence_level": "independent_corroboration",
                    "source_role": "crossref_work_record",
                    "dependency_group": "crossref",
                    "canonical_url": cr_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "raw_sha256": None,
                    "text_sha256": None,
                    "document_version_or_date": None,
                    "source_locator": f"api.crossref.org/works/{doi}",
                    "excerpt": None,
                    "error": rec.get("error"),
                    "has_accessible_content": False,
                    "construction_source_overlap": False,
                })

        official_url = src_props.get("official_url")
        if official_url:
            rec, raw = self._read_cached_bytes(official_url)
            if raw is not None and rec is not None:
                parsed = _parse_proceedings_html(raw, official_url)
                p_str = json.dumps({
                    "meta_title": parsed.get("meta_title"),
                    "meta_doi": parsed.get("meta_doi"),
                    "meta_references_count": parsed.get("meta_references_count"),
                    "meta_references": parsed.get("meta_references", [])[:20],
                }, sort_keys=True, ensure_ascii=False)
                packet["evidence"].append({
                    "evidence_id": f"indep:proceedings:{src_id}",
                    "kind": "independent_official_proceedings",
                    "evidence_level": "independent_corroboration",
                    "source_role": "official_proceedings_page",
                    "dependency_group": "official_proceedings",
                    "canonical_url": official_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "raw_sha256": rec["raw_sha256"],
                    "text_sha256": _text_sha256(p_str),
                    "document_version_or_date": str(src_props.get("year")),
                    "source_locator": f"{official_url}#citation_reference",
                    "excerpt": p_str,
                    "has_accessible_content": True,
                    "construction_source_overlap": False,
                })

    def _enrich_org_hierarchy(self, uid: str, packet: dict[str, Any], edges_by_id: dict[str, dict[str, Any]]) -> None:
        edge = edges_by_id[uid]
        src_id = edge["source_id"]
        wd = self.org_wikidata.get(src_id)
        if wd:
            wd_str = json.dumps(wd, sort_keys=True, ensure_ascii=False)
            packet["evidence"].append({
                "evidence_id": f"const:org-wikidata:{src_id}",
                "kind": "construction_source_wikidata",
                "evidence_level": "construction_source_fidelity",
                "source_role": "local_org_wikidata_snapshot",
                "dependency_group": "wikidata",
                "canonical_url": f"https://www.wikidata.org/wiki/{wd.get('qid')}" if wd.get("qid") else None,
                "retrieval_status": "ok",
                "retrieved_at": "2026-11-24T12:58:00+07:00",
                "raw_sha256": _text_sha256(wd_str),
                "text_sha256": _text_sha256(wd_str),
                "document_version_or_date": "enrichment-v1",
                "source_locator": f"org-wikidata.json:matches.{src_id}",
                "excerpt": wd_str,
                "has_accessible_content": True,
                "construction_source_overlap": True,
            })

    def _enrich_related_to(
        self,
        uid: str,
        packet: dict[str, Any],
        edges_by_id: dict[str, dict[str, Any]],
        nodes_by_id: dict[str, dict[str, Any]],
        reader: Any,
    ) -> None:
        edge = edges_by_id[uid]
        for role, nid in (("source", edge["source_id"]), ("target", edge["target_id"])):
            node = nodes_by_id[nid]
            wiki_title = node.get("properties", {}).get("wikipedia_title")
            lead = reader.wiki_leads.get(wiki_title) if wiki_title else None
            if lead and reader.wiki_leads_sha256:
                packet["evidence"].append({
                    "evidence_id": f"const:lead:{role}:{wiki_title}",
                    "kind": "construction_source_lead",
                    "evidence_level": "construction_source_fidelity",
                    "source_role": "wikipedia_lead_snapshot",
                    "dependency_group": "wikipedia",
                    "canonical_url": node.get("properties", {}).get("wikipedia_url"),
                    "retrieval_status": "ok",
                    "retrieved_at": "2026-11-24T12:58:00+07:00",
                    "raw_sha256": reader.wiki_leads_sha256,
                    "text_sha256": _text_sha256(lead),
                    "document_version_or_date": str(node.get("properties", {}).get("wikipedia_revision_id")),
                    "source_locator": f"link-leads.jsonl:id={wiki_title}",
                    "excerpt": lead,
                    "has_accessible_content": True,
                    "construction_source_overlap": True,
                })
        sp_ids = edge.get("properties", {}).get("support_paper_ids", [])
        packet["total_support_count"] = len(sp_ids)
        packet["shown_support_count"] = len(sp_ids)
        packet["supporting_papers"] = [
            reader.get_paper_text(pid, nodes_by_id[pid]["name"]) for pid in sp_ids if pid in nodes_by_id
        ]
