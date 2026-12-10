# Phase 2 deterministic data recovery

This offline candidate binds frozen v4 `release-d3c788c3114a`, enriched v3 `enriched-cb371912e308` and the accepted Phase 1 projection. The manifest contains 473 position-bound authorship observations, 29 affiliation triples and 17 organization sector patches. The same 19 papers remain ineligible for work-dependent candidate records. These are proposed changes and coverage projections.

## Before and after

The paper and byline denominators include all official records, including papers in review. Missing provider IDs count all official positions unless the row explicitly uses matched positions. Entity counts refer to production enrichment v3 over frozen v4 and its carried-forward layer. Phase 1 did not project enrichment.

| Metric | Frozen production | Accepted Phase 1 | Phase 2 projection | Change from Phase 1 |
| --- | ---: | ---: | ---: | ---: |
| Official papers | 13,617 | 13,617 | 13,617 | +0 |
| Accepted OpenAlex works | 13,606 | 13,598 | 13,598 | +0 |
| Papers in review | 11 | 19 | 19 | +0 |
| Accepted DOI mismatches | 7 | 0 | 0 | +0 |
| Accepted year mismatches | 1 | 0 | 0 | +0 |
| Official author positions | 65,507 | 65,507 | 65,507 | +0 |
| Matched author positions | 65,469 | 65,445 | 65,445 | +0 |
| Resolved authorship positions | 50,437 | 50,414 | 50,887 | +473 |
| Authorship coverage | 50,437/65,507 (76.9948%) | 50,414/65,507 (76.9597%) | 50,887/65,507 (77.6818%) | +0.7221 pp |
| Authorship coverage among matched | 50,437/65,469 (77.0395%) | 50,414/65,445 (77.0326%) | 50,887/65,445 (77.7554%) | +0.7227 pp |
| IJCAI 2024 authorship coverage | 1,917/3,880 (49.4072%) | 1,917/3,880 (49.4072%) | 2,390/3,880 (61.5979%) | +12.1907 pp |
| Missing provider author IDs | 6,323 | 6,347 | 5,874 | -473 |
| Missing provider author IDs on matched works | 6,285 | 6,285 | 5,812 | -473 |
| Positions with affiliation | 48,259 | 48,236 | 48,262 | +26 |
| Affiliation coverage | 48,259/65,507 (73.6700%) | 48,236/65,507 (73.6349%) | 48,262/65,507 (73.6746%) | +0.0397 pp |
| Affiliation coverage among matched | 48,259/65,469 (73.7127%) | 48,236/65,445 (73.7046%) | 48,262/65,445 (73.7444%) | +0.0397 pp |
| Affiliation coverage among resolved | 48,259/50,437 (95.6817%) | 48,236/50,414 (95.6798%) | 48,262/50,887 (94.8415%) | -0.8383 pp |
| Unknown-sector organizations | 425 | 425 | 408 | -17 |
| Unknown-sector rate | 425/2,047 (20.7621%) | 425/2,047 (20.7621%) | 408/2,047 (19.9316%) | -0.8305 pp |
| Known-sector coverage | 1,622/2,047 (79.2379%) | 1,622/2,047 (79.2379%) | 1,639/2,047 (80.0684%) | +0.8305 pp |
| Affiliation observations with known-sector organization | 51,471/56,273 (91.4666%) | 51,442/56,243 (91.4638%) | 51,675/56,272 (91.8308%) | +0.3669 pp |
| Existing collaboration edges with known-sector endpoints | 9,977/13,031 (76.5636%) | 9,977/13,031 (76.5636%) | 10,111/13,031 (77.5919%) | +1.0283 pp |
| Enrichment cross-type key conflicts carried | 63 | 63 | 63 | +0 |
| Enrichment cross-type shared assigned QIDs carried | 16 | 16 | 16 | +0 |
| Unsupported proposed observations | N/A | N/A | 0 | N/A |

The collaboration metric uses the same 13,031 existing frozen edges in each column. The affiliation observation denominators count triples, whereas the coverage rows count positions. Unsupported proposed observations is a structural and source-evidence gate on Phase 2 proposals. Semantic correctness is `not_measured`.

## Venue and year

The authored and affiliated columns show counts for production, Phase 1 and Phase 2 in that order. Divide each count by the official position denominator for that row. The final column shows percentage-point changes from Phase 1 and the CSV has the exact rates and matched denominators.

| Venue and year | Official papers | Official author positions | Authored v4 / P1 / P2 | Affiliated v4 / P1 / P2 | Authored / affiliated change |
| --- | ---: | ---: | ---: | ---: | ---: |
| AAAI 2021 | 1,654 | 7,110 | 5,938 / 5,936 / 5,936 | 5,689 / 5,687 / 5,687 | +0.0000 / +0.0000 pp |
| AAAI 2022 | 1,319 | 5,767 | 4,746 / 4,743 / 4,743 | 4,576 / 4,573 / 4,577 | +0.0000 / +0.0694 pp |
| AAAI 2023 | 1,578 | 7,571 | 5,982 / 5,979 / 5,979 | 5,725 / 5,722 / 5,722 | +0.0000 / +0.0000 pp |
| AAAI 2024 | 2,331 | 11,553 | 9,199 / 9,199 / 9,199 | 8,788 / 8,788 / 8,789 | +0.0000 / +0.0087 pp |
| AAAI 2025 | 3,028 | 15,976 | 11,958 / 11,958 / 11,958 | 11,335 / 11,335 / 11,343 | +0.0000 / +0.0501 pp |
| IJCAI 2021 | 586 | 2,532 | 2,042 / 2,041 / 2,041 | 1,999 / 1,998 / 1,998 | +0.0000 / +0.0000 pp |
| IJCAI 2022 | 678 | 3,018 | 2,456 / 2,448 / 2,448 | 2,346 / 2,338 / 2,347 | +0.0000 / +0.2982 pp |
| IJCAI 2023 | 639 | 2,904 | 2,331 / 2,331 / 2,331 | 2,245 / 2,245 / 2,245 | +0.0000 / +0.0000 pp |
| IJCAI 2024 | 790 | 3,880 | 1,917 / 1,917 / 2,390 | 1,841 / 1,841 / 1,841 | +12.1907 / +0.0000 pp |
| IJCAI 2025 | 1,014 | 5,196 | 3,868 / 3,862 / 3,862 | 3,715 / 3,709 / 3,713 | +0.0000 / +0.0770 pp |
| Total | 13,617 | 65,507 | 50,437 / 50,414 / 50,887 | 48,259 / 48,236 / 48,262 | +0.7221 / +0.0397 pp |

## Recovery funnel

| Workstream | Initial target | Investigated | Objectively recoverable | Proposed | Remaining | Status |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| A. Copy-guard affiliations | 525 positions | 525 | 26 positions | 29 triples across 26 positions | 499 positions | Completed |
| B. IJCAI 2024 author IDs | 1,668 positions | 1,668 | 475 positions with supported identifiers | 473 authorship observations | 1,195 provider IDs | Completed |
| C. Organization sector | 425 unknown | 425 unknown plus 1,622 classified | 17 sectors | 17 patches | 408 unknown | Completed |
| D. Entity normalization | 63 cross-type key conflicts | 63 conflicts across an inventory of 2,004 entities | 0 | 0 | 63 conflicts | Blocked by insufficient source evidence |

### A. Affiliation copy guard

All 525 targets on 147 papers trace to historical copy-guard decisions. They all had multiple institution IDs and nonempty raw strings. Within this population, 385 shared identical raw strings across all authors on the paper and 25 lacked a complete frozen institution mapping, including five with no frozen mapping. No target had a duplicate institution assignment, a raw-string disagreement between the two authorship fields or differing institution-ID sets between the structured fields. Differing raw strings on the remaining positions could not by themselves overturn a copied institution list.

The recovery rule checks the official DOI and full ordered, unique byline before considering any affiliation text. Of the 29 supported triples, 17 used an exact institution name on the publisher's author record joined to an existing institution ID on the same OpenAlex authorship. Twelve used an exact publisher affiliation string with a single institution ID in the OpenAlex string-to-institution field. The rule also supports explicit, unique ROR agreement. Three positions had two verified organizations each. Six paper–organization pairs were explicitly shared across verified author positions. The candidate contains zero duplicate or unsupported triples. The historical guard is intact.

For 418 positions, the sources reviewed supplied no usable author-position affiliation. For 81, publisher text was present but the exact frozen organization could not be bound. Further recovery would need position-attributed publisher metadata or an official first page with an explicit author mapping and a defensible link to the exact institution ID. The bounded acquisition focused on publisher metadata. It did not collect PDFs or treat a nested lab, university or parent listed on the same line as interchangeable.

### B. IJCAI 2024 provider identities

The source objects themselves contained 1,668 null `authorships[*].author.id` fields. They occurred on 71 entirely missing and 381 partially missing papers. The other 338 papers had no missing-provider-ID target. The nulls span 16 original request batches, all within main-track conference-paper records. There were no malformed IDs or missing ID keys among the targets, and no selected alternate versions on those papers. Twelve positions had another exact-DOI historical cache response, which did not provide a usable recovery. The missingness originates in the historical source payloads. The upstream reason for individual null assignments is unverified.

| Comparator | Missing provider IDs on accepted works | Matched-position missingness |
| --- | ---: | ---: |
| IJCAI 2023 | 158 / 2,904 | 5.44% |
| IJCAI 2024 | 1,668 / 3,880 | 42.99% |
| IJCAI 2025 | 555 / 5,190 | 10.69% |
| AAAI 2024 | 721 / 11,553 | 6.24% |

Newer OpenAlex source records could contribute an author ID only for the same work ID, DOI, year and normalized title and a complete unambiguous ordered byline. Known byline IDs had to agree, and malformed ORCIDs, conflicting IDs and ambiguous ORCID ownership blocked graph assignment. Names check position alignment. The OpenAlex authorship ID is the identifier evidence.

- 247 positions link to existing frozen researchers. Another 226 positions support 217 distinct new OpenAlex researcher IDs. The candidate requires no researcher merges.
- Two additional positions have checksum-valid raw paper ORCIDs and remain graph-unresolved. No position-bound crosswalk linked either to an OpenAlex researcher. A further 27 positions supplied OpenAlex identifier evidence that was withheld for ORCID conflicts or ambiguous ownership.
- The conflict ledger covers 65 positions. This includes the 27 ownership or malformed-identifier cases and 38 positions on refreshed works whose other provider IDs disagreed with the frozen work. The final candidate has zero duplicate positions and unsupported assignments.
- Of the 473 accepted authorship observations, 463 have frozen source institution IDs and 462 have an existing frozen organization match. These are leads for affiliation verification. They contribute zero verified affiliation gains in Phase 2.

The remaining 1,195 provider-ID gaps need either an updated same-work OpenAlex authorship or a stable external identifier tied to the exact paper position with a verified crosswalk. Complete source byline changes and ID conflicts need direct provider or publisher evidence before reconsideration. Repeating the same requests against this snapshot would add no such evidence.

### C. Organization metadata

The audit reproduced 1,261 academia, 270 industry, 55 government, 36 nonprofit and 425 unknown organizations. It sorted the unknown group by distinct supporting papers, affiliation observations and incident collaboration edges. The 17 proposals add six government and eleven nonprofit classifications. The other 408 unknown organizations include 406 without an unambiguous eligible sector type and two whose Wikidata education type lacked registry confirmation. No organization name, parent sector or generic facility, hospital or research institute type assigned a sector. Three QIDs were shared by multiple frozen organizations. There were zero duplicate frozen ROR IDs, invalid ISO 3166-1 alpha-2 country codes or ROR-to-QID ambiguities in the historical ROR match table. Two supplementary ROR records supplied conflicting or multiple QIDs. Multiple directly applicable conflicting sectors would be withheld. No such conflict produced an unknown-sector patch.

Of the 202 historical OpenAlex/Wikidata disagreements, 195 lacked an agreeing OpenAlex institution ID and exposed identifiers outside the institution namespace. The other seven contained a different institution ID. All remain recorded, alongside their raw statements. The candidate preserves the original crosswalks. Direct legal or registry classification would be needed for the remaining unknown organizations. Current ROR describes the retrieved snapshot. It cannot establish historical sectors at the time of publication.

### D. Entity identity and contextual roles

The enriched graph reproduced all 63 reported normalized-key conflicts and contained 62 duplicate normalized-name groups. Sixteen assigned QIDs span multiple types, including 15 of the conflicting normalized keys. The sixteenth shares the assigned QID across different keys. Shared assigned identifiers are recorded as such, while contextual semantic legitimacy is `not_measured`. The source data contains zero same-type duplicate QID groups, invalid QID formats or orphan entities.

The normalization rule can correct the spelling of a QID property only when the typed node ID and a unique linked revision already confirm the canonical identifier. No frozen entity met a correction rule. A common surface name or QID supplied no reason to merge typed nodes. All 15,487 distinct original incident evidence references remain intact. All 15,235 span-bearing references matched an original extraction mention by paper, offsets and surface. No relationship rewrites or duplicate relationships were introduced. Ontology constraints or explicit paper evidence that disambiguates a role would be needed to justify a later correction.

## Acquisition and implementation

- Historical sources were checked first. The original work, request and roster objects, V4 and enrichment receipts, accepted Phase 1 artifacts, Wikidata statements and entity links were read by hash or immutable locator.
- A used a ten-request pilot across five papers followed by 19 publisher landing pages prioritized from the cached position data. All 29 requests returned HTTP 200. Requests were limited to official AAAI and IJCAI landing pages and Crossref paper metadata.
- B used 15 pilot requests covering seven target papers and 29 target positions, plus a DBLP proceedings access check included in that request budget. Four target positions had refreshed OpenAlex IDs and two passed the identity gate in the pilot. Fourteen responses returned HTTP 200. DBLP returned HTTP 202 without usable bibliographic data, and that route stopped. The expansion used 12 exact-DOI batches for the 448 remaining target papers, all HTTP 200. Papers without sufficient evidence remained unresolved.
- C requested ROR v2 records for the 20 highest-impact unknowns and 17 additional organizations whose historical types could support a patch. All 37 returned HTTP 200. The processor checked exact ROR identity, status and type.
- All 93 request descriptors are in the supplementary manifest with retrieval time, response hash and cache path. The acquisition CLI applies a maximum of 30 unique HTTPS URLs per run, one-second inter-request spacing, a per-response byte cap and stops a route after two failed requests or one HTTP 429. No credentials or paid service were used. Retrieval and offline generation are separate.
- `phase2.py` validates eligibility, lineage, candidate references and reconciled coverage. `phase2_papers.py` resolves position-bound sources. `phase2_metadata.py` audits organization types and enrichment role conflicts. `phase2_acquire.py` records bounded source fetches. `configs/data-quality-phase2-v1.json` pins Phase 1 and supplementary inputs and defines the sector policy.
- `phase1.py` now shares an explicit position validation check and adds a transitive execution receipt via `provenance.py`. `test_data_quality_phase1.py` and `test_data_quality_phase2.py` add 11 focused tests for projection, duplicates, evidence alignment, identifier conflicts, copy guards, sector and role restrictions, hashes and deterministic output.

## Reproduction and validation

The final 24 record-level artifacts are under `data/processed/data-quality-phase2-v1-final/`. They include a standalone candidate manifest, per-record ledgers, all ten strata, the supplementary request manifest and the input receipt. The runner requires unused output directories. For another offline replay against the same caches, choose unused `data/processed/data-quality-phase2-*` names.

```bash
uv run --locked python -m scientific_network.quality.phase2 --output data/processed/data-quality-phase2-v1-final
PYTHONHASHSEED=17 uv run --locked python -m scientific_network.quality.phase2 --output data/processed/data-quality-phase2-v1-final-replay
diff -qr data/processed/data-quality-phase2-v1-final data/processed/data-quality-phase2-v1-final-replay
uv run --locked python -m scientific_network.quality.phase1 --output data/processed/data-quality-phase1-provenance-v3
diff -qr -x input-manifest.json data/processed/data-quality-phase1-v2 data/processed/data-quality-phase1-provenance-v3
uv run --locked pytest -q tests/test_data_quality_phase1.py tests/test_data_quality_phase2.py tests/test_release_acquisition.py
uv run --locked pytest -q -rs
```

The final Phase 2 replay was byte-identical across all 24 files. The independently written reconciliation checked 23 output hashes, all 65,507 official positions, all ten strata, the 473 authorship proposals against the raw work field, and the eligibility and uniqueness of the 29 triples. The separately versioned Phase 1 check reproduced six artifacts byte for byte, with additions confined to the input receipt. The Phase 2 receipt records 3,381 input objects, 42 local source-module hashes, configuration hashes, Python and installed dependency versions, and the `uv.lock` hash. [Reproducibility receipt](reproducibility-receipt.json)

The focused tests passed 70 checks. The full offline suite passed 1,046 tests with two skips and one existing warning. The skips were an empty CLI parameter set and an unavailable Neo4j 7690 integration. The warning concerns eigenvector centrality on a directed acyclic graph. No hosted evaluation ran.

## Candidate handoff

The candidate manifest includes all 13,617 paper eligibility decisions and references the frozen work and enrichment versions. It gives each proposed authorship position, its source identifier, its researcher ID and the eligibility dependency. It also gives each affiliation triple and its frozen authorship and organization dependencies. Organization patches contain the original and proposed values, rule IDs and source references. A later graph builder can consume these records, create at most one new researcher node per supported new ID, and recompute dependent edges within eligible evidence. The 462 possible affiliation leads, 202 historical organization identifier disagreements and unresolved entity groups stay outside the candidate changes. The manifest is suitable as a candidate input for a separately authorized rebuild.

## Preservation receipt

Pre-implementation and post-run hashing covered 10,143 existing files. All 10,139 protected files matched, including the frozen v4 and enriched v3 directories, original works, historical raw caches and manifests, experimental identity candidates and accepted Phase 1 v1, v2 and replay outputs. The four intentional changes were the Phase 1 code hardening and the decisions, status and work-log index additions. Their existing entries and unrelated user changes were preserved. Preliminary Phase 2 runs remain in their own local directories, and the final run and replay use the `-final` paths listed above. HEAD stayed at `f69bc3f`. No graph was rebuilt, written to Neo4j, promoted or deployed, and no commit or push was made. [Preservation receipt](preservation-receipt.json)
