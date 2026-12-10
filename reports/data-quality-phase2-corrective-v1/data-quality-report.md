# Phase 2.1 corrective data-quality audit

This offline projection starts from frozen `release-d3c788c3114a` and carries
`enriched-cb371912e308`. It inherits all 19 Phase 1 paper exclusions and the 473
authorship proposals from Phase 2 **final**. The 13,617 official papers and
65,507 positions remain the denominators. Semantic correctness is
`not_measured`. [Decision D053](../../docs/decisions.md#d053--phase-21-corrective-candidate-2026-12-09)

## A. Phase 2 affiliation proposals

The audit reproduced the original publisher and OpenAlex rule for all 29 triples
at 26 positions before testing the stricter rules. It retains 16 original
triples, replaces three, and withholds ten. The resulting additions are bound
separately to publisher author positions and institutional registry records.

| Paper | Result |
| --- | --- |
| AAAI 2022:20475 | Retained four MIT triples. The DOI-aligned journal author rows identify MIT, and ROR identifies it as the university, distinct from CSAIL. |
| AAAI 2024:28100 | Retained the School of Software author's explicitly named Tsinghua University affiliation and recovered one more Tsinghua position from the first-page markers. |
| AAAI 2025:34138 | Replaced all three US Augsburg bindings (ROR `057ewhh68`) with University of Augsburg, Germany (ROR `03p14d497`). DOI `10.1609/aaai.v39i18.34138`, full byline, Augsburg 86159 address, and OPUS 118151 agree. Both OpenAlex IDs occur at each position. |
| AAAI 2025:34197 | Retained five Queen's University triples. The first page associates all five authors with Canada. ROR distinguishes Kingston, Canada, from Queens University, Dhaka. |
| IJCAI 2022:484 | Retained University of Alberta for positions 6 and 9. Withheld the seven other triples because those positions carry only the DeepMind marker on the published first page. |
| IJCAI 2025:879 | Retained the explicitly named Hong Kong campus for position 3 and admitted four Guangzhou campus triples. Position 3 has independently supported affiliations at both campuses. The two ROR records remain distinct. |
| IJCAI 2025:911 | Withheld three VRAIN-to-IIIA-CSIC bindings. The first page names VRAIN and UPV separately. IIIA-CSIC is a distinct unit under CSIC in Bellaterra. Retained the three explicit UPV triples. No VRAIN node or substitute affiliation was proposed. |

Of the original 499 withheld positions, four gained coverage through the two
first-page routes above. Across the full 525 copy-guard positions, the audit
screened 60 for an independent binding. It supports 24 triples at 23 positions.
The remaining 502 positions include 460 without a bounded independent source
route, 37 without a certified binding after screening, and five without a
frozen organization mapping. Shared affiliations can qualify when the paper
attributes them to each author. [Position decisions](../../data/processed/data-quality-phase2-corrective-v1/affiliation-proposal-decisions.jsonl) · [Copy-guard ledger](../../data/processed/data-quality-phase2-corrective-v1/copy-guard-position-ledger.jsonl)

## B. Existing frozen affiliations

The raw census found seven VRAIN/IIIA-CSIC positions across three papers and
six dual Augsburg US/DE positions across three papers. The frozen-observation
manifest lists four IIIA-CSIC removals on AAAI 2022:20739 and IJCAI 2025:940.
It lists three US Augsburg removals on AAAI 2022:20439 and AAAI 2025:33488.
The correct UPV or German Augsburg observation already exists at each position
and is independently supported. Applying the seven removals to the projection
reduces triple count by seven and loses zero affiliated positions. Each action
identifies the original observation, triple, author position, evidence IDs and
source locator. [Family census](../../data/processed/data-quality-phase2-corrective-v1/known-affiliation-family-census.jsonl) · [Frozen observation manifest](../../data/processed/data-quality-phase2-corrective-v1/frozen-affiliation-observation-decisions.jsonl)

The diagnostic resolves frozen work locators against raw OpenAlex objects and
ranks normalized affiliation-string groups by existing observation support.
It found 3,807 flagged groups, including 626 with competing countries, six
with differing raw-string ID sets, 50 with near aliases across positions,
67 with near aliases within an authorship and 1,828 with parent-child
co-occurrence. Flag categories overlap. The provider-field and frozen
ROR/country disagreement checks emitted no groups in this scan.

| Group reviewed | Frozen observations in group | Evidence from bounded publisher checks |
| --- | ---: | --- |
| DAMO Academy, Alibaba Group | 147 | AAAI 2021:16290 positions 2 and 3 name DAMO and Alibaba together. The fields lack evidence to decide among the Chinese operating entities and Cayman parent. |
| Chinese University of Hong Kong, Shenzhen | 50 | AAAI 2021:16916 and 17477 distinguish the Shenzhen campus in publisher text. One position also names a robotics institute. The group includes other mappings requiring their own evidence. |
| Google DeepMind | 48 | AAAI 2024:28299 positions 10 and 11 name DeepMind. Their publisher fields lack an office or country, so they cannot resolve the global group. |
| J.P. Morgan AI Research | 42 | AAAI 2022:21229 positions 2 and 3 name the research unit. The paper metadata does not bind those positions to the US or UK entity. |
| Southeast University school | 40 | AAAI 2024:28722 positions 1 and 4 list the school without geography, while OpenAlex lists Chinese and Bangladeshi IDs. Other authors' more specific strings do not identify these positions. |
| NVIDIA | 32 | AAAI 2021:16118 positions 2 and 4 list Nvidia without a site. An independently listed US university on the paper does not establish the NVIDIA office. |

The six groups cover 12 inspected positions. Their 20 affected sample
observations carry review actions and remain in the projection. Group support
counts are descriptive and may overlap. [Ranked groups](../../data/processed/data-quality-phase2-corrective-v1/affiliation-ambiguity-groups.jsonl) · [Publisher checks](../../data/processed/data-quality-phase2-corrective-v1/high-impact-group-review.jsonl)

## C. Organization-sector decisions

All 17 proposed patches were reviewed against the cached ROR and Wikidata
objects and available official documentation. Four are accepted, Amii is
corrected, and 12 stay unknown. Sector updates describe applicable organization
metadata. A current legal or registry status does not imply a paper-year
classification unless the source gives that temporal evidence. The fixed
collaboration denominators use the existing v4 edges throughout.

| Organization | Phase 2 | Corrected | Frozen papers / affiliations / incident collaboration edges | Evidence and decision |
| --- | --- | --- | ---: | --- |
| Hasso Plattner Institute | nonprofit | nonprofit | 28 / 59 / 30 | Official imprint names the same registered charitable GmbH; its legal alias matches ROR. |
| Vector Institute | nonprofit | unknown | 25 / 41 / 23 | Official site blocked and government route unavailable; ROR facility/funder and Wikidata cannot establish legal nonprofit status. |
| Alberta Machine Intelligence Institute | government | nonprofit | 24 / 36 / 35 | Independent nonprofit since 2017. Government funding is described separately from legal governance. |
| Helmholtz Center for Information Security | nonprofit | unknown | 22 / 41 / 20 | Legal notice routes unavailable; Helmholtz membership and funder/facility labels do not establish the specific legal entity or its status. |
| CEA Paris-Saclay - Etablissement de Saclay | government | unknown | 4 / 5 / 8 | CEA official routes unavailable. The frozen object names the Saclay establishment; parent legal status does not classify that establishment. |
| TCG Crest | nonprofit | unknown | 3 / 3 / 11 | Official site confirms TCG CREST identity and links within the TCG group; it supplies no verified nonprofit registration for this entity. |
| Memorial Sloan Kettering Cancer Center | nonprofit | nonprofit | 1 / 4 / 3 | Official financial notice gives the center name and identifies its own annual IRS exempt-organization return. |
| National Institute on Drug Abuse | government | government | 1 / 4 / 2 | Federal law directly establishes NIDA as a national research institute; the official HHS/NIH/NIDA page corroborates identity. |
| Centre Inria de l'Université de Rennes | government | unknown | 1 / 3 / 8 | Official page confirms Rennes/Lannion center. No separate directly applicable legal-sector designation for the center. Inria parent versus university/center scope matters. |
| Boston Children's Hospital | nonprofit | unknown | 1 / 3 / 3 | Official about/financial routes gave insufficient same-entity legal classification. Healthcare/funder and Wikidata are insufficient. |
| Helmholtz-Zentrum Dresden-Rossendorf | nonprofit | unknown | 1 / 2 / 6 | The official imprint names the registered association. The e.V. form and ROR facility/funder do not directly establish nonprofit status. |
| Singapore Eye Research Institute | nonprofit | unknown | 1 / 1 / 6 | Official routes timed out or returned 404. ROR facility/funder does not establish charity status of SERI or its separation from SNEC. |
| Institut National de Physique Nucléaire et de Physique des Particules | government | unknown | 1 / 1 / 4 | Official CNRS site confirms the named institute. Parent public-sector legal status does not establish independent agency status for the division. |
| Weizenbaum Institute | nonprofit | unknown | 1 / 1 / 2 | Official imprint establishes registered association identity, with ROR alias agreement. Registration as an e.V. alone does not establish charitable tax status. |
| Santa Fe Institute | nonprofit | nonprofit | 1 / 1 / 1 | Active same-entity ROR record explicitly identifies nonprofit, in addition to funder. |
| German Cancer Research Center | nonprofit | unknown | 1 / 1 / 1 | Official imprint identifies a foundation under public law. This legal form alone does not settle nonprofit versus public sector under this policy. |
| National Institute of Water and Atmospheric Research | government | unknown | 1 / 1 / 0 | Former Crown Research Institute and stand-alone company; inactive ROR points to a distinct successor. Preserve historical status and avoid a timeless sector or successor assignment. |

Amii's legal status is supported by its own history and governance statement.
It has been an independent nonprofit since 2017. NIWA's official history
documents its role as a Crown Research Institute and stand-alone company,
and its 1 July 2025 merger with GNS Science. The old ROR is inactive and names
a distinct successor. NIWA remains unknown in the timeless candidate and its
historical identity is retained. [Sector ledger](../../data/processed/data-quality-phase2-corrective-v1/organization-sector-decisions.jsonl)

## D. Affiliation leads on newly recovered authorships

The 473 unchanged authorship proposals contain 247 links to existing
researchers and 226 positions supporting 217 new IDs. The audit rechecked the
exact raw refreshed work, complete byline and source author ID for every
proposal. Of the 473, 463 have source institution IDs, including 462 with a
frozen mapping lead.

The five-paper IJCAI 2024 pilot reviewed 20 positions using first-page author
markers. It supports 20 triples on 16 positions across four papers. The four
remaining positions show a geographic conflict with the frozen lead, including
Lancaster University Leipzig versus the UK institution record and India-based
Mastercard affiliations versus the US entity. There are 442 positions outside
the bounded independent source route, one with IDs and no frozen mapping, and
ten with no source institution IDs. Further recovery requires independently
attributed publisher evidence and the correct geographic or legal crosswalk.
[Lead ledger](../../data/processed/data-quality-phase2-corrective-v1/recovered-authorship-affiliation-ledger.jsonl)

## E. Reconciled counts and handoff

The v4 column counts frozen records. The other columns are projections.
Affiliation coverage counts distinct byline positions. The fixed affiliation
and collaboration metrics classify the same v4 observations and edges under
each sector scenario.

| Metric | Frozen v4 | Phase 1 | Phase 2 final | Corrected candidate |
| --- | ---: | ---: | ---: | ---: |
| Official papers | 13,617 | 13,617 | 13,617 | 13,617 |
| Matched papers | 13,606 | 13,598 | 13,598 | 13,598 |
| Official byline positions | 65,507 | 65,507 | 65,507 | 65,507 |
| Matched positions | 65,469 | 65,445 | 65,445 | 65,445 |
| Authored positions | 50,437 | 50,414 | 50,887 | 50,887 |
| Authorship coverage | 76.9948% | 76.9597% | 77.6818% | 77.6818% |
| Authorship coverage among matched | 77.0395% | 77.0326% | 77.7554% | 77.7554% |
| Distinct researchers with authored positions | 32,189 | 32,185 | 32,402 | 32,402 |
| Positions missing provider author ID | 6,323 | 6,347 | 5,874 | 5,874 |
| Affiliated positions | 48,259 | 48,236 | 48,262 | 48,275 |
| Affiliation coverage | 73.6700% | 73.6349% | 73.6746% | 73.6944% |
| Affiliation coverage among matched | 73.7127% | 73.7046% | 73.7444% | 73.7642% |
| Affiliation coverage among authored | 95.6817% | 95.6798% | 94.8415% | 94.8671% |
| Affiliation triples | 56,273 | 56,243 | 56,272 | 56,280 |
| Known-sector organizations | 1,622 | 1,622 | 1,639 | 1,627 |
| Unknown-sector organizations | 425 | 425 | 408 | 420 |
| Academia | 1,261 | 1,261 | 1,261 | 1,261 |
| Industry | 270 | 270 | 270 | 270 |
| Government | 55 | 55 | 61 | 56 |
| Nonprofit | 36 | 36 | 47 | 40 |
| Projected triples with known sector | 51,471 | 51,442 | 51,675 | 51,584 |
| Known sector on fixed 56,273 v4 affiliation observations | 51,471 | 51,471 | 51,678 | 51,575 |
| Both sectors known on fixed 13,031 v4 collaboration edges | 9,977 | 9,977 | 10,111 | 10,037 |

The corrected candidate has 44 new triples. Of these, 16 also appear in Phase 2 final. The remaining 28 include three Augsburg replacements, 20 triples for recovered authorships, and five other independently supported triples. Thirteen old proposal triples and seven frozen triples are absent from the corrected projection. Compared with Phase 2 final, the corrected projection gains eight net triples and 13 affiliated positions. Compared with Phase 1, it gains 37 triples and 39 affiliated positions.

### Venue and year

Each count series is ordered v4, Phase 1, Phase 2 final, corrected. The CSV gives exact rates and the matched-position denominators. IJCAI 2024 reaches 2,390 of 3,880 authored positions (61.5979%) from 1,917 (49.4072%).

| Stratum | Papers | Positions | Authored positions | Affiliated positions | Affiliation triples |
| --- | ---: | ---: | ---: | ---: | ---: |
| AAAI 2021 | 1,654 | 7,110 | 5,938 / 5,936 / 5,936 / 5,936 | 5,689 / 5,687 / 5,687 / 5,687 | 6,447 / 6,445 / 6,445 / 6,445 |
| AAAI 2022 | 1,319 | 5,767 | 4,746 / 4,743 / 4,743 / 4,743 | 4,576 / 4,573 / 4,577 / 4,577 | 5,421 / 5,418 / 5,422 / 5,418 |
| AAAI 2023 | 1,578 | 7,571 | 5,982 / 5,979 / 5,979 / 5,979 | 5,725 / 5,722 / 5,722 / 5,722 | 6,470 / 6,466 / 6,466 / 6,466 |
| AAAI 2024 | 2,331 | 11,553 | 9,199 / 9,199 / 9,199 / 9,199 | 8,788 / 8,788 / 8,789 / 8,790 | 10,282 / 10,282 / 10,283 / 10,284 |
| AAAI 2025 | 3,028 | 15,976 | 11,958 / 11,958 / 11,958 / 11,958 | 11,335 / 11,335 / 11,343 / 11,343 | 13,119 / 13,119 / 13,127 / 13,126 |
| IJCAI 2021 | 586 | 2,532 | 2,042 / 2,041 / 2,041 / 2,041 | 1,999 / 1,998 / 1,998 / 1,998 | 2,439 / 2,437 / 2,437 / 2,437 |
| IJCAI 2022 | 678 | 3,018 | 2,456 / 2,448 / 2,448 / 2,448 | 2,346 / 2,338 / 2,347 / 2,340 | 2,899 / 2,887 / 2,896 / 2,889 |
| IJCAI 2023 | 639 | 2,904 | 2,331 / 2,331 / 2,331 / 2,331 | 2,245 / 2,245 / 2,245 / 2,245 | 2,770 / 2,770 / 2,770 / 2,770 |
| IJCAI 2024 | 790 | 3,880 | 1,917 / 1,917 / 2,390 / 2,390 | 1,841 / 1,841 / 1,841 / 1,857 | 2,182 / 2,182 / 2,182 / 2,202 |
| IJCAI 2025 | 1,014 | 5,196 | 3,868 / 3,862 / 3,862 / 3,862 | 3,715 / 3,709 / 3,713 / 3,716 | 4,244 / 4,237 / 4,244 / 4,243 |

[Full coverage CSV](../../data/processed/data-quality-phase2-corrective-v1/venue-year-coverage.csv) · [Machine-readable summary](../../data/processed/data-quality-phase2-corrective-v1/quality-summary.json)

### Source snapshots and validation

The new cache holds 104 request descriptors across ten bounded batches.
Seventy-seven returned usable responses. Twenty-one returned HTTP errors,
five had URL transport failures, and one HTTP 200 response exceeded the
8 MB body cap. The processor inspected 15 publisher PDFs using only first-page
metadata. Raw responses stay in ignored local caches. Download plans and
receipts track public URLs, retrieval timestamps, raw object hashes, locators,
and blocked routes. The Augsburg OPUS record, the authoritative registry
records and the official legal disclosures remain distinct evidence sources.

```bash
UV_OFFLINE=1 uv run --locked python -m scientific_network.quality.phase2_corrective --output data/processed/data-quality-phase2-corrective-v1
PYTHONHASHSEED=17 UV_OFFLINE=1 uv run --locked python -m scientific_network.quality.phase2_corrective --output data/processed/data-quality-phase2-corrective-v1-replay
diff -qr data/processed/data-quality-phase2-corrective-v1 data/processed/data-quality-phase2-corrective-v1-replay
UV_OFFLINE=1 uv run --locked pytest -q tests/test_data_quality_phase1.py tests/test_data_quality_phase2.py tests/test_data_quality_phase2_corrective.py tests/test_release_acquisition.py
UV_OFFLINE=1 uv run --locked pytest -q -rs -k 'not live_neo4j_tools_integration'
git diff --check
```

Both generations produced 15 byte-identical files. The input receipt binds
3,180 files and the execution environment. An independent implementation
reconciled the four scenarios, all ten strata, 65,507 positions, observation
IDs, and 14 output hashes. The focused suite passed 76 tests. The full offline
suite passed 1,052 with one empty-parameter skip, one live Neo4j test deselected
and one existing centrality warning. The preservation receipt records the three
intentionally updated documentation files and byte preservation of the
remaining inventoried files. [Replay receipt](reproducibility-receipt.json) · [Independent reconciliation](independent-reconciliation.json) · [Preservation receipt](preservation-receipt.json)

The corrected manifest is ready as input for a separately authorized Phase 3
offline builder run. Apply the inherited eligibility before work-dependent
changes, apply frozen observation actions by ID and original triple, and
recompute dependent edges from eligible evidence. The candidate carries the
unchanged enrichment layer and requests no entity type changes. Production
graphs and services were untouched. [Candidate manifest](../../data/processed/data-quality-phase2-corrective-v1/candidate-change-manifest.json)
