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


def _norm_orcid(orcid: str | None) -> str | None:
    if not orcid:
        return None
    val = orcid.strip()
    for prefix in ("https://orcid.org/", "http://orcid.org/"):
        if val.startswith(prefix):
            val = val[len(prefix):]
    return val.strip("/") or None


def _norm_name_tokens(name: str | None) -> set[str]:
    if not name:
        return set()
    return {tok for tok in re.sub(r"[^a-z0-9]+", " ", name.lower()).split() if tok}


def _names_compatible(a: str | None, b: str | None) -> bool:
    ta = _norm_name_tokens(a)
    tb = _norm_name_tokens(b)
    if not ta or not tb:
        return False
    return ta == tb or ta <= tb or tb <= ta or len(ta & tb) >= min(2, len(ta), len(tb))


def _resolve_json_locator(data: Any, locator: str) -> Any:
    """Resolve a dotted/indexed JSON locator such as 'results[2].authorships[0]'."""
    cur = data
    for part in locator.lstrip("$.").split("."):
        if not part:
            continue
        m = re.match(r"^([^\[\]]+)(?:\[(\d+)\])?$", part)
        if not m:
            return None
        key, idx = m.group(1), m.group(2)
        if not isinstance(cur, dict) or key not in cur:
            return None
        cur = cur[key]
        if idx is not None:
            i = int(idx)
            if not isinstance(cur, list) or i < 0 or i >= len(cur):
                return None
            cur = cur[i]
    return cur


def _check_proceedings_alignment(
    parsed: dict[str, Any],
    paper_node: dict[str, Any],
    *,
    expected_author_name: str | None = None,
    pos: int | None = None,
) -> dict[str, Any]:
    """Validate DOI, title, author count, position, and name alignment against official roster."""
    props = paper_node.get("properties", {})
    exp_doi = _norm_doi(props.get("doi"))
    got_doi = _norm_doi(parsed.get("meta_doi"))
    doi_matches = bool(exp_doi and got_doi and exp_doi == got_doi)

    exp_title = _norm_text_simple(paper_node.get("name"))
    got_title = _norm_text_simple(parsed.get("meta_title"))
    title_matches = bool(exp_title and got_title and (exp_title == got_title or exp_title in got_title or got_title in exp_title))

    authors = parsed.get("authors", [])
    exp_count = props.get("author_count")
    if isinstance(exp_count, int) and exp_count > 0:
        author_count_matches = len(authors) == exp_count
    else:
        author_count_matches = len(authors) > 0

    position_in_range = bool(pos is not None and 1 <= pos <= len(authors))
    matched_author = authors[pos - 1] if position_in_range and pos is not None else None
    name_compatible = (
        _names_compatible(expected_author_name, matched_author.get("name"))
        if (expected_author_name and matched_author)
        else bool(matched_author)
    )
    aligned = bool((doi_matches or title_matches) and author_count_matches and position_in_range and name_compatible)
    return {
        "doi_matches": doi_matches,
        "title_matches": title_matches,
        "author_count_matches": author_count_matches,
        "position_in_range": position_in_range,
        "name_compatible": name_compatible,
        "aligned": aligned,
        "matched_author": matched_author,
    }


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

        # Pinned local construction files (no leaked pipeline decision files)
        self.works_by_paper: dict[str, dict[str, Any]] = {}
        works_path = repo_root / cand["works_jsonl_path"]
        with works_path.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    self.works_by_paper[r["paper_id"]] = r

        org_wd_path = repo_root / cand["org_wikidata_path"]
        org_wp_path = repo_root / cand["org_wikipedia_path"]
        base_graph_path = repo_root / cand["base_graph_path"]

        self.org_wikidata = json.loads(org_wd_path.read_text(encoding="utf-8")).get("matches", {})
        self.org_wikipedia = json.loads(org_wp_path.read_text(encoding="utf-8"))

        base_graph = json.loads(base_graph_path.read_text(encoding="utf-8"))
        self.base_graph_sector_counts: dict[str, int] = dict(sorted(Counter(
            n.get("properties", {}).get("sector")
            for n in base_graph.get("nodes", [])
            if n.get("label") == "Organization"
        ).items()))

        self.source_file_hashes: dict[str, str] = {
            "works_jsonl": sha256_file(works_path),
            "org_wikidata": sha256_file(org_wd_path),
            "org_wikipedia": sha256_file(org_wp_path),
            "base_graph": sha256_file(base_graph_path),
        }

        # Frozen independent acquisition cache (verified end-to-end when configured)
        self.cache_dir: Path | None = None
        self.requests_by_url: dict[str, dict[str, Any]] = {}
        self.acquisition_receipt: dict[str, Any] | None = None
        ev_dir_rel = cand.get("evidence_cache_dir")
        if ev_dir_rel:
            cdir = repo_root / ev_dir_rel
            if cdir.is_dir() and (cdir / "requests.jsonl").is_file():
                if cdir.is_symlink():
                    raise ValueError(f"Symlink not permitted for evidence_cache_dir: {cdir}")
                req_file = cdir / "requests.jsonl"
                receipt_file = cdir / "acquisition-receipt.json"
                if req_file.is_symlink() or (receipt_file.exists() and receipt_file.is_symlink()):
                    raise ValueError("Symlink not permitted in evidence cache metadata")
                self.cache_dir = cdir
                if receipt_file.is_file():
                    self.acquisition_receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
                    self.source_file_hashes["acquisition_receipt"] = sha256_file(receipt_file)
                    actual_req_sha = sha256_file(req_file)
                    if actual_req_sha != self.acquisition_receipt.get("requests_jsonl_sha256"):
                        raise ValueError("Evidence cache requests.jsonl SHA-256 does not match acquisition-receipt.json")
                    self.source_file_hashes["acquisition_requests_jsonl"] = actual_req_sha
                obj_root = (cdir / "objects").resolve()
                with req_file.open("r", encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            rec = json.loads(line)
                            self.requests_by_url[rec["canonical_url"]] = rec
                            sha = rec.get("raw_sha256")
                            if sha:
                                obj_path = cdir / "objects" / sha
                                if obj_path.is_symlink() or obj_path.resolve().parent != obj_root or not obj_path.is_file():
                                    raise ValueError(f"Invalid or missing cached evidence object for {rec['canonical_url']}")
                                raw_bytes = obj_path.read_bytes()
                                if hashlib.sha256(raw_bytes).hexdigest() != sha or len(raw_bytes) != rec.get("byte_length"):
                                    raise ValueError(f"Cached object hash/length mismatch for {rec['canonical_url']}")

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

    _IN_SOURCE_TASKS = frozenset({
        "uses_method",
        "uses_dataset",
        "addresses_task",
        "applied_to",
        "evaluated_on",
        "entity_linking",
        "part_of",
        "member_of",
        "related_to",
    })

    def _load_supplementary_record(self, supp_ref: dict[str, Any]) -> tuple[dict[str, Any], str, str | None] | None:
        """Resolve a pinned supplementary raw JSON object and verify its SHA-256."""
        src = supp_ref.get("source") or {}
        rel_path = src.get("path")
        expected_sha = src.get("sha256")
        locator = src.get("locator")
        if not rel_path or not expected_sha or not locator:
            return None
        obj_path = (self.repo_root / rel_path).resolve()
        repo_resolved = self.repo_root.resolve()
        if repo_resolved not in obj_path.parents or obj_path.is_symlink() or not obj_path.is_file():
            raise ValueError(f"Invalid supplementary raw object path: {rel_path}")
        actual_sha = sha256_file(obj_path)
        if actual_sha != expected_sha:
            raise ValueError(f"Supplementary raw object SHA-256 mismatch: {rel_path}")
        data = json.loads(obj_path.read_text(encoding="utf-8"))
        # For author_id locators like results[2].authorships[0].author.id, extract the full authorship dict
        auth_loc = locator.replace(".author.id", "")
        resolved = _resolve_json_locator(data, auth_loc)
        if not isinstance(resolved, dict):
            resolved = {"value": _resolve_json_locator(data, locator)}
        return resolved, actual_sha, src.get("retrieved_at")

    def enrich_claim_packet(
        self,
        task: str,
        packet: dict[str, Any],
        nodes_by_id: dict[str, dict[str, Any]],
        edges_by_id: dict[str, dict[str, Any]],
        aff_by_id: dict[str, dict[str, Any]],
        reader: Any,
    ) -> None:
        """Enrich packet['evidence'] with honest multi-level evidence items and availability metadata."""
        uid = packet["unit_id"]
        is_in_source = task in self._IN_SOURCE_TASKS

        # Tag existing ledger evidence items with full contract fields (never default missing flags to True)
        for ev in packet.get("evidence", []):
            has_content = bool(ev.get("literal_surface") or ev.get("excerpt") or ev.get("wikidata") or ev.get("wikipedia"))
            ev.setdefault("evidence_level", "in_source_declared_frame" if is_in_source else "construction_source_fidelity")
            ev.setdefault("source_role", ev.get("source") or ev.get("kind") or "ledger_evidence")
            ev.setdefault("dependency_group", ev.get("source") or ev.get("kind") or "ledger")
            ev.setdefault("canonical_url", ev.get("source_url"))
            ev.setdefault("retrieval_status", "ok" if has_content else "locator_only")
            ev.setdefault("transport_success", has_content)
            ev.setdefault("parsed_record_available", has_content)
            ev.setdefault("source_file_sha256", ev.get("source_file_sha256"))
            ev.setdefault("raw_response_sha256", ev.get("raw_response_sha256"))
            ev.setdefault(
                "canonical_excerpt_sha256",
                _text_sha256(ev["excerpt"]) if isinstance(ev.get("excerpt"), str) else None,
            )
            ev.setdefault("text_sha256", (ev.get("literal_surface") or {}).get("text_sha256"))
            ev.setdefault("document_version_or_date", ev.get("retrieved_at"))
            ev.setdefault("has_accessible_content", has_content)
            ev.setdefault("task_evidence_usable", has_content)
            ev.setdefault("eligible_for_in_source_task", bool(is_in_source and has_content))
            ev.setdefault("eligible_for_factual_correctness", False)
            ev.setdefault(
                "availability_reason",
                ("in_source_declared_frame" if is_in_source else "construction_source_only")
                if has_content
                else "locator_only",
            )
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

        # Ensure evidence_id uniqueness within packet
        ev_ids = [ev.get("evidence_id") for ev in packet["evidence"]]
        if len(ev_ids) != len(set(ev_ids)):
            raise ValueError(f"Duplicate evidence_id within packet {uid}")

        # Compute honest packet-level availability summary
        const_ok = any(
            ev.get("evidence_level") in {"construction_source_fidelity", "in_source_declared_frame"}
            and ev.get("has_accessible_content") is True
            and ev.get("task_evidence_usable") is True
            for ev in packet["evidence"]
        )
        same_src_evs = [ev for ev in packet["evidence"] if ev.get("evidence_level") == "same_source_refresh"]
        same_src_ok = any(ev.get("has_accessible_content") is True for ev in same_src_evs)

        indep_evs = [ev for ev in packet["evidence"] if ev.get("evidence_level") == "independent_corroboration"]
        indep_usable = any(
            ev.get("has_accessible_content") is True and ev.get("task_evidence_usable") is True
            for ev in indep_evs
        )
        factual_eligible = any(
            ev.get("has_accessible_content") is True and ev.get("eligible_for_factual_correctness") is True
            for ev in packet["evidence"]
        )
        if indep_usable:
            indep_status = "available"
        elif any(ev.get("retrieval_status") == "blocked" for ev in indep_evs):
            indep_status = "blocked"
        elif is_in_source:
            indep_status = "not_applicable_in_source_frame"
        else:
            indep_status = "unavailable"

        packet["evidence_availability"] = {
            "construction_source_fidelity": "available" if const_ok else "unavailable",
            "same_source_refresh": (
                "available" if same_src_ok else ("not_applicable" if not same_src_evs else "unavailable")
            ),
            "independent_corroboration": indep_status,
            "independent_factual_corroboration_eligible": factual_eligible,
            "evidence_count_total": len(packet["evidence"]),
            "transport_success_count": sum(1 for ev in packet["evidence"] if ev.get("transport_success") is True),
            "parsed_record_available_count": sum(1 for ev in packet["evidence"] if ev.get("parsed_record_available") is True),
            "accessible_content_count": sum(1 for ev in packet["evidence"] if ev.get("has_accessible_content") is True),
            "task_usable_count": sum(1 for ev in packet["evidence"] if ev.get("task_evidence_usable") is True),
            "factual_eligible_count": sum(1 for ev in packet["evidence"] if ev.get("eligible_for_factual_correctness") is True),
            "availability_reasons": sorted({str(ev.get("availability_reason")) for ev in packet["evidence"] if ev.get("availability_reason")}),
        }

    def _enrich_org_sector(self, oid: str, packet: dict[str, Any], nodes_by_id: dict[str, dict[str, Any]]) -> None:
        org = nodes_by_id[oid]
        props = org.get("properties", {})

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
                "retrieved_at": None,
                "source_file_sha256": self.source_file_hashes["org_wikidata"],
                "raw_response_sha256": None,
                "raw_sha256": None,
                "canonical_excerpt_sha256": _text_sha256(wd_str),
                "text_sha256": _text_sha256(wd_str),
                "document_version_or_date": "enrichment-v1",
                "source_locator": f"org-wikidata.json:matches.{oid}",
                "excerpt": wd_str,
                "transport_success": True,
                "parsed_record_available": True,
                "has_accessible_content": True,
                "task_evidence_usable": True,
                "eligible_for_factual_correctness": False,
                "construction_source_overlap": True,
                "availability_reason": "construction_source_only",
            })

        ror_ok = False
        ror_id = _norm_ror_id(props.get("ror"))
        if ror_id:
            ror_url = f"https://api.ror.org/v2/organizations/{ror_id}"
            rec, raw = self._read_cached_bytes(ror_url)
            if raw is not None and rec is not None:
                parsed = _parse_ror_v2(raw)
                p_str = json.dumps(parsed, sort_keys=True, ensure_ascii=False)
                ror_ok = True
                packet["evidence"].append({
                    "evidence_id": f"refresh:ror:{ror_id}",
                    "kind": "same_source_refresh_ror_v2",
                    "evidence_level": "same_source_refresh",
                    "source_role": "ror_v2_record",
                    "dependency_group": "ror",
                    "canonical_url": ror_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "source_file_sha256": rec["raw_sha256"],
                    "raw_response_sha256": rec["raw_sha256"],
                    "raw_sha256": rec["raw_sha256"],
                    "canonical_excerpt_sha256": _text_sha256(p_str),
                    "text_sha256": _text_sha256(p_str),
                    "document_version_or_date": parsed.get("last_modified"),
                    "source_locator": f"api.ror.org/v2/organizations/{ror_id}",
                    "excerpt": p_str,
                    "transport_success": True,
                    "parsed_record_available": True,
                    "has_accessible_content": True,
                    "task_evidence_usable": True,
                    "eligible_for_factual_correctness": False,
                    "same_source_family": True,
                    "construction_source_overlap": True,
                    "availability_reason": "same_source_refresh",
                })
            elif rec is not None:
                packet["evidence"].append({
                    "evidence_id": f"refresh:ror:{ror_id}",
                    "kind": "same_source_refresh_ror_v2",
                    "evidence_level": "same_source_refresh",
                    "source_role": "ror_v2_record",
                    "dependency_group": "ror",
                    "canonical_url": ror_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "source_file_sha256": None,
                    "raw_response_sha256": None,
                    "raw_sha256": None,
                    "canonical_excerpt_sha256": None,
                    "text_sha256": None,
                    "document_version_or_date": None,
                    "source_locator": f"api.ror.org/v2/organizations/{ror_id}",
                    "excerpt": None,
                    "error": rec.get("error"),
                    "transport_success": False,
                    "parsed_record_available": False,
                    "has_accessible_content": False,
                    "task_evidence_usable": False,
                    "eligible_for_factual_correctness": False,
                    "same_source_family": True,
                    "construction_source_overlap": True,
                    "availability_reason": rec.get("error") or "unavailable",
                })

        wd_ok = False
        qid = (wd or {}).get("qid")
        if qid:
            wd_url = f"https://www.wikidata.org/wiki/Special:EntityData/{qid}.json"
            rec, raw = self._read_cached_bytes(wd_url)
            if raw is not None and rec is not None:
                parsed = _parse_wikidata_entity(raw, qid)
                p_str = json.dumps(parsed, sort_keys=True, ensure_ascii=False)
                wd_ok = True
                packet["evidence"].append({
                    "evidence_id": f"refresh:wikidata:{qid}",
                    "kind": "same_source_refresh_wikidata_entity",
                    "evidence_level": "same_source_refresh",
                    "source_role": "wikidata_entity_record",
                    "dependency_group": "wikidata",
                    "canonical_url": wd_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "source_file_sha256": rec["raw_sha256"],
                    "raw_response_sha256": rec["raw_sha256"],
                    "raw_sha256": rec["raw_sha256"],
                    "canonical_excerpt_sha256": _text_sha256(p_str),
                    "text_sha256": _text_sha256(p_str),
                    "document_version_or_date": parsed.get("modified"),
                    "source_locator": f"Special:EntityData/{qid}.json#claims.P31",
                    "excerpt": p_str,
                    "transport_success": True,
                    "parsed_record_available": True,
                    "has_accessible_content": True,
                    "task_evidence_usable": True,
                    "eligible_for_factual_correctness": False,
                    "same_source_family": True,
                    "construction_source_overlap": True,
                    "availability_reason": "same_source_refresh",
                })
            elif rec is not None:
                packet["evidence"].append({
                    "evidence_id": f"refresh:wikidata:{qid}",
                    "kind": "same_source_refresh_wikidata_entity",
                    "evidence_level": "same_source_refresh",
                    "source_role": "wikidata_entity_record",
                    "dependency_group": "wikidata",
                    "canonical_url": wd_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "source_file_sha256": None,
                    "raw_response_sha256": None,
                    "raw_sha256": None,
                    "canonical_excerpt_sha256": None,
                    "text_sha256": None,
                    "document_version_or_date": None,
                    "source_locator": f"Special:EntityData/{qid}.json",
                    "excerpt": None,
                    "error": rec.get("error"),
                    "transport_success": False,
                    "parsed_record_available": False,
                    "has_accessible_content": False,
                    "task_evidence_usable": False,
                    "eligible_for_factual_correctness": False,
                    "same_source_family": True,
                    "construction_source_overlap": True,
                    "availability_reason": rec.get("error") or "unavailable",
                })

        packet["sector_evidence_dimensions"] = {
            "stated_sector": props.get("sector"),
            "is_unknown_abstention": props.get("sector") == "unknown",
            "ror_same_source_refresh_available": ror_ok,
            "wikidata_same_source_refresh_available": wd_ok,
            "independent_legal_about_document_available": False,
            "availability_reason": "no_independent_legal_or_about_source",
        }
        sector_list = ", ".join(f"{k} ({v})" for k, v in self.base_graph_sector_counts.items())
        packet["sector_crosswalk_notes"] = (
            f"Base graph sector ontology ({sector_list}). "
            "ROR v2 and Wikidata snapshots are same-source refreshes of construction sources, not independent legal/about corroboration; "
            "unknown is treated as abstention, never corrected during preparation."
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
        frozen_author_id = ((auth_rec or {}).get("author") or {}).get("id") if auth_rec else None
        if auth_rec:
            a_str = json.dumps(auth_rec, sort_keys=True, ensure_ascii=False)
            packet["evidence"].append({
                "evidence_id": f"const:oa-authorship:{uid}",
                "kind": "construction_source_authorship",
                "evidence_level": "construction_source_fidelity",
                "source_role": "openalex_authorship_record",
                "dependency_group": "openalex",
                "canonical_url": (work.get("openalex") or {}).get("id"),
                "retrieval_status": "ok" if frozen_author_id else "author_id_null",
                "retrieved_at": None,
                "source_file_sha256": self.source_file_hashes["works_jsonl"],
                "raw_response_sha256": None,
                "raw_sha256": None,
                "canonical_excerpt_sha256": _text_sha256(a_str),
                "text_sha256": _text_sha256(a_str),
                "document_version_or_date": str(work.get("year")),
                "source_locator": f"works.jsonl:paper_id={pid}.openalex.authorships[{idx}]",
                "excerpt": a_str,
                "transport_success": True,
                "parsed_record_available": True,
                "has_accessible_content": bool(frozen_author_id),
                "task_evidence_usable": bool(frozen_author_id),
                "eligible_for_factual_correctness": False,
                "construction_source_overlap": True,
                "availability_reason": (
                    "construction_source_only" if frozen_author_id else "frozen_author_id_null_see_supplementary"
                ),
            })

        # Resolve any supplementary raw author recovery evidence (do NOT expose projected-position-ledger decisions)
        supp_resolved = False
        supp_refs: list[dict[str, Any]] = []
        for ev in packet.get("evidence", []):
            for sr in ev.get("supplementary_source_refs", []):
                if sr.get("role") == "author_id":
                    supp_refs.append(sr)
        for sr in supp_refs:
            loaded = self._load_supplementary_record(sr)
            if loaded is not None:
                supp_obj, supp_sha, supp_ts = loaded
                supp_str = json.dumps(supp_obj, sort_keys=True, ensure_ascii=False)
                src_meta = sr["source"]
                supp_resolved = True
                packet["evidence"].append({
                    "evidence_id": f"const:supp-oa-authorship:{uid}",
                    "kind": "construction_source_supplementary_authorship",
                    "evidence_level": "construction_source_fidelity",
                    "source_role": "supplementary_openalex_authorship_record",
                    "dependency_group": "openalex",
                    "canonical_url": src_meta.get("url"),
                    "retrieval_status": "ok",
                    "retrieved_at": supp_ts,
                    "source_file_sha256": supp_sha,
                    "raw_response_sha256": supp_sha,
                    "raw_sha256": supp_sha,
                    "canonical_excerpt_sha256": _text_sha256(supp_str),
                    "text_sha256": _text_sha256(supp_str),
                    "document_version_or_date": str((work or {}).get("year")),
                    "source_locator": f"{src_meta['path']}#{src_meta['locator']}",
                    "excerpt": supp_str,
                    "transport_success": True,
                    "parsed_record_available": True,
                    "has_accessible_content": True,
                    "task_evidence_usable": True,
                    "eligible_for_factual_correctness": False,
                    "construction_source_overlap": True,
                    "availability_reason": "supplementary_construction_record_resolved",
                })
                break

        official_url = nodes_by_id[pid].get("properties", {}).get("official_url")
        byline_corroborated = False
        identity_corroborated = False
        structurally_aligned = False
        matched_orcid: str | None = None
        node_orcid = nodes_by_id[rid].get("properties", {}).get("orcid")
        if official_url:
            rec, raw = self._read_cached_bytes(official_url)
            if raw is not None and rec is not None:
                parsed = _parse_proceedings_html(raw, official_url)
                alignment = _check_proceedings_alignment(
                    parsed,
                    nodes_by_id[pid],
                    expected_author_name=nodes_by_id[rid].get("name"),
                    pos=pos,
                )
                matched_author = alignment["matched_author"]
                authors = parsed.get("authors", [])
                structurally_aligned = alignment["aligned"]
                byline_corroborated = bool(structurally_aligned and (matched_author or parsed.get("ijcai_authors_text")))
                matched_orcid = matched_author.get("orcid") if matched_author else None
                identity_corroborated = bool(
                    byline_corroborated
                    and matched_orcid
                    and node_orcid
                    and _norm_orcid(matched_orcid) == _norm_orcid(node_orcid)
                )
                excerpt_obj = {
                    "meta_title": parsed.get("meta_title"),
                    "meta_doi": parsed.get("meta_doi"),
                    "byline_position_1based": pos,
                    "matched_byline_author": matched_author,
                    "all_byline_authors_count": len(authors),
                    "ijcai_authors_text": parsed.get("ijcai_authors_text"),
                    "alignment": {k: v for k, v in alignment.items() if k != "matched_author"},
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
                    "source_file_sha256": rec["raw_sha256"],
                    "raw_response_sha256": rec["raw_sha256"],
                    "raw_sha256": rec["raw_sha256"],
                    "canonical_excerpt_sha256": _text_sha256(e_str),
                    "text_sha256": _text_sha256(e_str),
                    "document_version_or_date": str(nodes_by_id[pid].get("properties", {}).get("year")),
                    "source_locator": f"{official_url}#citation_author[{pos}]",
                    "excerpt": e_str,
                    "transport_success": True,
                    "parsed_record_available": True,
                    "has_accessible_content": byline_corroborated,
                    "task_evidence_usable": byline_corroborated,
                    "eligible_for_factual_correctness": identity_corroborated,
                    "construction_source_overlap": False,
                    "availability_reason": (
                        "unique_identity_corroborated"
                        if identity_corroborated
                        else ("byline_only_unique_identity_unavailable" if byline_corroborated else "missing_author_alignment")
                    ),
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
                    "source_file_sha256": None,
                    "raw_response_sha256": None,
                    "raw_sha256": None,
                    "canonical_excerpt_sha256": None,
                    "text_sha256": None,
                    "document_version_or_date": None,
                    "source_locator": official_url,
                    "excerpt": None,
                    "error": rec.get("error"),
                    "transport_success": False,
                    "parsed_record_available": False,
                    "has_accessible_content": False,
                    "task_evidence_usable": False,
                    "eligible_for_factual_correctness": False,
                    "construction_source_overlap": False,
                    "availability_reason": rec.get("error") or "unavailable",
                })

        packet["identity_evidence_dimensions"] = {
            "researcher_id": rid,
            "researcher_orcid": node_orcid,
            "matched_proceedings_orcid": matched_orcid,
            "byline_position": pos,
            "frozen_author_id_present": bool(frozen_author_id),
            "supplementary_recovered_author_resolved": supp_resolved,
            "proceedings_structurally_aligned": structurally_aligned,
            "byline_corroboration_present": byline_corroborated,
            "unique_identity_evidence_available": identity_corroborated,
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
                "retrieved_at": None,
                "source_file_sha256": self.source_file_hashes["works_jsonl"],
                "raw_response_sha256": None,
                "raw_sha256": None,
                "canonical_excerpt_sha256": _text_sha256(a_str),
                "text_sha256": _text_sha256(a_str),
                "document_version_or_date": str(work.get("year")),
                "source_locator": f"works.jsonl:paper_id={pid}.openalex.authorships[{matched_idx}]",
                "excerpt": a_str,
                "transport_success": True,
                "parsed_record_available": True,
                "has_accessible_content": True,
                "task_evidence_usable": True,
                "eligible_for_factual_correctness": False,
                "construction_source_overlap": True,
                "availability_reason": "construction_source_only",
            })

        official_url = nodes_by_id[pid].get("properties", {}).get("official_url")
        byline_aligned = False
        has_author_inst = False
        if official_url:
            rec, raw = self._read_cached_bytes(official_url)
            if raw is not None and rec is not None:
                parsed = _parse_proceedings_html(raw, official_url)
                pos_1based = (matched_idx + 1) if matched_idx is not None else None
                alignment = _check_proceedings_alignment(
                    parsed,
                    nodes_by_id[pid],
                    expected_author_name=nodes_by_id[rid].get("name"),
                    pos=pos_1based,
                )
                matched_byline = alignment["matched_author"]
                byline_aligned = alignment["aligned"]
                has_author_inst = bool(byline_aligned and matched_byline and matched_byline.get("institutions"))
                excerpt_obj = {
                    "meta_title": parsed.get("meta_title"),
                    "meta_doi": parsed.get("meta_doi"),
                    "paper_year": nodes_by_id[pid].get("properties", {}).get("year"),
                    "matched_byline_author": matched_byline,
                    "ijcai_authors_text": parsed.get("ijcai_authors_text"),
                    "alignment": {k: v for k, v in alignment.items() if k != "matched_author"},
                }
                org_id_corroborated = False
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
                    "source_file_sha256": rec["raw_sha256"],
                    "raw_response_sha256": rec["raw_sha256"],
                    "raw_sha256": rec["raw_sha256"],
                    "canonical_excerpt_sha256": _text_sha256(e_str),
                    "text_sha256": _text_sha256(e_str),
                    "document_version_or_date": str(nodes_by_id[pid].get("properties", {}).get("year")),
                    "source_locator": f"{official_url}#citation_author_institution[{pos_1based}]",
                    "excerpt": e_str,
                    "transport_success": True,
                    "parsed_record_available": True,
                    "has_accessible_content": has_author_inst,
                    "task_evidence_usable": has_author_inst,
                    "eligible_for_partial_attribution": has_author_inst,
                    "org_identity_alias_country_corroborated": org_id_corroborated,
                    "eligible_for_factual_correctness": bool(has_author_inst and org_id_corroborated),
                    "construction_source_overlap": False,
                    "availability_reason": (
                        "partial_author_institution_attribution_only_org_id_uncorroborated"
                        if has_author_inst
                        else "missing_author_alignment_or_institution"
                    ),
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
                    "source_file_sha256": None,
                    "raw_response_sha256": None,
                    "raw_sha256": None,
                    "canonical_excerpt_sha256": None,
                    "text_sha256": None,
                    "document_version_or_date": None,
                    "source_locator": official_url,
                    "excerpt": None,
                    "error": rec.get("error"),
                    "transport_success": False,
                    "parsed_record_available": False,
                    "has_accessible_content": False,
                    "task_evidence_usable": False,
                    "eligible_for_partial_attribution": False,
                    "org_identity_alias_country_corroborated": False,
                    "eligible_for_factual_correctness": False,
                    "construction_source_overlap": False,
                    "availability_reason": rec.get("error") or "unavailable",
                })

        packet["affiliation_evidence_dimensions"] = {
            "byline_position_aligned": byline_aligned,
            "author_specific_institution_string_present": has_author_inst,
            "partial_attribution_available": has_author_inst,
            "org_identity_alias_country_corroborated": False,
            "full_triple_factual_correctness_eligible": False,
            "temporal_applicability_present": bool(nodes_by_id[pid].get("properties", {}).get("year")),
            "note": (
                "Publisher affiliation string supports partial paper-author attribution only, not full "
                "researcher-paper-canonical-organization factual correctness; full-triple decided verdicts "
                "require independent organization-linking corroboration."
            ),
        }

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
                "retrieved_at": None,
                "source_file_sha256": self.source_file_hashes["works_jsonl"],
                "raw_response_sha256": None,
                "raw_sha256": None,
                "canonical_excerpt_sha256": _text_sha256(c_str),
                "text_sha256": _text_sha256(c_str),
                "document_version_or_date": str(src_work.get("year")),
                "source_locator": f"works.jsonl:paper_id={src_id}.openalex.referenced_works[{ref_idx}]",
                "excerpt": c_str,
                "transport_success": True,
                "parsed_record_available": True,
                "has_accessible_content": True,
                "task_evidence_usable": True,
                "eligible_for_factual_correctness": False,
                "construction_source_overlap": True,
                "availability_reason": "construction_source_only",
            })

        cr_transport_ok = False
        cr_ref_list_present = False
        cr_exact_doi = False
        cr_title_only = False
        doi = _norm_doi(src_props.get("doi"))
        if doi:
            cr_url = f"https://api.crossref.org/works/{quote(doi, safe='/')}"
            rec, raw = self._read_cached_bytes(cr_url)
            if raw is not None and rec is not None:
                parsed = _parse_crossref_work(raw, tgt_props.get("doi"), nodes_by_id[tgt_id]["name"])
                p_str = json.dumps(parsed, sort_keys=True, ensure_ascii=False)
                cr_transport_ok = True
                cr_ref_list_present = bool(parsed["reference_list_present"])
                cr_exact_doi = any(m["match_type"] == "doi_exact" for m in parsed["matched_target_references"])
                cr_title_only = (not cr_exact_doi) and any(
                    m["match_type"] == "title_substring" for m in parsed["matched_target_references"]
                )
                packet["evidence"].append({
                    "evidence_id": f"indep:crossref:{doi}",
                    "kind": "independent_crossref_references",
                    "evidence_level": "independent_corroboration",
                    "source_role": "crossref_work_record",
                    "dependency_group": "crossref_publisher_deposited",
                    "canonical_url": cr_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "source_file_sha256": rec["raw_sha256"],
                    "raw_response_sha256": rec["raw_sha256"],
                    "raw_sha256": rec["raw_sha256"],
                    "canonical_excerpt_sha256": _text_sha256(p_str),
                    "text_sha256": _text_sha256(p_str),
                    "document_version_or_date": parsed.get("deposited_timestamp"),
                    "source_locator": f"api.crossref.org/works/{doi}#message.reference",
                    "excerpt": p_str,
                    "transport_success": True,
                    "parsed_record_available": True,
                    "has_accessible_content": cr_ref_list_present,
                    "task_evidence_usable": cr_ref_list_present,
                    "eligible_for_factual_correctness": cr_ref_list_present,
                    "construction_source_overlap": False,
                    "availability_reason": "reference_list_present" if cr_ref_list_present else "reference_list_absent",
                })
            elif rec is not None:
                packet["evidence"].append({
                    "evidence_id": f"indep:crossref:{doi}",
                    "kind": "independent_crossref_references",
                    "evidence_level": "independent_corroboration",
                    "source_role": "crossref_work_record",
                    "dependency_group": "crossref_publisher_deposited",
                    "canonical_url": cr_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "source_file_sha256": None,
                    "raw_response_sha256": None,
                    "raw_sha256": None,
                    "canonical_excerpt_sha256": None,
                    "text_sha256": None,
                    "document_version_or_date": None,
                    "source_locator": f"api.crossref.org/works/{doi}",
                    "excerpt": None,
                    "error": rec.get("error"),
                    "transport_success": False,
                    "parsed_record_available": False,
                    "has_accessible_content": False,
                    "task_evidence_usable": False,
                    "eligible_for_factual_correctness": False,
                    "construction_source_overlap": False,
                    "availability_reason": rec.get("error") or "unavailable",
                })

        proc_transport_ok = False
        proc_refs_extracted = False
        official_url = src_props.get("official_url")
        if official_url:
            rec, raw = self._read_cached_bytes(official_url)
            if raw is not None and rec is not None:
                parsed = _parse_proceedings_html(raw, official_url)
                proc_transport_ok = True
                proc_refs_extracted = parsed.get("meta_references_count", 0) > 0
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
                    "source_file_sha256": rec["raw_sha256"],
                    "raw_response_sha256": rec["raw_sha256"],
                    "raw_sha256": rec["raw_sha256"],
                    "canonical_excerpt_sha256": _text_sha256(p_str),
                    "text_sha256": _text_sha256(p_str),
                    "document_version_or_date": str(src_props.get("year")),
                    "source_locator": f"{official_url}#citation_reference",
                    "excerpt": p_str,
                    "transport_success": True,
                    "parsed_record_available": True,
                    "has_accessible_content": proc_refs_extracted,
                    "task_evidence_usable": proc_refs_extracted,
                    "eligible_for_factual_correctness": proc_refs_extracted,
                    "construction_source_overlap": False,
                    "availability_reason": "reference_list_present" if proc_refs_extracted else "reference_list_absent",
                })
            elif rec is not None:
                packet["evidence"].append({
                    "evidence_id": f"indep:proceedings:{src_id}",
                    "kind": "independent_official_proceedings",
                    "evidence_level": "independent_corroboration",
                    "source_role": "official_proceedings_page",
                    "dependency_group": "official_proceedings",
                    "canonical_url": official_url,
                    "retrieval_status": rec["retrieval_status"],
                    "retrieved_at": rec["retrieved_at"],
                    "source_file_sha256": None,
                    "raw_response_sha256": None,
                    "raw_sha256": None,
                    "canonical_excerpt_sha256": None,
                    "text_sha256": None,
                    "document_version_or_date": None,
                    "source_locator": official_url,
                    "excerpt": None,
                    "error": rec.get("error"),
                    "transport_success": False,
                    "parsed_record_available": False,
                    "has_accessible_content": False,
                    "task_evidence_usable": False,
                    "eligible_for_factual_correctness": False,
                    "construction_source_overlap": False,
                    "availability_reason": rec.get("error") or "unavailable",
                })

        packet["citation_evidence_dimensions"] = {
            "construction_ref_present": ref_idx is not None,
            "crossref_transport_ok": cr_transport_ok,
            "crossref_reference_list_present": cr_ref_list_present,
            "crossref_exact_doi_match": cr_exact_doi,
            "crossref_title_only_match": cr_title_only,
            "proceedings_transport_ok": proc_transport_ok,
            "proceedings_references_extracted": proc_refs_extracted,
            "negative_citation_claim_forbidden_when_list_absent": True,
        }

    def _enrich_org_hierarchy(self, uid: str, packet: dict[str, Any], edges_by_id: dict[str, dict[str, Any]]) -> None:
        edge = edges_by_id[uid]
        src_id = edge["source_id"]
        wd = self.org_wikidata.get(src_id)
        if wd:
            wd_str = json.dumps(wd, sort_keys=True, ensure_ascii=False)
            packet["evidence"].append({
                "evidence_id": f"const:org-wikidata:{src_id}",
                "kind": "construction_source_wikidata",
                "evidence_level": "in_source_declared_frame",
                "source_role": "local_org_wikidata_snapshot",
                "dependency_group": "wikidata",
                "canonical_url": f"https://www.wikidata.org/wiki/{wd.get('qid')}" if wd.get("qid") else None,
                "retrieval_status": "ok",
                "retrieved_at": None,
                "source_file_sha256": self.source_file_hashes["org_wikidata"],
                "raw_response_sha256": None,
                "raw_sha256": None,
                "canonical_excerpt_sha256": _text_sha256(wd_str),
                "text_sha256": _text_sha256(wd_str),
                "document_version_or_date": "enrichment-v1",
                "source_locator": f"org-wikidata.json:matches.{src_id}",
                "excerpt": wd_str,
                "transport_success": True,
                "parsed_record_available": True,
                "has_accessible_content": True,
                "task_evidence_usable": True,
                "eligible_for_in_source_task": True,
                "eligible_for_factual_correctness": False,
                "construction_source_overlap": True,
                "availability_reason": "in_source_declared_frame",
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
                    "evidence_level": "in_source_declared_frame",
                    "source_role": "wikipedia_lead_snapshot",
                    "dependency_group": "wikipedia",
                    "canonical_url": node.get("properties", {}).get("wikipedia_url"),
                    "retrieval_status": "ok",
                    "retrieved_at": None,
                    "source_file_sha256": reader.wiki_leads_sha256,
                    "raw_response_sha256": None,
                    "raw_sha256": None,
                    "canonical_excerpt_sha256": _text_sha256(lead),
                    "text_sha256": _text_sha256(lead),
                    "document_version_or_date": str(node.get("properties", {}).get("wikipedia_revision_id")),
                    "source_locator": f"link-leads.jsonl:id={wiki_title}",
                    "excerpt": lead,
                    "transport_success": True,
                    "parsed_record_available": True,
                    "has_accessible_content": True,
                    "task_evidence_usable": True,
                    "eligible_for_in_source_task": True,
                    "eligible_for_factual_correctness": False,
                    "construction_source_overlap": True,
                    "availability_reason": "in_source_declared_frame",
                })
        sp_ids = edge.get("properties", {}).get("support_paper_ids", [])
        packet["support_estimand"] = "relation_supported_by_wikipedia_link_and_cooccurrence"
        packet["total_support_count"] = len(sp_ids)
        packet["shown_support_count"] = len(sp_ids)
        packet["supporting_papers"] = [
            reader.get_paper_text(pid, nodes_by_id[pid]["name"]) for pid in sp_ids if pid in nodes_by_id
        ]
