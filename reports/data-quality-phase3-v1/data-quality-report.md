# Phase 3 offline graph candidates

## A. Workstream status

Phase 3 materializes the D053 corrected candidate against the immutable
official corpus. The resulting base is `release-phase3-candidate-558997c42d8162bd9d87c503`. Its
enriched counterpart is `enriched-eb4276f1526b`. Both are local offline
artifacts for independent review. The acceptance checks measure provenance
and structural consistency. Semantic correctness is `not_measured`.

| Workstream | Status | Implementation and artifacts |
| --- | --- | --- |
| Manifest inheritance and source pins | Verified | The successor checks the Phase 1, Phase 2 final and Phase 2.1 manifests and their byte-matched replays before generation. |
| Projected coverage | Rebuilt | `scientific_network.quality.phase3` emits the position ledger, all ten strata and corpus metrics. |
| Base graph | Materialized and validated | `scientific_network.quality.phase3_base` filters evidence by dependency, revalidates supplementary identities, applies exact observation actions and invokes the existing base materializer and validator. |
| Enrichment | Migrated and validated | `scientific_network.quality.phase3_enriched` checks complete text hashes, offsets and source lineage, filters eligible support and validates the exact new base layer. |
| Independent reconciliation | Passed | `scientific_network.quality.phase3_verify` constructs the expected derived relations and checks both directions of every inventory and support set. |

The accepted Phase 2.1 run matched 3,180 input hashes, 43 transitive
module hashes, 14 output hashes and 15 replay files. Phase 2 final matched
3,381 inputs, 42 modules, 23 outputs and 24 replay files. Phase 1 matched 789
inputs, six outputs and all seven replay files. Its historical `phase1.py`
pin corresponds to the initial run. The logged provenance-v3 successor
pins the current code and reproduces the six substantive output hashes.
The two inherited manifest hashes, all eligibility records and all 473
authorship proposals agree. The original works, raw responses and
previous-stage outputs serve as immutable inputs throughout.
[Decision D054](../../docs/decisions.md#d054--offline-phase-3-materialization-2026-12-10)

## B. Conserved position metrics

The frozen column is reconstructed from the v4 graph. Phase 1, Phase 2 final
and Phase 2.1 are projections. The last column independently matches the
validated candidate's actual authored-position and affiliation-triple sets to
the corrected ledger. Provider and source-availability metrics describe the
reconciled input rows in that column.

| Metric | Frozen v4 | Phase 1 | Phase 2 final | Phase 2.1 corrected | Materialized candidate |
| --- | ---: | ---: | ---: | ---: | ---: |
| Official papers | 13,617 | 13,617 | 13,617 | 13,617 | 13,617 |
| Eligible work matches | 13,606 | 13,598 | 13,598 | 13,598 | 13,598 |
| Review work matches | 11 | 19 | 19 | 19 | 19 |
| Official positions | 65,507 | 65,507 | 65,507 | 65,507 | 65,507 |
| Matched-work positions | 65,469 | 65,445 | 65,445 | 65,445 | 65,445 |
| Resolved positions | 50,437 | 50,414 | 50,887 | 50,887 | 50,887 |
| Ambiguous positions | 8,727 | 8,726 | 8,726 | 8,726 | 8,726 |
| Unresolved positions | 6,343 | 6,367 | 5,894 | 5,894 | 5,894 |
| Positions without resolved author | 15,070 | 15,093 | 14,620 | 14,620 | 14,620 |
| Positions without accepted provider ID | 6,323 | 6,347 | 5,874 | 5,874 | 5,874 |
| Positions with original-source institutions | 63,287 | 63,263 | 63,263 | 63,263 | 63,263 |
| Original-source institutions, without graph triple | 15,028 | 15,027 | 15,001 | 14,988 | 14,988 |
| Positions with supplementary institution leads | 0 | 0 | 463 | 463 | 463 |
| Affiliated positions | 48,259 | 48,236 | 48,262 | 48,275 | 48,275 |
| Affiliation triples | 56,273 | 56,243 | 56,272 | 56,280 | 56,280 |
| Distinct authored researchers | 32,189 | 32,185 | 32,402 | 32,402 | 32,402 |
| Authorship / official positions | 76.9948% | 76.9597% | 77.6818% | 77.6818% | 77.6818% |
| Authorship / matched positions | 77.0395% | 77.0326% | 77.7554% | 77.7554% | 77.7554% |
| Affiliation / official positions | 73.6700% | 73.6349% | 73.6746% | 73.6944% | 73.6944% |
| Affiliation / matched positions | 73.7127% | 73.7046% | 73.7444% | 73.7642% | 73.7642% |
| Affiliation / authored positions | 95.6817% | 95.6798% | 94.8415% | 94.8671% | 94.8671% |

The JSON carries exact integer numerators and denominators. A zero denominator
gives null. The status partition is 50,887 + 8,726 + 5,894 = 65,507. The
14,620 positions without accepted authorship equal ambiguous plus unresolved.
Source institution availability is determined on the eligible original work
snapshot. A separate supplementary field counts 463 institution lead sets
on the 473 recovered rows. These leads were already present as institution
availability in the original snapshot. Accepted affiliation requires a graph
observation, regardless of the number of provider institution IDs. Provider ID
counts include eligible original IDs plus accepted recoveries. Original IDs and
historical source ORCID fields are retained separately. A recovered position
does not imply a new ORCID.

Every venue/year row below is ordered frozen v4, Phase 1, Phase 2 final,
Phase 2.1. All additive metrics reconcile from the ten strata to corpus totals.
The candidate has the corrected counts in the last value of each series.
[Coverage CSV](venue-year-coverage.csv) · [Full metrics](quality-summary.json) · [Metric definitions](metric-definitions.md) · [Independent position census](position-conservation.json) · [Projected position ledger](../../data/processed/data-quality-phase3-v1/projected-position-ledger.jsonl)

| Venue/year | Official papers | Official positions | Authored positions | Ambiguous positions | Unresolved positions | Affiliated positions | Affiliation triples |
| --- | ---: | ---: | --- | --- | --- | --- | --- |
| AAAI 2021 | 1,654 | 7,110 | 5,938 / 5,936 / 5,936 / 5,936 | 907 / 906 / 906 / 906 | 265 / 268 / 268 / 268 | 5,689 / 5,687 / 5,687 / 5,687 | 6,447 / 6,445 / 6,445 / 6,445 |
| AAAI 2022 | 1,319 | 5,767 | 4,746 / 4,743 / 4,743 / 4,743 | 734 / 734 / 734 / 734 | 287 / 290 / 290 / 290 | 4,576 / 4,573 / 4,577 / 4,577 | 5,421 / 5,418 / 5,422 / 5,418 |
| AAAI 2023 | 1,578 | 7,571 | 5,982 / 5,979 / 5,979 / 5,979 | 1,141 / 1,141 / 1,141 / 1,141 | 448 / 451 / 451 / 451 | 5,725 / 5,722 / 5,722 / 5,722 | 6,470 / 6,466 / 6,466 / 6,466 |
| AAAI 2024 | 2,331 | 11,553 | 9,199 / 9,199 / 9,199 / 9,199 | 1,627 / 1,627 / 1,627 / 1,627 | 727 / 727 / 727 / 727 | 8,788 / 8,788 / 8,789 / 8,790 | 10,282 / 10,282 / 10,283 / 10,284 |
| AAAI 2025 | 3,028 | 15,976 | 11,958 / 11,958 / 11,958 / 11,958 | 2,091 / 2,091 / 2,091 / 2,091 | 1,927 / 1,927 / 1,927 / 1,927 | 11,335 / 11,335 / 11,343 / 11,343 | 13,119 / 13,119 / 13,127 / 13,126 |
| IJCAI 2021 | 586 | 2,532 | 2,042 / 2,041 / 2,041 / 2,041 | 345 / 345 / 345 / 345 | 145 / 146 / 146 / 146 | 1,999 / 1,998 / 1,998 / 1,998 | 2,439 / 2,437 / 2,437 / 2,437 |
| IJCAI 2022 | 678 | 3,018 | 2,456 / 2,448 / 2,448 / 2,448 | 400 / 400 / 400 / 400 | 162 / 170 / 170 / 170 | 2,346 / 2,338 / 2,347 / 2,340 | 2,899 / 2,887 / 2,896 / 2,889 |
| IJCAI 2023 | 639 | 2,904 | 2,331 / 2,331 / 2,331 / 2,331 | 415 / 415 / 415 / 415 | 158 / 158 / 158 / 158 | 2,245 / 2,245 / 2,245 / 2,245 | 2,770 / 2,770 / 2,770 / 2,770 |
| IJCAI 2024 | 790 | 3,880 | 1,917 / 1,917 / 2,390 / 2,390 | 295 / 295 / 295 / 295 | 1,668 / 1,668 / 1,195 / 1,195 | 1,841 / 1,841 / 1,841 / 1,857 | 2,182 / 2,182 / 2,182 / 2,202 |
| IJCAI 2025 | 1,014 | 5,196 | 3,868 / 3,862 / 3,862 / 3,862 | 772 / 772 / 772 / 772 | 556 / 562 / 562 / 562 | 3,715 / 3,709 / 3,713 / 3,716 | 4,244 / 4,237 / 4,244 / 4,243 |

IJCAI 2024 retains 790 papers and 3,880 official positions. Authorship increases
from 1,917 (49.4072%) to 2,390 (61.5979%) as 473 unresolved positions receive
verified provider IDs. The 1,490 remaining uncovered positions consist of
295 ambiguous and 1,195 unresolved. Affiliation coverage increases from
1,841 to 1,857 positions, including 20 triples across 16 recovered positions.
The change measures recovery within the same conference cohort.

## C. Graph content and provenance

| Layer | Graph version | Graph file SHA-256 | Nodes | Edges | Evidence |
| --- | --- | --- | ---: | ---: | ---: |
| Frozen base | `release-d3c788c3114a` | `6f665a946cec7473889a09e883a3ef88469de867cb1054d6a3b145239ea59c90` | 47,875 | 225,731 | 142,928 |
| Base candidate | `release-phase3-candidate-558997c42d8162bd9d87c503` | `6b7f402b6b9e70d170d71237e40b1860468966556436fba0fb5c9e825bcadd6b` | 48,088 | 227,030 | 144,153 |
| Frozen enriched | `enriched-cb371912e308` | `37ee8c59d8245d452e42575b7afbb13808b5f835d51c9ee838bd5581434633e3` | 50,144 | 242,048 | 159,355 |
| Enriched candidate | `enriched-eb4276f1526b` | `43d87f4b40afcc84e138807306e5cddd2607bdcd7e87a5b0f552fe084beef648` | 50,356 | 243,343 | 160,576 |

The enriched base-layer canonical SHA-256 is `71a4fcfb68cdd30cac75b63b9731e295dcf82bbac6e8432381c58bc447c1d2e5`.
`split_layers` reproduces the full candidate base, including its evidence and
affiliation observation order. Both validators returned zero errors. The
independent reconciliation matched 102,344 derived edges and their exact paper
and edge support sets, recomputed aggregation weights and verified uniqueness,
graph linkage and evidence reference closure. The summaries include all
node labels, edge predicates and evidence classes, including record additions,
removals and changed aggregates. [Base summary](base-summary.json) ·
[Enriched summary](enriched-summary.json) · [Independent support reconciliation](independent-graph-reconciliation.json)


### Work quarantine and base observations

All 19 official paper nodes and their proceedings-based `PUBLISHED_IN` edges
survive. The quarantine ledger records the original primary and alternate
work IDs, raw hashes, original and candidate source locators, evidence IDs and
actions. All 27 incident citations depend on an ineligible endpoint mapping.
The builder resolved the original reference IDs against the original primary
and alternate map, checked the source edge evidence and withheld all 27.
Eleven topic edges have exact official-title spans. Two abstract-based topic
edges, on IJCAI 2021:43 and IJCAI 2025:446, were withheld. The original raw
abstracts of AAAI 2023:26269 and AAAI 2025:32251 fed the historical enrichment
text despite prior work review. Only the former supplied a frozen accepted
extraction affected by the quarantine.

Of the 50,437 frozen authorships, 50,414 remain and 23 depended on ineligible
work. Each of the 473 recoveries was rebound to the exact raw supplementary
response, validated against work ID, DOI, year, full ordered byline and the
original missing ID. There are 247 accepted links to existing researchers and
226 positions across 217 new IDs. Four frozen researcher nodes lose all
accepted positions. The new nodes carry official display names and certified
provider IDs. The recovery assigns no new ORCID and leaves existing profiles
with independently supported fields. York University remains an isolated
organization with an independent ROR-to-Wikidata match.

The frozen affiliation total reconciles as 56,273 − 30 − 7 + 44 = 56,280.
All seven exact removals were bound by ID and original triple. Four remove
VRAIN-to-IIIA-CSIC bindings and three remove German Augsburg-to-US-Augsburg
bindings. The seven correct counterparts survive. Seven retain and 20 review
actions changed no observation. The 44 additions include 16 previously vetted
original Phase 2 triples and 28 other verified additions. The ten withheld
and three superseded Phase 2 bindings are absent. The 44 additions cover 24
triples on retained authorships and 20 on newly recovered authorships. Each
observation carries separate observed records for publisher author-position
attribution and institutional identity with hashes and locators. Source
work IDs remain input leads for those additions. The 157 pruned observed
records include eight rejected-work records and 149 other no-longer-referenced
records. Evidence attached to eligible frozen observations remains intact.

Five sector patches carry previous value, direct-source evidence IDs and
temporal scope. Hasso Plattner Institute, Amii, Memorial Sloan Kettering Cancer
Center and Santa Fe Institute become nonprofit. NIDA becomes government.
NIWA remains unknown under its historical organization ID. Of the original
2,047 organizations, 1,627 have a known sector and 420 remain unknown
(20.52%). These are current or applicable snapshot properties. Paper-year
classification requires separate temporal evidence.
[All 19 official papers](paper-quarantine-summary.csv) ·
[Base quarantine decisions](../../data/processed/release-graph-v5-candidate-phase3-v1/quarantine-decisions.jsonl) ·
[Corrective observation and sector sources](../../data/processed/data-quality-phase2-corrective-v1/candidate-change-manifest.json)

### Enrichment dependency decisions

| Official paper | Original extraction | Span | Candidate action |
| --- | --- | ---: | --- |
| AAAI 2021:16665 | `USES_METHOD`, polynomial-time algorithm | 1001–1026 | Withheld, ineligible abstract. Method retained with eligible support. |
| AAAI 2021:17091 | `USES_METHOD`, Policy Gradient | 30–45 | Retained, exact official title and proceedings hash. |
| AAAI 2023:26269 | `USES_DATASET`, The Cancer Genome Atlas (TCGA) | 1577–1607 | Withheld, abstract from a work already in author-count review. |
| IJCAI 2021:390 | `USES_METHOD`, Contrastive Losses | 0–18 | Retained, exact official title and proceedings hash. |

The extraction checks validated all 15,471 historical extracted records
against complete text hashes and character offsets. Of the 15,235 records
with a selected surface, 311 used the existing in-text acronym expansion
rule. The remaining selected surfaces matched literally. TCGA went from
three to two eligible papers, below the unchanged entity threshold. Removing
the node also removed its paper edges from AAAI 2023:25315 and IJCAI 2025:869.
The affected method's paper count and mention surfaces were recomputed with
the frozen merge lookup. The builders checked the eligible support intersection
for every `APPLIED_TO`, `EVALUATED_ON` and `RELATED_TO` edge. The actual
candidate preserves the inventory of all three. Wikidata organization
relationships and independent Wikipedia evidence survive with the existing
types and rules. [Enrichment quarantine decisions](../../data/processed/enriched-graph-phase3-v1-candidate/quarantine-decisions.jsonl)

## D. Network comparison

The existing release `analyze` pipeline was run over both base files using
`configs/analysis-release-v1.yaml` and `configs/quality-release-v1.yaml`.
The same run also rebuilt the production Explorer's derived release
extension using its frozen years and support rules. The final-exam projections
use `configs/analysis-final-exam-v3.yaml`, whose common stages are those used
by the Navigator's v2 package, plus the D050 core stage. The analysis input
binding explicitly records the graph hash for each run. The standalone release
analysis, production Explorer extension and coursework analysis each have
different projection roles.

| Projection | Vertices (v4 / candidate) | Edges | Isolates | Components | Largest component |
| --- | ---: | ---: | ---: | ---: | ---: |
| Co-authorship | 32,189 / 32,402 | 80,482 / 81,302 | 414 / 399 | 2,936 / 2,923 | 20,776 / 20,980 |
| Organization collaboration | 2,047 / 2,047 | 13,031 / 13,014 | 90 / 92 | 102 / 104 | 1,932 / 1,930 |
| Core citations | 13,617 / 13,617 | 7,308 / 7,281 | 7,302 / 7,317 | 8,093 / 8,106 | 3,899 / 3,889 |
| Paper topics | 13,637 / 13,637 | 14,222 / 14,220 | 2,046 / 2,048 | 2,047 / 2,049 | 11,591 / 11,589 |
| Organization topics | 2,067 / 2,067 | 2,332 / 2,333 | 1,439 / 1,439 | 1,440 / 1,440 | 628 / 628 |

N1 and N2 use canonical unordered pairs and fractional strength.
Each official paper contributes `1/(official_byline_count−1)` to each
accepted author pair. For N2, each paper contributes `1/q` to each of its
`q` eligible organization pairs, supported by distinct researchers. The
citation projection is directed from citing paper to cited paper, with unit
weight and weak components in the displayed table. A directed citation
isolate has zero in-degree and out-degree. Density uses `2m/[n(n−1)]`
for undirected networks and `m/[n(n−1)]` for the directed network.
The original release method computes seeded approximate betweenness with
256 sampled vertices and inverse strength as distance, with seed 20261101.
The stricter filter uses at least two distinct support papers. Exact
cohort citation distributions include papers with zero in-degree and use
the fixed official per-cohort denominator. IJCAI 2024's network changes
follow recovered byline and affiliation coverage. Its corpus size is fixed.
[Release and Explorer comparison](release-analysis-summary.json)

### Final-exam network structure, ranking and cores

N4 is the full enriched graph projected as one undirected simple graph. Exact paths and clustering use each appropriate projection’s largest connected component. Average local clustering assigns zero to vertices of degree below two.

| Network | Density frozen / candidate | LCC average local clustering | LCC mean unweighted path | Largest weak component |
| --- | ---: | ---: | ---: | ---: |
| N1 | 0.000155356 / 0.000154882 | 0.810236 / 0.809932 | 8.807058 / 8.786894 | 20,776 / 20,980 |
| N2 | 0.006222777 / 0.006214659 | 0.498385 / 0.497822 | 3.253163 / 3.253763 | 1,932 / 1,930 |
| N3 | 0.000039416 / 0.000039270 | not defined here | not run | 3,899 / 3,889 |
| N4 | 0.000192308 / 0.000191715 | 0.541919 / 0.544232 | 3.361071 / 3.365265 | 50,144 / 50,354 |

Degree distributions, exact path histograms, isolated vertices, component-size distributions, and in/out degree for directed citations are in the machine summary. Both runs computed exact Brandes betweenness on N1 and N2 under the existing inverse-strength distance rule. PageRank uses damping 0.85, fractional weights in N1/N2, directed unit edges in N3 and undirected unit edges in N4. Personalized restart is uniform over accepted subject papers. The software warns that eigenvector values concentrate in disconnected networks. The comparison reports them as diagnostics with the existing applicability rules.

| Network | Common IDs | Frozen-only / candidate-only | PageRank top-20 overlap | Common-set Spearman |
| --- | ---: | ---: | ---: | ---: |
| N1 | 32,185 | 4 / 217 | 20 | 0.993980 |
| N2 | 2,047 | 0 / 0 | 20 | 0.999372 |
| N3 | 13,617 | 0 / 0 | 19 | 0.997963 |
| N4 | 50,139 | 5 / 217 | 20 | 0.993903 |

Rank correlations use average ranks for ties on the common ID set. The top 20 comparison also uses each graph’s full vertex set and reports entering and leaving IDs. Degree, strength, PageRank, betweenness and eigenvector rankings are recorded where applicable. Leiden uses resolutions 0.8, 1.0 and 1.2 with seeds 17, 42 and 101. The headline uses resolution 1.0 and seed 17. Cores use distinct neighbors with the strict support ≥2 variant, and rich-club baselines use the existing 20 seeded rewires.

| Network | Headline communities frozen / candidate | Innermost k | Innermost vertices | Strict innermost k |
| --- | ---: | ---: | ---: | ---: |
| N1 | 3,029 / 3,016 | 16 / 16 | 17 / 17 | 7 / 7 |
| N2 | 117 / 120 | 31 / 31 | 72 / 72 | 18 / 18 |

The N1 innermost core remains a 17-person clique supported in full by a single paper. The strict variant stays at k=7. Cumulative N1 collaboration through 2024 rises from 53,774 to 54,660 pairs. This spans both venues and all years to 2024. Within IJCAI 2024, 724 of 790 papers have zero in-corpus citations in both versions, and the cohort receives 79 accepted citations in both. Authorship recovery and citation quarantine affect different inputs.

The full coursework S1 null-model sweep and degree-tail fitting were omitted. The recorded historical small-world stage took 1,734.9 seconds for one graph. Exact observed-network path metrics are complete for the undirected projections and no substitute null model or small-world classification is reported. The stage comparisons use the same frozen thresholds and scope.

### Sector and country mixing

Each organization pair is counted once in the unweighted projection. Distinct pair-paper events count an organization pair once for each supporting paper. Fractional weight sums per-paper contributions, with each paper distributing one unit across its eligible organization pairs. The fixed scenario keeps frozen edges and weights and applies the candidate metadata patches.

| Scenario | Both sectors known / all edges | Both-known pair-paper events / all | Both-known fractional weight / total |
| --- | ---: | ---: | ---: |
| Frozen | 9,977 / 13,031 | 16,900 / 22,660 | 6,334.193101 / 7,704.000000 |
| Fixed | 10,037 / 13,031 | 17,004 / 22,660 | 6,361.714791 / 7,704.000000 |
| Candidate | 10,025 / 13,014 | 16,989 / 22,640 | 6,359.268470 / 7,701.000000 |

| Scenario | Both countries known / all edges | Cross-country / known-country edges | Cross-country / known fractional weight |
| --- | ---: | ---: | ---: |
| Frozen | 13,031 / 13,031 | 6,623 / 13,031 | 3,064.379710 / 7,704.000000 |
| Fixed | 13,031 / 13,031 | 6,623 / 13,031 | 3,064.379710 / 7,704.000000 |
| Candidate | 13,014 / 13,014 | 6,608 / 13,014 | 3,060.580143 / 7,701.000000 |

The machine summary includes every sector and country pair, the missing-endpoint shares, cumulative collaboration counts by year and topic/entity trend outputs. Raw citation counts are cohort-specific and unadjusted for exposure time. Trend group membership, annual subject shares and personalized results remain descriptive under the existing filters. Both graphs use the same official cohort denominators. TCGA is the sole loss from the trend subject inventory, from 371 to 370 dataset subjects, and previously had insufficient trend data.

[Final-exam comparison](final-exam-analysis-summary.json) · [Full candidate analysis](../runs/WORK-2026-12-10-001/final-exam-analysis-v4/candidate/) · [Full frozen analysis](../runs/WORK-2026-12-10-001/final-exam-analysis-v4/frozen/)

## E. Residual gaps and interpretation

The candidate keeps the AAAI and IJCAI 2021–2025 main-track roster. It has
8,726 ambiguous and 5,894 unresolved byline positions, and 420 organizations
with unknown sector. Remaining leads require position-specific evidence.
Examples include DAMO Academy/Alibaba, CUHK Shenzhen, Google DeepMind,
J.P. Morgan AI Research, Southeast University and NVIDIA. D053's broader
census flagged 3,807 potentially ambiguous groups with overlapping
diagnostic categories. Its 20 observation reviews stay review-only.
Twelve inconclusive organization-sector proposals stay unknown. The
63 cross-type conflicts and 16 shared cross-type QID groups continue to
require independent role evidence. The migration used frozen type roles
and made no new mappings. The eligible historical extraction texts of
AAAI 2023:25813, AAAI 2025:33127 and IJCAI 2021:249 use provider title
variants. These are documented separately from the two pre-existing
work-review abstract dependencies. [D053 diagnostics](../data-quality-phase2-corrective-v1/data-quality-report.md)

Citation changes describe within-corpus accepted links. Current
organization metadata cannot establish an author's nationality or a
paper-year sector. Topic and entity trends describe inferred or extracted
coverage. Counts, centrality and rankings cannot establish correctness.
No semantic precision, recall or F1 was measured. Historical audit receipts
retain their original graph binding.

## F. Reproduction and validation

Run from the repository root with the locked offline environment. Use new
versioned output directories. The first generation used the process-default
hash seed. The second used `PYTHONHASHSEED=17`. Repeat the four build commands
with a consistent new suffix on all three output paths.

```bash
export UV_OFFLINE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
quality=data/processed/data-quality-phase3-v1
base=data/processed/release-graph-v5-candidate-phase3-v1
enriched=data/processed/enriched-graph-phase3-v1-candidate
run=reports/runs/WORK-2026-12-10-001

uv run --locked python -m scientific_network.quality.phase3 \
  --output "$quality"
uv run --locked python -m scientific_network.quality.phase3_base \
  --quality "$quality" --output "$base"
uv run --locked python -m scientific_network.quality.phase3_enriched \
  --base "$base" --output "$enriched"
uv run --locked python -m scientific_network.quality.phase3_verify \
  --base "$base" --enriched "$enriched" \
  --output "$quality/independent-graph-reconciliation.json"

mkdir "$run/analysis-v1"
for scenario in frozen candidate; do
  if [ "$scenario" = frozen ]; then
    graph=data/processed/release-graph-v4/graph.json
  else
    graph="$base/graph.json"
  fi
  uv run --locked research-network analyze --input "$graph" \
    --config configs/analysis-release-v1.yaml --quality-config configs/quality-release-v1.yaml \
    --output "$run/analysis-v1/$scenario-release.json"
  uv run --locked python -m scientific_network.analysis.explorer_derived \
    --graph "$graph" --config configs/explorer-analysis-release-v1.yaml \
    --output "$run/analysis-v1/$scenario-explorer.json"
done
PYTHONHASHSEED=17 uv run --locked python -m scientific_network.quality.phase3_analysis \
  --base "$base" --enriched "$enriched" --output "$run/final-exam-analysis-v4"

uv run --locked pytest -q -rs tests/test_data_quality_phase3.py
uv run --locked pytest -q -rs -k 'not live_neo4j_tools_integration'
git diff --check
```

The graph generation checks input files again at completion. Per-workstream
input manifests bind artifact inputs, transitive repository modules,
configuration hashes, `uv.lock`, installed versions and Python runtime.
Output manifests pin graph bytes, ledgers, metrics and validation records.
[Projection manifest](../../data/processed/data-quality-phase3-v1/input-manifest.json) ·
[Base manifest](../../data/processed/release-graph-v5-candidate-phase3-v1/input-manifest.json) ·
[Enrichment manifest](../../data/processed/enriched-graph-phase3-v1-candidate/input-manifest.json) ·
[Release and Explorer provenance](release-analysis-provenance.json) ·
[Final-exam analysis manifest](../runs/WORK-2026-12-10-001/final-exam-analysis-v4/input-manifest.json)

The data build completed twice. Recursive comparisons passed for all 13
files across the projection, base and enrichment directories, including
both graph files and the independent reconciliation receipt. The graph files
have the SHA-256 values in section C.

| Check | Outcome |
| --- | --- |
| Focused Phase 3 pytest | Exit 0. 10 passed, including the full local candidate artifact regression. |
| Full offline pytest | Exit 0. 1,062 passed, one skipped, one deselected and one warning in 17.86 s. |
| Matrix of projected metrics | All four scenarios and ten strata reconciled. All 65,507 position keys were unique. |
| Base and enrichment validators | Zero errors in both original and replay generations. |
| Independent support validation | Exact two-way agreement on derived relations, support sets and weights. Exact base equivalence in the enriched graph. |

The skip was the empty CLI stage parameter set in `tests/test_cli.py`.
The live Neo4j test was deselected. The one suite warning is the existing
igraph directed-acyclic eigenvector diagnostic in
`test_eigenvector_computed_on_undirected_and_not_fatal_on_dag`.
Separate final-exam runs also logged the existing disconnected-graph
eigenvector warning. [Focused test log](../runs/WORK-2026-12-10-001/pytest-phase3.log) ·
[Offline suite log](../runs/WORK-2026-12-10-001/pytest-offline.log) ·
[Analysis log](../runs/WORK-2026-12-10-001/final-exam-analysis-v4.log)

The candidate release analysis reproduced exactly after excluding `run_at`.
The Explorer replay was byte-identical. The final-exam candidate replay
checked 43 substantive files, including 29 byte-identical files and eight
identical CSV payloads after decompression. The remaining files agree after
normalizing the run timing fields and the input path label. The replay
comparison allowed absolute tolerance `1e-12` and relative tolerance
`1e-10` for numeric results. No substantive difference used that tolerance.
The two final-exam runs use Python's shared RNG seeded at 20261125,
declared stage seeds, `PYTHONHASHSEED=17` and one BLAS/OMP thread. The
reference audit resolved 50,381 distinct graph IDs in the candidate outputs
and found zero unresolved references.
[Replay receipt](replay-receipt.json) ·
[Replay commands](../runs/WORK-2026-12-10-001/replay-commands.sh) ·
[Analysis reference check](analysis-reference-validation.json)

The preservation check covers the pre-existing tracked and untracked files
and historical raw, interim, processed and report artifacts. Repository
documentation changes are limited to the new D054 decision, the Phase 3
status and work-log index updates and a new work entry. The earlier reports,
raw caches, frozen graphs, release inputs and production configuration
remain at their recorded hashes. One active execution event log grew during
the run. Its full pre-run byte prefix matches the original SHA-256.
`git diff --check` passed.
[Preservation receipt](preservation-receipt.json)

## G. Handoff

**Ready for independent review of the offline candidate.** Review the changed
position and affiliation evidence, the quarantine ledgers, the fixed-edge
sector comparison and the replay receipts against the separately versioned
graphs. The candidate has no production certification. The branch and
HEAD stayed at their starting values. Graph import, deployment, RAG
reindexing, commits and pushes were outside this run.

A later release requires a separate authorization and decision, independent
review, an isolated Neo4j import and query verification, rebuilding retrieval
indexes and graph-bound analysis packages, and production acceptance smoke
checks before routing any application to the new graph.
