# Decision register

## Index

**Current phase:** [D042 — Final exam phase: research-trend application on an enriched graph](#d042--final-exam-phase-research-trend-application-on-an-enriched-graph-2026-11-23).

**Governing the frozen v4 release:** [D040 — Release reset for the 11 November submission](#d040--release-reset-for-the-11-november-submission-2026-11-08); [D040 amendment — Explorer presentation redesign](#d040-amendment--explorer-presentation-redesign-2026-11-11); [D040 amendment — Interactive labels and analytical hierarchy](#d040-amendment--interactive-labels-and-analytical-hierarchy-2026-11-11); [D040 amendment — V5 quality audit and isolated identity development](#d040-amendment--v5-quality-audit-and-isolated-identity-development-2026-11-11); [D041 — Human-review evidence distinction and flagged diagnostic supplement](#d041--human-review-evidence-distinction-and-flagged-diagnostic-supplement-2026-11-11).

**Historical** (pilot, five-year collection and pregraph holds; superseded for the release by D040): [D015](#d015--authorized-additive-expanded-collection-2026-11-03), [D016](#d016--standalone-read-only-visual-report-2026-11-03), [D017](#d017--input-bound-development-source-review-2026-11-04), [D018](#d018--five-year-core-scope-planning-only-2026-11-04), [D019](#d019--existing-site-for-plan-and-evolving-report-2026-11-04), [D020](#d020--native-report-integration-in-the-existing-site-2026-11-04), [D021](#d021--deadline-driven-execution-readiness-planning-only-2026-11-06), [D022](#d022--authorized-five-year-staged-collection-2026-11-06), [D023](#d023--corrected-roster-contracts-and-prospective-five-year-diagnostics-2026-11-06), [D024](#d024--frozen-development-pdf-headers-and-source-candidates-2026-11-06), [D025](#d025--reviewed-source-overlays-and-public-identifier-corroboration-2026-11-06), [D026](#d026--pregraph-evidence-closure-without-graph-construction-2026-11-06), [D027](#d027--bounded-official-ojs-source-recovery-with-frozen-leakage-guards-2026-11-06), [D028](#d028--complete-pregraph-prerequisite-plan-documentation-only-2026-11-06), [D029](#d029--icaps-2025-roster-correction-and-enrichment-no-go-2026-11-07), [D030](#d030--official-route-closure-and-coling-joint-edition-mapping-2026-11-07), [D031](#d031--aamas-official-roster-closure-and-2023-reconciliation-hold-2026-11-07), [D032](#d032--miccai-roster-closure-and-unresolved-edition-counts-2026-11-07), [D033](#d033--miccai-2024-full-proceedings-reconciliation-2026-11-07), [D034](#d034--miccai-2022-official-route-follow-up-2026-11-07), [D035](#d035--acm-multimedia-2024-official-source-hold-2026-11-07), [D036](#d036--icdm-2021-official-source-hold-2026-11-07), [D037](#d037--icdm-2025-accepted-list-audit-2026-11-08), [D038](#d038--acm-multimedia-2024-browser-source-follow-up-2026-11-08), [D039](#d039--cikm-2025-browser-source-audit-2026-11-08).

The summary table below covers D001–D014 and later one-line entries; full records follow it.

| ID | Date | Decision/status | Reason |
| --- | --- | --- | --- |
| D001 | 2026-11-02 | Retain original Sites corpus, five labels, ten predicates and stronger size targets | Scaffold follows the existing plan |
| D002 | 2026-11-02 | Use `src/scientific_network/<stage>/` Python package layout | Keeps planned stage boundaries with installable/importable code |
| D003 | 2026-11-02 | Pin Python 3.12, package lock and explicit Neo4j/GROBID tags | Reproducible starting environment; service runtime still needs host validation |
| D004 | 2026-11-02 | Leave real pipeline stages explicitly pending | A scaffold must not fabricate acquisitions, graphs or scores |
| D005 | 2026-11-02 | GDS/model revision, calibrated thresholds and code license pending pilot/owner selection | Compatibility, evidence and rights have not yet been established |
| D006 | 2026-11-02 | Lecturer interpretation of accuracy and heterogeneous/derived predicates pending | Course-specific acceptance must be recorded in week one |
| D007 | 2026-11-03 | Use a short current-status page and dated per-task Markdown work records; keep raw command output under ignored `reports/runs/<work-id>/` | Humans and future agents need a portable progress history, exact verification outcomes and a concrete handoff; see [logging workflow](work-log/README.md) |
| D008 | 2026-11-03 | Freeze official roster and deterministic title-leakage groups before acquisition; pilot excludes all test groups | Live reconciliation found 5,046 eligible main papers; normalized-title grouping prevents leakage without asserting work identity. Implementation: Codex; independent review pending |
| D009 | 2026-11-03 | Pilot accepts public-publication-corroborated ORCID identities and exact printed institution plus authorship-specific provider matches; withhold other claims | Stable IDs alone can contain provider errors. Conservative corroboration and PDF-nested triples trade recall for inspectability; this is a pilot policy, not a release-quality claim. Review pending |
| D010 | 2026-11-03 | Replace GROBID 0.8.1 with pinned `0.8.2-crf`; disable external header consolidation | Official Docker documentation and registry inspection showed the original image was 12.51 GB compressed versus 536.79 MB for the CRF image. `/api/isalive` succeeded; parser method/cache version changed. Corpus/schema unaffected |
| D011 | 2026-11-03 | Load only validated, versioned pilot artifacts transactionally; refuse foreign/different-version entity IDs | Prevents silently replacing a previous graph. Replay is supported; cross-version migration needs a separate reviewed procedure. GDS compatibility remains separate |
| D012 | 2026-11-03 | Clarify R7 denominator as full official byline size, while emitting pairs only for resolved people | Using only resolved authors inflates weight on incompletely resolved papers. This explicitly supersedes the earlier resolved-author denominator wording; raw support counts, predicates and release gates stay unchanged. Offline four-author case verifies the distinction. Review pending |
| D013 | 2026-11-03 | Use an uncalibrated literal-phrase topic baseline with explicit abstention for the first pilot | Keeps evidence inspectable without downloading a model or consulting held-out papers. Draft taxonomy, exclusions/context rules and substantive-label accuracy require development annotation before freezing. No semantic accuracy claim |

| D014 | 2026-11-03 | Expand the target from the NeurIPS/ICML examples to the explicit flagship AI/related venue registry, retaining 2023; planning only, collection paused | Explicit user correction authorizes a scope change. 34 series / 31 planned editions; ECCV, NAACL and COLING have no 2023 edition. Supersedes D001's venue boundary only; five labels, ten predicates and release gates remain. Preserve legacy configs/data/splits/reports; new adapters, cross-venue leakage controls, annotation budget and resource estimates precede a separately authorized run. See [scope policy](archive/scope/conference-scope.md). |
| D032 | 2026-11-07 | Add count-reconciled MICCAI 2021/2023/2025 rosters; hold 2022/2024 unresolved | Preserve source/index counts separately, retain D015 byline requirements, do not redistribute per-record metadata; no scope, threshold, split or enrichment change |
| D035 | 2026-11-07 | Keep ACM Multimedia 2024 unavailable pending complete roster and track/proceedings reconciliation | Official ID file has 1,149 unique numeric values while the research-track statistics report 1,150 acceptances; do not infer the missing record or track boundary. No roster, split, enrichment or graph change |
| D036 | 2026-11-07 | Keep ICDM 2021 unresolved pending proceedings reconciliation and reuse authorization | The official list has 197 IDs and the schedule's 42 additional IDs are in separately named workshop/PhD Panel events; IEEE Xplore returned HTTP 418 and source ownership/reuse terms remain unclear. No roster or frozen assignment change |
| D037 | 2026-11-08 | Keep ICDM 2025 unresolved pending final proceedings reconciliation and reuse status | The hash-bound accepted list has 105 Regular and 70 Short entries, but the CFP's no-short-track language, incomplete program join, unavailable publisher index and unclear metadata reuse status leave final main-proceedings membership unresolved. No roster or frozen assignment change |
| D038 | 2026-11-08 | Keep ACM Multimedia 2024 unavailable after browser-source follow-up | The official call clarifies length-neutral regular-paper review and says BNI acceptances appear in main proceedings, but the 1,149/1,150 count conflict, incomplete program join and unknown metadata reuse terms still prevent roster closure. No roster or frozen assignment change |
| D040 | 2026-11-08 | Release reset for the 11 Nov submission: AAAI + IJCAI 2021–2025 graph from roster v10 with DOI-matched OpenAlex evidence, embedding topics and a feasible frozen audit; source closure stops | P01 cannot close by the deadline, the D009 pilot rules yield too little to form a network, and no release graph or report exists. See [D040](#d040--release-reset-for-the-11-november-submission-2026-11-08) and the [release plan](release-plan.md) |

Add the rationale, evidence, scope impact and reviewer to subsequent material
decisions. Preserve original requirements and old frozen audit results.

## D015 — Authorized additive expanded collection (2026-11-03)

The user explicitly requested implementation and collection, superseding D014's
collection pause. Preserve all legacy configs, 5,046 eligible roster records,
120 test / 60 development assignments and 100 diagnostic papers. New executable
`configs/corpus-extended-v2.yaml` is separate from the historical planning registry.
Every one of the 34 series gets an edition ledger status; inaccessible, unverified
and no-edition cases do not masquerade as collected. Public official proceedings
remain track authority; do not bypass access restrictions.

Freeze supplemental samples before detail/API/PDF enrichment: 60 test / 30 dev
groups for editions with at least 100 independent eligible groups; otherwise
reserve floor(20%) test (minimum 1) and max(10, floor(10%)) development. Add ten
diagnostic papers from development per available new edition. This is a staging
and annotation allocation, not a changed release gate or completed audit. Reserve
all title-matched versions of old test papers; quarantine other cross-venue/version
collisions from acquisition rather than treating normalized titles as work identity.
Old exposed pool/development IDs never become new independent test examples.

Use a separate Neo4j Community service/volume on localhost:7475/7688 for the
expanded graph. Retain the original database; no destructive migration. Keep
conservative ORCID and printed authorship-specific affiliation acceptance, draft
topics and all release thresholds. Large rosters alone cannot establish accuracy.
Implementation/review: Codex; independent human review remains pending.

D015 implementation details: COLT retains Original Papers, excluding front matter
and the Open Problems section; AAMAS retains regular research sessions, excluding
Blue Sky, Innovative Applications, poster extended abstracts, demonstrations and
doctoral material. These are conservative explicit track maps; exclusions remain
visible for review. MICCAI's accepted-title roster has no bylines: freeze title
groups first, then require an authoritative detail byline before work matching or
accepting a core paper. Failure is explicit, not inferred authorship. CoRL repeats
two identical official records under presentation headings; collapse only identical
rows, reject any conflicting title/byline/track. RSS XIX→2023 is corroborated by
the publisher's master volume page, whose hash and required text are pinned.

D015 provenance/version safeguards: R3 points to the official roster; topic spans
point to the actual detail/title/abstract source, with a separate evidence ID and
versioned classifier method. A shared matched provider work across two official
records blocks both from core graph admission pending version review; it does not
silently merge publications or inflate paper/citation counts.

## D016 — Standalone read-only visual report (2026-11-03)

The user requested HTML visualization of the existing output. Provide an offline,
self-contained report generated from a versioned graph, matching recorded metrics
and hashed quality/scope configs. No collection, database writes or semantic
threshold changes are needed. Preserve all input artifacts and refuse existing
output paths. Separate global snapshot statistics from filtered graph counts;
conference filters follow supporting papers and exact affiliation triples. Keep
social weights as stored and disclose that filtering does not recompute them.
Use seeded NetworkX/NumPy coordinates only for display, preserving typed isolates
in social views. NumPy is explicit in the locked core dependencies.

Embed public entity metadata, evidence references and short topic phrases; omit
full abstracts and arbitrary node properties. Embed licensed fonts and include
SIL OFL text. Distinguish freshly checked structure/hashes from historical source
and database checks; the report does not measure accuracy or replace the final
course report. Implementation/review: Codex; independent semantic audit pending.
See [report documentation](archive/workflows/visual-report.md) and
[task 007](work-log/2026-11-03-007-html-report.md).

## D017 — Input-bound development source review (2026-11-04)

Use the ACL article's unique visible publication byline when it agrees in full
order with the frozen roster; retain citation-export name differences as separate
evidence. Preserve Unicode letter tokens during name comparison. This fixes
erased Chinese-script names without creating transliteration aliases or permitting
name-only identity merges. Keep complete ordered OpenAlex matching and public
ORCID publication corroboration unchanged. Resumable acquisition may reuse only
successful records bound to the same frozen manifest, membership and roster.

PDF inspection can still contradict an HTML byline. The reviewed diagnostic set
has three retained papers and two withheld core records: EACL 2023 main 280 has
a different printed author order; the MLSys record has nine PDF authors versus
eight in HTML. Preserve these conflicts and all original files. A source-parser
recovery is not automatic core admission or researcher identity acceptance.

Allow explicitly reviewed printed author–paper–organization observations only
after identity acceptance, with exact institution agreement on that author's
matched provider authorship. Bind decisions to the full input, individual record
and cached PDF hashes; require byline position, printed locator and decision ID.
Merge support for an existing deterministic triple rather than duplicating it.
Do not expand aliases, assign other authors' institutions, or relax thresholds.
The five reviewed observations in this task corroborate existing triples: GROBID
repeated combined institution lists under several authors, but the provider
intersection had already retained their correct organizations. Triple totals
remain 38. The review ledger adds direct printed-source support.

The offline `review` utility preserves every original queue row and source hash;
its decisions are technical triage, with no graph overrides. Accepted-claim checks
test stored byline/ORCID/TEI consistency, not independent semantic correctness.
The input-bound source ledger separately records the agent's development review.
No held-out papers, release gates or database version policies change. Candidate
outputs remain separate from loaded graphs until a safe migration is implemented.
Implementation/review: Codex; independent human adjudication remains pending.
See [review results](../reports/evidence-review-v1.md) and
[task 008](work-log/2026-11-04-001-evidence-review.md).

## D018 — Five-year core scope, planning only (2026-11-04)

The user extends the core release to **2021–2025**, retaining 34 flagship series.
This supersedes D014/D015's 2023 release boundary. The current request pauses
further pipeline implementation/collection despite historical D015 authorization;
documentation and Site presentation work are authorized. No new discovery,
academic API/PDF request, split, pipeline feature or graph import.

Preserve old configs, frozen inputs/memberships, measured artifacts and reference
snapshots. Add `configs/conference-scope-2021-2025.yaml` as a non-executable planning
registry. Its 170 venue–year candidates are review slots, not confirmed editions.
Verify each edition/year/track/access, including series with no 2023 edition;
do not infer five editions per series or substitute years. Keep five labels,
ten predicates and release thresholds. Deduplicate works/people over the union;
recompute annual/cumulative support within explicit windows. Protect cross-year
versions of old tests, budget annotation prospectively and disclose citation-age/
snapshot bias. No 2023 count becomes a five-year result. Re-estimate resources,
schedule and samples before a later implementation instruction.
See [temporal design](archive/scope/five-year-scope.md). Requested by user; documented by Codex.

## D019 — Existing Site for Plan and evolving Report (2026-11-04)

Retain project `appgprj_6ae7698b8b2881919d49df2426c517a2`, current public audience
and URL. Rename it **AI Research Network — Plan & Report (2021–2025)**. Preserve
the full Plan; add a dated Report combining measured progress and the existing
2023 HTML explorer. Separate loaded graph (399/533), local candidate (402/538),
Plan targets and historical checks.

Refresh/publish Report after material project iterations from permitted versioned
evidence. Preserve Site source history, dated snapshots and receipts. This is
task-driven publication, not unattended sync or authorization for research
collection. Do not create a schedule, change audience or replace the required
final ≥10-page report. [Workflow](sites-workflow.md). These presentation changes
are authorized; pipeline changes remain paused by D018.


## D020 — Native Report integration in the existing Site (2026-11-04)

The user explicitly rejects embedding the standalone HTML report. Clarify D019:
merge graph visualization, projections, conference/name filters, charts, coverage,
evidence inspection and exports directly into the Site's Report DOM. Share its
editorial palette, typography, Plan/Report navigation and publication history.
Use namespaced IDs and scoped styles/scripts; preserve the full 20-section Plan.
Remove the iframe, separate deployed explorer page and its open-separately flow.

Reuse the exact permitted payload of the 399-node / 533-edge historical report,
`pilot-topic-d512d7239923`, without recollection or scientific recomputation.
Keep the separate 402/538 candidate clearly labeled, and preserve the original
standalone offline HTML and historical receipts/logs. Report hash and structure
checks as their original task 007 results, not newly rerun scientific checks.
The current five-year target remains planning-only under D018. Task-driven Site
updates remain required; no live Neo4j connection or background synchronization.
See [Site workflow](sites-workflow.md) and
[WORK-2026-11-04-003](work-log/2026-11-04-003-native-site-report.md).


## D021 — Deadline-driven execution readiness, planning only (2026-11-06)

The user accepted the proposed execution-plan task and confirmed **11 November
2026** as the deadline, asking to ignore the remaining capacity/lecturer questions.
Do not make those answers prerequisites or infer committed reviewer hours. Keep
existing proposed accuracy interpretation and release gates; no new thresholds.
Use internal cutoff proposals on 8–10 November, protect writing/evaluation time,
and disclose partial delivery if independent evidence is insufficient. No claim
that the five-year release or audit fits the remaining calendar.

Produce a 170-row **planning** queue from the unchanged registry, with every
candidate pending new-scope verification. Historical 2023 roster statuses remain
context only. Estimate resources with explicitly hypothetical paper counts and
review-time ranges; cached extraction timings are not cold benchmarks. Preserve
all historical inputs/configs/splits/graphs and earlier reference snapshots.

The user's “proceed” authorizes this plan and native Site updates, not E01–E09
execution. D018's source-discovery/collection/pipeline/split/import pause remains.
Future work needs a later explicit instruction. Use proposed new versions and
isolated Neo4j storage rather than overwriting current snapshots. See
[execution plan](archive/plans/five-year-execution-plan.md) and
[WORK-2026-11-06-001](work-log/2026-11-06-001-five-year-execution-plan.md).

## D022 — Authorized five-year staged collection (2026-11-06)

The user explicitly requested “now start data collecting, based on the plan”.
This supersedes D018's execution pause for necessary implementation and staged
2021–2025 collection under the existing scope and gates. D018 remains the scope
and reproducibility decision; the unchanged planning registry is a historical
snapshot, not an executable config. No paid services, threshold relaxation or
historical database replacement is authorized or required.

Start E01–E03 with `configs/corpus-five-year-v1.yaml`, additive official catalog/
roster adapters and `data/manifests/five-year-roster-v1/`. Every one of the 170
candidates must retain a ledger record, including blocked sources, unsupported
layouts, nonresearch exclusions and unresolved/missing routes. Missing links or
HTTP failures do not prove that no edition existed. A retrieved catalog does not
establish an eligible edition. Partial multi-page editions cannot enter sampling.
Official year/track routes, hashes, retrieval dates and unknown rights stay explicit.

This first executable version is **roster-only**. Cross-year/version and exposure
reconciliation, a prospective frozen sampling design, new enrichment contracts,
isolated graph import and independent evaluation remain required ordered work
before their respective stages. Do not apply the historical split/acquisition
implementation to the new config. Preserve all original IDs and frozen memberships;
no names are merged and no new graph/release-quality claims follow from rosters.
See [collection work entry](work-log/2026-11-06-002-five-year-collection.md).

## D023 — Corrected roster contracts and prospective five-year diagnostics (2026-11-06)

Continue D022 under the user's “proceed” instruction. Preserve roster/reconciliation
v1 and every original/expanded assignment. Create roster v2 for source-layout fixes:
NeurIPS position-track papers are outside main research; ECVA eligibility requires
the edition accordion and paper path to agree; RSS years require official catalog
edition/date evidence plus matching Roman numeral on the proceedings page. KR
Full/Short Papers (2021) and Main Track count; named special/application tracks are
excluded under the existing main-track policy. Unknown tracks still require review.
These mappings implement the existing boundary, without relaxing gates.

Freeze a bounded **development diagnostic** design before enrichment. Strata are
source-adapter family × conference year among eligible, new, unexposed singleton
leakage candidates. Reserve five test groups then two development diagnostics per
stratum by a recorded seeded uniform permutation, or fail if a stratum cannot
support it. All other new independent groups enter pool. Preserve the complete
14,909 historical assignments unchanged; previously reserved/exposed records are
not eligible for fresh tests. Quarantine ambiguous/changed/mixed-exposure groups.
Record population, selection probabilities, manifest/config/ledger/triage hashes
and seed. This is a layout/year coverage diagnostic with a reserved component test,
not the final 600-edge audit or a representative all-venue semantic accuracy claim.

Title similarity guards leakage but never proves a canonical merge. Preserve a
provisional identity per official record and review same-title/identifier versions.
Later provider-ID/version conflicts trigger quarantine, never a new test allocation
or development exposure of old tests. Canonical work resolution and independent
human scientific evaluation remain incomplete; disclose alternate-title detection
limits. Metadata acquisition is bounded to the frozen development IDs and existing
free API allowance, with immutable evidence and explicit failures. No graph import
or historical DB replacement in this iteration. See task WORK-2026-11-06-003.

## D024 — Frozen development PDF headers and source candidates (2026-11-06)

Under D022 and the user's next “proceed”, implement bounded PDF/header extraction
for exactly the 68 D023 development records, with every frozen input hash and
held-out group checked before source access. Use a separate extraction config;
do not modify the frozen sampling/metadata config. Preserve original acquisition
and legacy PDF/TEI artifacts. Disable GROBID external consolidation and keep PDFs,
TEI, full abstracts and source review observations local/ignored. Unknown rights
do not grant redistribution; only aggregate measurements go to the public Site.

A withheld metadata record may have its official PDF inspected for source-review
evidence, without changing acquisition status, accepting aliases or admitting graph
support. Record PDF/header title and complete ordered byline agreement separately.
Header author names must be unique within the paper before proposing positional
affiliation bindings. Exact printed institution matches may use only that author's
complete matched provider authorship; never the paper-wide institution union.
Deduplicate repeated printed observations and preserve every TEI locator.

All resulting author–paper–organization records remain **review candidates**.
GROBID nesting and metadata agreement are development evidence, not a verified
printed-marker mapping, accepted person identity, independent semantic audit or
graph edge. Public ORCID publication corroboration, canonical work/version review
and source-specific marker verification are still required before acceptance.
No model thresholds, edge semantics or release gates change. No new graph/import
in this iteration. See WORK-2026-11-06-004.

## D025 — Reviewed source overlays and public identifier corroboration (2026-11-06)

Continue D022 under the user's “proceed” instruction with Docker restored. Keep
the original 68 metadata/header records, two GROBID failures, every frozen test
assignment and both databases unchanged. Create source corrections as explicit,
input/PDF-hash-bound review records, never a global author alias or parser-score
override. The printed COLT author blocks exclude the labelled editors; the RSS
headers/markers are available through reviewed rendered pages despite unavailable
machine-readable text. Label these as **printed-source reviews**, not successful
GROBID/OCR parses. The MLSys printed byline corroborates the roster while its
citation export abbreviates a name; preserve the original failed metadata status
and attach the reviewed bibliographic observation in a new staging version.

For the frozen development sample only, stage person/publication support using
complete ordered provider authorships plus unambiguous stable ORCID/OpenAlex IDs
and public ORCID work corroboration. A typed DOI match or Unicode-preserving exact
title with publication-year corroboration is required; no name-only clustering.
Quarantine shared provider works, historical/test version links, conflicting
provider–ORCID crosswalks and contradictory source bylines. Preserve stable
internal researcher IDs and all rejected/uncorroborated mentions with reasons.

Accepted affiliation support additionally requires reviewed printed author/marker
evidence and an exact institution match within that same provider authorship.
Other TEI/metadata candidates remain review. Deduplicate support by paper and
canonical institution; store triples before any aggregation. Accepted here means
the implemented development evidence contract, not independently measured semantic
accuracy. Global canonical work resolution, final human audit, graph materialization
and isolated DB import remain subsequent work; no DB writes in this iteration.
No release threshold, predicate, corpus boundary or model threshold changes.

## D026 — Pregraph evidence closure without graph construction (2026-11-06)

The user requests finishing remaining preparation before building the graph.
Continue source inspection on the already frozen development sample, add
input/PDF-bound reviewed bylines and author-specific printed affiliation mappings,
and preserve all original failures, conflicts and frozen tests. Do not force
acceptance when a source is missing or contradictory. A final withheld disposition
closes a development triage action; it does not improve coverage or satisfy a gate.

Stage canonical work crosswalks, citations, organization crosswalks and topic
candidates before graph construction, with immutable input/output hashes, complete
claim dispositions and explicit readiness gates. Shared provider/DOI/version links
must be quarantined across the whole known roster, including reserved IDs, without
acquiring held-out content. Title matches can guard leakage but never merge works.
An accepted diagnostic singleton means no conflicting version in the known frame,
not exhaustive global canonical identity or complete five-year coverage.

Freeze a reproducible pregraph bundle only for the actual inspected population.
Keep full-scope edition, enrichment, canonical-work and independent annotation gaps
explicit and return nonzero for unmet full pregraph gates. No new graph JSON,
node/edge materialization, derivations, Neo4j services/imports or DB writes in this
task. Existing schema, release thresholds and ORCID/publication requirements stay
unchanged. Topic phrase outputs remain uncalibrated review candidates; no independent
accuracy, recall or F1 can be inferred from agent review or software tests.

## D027 — Bounded official OJS source recovery with frozen leakage guards (2026-11-06)

Under the user's instruction to proceed with source/evidence recovery, add a new
roster-only v3 overlay for AAAI and ICAPS. Inherit the other 160 edition observations
from the input-hashed v2 baseline without re-dating or retrying unavailable hosts.
Preserve every prior manifest, development/test membership, reviewed support table,
pregraph freeze and loaded graph. Do not expand enrichment or construct a graph.

Follow the official journal's linked archive pages until the 2021 boundary is
crossed or the archive ends, within a fixed page budget. Require monotonic year
evidence, unique official issue URLs, complete AAAI technical/publication issue
sequences, exact archive/issue heading agreement and complete article sections.
Any missing page/issue, access failure or unknown track prevents edition eligibility.
Stop journal retrieval after an access failure; do not bypass restrictions.

AAAI main technical issues/sections qualify under the existing main-only policy;
special/IAAI/EAAI/student/demo issues are recorded as excluded catalog routes and
are not fetched. Their unobserved article counts remain unknown. ICAPS's explicit
Main Track qualifies; separately labelled special/application tracks and editorial
or position material are excluded. Unknown 2025 research categories remain review
until official main-track corroboration; do not relabel them from their names alone.
This operationalizes the existing boundary and does not expand eligible tracks.

Run roster-only leakage triage using the union of historical and five-year roster
evidence plus the current frozen membership (including all 170 new test groups).
Hash-check every frozen input and verify earlier assignments match before source
access. Equal titles quarantine candidate versions, never merge papers or people.
No new split, canonical merge, accepted researcher/affiliation/topic, independent
semantic score, graph artifact or DB write is produced by this recovery.

Source inspection in this iteration identified four literal main-technical heading
variants within archive-verified AAAI Technical Tracks issues: three 2021
`AAAI Technical Track Focus Area on ...` sections (Neuro-Symbolic AI; AI Responses
to the COVID-19 Pandemic; AI for Conference Organization and Delivery) and 2024's
`Intelligent Robots (ROB)`. V5 recognizes only these exact edition-bound headings,
retains their source/section locators and never repairs missing bylines this way.
V3's older-archive-title failure and v4's conservative unknown-section results
remain immutable. V4 stops after the first corroborated pre-2021 issue, avoiding
parsing irrelevant older titles without guessing the year of any target issue.

## D028 — Complete pregraph prerequisite plan; documentation only (2026-11-06)

The user requested a Markdown plan for everything remaining before final graph
construction and explicitly deferred implementation. The
[pregraph completion plan](pregraph-completion-plan.md) organizes P00–P10 and
twelve preparation gates around official scope closure, resource feasibility,
prospective leakage-safe sampling, calibrated methods, population evidence,
independent component review and reproducible accepted support tables/tooling.
This records a planning sequence, not a newly implemented or passed capability.

Retain D018/D022's 2021–2025 scope, existing schema, acceptance thresholds,
corroboration rules and every historical/new frozen assignment. No source access,
implementation, collection, new split, annotations, service operation, graph build
or Site publication is authorized by this document-only iteration. Existing
execution decisions remain historical context; a later instruction must initiate
execution of this plan.

An operationally closed access/review item is not successful scientific coverage.
Diagnostic preparation v3 stays input-bound and not ready; a future release needs
a genuine population-capable readiness evaluator and immutable new artifacts,
not manually changed flags. Unmet evidence, resources or independent-review gates
must be recorded as no-go, even if the deadline arrives. Actual final graph/import,
uniform-edge audit, graph statistics/findings and final report results necessarily
follow construction; prepare their tooling/protocols without claiming results now.

## D029 — ICAPS 2025 roster correction and enrichment no-go (2026-11-07)

Use a new roster-only v6 to resolve ICAPS 2025 using the official main technical
call, the conference's topic-based track policy, and its accepted-paper page. The
48 theoretical/algorithmic/modelling/tools OJS records match accepted publisher
IDs and qualify as main research papers under the existing scope. Keep the three
position papers excluded under the existing main archival research rule, and keep
front matter excluded. Do not change the five-year boundary, schema, thresholds,
or any older roster/config/frozen assignment. V1–v5 and the v2-bound diagnostic and
pregraph artifacts remain unchanged.

P01 remains incomplete with 81 edition gaps. For P02, do not begin broader paper,
ORCID, PDF, model, or annotation enrichment until the canonical population, P03
prospective frame, live free-resource limits, storage budget, and actual reviewer
capacity can be measured. This is a current no-go, not a full-release cost estimate
or a decision to reduce the release scope. See the [source triage](five-year-source-triage.md),
[v6 measured report](../reports/five-year-source-recovery-v6.md), and
[P02 feasibility checkpoint](../reports/five-year-pregraph-feasibility-v1.md).

## D030 — Official route closure and COLING joint-edition mapping (2026-11-07)

Apply authoritative edition-history evidence to the 11 previously unverified
routes. Record ICCV 2022/2024, ECCV 2021/2023/2025, NAACL 2023, EACL 2022/2025,
and COLING 2021/2023 as verified no-edition candidates. Add the complete official
LREC-COLING 2024 proceedings roster to the in-scope COLING series. Every joint
paper receives one primary series (`venue:coling`) and a crosswalk to the joint
event and LREC co-host; do not duplicate LREC papers or add LREC as a new series.
One volume-frontmatter record remains excluded. The edition evidence and source
hashes are in [source corrections v5](../data/manifests/five-year-source-corrections-v5.json).

This applies the current 34-series boundary and existing one-primary-venue rule;
it does not change conference scope, track thresholds, graph semantics, or quality
gates. Roster v7 remains roster-only: 30 unsupported-adapter editions and 40
publisher-access editions remain gaps. Do not begin broader enrichment or graph
construction; P02/P03 gates remain open. See the [v7 source report](../reports/five-year-source-recovery-v7.md)
and [current source triage](five-year-source-triage.md).

## D031 — AAMAS official roster closure and 2023 reconciliation hold (2026-11-07)

Create a new roster-only v8 overlay for AAMAS 2021, 2022, 2024 and 2025. Apply
D015's existing regular-research policy to the explicit official sections: Main
Track (2021: 151; 2022: 166), Full Research Papers (2024: 230), and Research Paper
Track (2025: 260). Keep other identified sections excluded. This is an application
of the existing venue policy, not a track/scope or quality-threshold change.

Keep AAMAS 2023 unresolved. Its official news page announces 237 full papers and
221 extended abstracts, while the accepted-paper page lists 237 full papers and
219 extended abstracts. A bounded exact-title reconciliation maps 225 of 237 full
paper titles to the proceedings contents; 12 titles remain unmatched, and 35 of
the exact-title matches have different author strings. Session/poster contents do
not provide a reconciled boundary. Do not infer stable publication IDs, fill title
differences, or promote the year from these partial joins.

The IFAAMAS notices allow limited personal/classroom copying with attribution and
require prior permission or a fee for republication/redistribution. Keep detailed
rosters in the ignored local cache/output; publish only credited aggregate counts.
No PDFs, enrichment requests, new splits, canonical merges, graph construction or
database writes are part of v8. Preserve all v1–v7 outputs and the v2-bound
diagnostic/pregraph artifacts. See [source correction v6](../data/manifests/five-year-source-corrections-v6.json),
[v8 recovery report](../reports/five-year-source-recovery-v8.md), and
[current source triage](five-year-source-triage.md).

## D032 — MICCAI roster closure and unresolved edition counts (2026-11-07)

Create a new roster-only v9 overlay on the immutable v8 baseline. Add MICCAI 2021
(531), 2023 (730), and 2025 (1,027) from captured official conference/Society
accepted-paper lists that match the year-specific Springer full-paper descriptions.
The 2025 Society final acceptance update also reports 1,027. The 2021 and 2023
lists expose titles and record identifiers without bylines; 2025 provides BibTeX
names. Under D015, names/roster presence alone do not establish person identities
or accepted graph claims, and authoritative detail bylines remain required before
work matching or core-paper acceptance.

Keep MICCAI 2022 unresolved: the official accepted-paper route returned HTTP 522;
the Springer volume describes 574 revised full papers while its series index
displays 576. Keep MICCAI 2024 unresolved: the Society list has 856 numbered
records while Springer reports 857 accepted full papers. The series index also
displays 857 for 2024. These catalog counters remain separate from accepted-paper
counts; do not infer missing records or expand track scope. Source responses and
aggregate dispositions are hash-bound in [source corrections v7](../data/manifests/five-year-source-corrections-v7.json).

Captured pages establish official source/count findings, not permission to
redistribute per-record roster metadata. Keep the detailed source captures and
full rosters in ignored local storage; publish aggregate counts and official links
only. Download no PDFs. Do not change the 2021–2025 boundary, existing track
policy, schema, thresholds, frozen assignments, D022 collection gates, P02 no-go,
or the v2-bound diagnostic/pregraph inputs. V9 adds 2,288 roster observations;
the ledger has 97 eligible editions / 10 verified no-edition findings / 23
unresolved roster/adapter editions / 40 access-unavailable editions. All 76,629
frozen assignments, including 1,095 tests, remain guarded. See the [v9 recovery
report](../reports/five-year-source-recovery-v9.md), [edition ledger](../reports/five-year-edition-ledger-v9.csv),
and [source triage](five-year-source-triage.md). Requested by user; implemented by Codex.


## D033 — MICCAI 2024 full-proceedings reconciliation (2026-11-07)

Create a roster-only v10 overlay on immutable v9. The official MICCAI Society
accepted-paper list contains 856 unique numbered research records. Reconcile it
one-to-one against all 12 Springer main-proceedings volumes: 49 captured contents
pages contain 857 unique chapters. The complete matching comprises 836 exact-title
matches and 20 unique title-and-byline matches; the one remaining publisher chapter
is a correction notice linked to an already-listed accepted paper. Exclude that
nonresearch correction and include the 856 Society research records under the
existing D015 policy. No guessed paper or new track is added.

Bind the official pages, hashes, per-volume counts, rights caveat and matching
metrics in [source corrections v8](../data/manifests/five-year-source-corrections-v8.json).
Keep full captures and per-record rosters local and ignored; publish aggregate
counts and official links only. Preserve all prior roster versions, the 76,629
frozen assignments (including 1,095 tests), and the v2-bound diagnostic/pregraph
inputs. V10 has 98 eligible editions, 10 verified no-edition findings, 22 unresolved
roster/adapter editions and 40 access-unavailable editions; its 94,857 observations
include 91,355 and exclude 3,502. P01 remains incomplete and P02 remains no-go for
broader enrichment. No splits, enrichment, PDF downloads, graph writes or DB
operations are part of D033. See the [v10 report](../reports/five-year-source-recovery-v10.md),
[ledger](../reports/five-year-edition-ledger-v10.csv), and [source triage](five-year-source-triage.md).
Requested by user; implemented by Codex.

## D034 — MICCAI 2022 official route follow-up (2026-11-07)

Keep MICCAI 2022 unresolved and ineligible under P01. The direct official Society
accepted-paper index has 573 unique paper-detail records (the topic-category page
has 572); the eight official Springer main-volume tables contain 576 chapter DOI
records, while their set description states 574 revised full papers and the series
index displays 576. A normalized-title join finds 558 unique exact-title pairs;
15 accepted-index records and 18 publisher chapters remain outside that join,
including three publisher correction titles. No byline adjudication was completed
for the title differences, and the official program documents do not resolve the
one-record count discrepancy. Do not infer a missing/duplicate paper, change track
scope, or promote the edition from these counters.

Hash-bind the official route and volume-page captures in [source corrections v9](../data/manifests/five-year-source-corrections-v9.json).
Keep raw pages and program PDFs ignored; do not publish the per-record listings or
download paper PDFs. Preserve v10 as the current roster, all frozen assignments,
and the v2-bound diagnostic/pregraph inputs. P01 remains failed and P02 remains
no-go for broader enrichment. See [source triage](five-year-source-triage.md)
and [WORK-007](work-log/2026-11-07-007-miccai-2022-source-followup.md).
Requested by user; implemented by Codex.

## D035 — ACM Multimedia 2024 official-source hold (2026-11-07)

Keep ACM Multimedia 2024 `access_unavailable` in roster v10. The locally captured
official `accepted_papers.txt` contains 1,149 unique numeric values (5,497 bytes,
SHA-256 `00441e7cd5f52a8030d6b5d316c66bae7707021fddb2a3647c3dd1e0d2c25fc2`).
The official ACM Multimedia research-track statistics page reports 4,385
submissions and 1,150 acceptances (26.20%) for 2024; its captured page is 43,256
bytes, SHA-256 `1b3428b0a898f66dc92a5bd517f882d06dada0164d805cabae627107cda05a47`.
The conference-hosted regular-papers URL returns a 7,508-byte JavaScript shell
(SHA-256 `24131a90c6f898357a100157e932bbc6e8d2c0651c6075207bcad09e71eae544`)
without the accepted records. The official file index also lists the full program
and a separate Brave New Ideas call; Search-rendered text says BNI papers appear
in the main proceedings, but those views are not locally hash-bound.

The source does not explain the one-record difference, define the numeric-ID
schema, resolve whether a separate archival track belongs in this roster, or
provide a complete official accepted-to-proceedings crosswalk. Bulk metadata reuse
terms are unverified. Do not guess a missing record, include or exclude a track
from counts alone, or promote the edition. Keep the captures ignored under
`reports/runs/WORK-2026-11-07-017/`; publish aggregate counts and official links
only. All 42 v10 output hashes and all five configured frozen-input hashes were
verified. The 76,629 assignments, including 1,095 tests, remain unchanged. P01
still has 62 incomplete candidates; P02 remains no-go with one reviewer of
unknown hours and a second independent reviewer unconfirmed. No scope, threshold,
split, enrichment, PDF, graph or database change. See [source triage](five-year-source-triage.md#
acm-multimedia-2024-official-source-follow-up-work-017) and
[WORK-017](work-log/2026-11-07-017-p01-acmmm-2024-source-closure.md).
Codex recorded this source hold; the user authorized continuation under D022.

## D036 — ICDM 2021 official-source hold (2026-11-07)

Keep ICDM 2021 unresolved and ineligible in roster v10. The official accepted list
contains 197 unique DM IDs (98 Regular and 99 Short); all occur in the official
schedule. The schedule contains 239 unique IDs, with the additional 42 occurring
in separately named workshop events (40) and a separate PhD Panel event (2).
The conference call states that accepted conference papers appear in IEEE
Computer Society proceedings. The separate PhD Forum call accepts doctoral
submissions and says those accepted papers appear in IEEE proceedings, but no
record-level link was established between its proceedings and the two PhD Panel
items. The direct local IEEE Xplore proceedings request returned HTTP 418; no
bypass was attempted, and no complete proceedings crosswalk was captured.

The University of Auckland copyright page distinguishes University-owned from
third-party material. The captured conference pages do not state who owns or may
authorize bulk reuse of the accepted-paper metadata, so reuse permission is not
established. Do not infer a permission grant from hosting domain or public
accessibility. Preserve the official counts and named event distinctions, but do
not add the records to v11 or publish per-record metadata. Keep the 76,629 frozen
assignments and all v10 artifacts unchanged. P01 remains partial; P02 remains
no-go with one reported reviewer of unknown hours and a second independent
reviewer unconfirmed. See [source triage](five-year-source-triage.md#icdm-2021-official-accepted-list-follow-up-work-018)
and [WORK-018](work-log/2026-11-07-018-icdm-2021-source-closure.md). The
source hold is recorded by Codex under the user's D022 continuation instruction.

## D037 — ICDM 2025 accepted-list audit (2026-11-08)

Keep ICDM 2025 unresolved in roster v10. Fresh direct captures of the official
accepted-page, main call, BlueSky call and program routes returned HTTP 200 and
are hash-bound in [source corrections v10](../data/manifests/five-year-source-corrections-v10.json).
The accepted page has two complete, sequential tables with 105 Regular and 70
Short entries (175 unique IDs). The main CFP says accepted conference papers go
to IEEE Computer Society proceedings, conditions inclusion on registration and
presentation, and states there is no separate short-paper submission track; the
accepted-page Short Papers heading leaves the classification of those 70 entries
unclear. The BlueSky call says its accepted papers appear in separate workshop
proceedings.

The official program capture contains 97 distinct DM IDs, 95 also on the accepted
page; 94 accepted titles match program text after normalized exact-title
comparison. This is not a complete publication crosswalk. The candidate IEEE
Xplore proceedings route returned HTTP 418 to a direct HEAD request. No bypass was
attempted. The captured pages provide no metadata license or bulk-reuse grant; a
generic footer link points to University of Auckland copyright terms without
establishing ownership or permission for this page's content. Keep detailed data
in ignored local captures; publish only aggregate counts and official links.

No v11 config or roster was created. V10 remains at 98 eligible / 10 verified
no-edition / 22 unresolved / 40 access-unavailable editions, with 94,857
observations (91,355 included; 3,502 excluded). All 76,629 frozen assignments,
including 1,095 tests, remain unchanged. P01 remains incomplete and P02 remains
no-go: one reviewer is reported, exact hours are unknown, and no second
independent reviewer is confirmed. No split, enrichment, paper PDF, graph or
database operation occurred. See [source triage](five-year-source-triage.md#icdm-2025-official-accepted-list-audit-work-020)
and [WORK-020](work-log/2026-11-07-020-icdm-2025-offline-source-audit.md).
This is a year-specific 2025 finding; D036 remains specific to ICDM 2021.
Recorded by Codex under D022 and the user's proceed instruction.

## D038 — ACM Multimedia 2024 browser-source follow-up (2026-11-08)

Keep ACM Multimedia 2024 `access_unavailable` in roster v10 after WORK-021. The
connected browser retrieved the conference-hosted accepted-ID file; its decoded
5,497-byte body exactly matches WORK-017's hash
`00441e7cd5f52a8030d6b5d316c66bae7707021fddb2a3647c3dd1e0d2c25fc2` and still
contains 1,149 unique numeric IDs. A current local `curl` request failed with
exit 6 because the host did not resolve.

The official [regular-paper call](https://2024.acmmm.org/regular-papers) says
there is no long/short distinction and all regular papers undergo the same review
process. The separate [Brave New Idea call](https://2024.acmmm.org/files/MM24_BNI.pdf)
says accepted BNI papers are full papers in the main proceedings, with a separate
committee and review criteria. These call pages and the five-page
[full program](https://2024.acmmm.org/files/MM24-Full_Program.pdf) were available
as connected-browser/Search/MarkItDown rendered views, not locally hash-bound
source captures. A diagnostic parse found only 63 explicit `Paper <id>` labels in
the rendered program and did not produce a complete accepted-paper crosswalk.

The existing research-track statistics still report 1,150 acceptances. The
program and call views do not reconcile that count to the 1,149 accepted-ID file,
and no applicable bulk metadata reuse terms were found. Do not infer the missing
record, treat the program's visible labels as a complete roster, or create a new
roster version. Preserve D035's original hold, v10, and all frozen assignments.
No split, enrichment, paper PDF, graph or database operation occurred. See the
[source triage](five-year-source-triage.md#acm-multimedia-2024-browser-source-follow-up-work-021)
and [WORK-021](work-log/2026-11-08-021-acmmm-2024-browser-source-review.md).

## D039 — CIKM 2025 browser-source audit (2026-11-08)

Keep CIKM 2025 `access_unavailable` in roster v10 after WORK-022. Hash-bound browser
captures cover the official accepted-paper page, proceedings page, and Full,
Short, and Applied Research calls. The accepted page contains 827 unique IDs:
436 Full Research, 185 Short Research, 93 Applied Research, 52 Resource, 37
Demo, 11 PhD Symposium, and 13 Industry Day entries. The Full and Short
categories are 621 candidate main-research records under the existing policy;
the separate Applied Research call says it is unlike the Research Track, but no
project-specific inclusion decision was made.

The official proceedings page links to 852 unique ACM Digital Library records
under one DOI collection. Normalized title comparison matches 789 accepted
entries; exact title plus author-set comparison matches 697 overall and 531
Full/Short entries. The proceedings page does not expose accepted-list IDs,
38 accepted entries have no exact normalized proceedings title, and 63 publisher
records have no exact normalized accepted title. Fuzzy/title/byline candidates
were not adjudicated, so this is not a complete crosswalk. The Full and Short
calls require an author to register and present accepted work on-site for
proceedings inclusion. Their footer says all rights reserved; the captured pages
do not provide a metadata license or bulk-reuse authorization.

Do not create a roster v11 or change CIKM's disposition. Keep raw captures in
ignored run artifacts and publish aggregate counts and official links only.
Preserve v10, all 76,629 frozen assignments including 1,095 reserved tests, and
the P02 no-go. No split, enrichment, PDF, graph, or database operation occurred.
See [source corrections v12](../data/manifests/five-year-source-corrections-v12.json),
[source triage](five-year-source-triage.md#cikm-2025-browser-source-capture-work-022),
and [WORK-022](work-log/2026-11-08-022-cikm-2025-browser-source-capture.md).
This year-specific finding does not change earlier CIKM editions. Recorded by
Codex under D022 and the user's proceed instruction.

## D040 — Release reset for the 11 November submission (2026-11-08)

Requested by the user after an independent review of the project state
([WORK-2026-11-08-024](work-log/2026-11-08-024-release-plan-reset.md)); drafted by
Claude. It applies until submission, and the [release plan](release-plan.md) holds
the operational detail. The user may amend the defaults below before release-plan
phase 1; record any amendment here with its date.

- **Scope:** AAAI and IJCAI 2021–2025 main-track papers from roster v10 (13,617),
  as one cumulative graph. Roster v10 is final and P01 source closure stops. Other
  editions and the 62 incomplete candidates are reported as collected data and
  coverage limits. D018's 34-series registry stays the long-term scope.
- **Evidence:** works are matched by the DOI derived from the official URL, with
  title and author-count agreement. A researcher is the OpenAlex author ID on a
  name-compatible authorship (ORCID recorded, not required). Affiliation triples
  come from that authorship's OpenAlex institutions with raw strings as evidence;
  papers showing a paper-level institution list go to review. Citations link only
  matched in-scope works. PDF/GROBID checks are optional. For this release this
  supersedes D009's pilot identity and affiliation rule.
- **Topics:** a frozen embedding classifier with abstention, compared with the
  phrase baseline on 50 papers frozen before tuning (30 reserved IJCAI tests and
  20 newly reserved AAAI papers).
- **Audit:** `quality-release-v1`: 200 uniform edges plus 10 per relation type.
  Each edge gets one review, split between two reviewers, plus a 50-edge overlap
  both review. Report Wilson 95% intervals against the course requirement (>90%)
  and the project target (≥95% with lower bound >90%). Size and coverage targets
  are unchanged.
- **Gates and process:** P00–P10, G01–G12, the P02 enrichment no-go (D029),
  D022's enrichment preconditions and readiness receipts no longer block release
  work; gates are reported as measured pass/fail. The Site is updated once, after
  final results. All other integrity rules in `AGENTS.md`, historical artifacts
  and held-out IDs are kept.
- **Evidence for the change:**
  - On the 2023 candidate, D009's rules resolved 85 of 1,206 author positions (7%)
    and 36 affiliated author–paper pairs (3%); no researcher appeared on two papers.
  - Thirteen source tasks after roster v10 changed no roster.
  - Access issues block 40 ACM/SIAM, 15 IEEE and 5 ICLR candidates.
  - Keyless OpenAlex checks on 8 Nov returned 24 of 24 derived AAAI/IJCAI DOIs,
    with author IDs, institutions, raw affiliation strings and abstracts. Sampled
    ICML papers were indexed only as arXiv records.
- **Risks, disclosed in the report:** OpenAlex author disambiguation and
  institution assignment errors (measured by the audit), the single-review design,
  and the narrower venue coverage.

### D040 amendments

- **2026-11-08 — tooling choices in phase 1
  ([WORK-2026-11-08-026](work-log/2026-11-08-026-release-phase-1-tooling.md)).**
  These implement the release plan; none changes a §2 default.
  - A graph versioned `release-…` can only be imported into bolt port 7689 (the
    isolated `neo4j-five-year` service), and a non-release graph cannot use that
    port. `.env` points `NEO4J_URI` at the pilot service, so a forgotten override
    would otherwise write the release graph into the pilot database.
  - `analyze`, `freeze-audit-sample` and `score-edge-audit` no longer require a
    readiness receipt (one is still verified when supplied) and record each size
    gate as passed or failed. A relation with no edges no longer aborts the audit
    freeze; the empty relation shows up as a failed `required_relation_types` gate.
  - The audit error categories are the five in release plan §5 plus `other`, so a
    wrong `PUBLISHED_IN` or `SUBTOPIC_OF` edge has a valid category. `double_review`
    stays the default when `audit.review_design` is absent, so older configs and
    fixtures behave as before.
- **2026-11-08 — duplicate OpenAlex records for one DOI
  ([WORK-2026-11-08-027](work-log/2026-11-08-027-release-phase-2-openalex-acquisition.md)).**
  In the full acquisition 330 of 13,617 DOIs returned two works: one crawled from the
  official page and one merged from Crossref and arXiv. Among duplicates that pass the
  title (at least 0.9) and author-count checks, the single record whose landing page equals
  the roster official URL is chosen; the others are kept as alternates and whether their
  author IDs agree is recorded. Any other duplicate stays in review (9 papers). The
  OpenAlex `select` gained `type` and `primary_location` to make this possible, which
  extends the field list in release plan section 8.2. Alternate IDs also resolve CITES
  targets, so a reference to the merged record still reaches the paper.
- **2026-11-08 — topic-review allocation for the frozen test set (user decision).**
  The D040 workload estimate of 25 papers per reviewer with 10 overlapping covered
  only 40 of the 50 frozen papers. The user selected 30 papers each with 10 shared,
  covering all 50 in 60 judgments. The deterministic venue-stratified allocation
  gives each reviewer 12 AAAI and 18 IJCAI papers; the overlap contains four AAAI
  and six IJCAI papers. The graph, test membership and classifier are unchanged.
  The allocation manifest and reviewer sheet hashes are recorded in
  [`freeze.json`](../reports/release-v1/freeze.json).
- **2026-11-08 — topic metrics for the partial-overlap allocation.** Each of the
  50 frozen papers contributes equal total weight to model metrics: a single
  annotation has weight one and each annotation on a shared paper has weight one
  half. This keeps all 50 papers in the estimate without treating repeated labels
  on the overlap as extra papers. Reviewer labels on overlap papers remain
  separate; exact-set agreement and per-topic Cohen's kappa are reported on those
  ten papers. An empty label set requires a note confirming that no leaf applies.
  This is an evaluation-weighting choice, not an accuracy threshold or a license
  to tune on the reserved test set.
- **2026-11-09 — pre-audit taxonomy correction and implemented fallbacks
  ([WORK-037](work-log/2026-11-08-037-pre-audit-corrections.md)).**
  The frozen embedding graph copied baseline taxonomy metadata. Correct it by
  synchronizing Topic nodes, hierarchy and evidence with the already frozen
  classifier config, using the existing predictions and evidence without inference.
  A deterministic new graph identity binds the old graph, summary, freeze and
  unchanged taxonomy/quality bytes; every edge receives the new graph version.
  Canonical comparisons must preserve every non-taxonomy node/edge/evidence record,
  affiliation observation, semantic identity, excerpt, score, support and weight.
  The original graph/freeze/packets remain immutable; replacement artifacts use
  `release-graph-v3` and `reports/release-v2/`. Normal future embedding builds also
  synchronize and check taxonomy content/provenance against its source config.
  - The normal two-reviewer design remains active. A separate frozen
    `quality-single-reviewer-release-v1.yaml` and separate optional packets implement
    D040's 200-global-plus-five-per-type fallback, assigned only to A with no
    overlap. Preparing these does not activate the fallback; agreement is unavailable.
  - Complete assignment validation remains the default. `--allow-partial` scores
    only supplied completed rows, with no automatic blank-row filtering. Exports
    may be passed as separate CSV files; each is parsed independently. Duplicates,
    foreign/malformed rows and hash/assignment mismatches remain fatal. A missing
    second overlap judgment allows the one returned judgment to contribute, while
    agreement uses only actual pairs. Returned conflicts still require adjudication.
    Report actual global n/planned n, missing assignments, overlap and relation
    coverage, partial status and possible nonresponse bias. Supplements remain
    separate; an incomplete census is an estimate with an interval. A real partial
    result exits nonzero even when its observed numeric thresholds pass.
  - Frozen prediction-blind topic sheets and their allocation may be reused by
    exact-byte reference: the correction changes no paper, taxonomy config, test
    membership or annotation context in those sheets. Explicit embedding graph,
    summary and freeze inputs support corrected releases while historical paths
    and CLI options stay compatible.
  - Reviewer context is complete rather than clipped: full evidence hashes,
    locators, support edges/papers and affiliation observations are inspectable in
    the HTML. Primary summaries remain concise. CSV files bypass Git newline
    normalization so embedded quoted CRLFs cannot invalidate frozen hashes.

  - **Same-session descriptive analysis correction:** fresh recomputation exposed
    floating-point accumulation over unordered paper sets, affecting rounded
    portfolio denominators and some tied community-topic rank cutoffs. Use exact
    rational sums (`d040-release-metrics-v2`) for fractional topic mass before
    rounding/display, then topic ID for exact ties. Recompute current analysis and
    figures; preserve the first diagnostic run in the ignored work directory.
    Recomputing the old graph with the corrected metric method must reproduce
    the corrected graph's descriptive metrics. This changes no graph support,
    classifier setting, prediction or quality threshold.
  - Dedicated A/B edge packets contain only each person's assignments. A supported
    `prepare-edge-adjudications` command copies returned conflicts into a blank
    joint form; final scoring still enforces all frozen bindings and assignments.

  - **Figure package revision:** the community heatmap stores only top-five topic
    profiles. Unstored cells must be masked and labelled as unshown, rather than
    drawn as measured zero. Figures under `figures-v3` and `freeze-v2.json` supersede
    the first corrective figure package; the earlier freeze/figures remain intact.
    The graph, analysis, samples, packets and topic allocation are unchanged.

  - **Final receipt metadata:** `reports/release-v2/freeze-v3.json` is the active
    package. It names the actual analysis and release-metric methods separately;
    the earlier corrected receipts are preserved with explicit supersession links.
    Historical unbound figure CSVs already have CRLF working-tree bytes versus LF
    Git blobs. Preserve both historical representations; do not renormalize them.
    Newly frozen CSVs bypass normalization and whitespace styling so quoted source
    strings, including CRLF and trailing whitespace, retain their exact bytes.
- **2026-11-09 — agent-led evaluation and local release completion (user decision;
  [WORK-2026-11-09-002](work-log/2026-11-09-002-agent-led-evaluation-handoff.md)).**
  The user directs agents to do all feasible work, reserving human input for
  genuinely unavailable facts/capabilities and external authorization. Human
  annotation is optional, replacing the requirement to wait for human A/B exports.
  [The agent workflow](agent-audit-workflow.md),
  [frozen protocol contract](../configs/evaluation-agent-release-v1.yaml) and
  [fresh-session prompt](prompts/agent-release-completion.md) implement this policy
  change in documentation; evaluator/scorer support and real review remain work
  for the execution session.
  - Default reviewer A/B are isolated fresh evaluator contexts with actual model/run
    provenance, no inherited conversation or shared answers. Freeze blind topic
    answers before edge packets expose predictions. Context separation does not
    establish human/statistical independence, even across different models.
  - Preserve existing sample recipes, graph, classifier, taxonomy, test membership,
    allocation, quality configs and frozen packets. Create a new agent quality
    config, bound edge forms, evaluator freeze and outputs under `reports/release-v3/`.
    New config hashes require new packet bindings, not edits to the old forms.
    A documented single-agent edge/topic variant is allowed only when isolation is
    unavailable, selected before judging; never duplicate one agent as two people.
  - Each judgment needs actual source inspection, evidence locator/hash/depth,
    source-reuse disclosure and evaluator run/timestamp. Graph/validator agreement
    alone is not correctness. Unverifiable edges remain incorrect; unreviewable
    topics are distinct from considered empty label sets. Preserve missingness,
    initial judgments, unresolved conflicts and failed numeric gates.
  - Report AI-assessed edge precision and topic agreement with AI-assigned labels.
    Numeric thresholds remain unchanged and explicitly AI-assessed. Human validation
    is not performed; reviewer independence and verified course accuracy are not
    established. Wilson intervals omit judge error/shared-model bias. No claim is
    made that the lecturer has accepted this evaluation method.
  - Agents finish scoring, report/README, rendered PDF checks and local submission
    preparation. Missing private team details stay pending without blocking other
    work. No push, tag, Site publication, invitation or submission is authorized.

- **2026-11-09 — evaluator implementation and pre-review freeze (WORK-003).**
  Select the available isolated A/B contexts, not the fallback. A dedicated
  `score-agent-review` wrapper preserves legacy behavior while checking canonical
  assignments, actual run/context IDs, source/receipt hashes and topic-before-edge
  timestamps. Unknown precise runtime models/providers remain explicitly unknown.
  Partial unreviewable topic references are excluded with explicit opt-in and
  planned overlap weights retained. All result metadata is AI-assessed before
  outputs are written. Sampling, thresholds, content freeze and graph unchanged.
  Optional Markdown rendering dependency is isolated in the `report` extra.

- **2026-11-09 — completed agent evaluation (WORK-004).**
  Preserve measured failed gates: 176/200 AI-assessed global precision (88%),
  Wilson 95% 82.7657%–91.8020%. Unverifiable counts incorrect; supplements remain
  separate. Topic embedding micro F1 .46666667 versus phrase .23008850 on the
  unchanged held-out set. No classifier tuning or post-audit graph mutation.
  Source conflict evidence in `author.observed_orcids` was retained in raw/full
  works but ignored by resolver singular-ORCID conflict handling. Document under
  `post-audit-findings.md`; any correction requires a separately versioned graph
  and new audit. AI judgments, unknown precise runtime IDs, source reuse and
  failed independence/course-accuracy establishment remain explicit.

- **2026-11-09 — local report packaging (WORK-005).**
  Render the measured Markdown report using an optional Markdown extra, embedded
  figures/fonts and local Chrome to A4 PDF. Shared PDF repository references are
  plain text to avoid machine-specific file links; packaged HTML preserves
  portable relative links. ZIP includes permitted tracked source bytes and explicit
  renders, with hashes/source commit; excludes credentials/raw/full graphs/models/
  volumes and existing archives/PDFs. Rendering validates local references, text,
  sections and images; external availability and visual/glyph QA are separately
  recorded. Personal/course facts remain pending in an explicitly local draft.


### D040 amendment — identity remediation and one prospective edge audit (2026-11-09)

The user explicitly adopted all five remediation steps. [The dated amendment](correction-amendment-2026-11-09.md) authorizes a separately versioned global observed-ORCID correction, corrected Neo4j/analysis, one edge-only prospective audit (seed 20261109 frozen before draw) and local packaging. Preserve old graphs, all failed outcomes, classifiers and references. No external delivery is authorized.

### D040 amendment — report graphs and existing Site publication (2026-11-09)

The user requests a current review, visible report graphs and an updated existing
public Site ([WORK-015](work-log/2026-11-09-015-release-review-graphs-site.md)).
This authorizes one completed Site update, superseding the earlier no-publication
instruction for this Site only; GitHub push/tag, invitation and course submission
remain outside scope. Preserve the Site project ID, public audience, URL and full
Plan. Add the current D040 amendment above the historical design.

`release-network-views-v1` selects at most100researchers/60organizations by
full-projection fractional strength, and80papers by within-corpus citation
in-degree, excluding isolates and breaking ties by ID. Keep all accepted induced
edges; use deterministic spring layout seed42. Export only public identifiers,
names and evidence pointers. These bounded illustrations are not representative
samples; full counts and score computations remain the original bound analysis.
Do not mutate/recompute graph content, classifier, judgments or audit samples for
this presentation update. Preserve old packages; render new local PDF/HTML/ZIP.


### D040 amendment — Azure Explorer runtime (2026-11-10)

The user explicitly authorizes deployment, Pages configuration and pushing tested
deployment changes for the existing Explorer (WORK-2026-11-10-007). This is an
operational copy of the frozen release, not a new graph build or scientific
release. Keep the authoritative local `neo4j-five-year` completely untouched
apart from read-only verification queries; retain Render and Aura until explicit
cleanup authorization. Restore the compatible verified dump into a fresh isolated
Azure volume and require full typed-property fingerprints and schema equality.

The existing 4 GB Azure VM uses a 4 GiB OS-disk swap file because inspection found
no temporary disk and sufficient persistent disk headroom. Neo4j heap/page cache
and container limits fit physical RAM. Its database defaults to read-only, and
Bolt/Browser are not public. One bounded API worker uses immutable indexed SQLite
for all evidence and aligned affiliation observations; compact runtime analysis
preserves exact API analytics, node metrics, communities and ranking responses.
Original research artifacts, accepted facts, weights and provenance stay unchanged.

The connected Cloudflare account has no zones. Use Caddy with the user-supplied
Azure DNS hostname `scientific-network-api.eastasia.cloudapp.azure.com`, retaining
the existing Pages project/audience/URL. Update its production Vite API origin only
after external API verification; build and test the resulting production frontend.
No paid resource, resize, registry, graph trimming or old-service deletion is
included. See [runbook](../ops/azure/README.md) and measured
[receipt](../reports/release-v4/azure-deployment-2026-11-10.md).


### D040 amendment — Automatic backend-only Azure delivery (2026-11-10)

The user authorizes CI/CD implementation, provisioning, real main pushes and
production verification (WORK-2026-11-10-009). Use hosted amd64 builds and private
one-day Actions image artifacts, delivered over Azure OIDC/VM Run Command. A free
managed identity has only VM read/instance-view/Run Command actions assigned on
the existing VM. Run Command remains root-equivalent there, so trust is restricted
to the exact main workflow and main-only production environment. No SSH credential,
production CI runner, registry, firewall opening or paid resource is introduced.

Routine updates recreate API only and retain exact previous configuration, images
and versioned read-only artifacts. Failed verification automatically rolls back;
failed rollback is critical. Root-owned policy separately pins compatibility-reader
code and the existing artifact manifest; CI cannot approve its own data/schema
change. Scientific releases remain explicitly coordinated operator work.
See [runbook](../ops/azure/README.md) for the security boundary and quota limitations.

### D040 amendment — Read-only Explorer intelligence extension (2026-11-10)

The user requests application correctness, defensible analytical drilldowns and
renderer continuity (WORK-2026-11-10-011), with no push or production changes.
Preserve the scientific release and all historical results. Serve existing frozen
analysis first; additional citation cohorts, R8 support persistence and component
representatives live in a separate deterministic `explorer-analysis-release-v1`
artifact with graph/config/method hashes and exploratory definitions. These are
presentation/descriptive additions, not a new evaluation or tuned graph.

Use one effective displayed slice for metrics/export/rendering. Repeated-paper
controls apply only to R7/R8; paper-window filtering requires accepted evidence
support and retains frozen full-period weights. Missing artifacts produce
unavailable states. A constrained expansion unsupported by the bounded endpoint
must explain that limitation rather than silently ignore filters.

Version shared/saved state, reconstruct bounded Ego/Path through actual requests,
and explicitly downgrade manual appended expansions to filtered overview links.
Keep Sigma/Graphology and ECharts instances through updates, preserving semantic
edge IDs and positions. Complete new analytical charts require a new immutable
runtime artifact directory and coordinated operator review through the existing
Azure runbook; no CI approval bypass, database reimport or production write is
authorized. Remaining feature/verification gaps are recorded in the implementation
receipt rather than represented as completed.

### D040 amendment — Explorer final integration and filter contract (2026-11-10)

WORK-2026-11-10-012 is application/operations work only. Preserve release-v4,
all scientific results and active production resources until separate authorization.
Caddy must reap orphaned HTTPS probe helpers using Docker init; never raise the
PID limit or bypass the healthy-service gate to hide the measured leak.

A narrowed collaboration edge requires at least one distinct accepted supporting
core paper satisfying year, venue and optional inferred topic together. Keep its
frozen full-period support count, fractional weight and node rankings; expose
in-window distinct support separately. Filters apply to a bounded candidate slice,
not a newly complete projection. Organization sector/country restrict both
organization endpoints; community IDs apply only to their corresponding frozen
partition. Citation paper filters apply to both endpoints. Unsupported preset
filters return 422 rather than substitute full-period data. Taxonomy is timeless
context; a selected non-paper Ego center may remain as explicit context when no
bounded supporting links match. Path traversal is full-period: suspend overview
filters with a notice and restore them on Back.

Comparison counts use complete accepted distinct neighbor/paper sets before
bounding deterministic previews. Shared organization papers require R8 evidence;
a sole dual-affiliated author is excluded. Comparisons are full-period, explicitly
independent of canvas filters. Version-2 views add backward-compatible analytical
section/controls; pre-spec bookmarks migrate to safe overview, clearing unsupported
hidden controls with a notice. No threshold tuning or graph reimport is involved.


WORK-2026-11-10-012 follow-up: Table workspace query, label, sector/venue,
predicate/evidence, sort and pagination state belongs in the versioned saved view,
with bounded validation and safe legacy defaults. Restoring a tab alone does not
restore an exploration. Graph/Table/Analytics save/reload tests cover the actual
workspace controls. No scientific artifact or runtime contract changes.

## D040 amendment — Explorer presentation redesign (2026-11-11)

User authorized a scrollable scientific dashboard, zoom-aware label readability,
frontend delivery and production audit. This is a presentation decision, not a new
release method, corpus boundary, graph threshold or evaluation. Existing API values,
identities, evidence actions and quality caveats are preserved. Topic deltas require
both selected endpoints; citation distributions retain venue/year denominators;
out-of-shortlist ranks and unavailable years are never encoded as zero.

ECharts engine and graph/dialog modules load separately. Offscreen chart instances
are disposed with retained entrance history. Screen-space label rejection wins over
routine names; selected/hovered identity has dedicated inspection. Existing v2
bookmark IDs remain compatible; overview/quality extend the section enumeration.
See WORK-2026-11-11-001 and the dated Explorer redesign verification report.
## D040 amendment — Interactive labels and analytical hierarchy (2026-11-11)

The user authorized frontend implementation and direct production delivery for
hover-neighborhood identification, dashboard whitespace and related UX defects.
Routine overview sparsity does not constrain interactive identification: focus,
selected endpoints and a bounded direct-neighbor set have their own screen-space
placement policy. Label collision rejection and remaining-neighbor disclosure
prevent dense neighborhoods from implying missing connections.

Section layouts follow analytical hierarchy instead of uniform mixed-height rows.
Compact rankings retain full linked tables; selected pair evidence replaces
repeated cards. Persistence cells carry stable endpoint IDs. Missing ranks/years
and bounded paper previews retain explicit meanings. No scientific/API/backend
change. See WORK-2026-11-11-002 and its verification report.

## D040 amendment — V5 quality audit and isolated identity development (2026-11-11)

The user authorizes Task1 census followed by Task2 implementation and a separate
identity candidate, superseding the no-post-audit-graph-change restriction for
this candidate only. Frozen v4, caches, original samples/votes/reports, topics,
public Explorer, services and deployment are protected. No push or publication.

Task1 checkpoint: `reports/quality-v5/baseline-audit.md` and JSON establish source
missingness, global-versus-paper ORCID scope, seven DOI-disagreement works, and
current builder dictionary/string shadowing. Frozen v4 uses the older builder
plus independent global filtering; no evidence the new state bug affected it.
No independently adjudicated identity references are available. Historical audit
errors are exposed development diagnostics and cannot certify the candidate.
See WORK-2026-11-11-003. Candidate acceptance policy will be documented separately
before execution; no source collection or name-only identity merges authorized.

### V5 candidate acceptance policy — frozen before candidate execution

`configs/identity-candidate-v5-release-v1.yaml` declares a development candidate,
not the final v5 release. Full-source ORCID collection is shared with v4; the
historical collector/correction semantics remain intact. The old builder state
bug is fixed in v1.3 without regenerating frozen outputs.

Each official mention remains in a deterministic decision ledger. Raw names
validate a position; compatible names/coauthors never create identity crosswalks.
Normal unconflicted provider IDs remain allowed without ORCID. Conflicting
profile identifiers or incompatible full-name variants make provider identity
ambiguous globally. Only paper raw ORCID with compatible name evidence can anchor
an identity independently. Multiple provider IDs may crosswalk only through direct
paper raw ORCID with compatible names and no collision. Unsupported aliases,
malformed values, repeated provider/canonical positions and ambiguous initials
abstain. Initials require equal token counts and a full-token anchor; middle-name
expansion requires direct raw ORCID, preserved token order/endpoints and canonical
agreement. No byline permutation or fuzzy spelling search is inferred.

Matching returned DOI/title/count are prerequisites for candidate identity claims;
seven historical DOI disagreements are quarantined separately in comparison.
Uniquely anchored exact raw positions may recover alongside other bad positions.
No threshold is tuned against historical labels or held-out errors. No semantic
accuracy score is inferred from this development census.

Materialization preserves citations,publication,taxonomy,topics and nonderived
source evidence. Only enumerated identity-specific paper unresolved reasons can
change. Rebuild R1/R2 and R7–R10 from accepted mentions/triples;retain historical
no-affiliation exclusions for existing positions and conservatively apply copy
guard to both full source and accepted bylines. No affiliation mapping or topic
model improvement. Centrality comparison uses identical common-node pivots,
clearly separate from the frozen v4 ranking computation. All output hashes and
code/config/input versions are recorded;no Neo4j load or deployment.

### V5 candidate materialization correction - prior affiliation support

Initial candidate-v1 (source commit dfaa01b) revealed affiliation changes on
retained author positions caused by rechecking copy guards. Preserve its outputs
as a diagnostic. Candidate-v2 uses method identity-candidate-v5.2 and new config:
for every retained position,preserve exactly its existing organization set and
prior exclusions. New-position affiliations still use cached authorship mappings
and conservative copy guards. Assert retained-position organization equality;
reuse unchanged R2 aggregates. No identity thresholds or decisions change.
This narrows the comparison to identity-attributable effects;Task3 is deferred.

### V5 multiple-account ambiguity regression

Final candidate-v3 (identity-candidate-v5.3;paper-mention-identity-v5.2) closes
a synthetic case:two direct raw ORCIDs on the same provider ID with compatible
names do not establish two people. Mark both account groups ambiguous rather
than splitting. Distinct raw identifiers plus incompatible independently aligned
bylines can support separate identities;all unanchored positions remain ambiguous.
No actual cached conflicting ID has multiple paper raw ORCIDs;this changes no
observed acceptance threshold or measured candidate population. Preserve v1/v2.

### Task2B amendment — bounded identity recovery and prospective references (2026-11-11)

The user authorizes targeted public enrichment and a new isolated candidate while
preserving v4, candidate-v3, all previous judgments and topic/application artifacts.
No Task3 affiliation enrichment, graph DB writes, production operations or push.
See WORK-2026-11-11-004 and `reports/quality-v5/task2b-v1/`.

Keep exact DOI agreement for identity construction. Seven proceedings/journal DOI
pairs have separate Crossref registrations and matching titles/bylines, but no
explicit deposited version relation. Preserve them as ambiguous mixed-version
metadata; no journal ORCIDs/affiliations are transferred to proceedings authors.
The singleton acquisition matcher now enforces DOI equality (method v1.1).

Extend the existing resolver, rather than substituting a parallel builder:

- A stable unconflicted provider ID can survive a full-given-letter boundary
  difference when all aligned official/raw bylines retain the ordered full letters
  and same surname. Do not omit middle tokens, substitute letters or merge IDs.
- Public ORCID person records may corroborate **explicitly declared** aliases for
  an otherwise unconflicted stable provider ID. Require hash-verified bytes,
  exact account path and agreement with all original profile ORCID observations.
  These owner declarations are construction evidence; upstream independence and
  correctness of every attached paper are not established.
- A missing selected provider ID can use a hash-verified cached alternate only
  with exact DOI/title/count, compatible uniquely aligned complete bylines,
  agreement of all nonmissing selected IDs, no duplicate positions and no
  source/alternate ORCID or name conflict. Preserve all contrary evidence.
  Use distinct locator-bound evidence IDs to retain the original batch record.

Retain existing affiliation sets/exclusions for retained positions; newly accepted
positions use original paper-specific mappings and copy guards only. Recompute
R7–R10 with the existing materializer. No source-corrected graph is justified yet.

Freeze one SRS assignment frame and a separately declared blocked pair frame before
recovery implementation, plus separate diagnostic samples. Construction metadata
has been exposed; no new independent labels exist. Blinded reviewer forms, source
packets, independence/adjudication requirements and a deterministic paired scorer
are provided, but AI/provider agreement cannot certify identity precision/recall.
Report unmeasured semantic metrics as null and preserve old audit judgments.

The initial Task2B candidate and replay have identical data and rankings but reveal
unstable reason-dictionary serialization in comparison reports. Preserve that
intermediate; final method `identity-candidate-v5.5` sorts the dictionaries and
binds additional transitive implementation hashes. This changes no acceptance
rule or counts. Promotion is not justified by coverage alone; the revised identity
population still cannot meet 80% affiliation coverage through enrichment alone.

### Task2C amendment — independent identity evaluation tooling and deferred promotion (2026-11-11)

The user authorizes auditing/scoring preparation, a practical local independent A/B
annotation workspace, bounded public evidence verification, three-way graph sensitivity
and Task3 input packaging. This does not authorize production replacement, graph DB
writes, topic/corpus changes, deployment or pushing. See WORK-2026-11-11-005 and
`reports/quality-v5/task2c-v1/` for measured evidence and exact checks.

Keep the Task2B frozen draw and original blank assignments unchanged. Scorer
`identity-evaluation-v2` corrects zero-TP F1, accepts explicitly complete empty
person crosswalks, and preserves descriptive partial-reference results while
population quality metrics/intervals stay null. Within-block pair estimates never
become global clustering estimates. Weighted coverage and raw-count conditional
Wilson intervals are distinguished from weighted totals and paired SRS bootstrap
intervals; sparse/boundary outcomes and evaluator/source error remain limitations.

Initial reviewer bundles contain official paper context and neutral source leads,
with no candidate predictions, provider profiles or other reviewer's answers.
Candidate claims are shipped only to the separate adjudication role and displayed
for a case after both submissions exist. Export hashes preserve original reviews;
strict person crosswalks and documented consensus/adjudication are required.
Two actual teammates may record consensus without fabricating a third reviewer.
Static local workflow separation is not authentication. AI assessments/adjudications
remain separate and cannot pass as human-reviewed references.

The bounded source inventory is not identity gold. Same-owner language variants,
provider duplicates, publisher bylines and alias construction evidence are explicitly
separated from independent paper/person ownership. No actual independent human
judgments exist in this session; no AI person votes or gold labels are invented.

Retain `release-identity-v5-503aafe10a31` only as the experimental development
foundation. Keep frozen v4 in production and preserve candidate-v3. No candidate
has demonstrated superior precision/recall or acceptable true merge/split risk.
Topology stability and increased accepted counts do not establish semantic accuracy.
Task3 receives versioned exact accepted/unresolved ledgers with explicit identity
ceilings; do not relax identity rules to meet an affiliation target. No Task3
organization/affiliation resolver change is included.

### D040 amendment — deadline quality sprint, supplemental Luna audit (2026-11-11)

The user's deadline sprint authorizes a bounded new relation-stratified diagnostic,
optional human packet, targeted metadata/topic review and local Explorer/report
clarifications. It does not require waiting for Task2C human exports and does not
authorize candidate promotion, production writes, frozen artifact replacement,
push or deployment. See WORK-2026-11-11-007 and `reports/final-quality-sprint/`.

Freeze eight accepted v4 edges per relation with seed 2026111107 and preserve
relation populations/inclusion probabilities. Use two fresh `gpt-6-luna` contexts,
reasoning `high`, for disjoint evidence reviews, plus one bounded metadata/topic
diagnostic context. These are AI assessments with shared construction caches;
no human gold, evaluator independence or overall graph accuracy is inferred.
Per-relation Wilson intervals condition on these judgments and exclude judge error.
The historical uniform release audit remains unchanged and separate. Optional
human forms use 20 prespecified random audit units plus six separate diagnostics.

Three topic-derived aggregates are challenged and one authorship remains unknown;
all raw judgments and coordinator dispositions are retained. These exposed cases
are development diagnostics only. No post-audit relabeling, threshold change,
identity repair or graph rebuild follows. The seven DOI cases still lack verified
equivalence; Task2B's exact-DOI guard already covers future acquisition. Safe changes
are coverage/denominator explanations, a bounded topic-coverage figure from frozen
analysis and qualification of identity-sensitive bridge shortlists. Historical
results, graphs, source caches and prior Task2D user edits are preserved.

## D041 — Human-review evidence distinction and flagged diagnostic supplement (2026-11-11)

For the optional deadline-sprint human packet, keep the existing `correct`,
`incorrect`, `unverifiable` vocabulary and CSV fields. The rubric must distinguish
a **source-consistent relationship** from an **independently verified
relationship**. An official positional byline aligned to an accepted OpenAlex
author ID is construction evidence, not independent proof that the canonical
researcher node represents the named person. `AFFILIATED_WITH` and the derived
`COAUTHORED_WITH`, `COLLABORATED_WITH`, `RESEARCHES_TOPIC`, and
`CONTRIBUTES_TO_TOPIC` claims inherit researcher-identity uncertainty. A
mechanically correct derivation does not validate its inputs. The existing form
cannot store source consistency and independent verification as separate coded
answers; its criteria and reviewer explanation therefore state this limitation.

Add every edge in the current `issues.json` ledger to both reviewers' dedicated
flagged diagnostic section, with overlapping random/risk tags retained and each
edge shown once. Preserve the existing frozen 80-edge sample, 20-case human random
draw and six risk diagnostics. Only the random tag contributes to probability
calculations; diagnostic-only cases are excluded. Keep AI concerns and their
source locators in separate post-blind views so initial decisions can be exported
before reviewers see the AI concerns. The issue file is the source of flagged IDs;
none are hardcoded in application logic. No human judgments are created by packet
generation. See [WORK-2026-11-11-008](work-log/2026-11-11-008-final-cleanup-submission-readiness.md)
and `reports/final-quality-sprint/`.

## D042 — Final exam phase: research-trend application on an enriched graph (2026-11-23)

The user supplied new final-exam requirements (10 points: enrichment, network
analysis, a knowledge-graph application with a ≤9B language model, and slides,
presentation and an arXiv report) due 20 December 2026, 23:59. They selected the
research-trend application and decided:

- the corpus stays AAAI and IJCAI 2021–2025 (13,617 papers); enrichment adds
  entities and relations about these papers only, with any source allowed;
- no training or fine-tuning; any suitable model with ≤9B parameters, not
  necessarily offline;
- quality evaluation stays AI-assessed, with the D040 labelling and integrity rules;
- the application scope can be large.

Consequences: graph v4 and its database, audit and reports stay frozen. A new
version, v5-enriched, keeps every v4 node and edge unchanged and adds a separate
enrichment layer. That layer has three labels (`Method`, `Task`, `Dataset`) and seven
predicates (`USES_METHOD`, `ADDRESSES_TASK`, `USES_DATASET`, `APPLIED_TO`,
`EVALUATED_ON`, `PART_OF`, `RELATED_TO`). This is the explicit decision `AGENTS.md`
requires for a schema change; the v4 five labels and ten predicates are unchanged.
v5-enriched loads into a new isolated Neo4j service. The Research Explorer is
extended instead of replaced. Defaults (models, thresholds, splits, milestones)
are in [the final exam specification](final-exam/specification.md); changes to
them are recorded here as dated D042 amendments. Rubric phrases that read as
translations are interpreted in [requirements](final-exam/requirements.md),
pending team confirmation. Recorded in WORK-2026-11-23-002.

## D042 amendment — Current models and strict parameter counting (2026-11-23)

At the user's request, the specification uses models current as of November 2026.
Extraction: GLiNER2.5 (`fastino/gliner2.5-base-v1`, 194M) by default, with
GLiNER-Relex (`knowledgator/gliner-relex-large-v1.0`, 467M) as the comparison.
Language model: chosen by experiment, as the user decided. Only checkpoints whose
total Hugging Face parameter count is ≤9.0B are eligible: Gemma-4-E4B-it (8.00B) and
Qwen3.5-4B (4.66B). Qwen3.5-9B (9.65B in total, including its vision encoder) is a
reference point. It is adopted only under the margin rule in specification §6.1
and a further recorded amendment. Parameter counts and licences were read from
Hugging Face model metadata on 23 November 2026.

## D042 amendment — Development-selected models for enrichment (2026-11-24)

The K1 experiment ran on the 100 development papers only
([k1-model-selection.md](../reports/enrichment-v1/k1-model-selection.md); WORK-2026-11-24-003),
scored against AI-assessed reference labels frozen before any model ran.

- **Language model: Qwen3.5-4B Q4_K_M** (the default in `ops/llm/`). It had the best eligible
  entity F1 and the best relation F1 among encoder-plus-SLM variants, ran about 2.4 times faster than
  Gemma-4-E4B-it and used less GPU memory. Qwen3.5-9B (reference only, 9.65B total) did not reach the
  specification §6.1 margin, so no model amendment is needed. The dev answer-accuracy arm of the rule
  cannot run until v5 exists; it is recorded as pending.
- **Candidate extractor: GLiNER-Relex-large**, replacing GLiNER2.5 as the default. Specification §4.2
  lets the development split pick the extractor. Encoder-only entity F1 was 0.556 against 0.468, and
  it stayed ahead after SLM verification. GLiNER2.5 stays as the documented comparison.
- Disclosed bias: prompts were tuned on development with Qwen3.5-4B in the loop; the other models ran
  the final prompts unchanged. Reference labels are conservative, so precision is understated for all
  systems. These are development comparisons, not quality claims.

## D042 amendment — Normalization fixes after the full-corpus run and extraction deviations (2026-11-24)

- `entities.entity_key` (trailing parenthetical acronym removed, letters split from digits) and a corrected plural stemmer in
  `textutil._stem` (-ies, -es; -ss/-us/-is kept) were changed after the full-corpus SLM run. They are generic text-normalization
  fixes, not thresholds, and dev scores are unchanged. They came from aggregate lists of frequent node names and a reviewer's
  duplicate-node report, not from item-level inspection of test-paper outputs; those aggregates include test-paper mentions, so test
  papers were not entirely unseen. Node counts before and after are in WORK-2026-11-24-004.
- Deviations from specification §4.2/§4.3: the SLM verifies candidates per paper (title and abstract), not per sentence, and `APPLIED_TO`
  and `EVALUATED_ON` are generated from the whole abstract. The same-sentence share is stored per edge and the audit samples
  same-sentence and cross-sentence edges separately.

## D042 amendment — Enrichment v2: rules and acceptance criteria declared before measurement (2026-11-25)

A reviewer asked for every open issue from the v1 E4 audit to be fixed as **enrichment v2**: a PART_OF rule, a
single-paper same-sentence rule for `APPLIED_TO` / `EVALUATED_ON`, and a linking guard, built in one rebuild (new
config `configs/enrichment-v2.json`, new graph version, new audit samples). Every v1 artifact (`enriched-c0f7d1dd4abd`,
`reports/enrichment-v1/`, the v1 audit) and the frozen v4 graph stay unchanged. WORK-2026-11-25-002 holds the record.

**Disclosure: these rules were motivated by v1 audit findings.** The error types (14 of 50 PART_OF edges wrong, 12 of 20
linking errors a page narrower than the entity, 32 and 4 relation edges) come from the v1 E4 audit, which used test
material. AGENTS.md forbids tuning against audit errors and then reusing that audit as independent evidence. So:

1. **Design material excludes every v1-audited item**: the 50 audited PART_OF edges and the 100 audited linked entities
   (`reports/enrichment-v1/audit/sample.json`), the papers shown in the audited relation items, and the 200 test papers
   for relation development. Relations are developed on the 100 development papers and their frozen reference labels
   (`data/manifests/enrichment-dev-labels-v1`).
2. **Measurement is on fresh samples** that exclude every v1-audited item (E4 v2 audit, below).
3. **Acceptance is declared here, before any development or non-audited measurement.** A rule that fails its own
   criterion is not adopted and is reported as a result. There is no second attempt on the same labels, and thresholds are
   not changed after labels are seen. Labels for development samples come from the building session, are AI-assessed,
   development material only, and are frozen (hashed and committed) before the rule is applied to them.
4. Development seed `2026112501`, audit seed `2026112502`; samples use the seeded hash ranking of `enrich.quality.draw`.
5. Targets are unchanged from v1: relation precision ≥0.80, linking accuracy ≥0.85, PART_OF ≥0.80 (v1: 0.694, supplementary
   v2 packet 0.720, linking 0.800).

**Rule A — PART_OF v2.** Fetch `P31` of every PART_OF target (and child) with the cached, rate-limited fetcher, plus
statement qualifiers (`P582` end time) and the reverse statements `P355` and `P527`. A statement is kept only if the target
is an organization of an allowed kind (`P31` or a superclass at limited depth reaches an allowed organization class, and no
excluded class: index, ranking, list, stock exchange, Wikimedia list item), has no end time, and does not conflict in
direction (reverse statement present, or an implausible type order). Where both properties exist `P749` is preferred.
Consortia, associations and joint or former memberships are removed from PART_OF and, only if the criterion below
passes, represented by a separate predicate `MEMBER_OF`. The exact class lists are written into `configs/enrichment-v2.json`
**before** the development sample is drawn and labeled.
- *Development sample*: 50 PART_OF edges drawn from the 1,129 v1 edges minus the 50 audited.
- *Adopt PART_OF v2 iff* the kept-edge precision point estimate is at least **0.85** and at least **70%** of the
  development edges labeled correct are kept (so the rule cannot pass by deleting nearly everything). Wilson intervals
  and the recall loss are reported either way. If it fails, the v1 PART_OF rule stays and the failure is reported.
- *Adopt `MEMBER_OF` iff* the rule yields at least **15** such edges on the full graph and at least **0.85** of up to 20
  non-audited candidates (all if fewer) are correct as "the first organization is a member of the second". Otherwise
  those edges are only dropped from PART_OF.

**Rule B — single-paper same-sentence relations.** Keep the current rule for pairs with at least two supporting papers
(marked `support_rule: "two_or_more_papers"`). Add pairs with exactly one supporting paper only when both endpoints are
entity nodes and the extractor found both in the same sentence, marked `support_rule: "single_paper_same_sentence"`,
`support_count: 1`. No new SLM run: `paper-relations.jsonl` already stores `same_sentence`.
- *`APPLIED_TO` development check*: paper-level precision against the frozen dev reference labels, same-sentence against
  cross-sentence predictions, with the K1 lenient matching rule (`enrich.scoring`). *Adopt iff* same-sentence precision is
  at least **0.80** and at least **0.15** above cross-sentence precision.
- *`EVALUATED_ON`*: the 100 development papers hold only one same-sentence `EVALUATED_ON` prediction, which cannot decide
  anything. A supplementary development sample of **30** same-sentence paper-level `EVALUATED_ON` relations (both endpoints
  entity nodes, fewer than two supporting papers, papers outside the development, test and audited sets) is labeled by the
  building session ("the shown abstract supports the relation") and frozen first. *Adopt iff* at least **0.80** are correct.
  The development cross-sentence figure is reported for context.
- Each predicate is decided separately.

**Rule C — linking guard.** Reject an otherwise accepted link when the page title, after removing a trailing parenthetical,
has at least one normalized token that the entity name lacks while containing every token of the name (the page is narrower
than the entity), unless the name is an initialism of the title. The v1 guards stay. A guard on "the lead defines a narrower
subtype" is **not implemented**: no deterministic lexical form was designed on development material, and it stays an open
option for later work.
- *Development sample*: 60 linked entities drawn from the v1 linked entities minus the 100 audited, labeled "right concept /
  narrower / broader / wrong" and frozen first. *Adopt iff* the accuracy of the kept links is at least **0.85** and at
  least **65%** of the correct links are kept. The number of links lost, and node counts before and after (a link change
  changes QID merges), are reported. As an informational check the guard is also run on the eight accepted dev links in
  `reports/enrichment-v1/link-dev.json`.

**Smaller items.** Entity keys that carry two types (61 in v1) are listed in `reports/enrichment-v2/type-conflicts.json`;
typing is not changed. `ResNet` and `ResNet-50` stay separate nodes: a family and a variant are different entities.

**E4 v2 audit (fresh samples only).** PART_OF kept edges 50 (excluding the 50 v1 items); `MEMBER_OF` up to 30; new
single-paper same-sentence `APPLIED_TO` up to 100; every new `EVALUATED_ON`; linking 100 (excluding the 100 v1 items).
Primary relation rule: the shown paper supports the relation. A and B overlap on 20% (all items when an axis has 50 or
fewer), C adjudicates, unclear is excluded from the primary figure and counted as incorrect in the sensitivity. The sample
and packets are frozen, hashed and committed before any judgement; the building session does not judge. Evaluator working
directories, Codex sessions and subagent transcripts are archived immediately. Unchanged axes are carried over from v1 and
labeled as such.

### Outcome of the enrichment v2 criteria (2026-11-25, same amendment)

Measured on development material outside every v1-audited item, with labels frozen and committed before each rule was applied
(`reports/enrichment-v2/dev/`, `reports/enrichment-v2/*-check.json`, `relation-rule-decision.json`):

| Rule | Declared criterion | Result | Decision |
| --- | --- | --- | --- |
| PART_OF v2 | kept precision ≥0.85 and ≥70% of correct edges kept | 0.778 (28 of 36 decided), 28 of 29 correct edges kept | **not adopted**; v1 `PART_OF` stays |
| `MEMBER_OF` | ≥15 edges and ≥0.85 of up to 20 candidates correct | 85 edges; 18 of 18 decided (2 unclear) | **adopted** as an additional predicate |
| single paper, same sentence, `APPLIED_TO` | dev same-sentence precision ≥0.80 and ≥0.15 above cross-sentence | 0.452 against 0.258 | **not adopted** |
| single paper, same sentence, `EVALUATED_ON` | ≥0.80 on a supplementary dev sample | 23 of 24 (pool had 24, not 30) | **adopted**: 27 new edges |
| linking guard (narrower page) | kept accuracy ≥0.85 and ≥65% of correct links kept | 0.821 (46 of 56), 46 of 47 correct kept | **not adopted**; v1 links stay |

Process notes. (1) Before any label existed, the PART_OF rule was changed twice because the unlabeled reason counts showed it over-fired:
the type-order check and the consortium check were restricted to the parent's direct instance-of classes (closure made a ministry a
"department" and Fraunhofer a "voluntary association"). Both changes are in the git history before the labels. (2) The `APPLIED_TO`
criterion compares paper-level precision with the conservative dev reference labels (84 relations labeled against 182 extracted), a
different scale from the E4 abstract-support rubric; an informational sample of 30 on the E4-style rubric scored 29 of 30 after the decision
and was not used for it. Whether to re-declare an `APPLIED_TO` criterion on the E4-style scale is a separate user decision that would need a
new amendment and new development labels. (3) `MEMBER_OF` was adopted on its own criterion while PART_OF v2 failed, so the 85 pairs carry
both predicates in the v2 graph; `docs/graph-schema.md` says so. (4) The linking development errors were mostly exact-title pages of a
different sense (Distributed learning, Crossover, Data augmentation), which a title-token guard cannot catch; a lead-based guard is an open
option. (5) The v2 graph is `enriched-827be09bc987`, built from the cached v1 inputs (no SLM run); rebuilding v1 with the same code reproduces
`enriched-c0f7d1dd4abd` exactly.

## D042 amendment — Enrichment v3: post-hoc adoption, APPLIED_TO re-declared on the audit scale, MEMBER_OF re-adjudication (2026-11-25)

Status: declared 2026-11-25, **before any v3 measurement** (no new label, sample or audit item exists when this is committed). The
user approved it after a separate reviewer session checked [WORK-2026-11-25-002](work-log/2026-11-25-002-enrichment-v2.md).

**What happened, stated plainly.**

1. **The v2 absolute criteria failed, and the reviewer judged them badly chosen.** PART_OF v2 and the link guard each improved on the
   v1 behaviour yet were rejected only for missing an absolute bar, and the single-paper `APPLIED_TO` bar was unreachable on the scale
   it was measured on.
2. **PART_OF v2.** On the same 50 development edges the v1 rule scored 0.592 (29/49 decided) and the v2 rule 0.778 (28/36 decided),
   keeping 28 of 29 correct edges (0.966). It missed the absolute 0.85. The v1 bug stays live in `neo4j-enriched`: 36 organizations
   are PART_OF "S&P 500", 14 "Dow Jones Industrial Average" and 2 "Forbes Global 2000".
3. **Link guard.** On the same 60 development entities the v1 rule scored 0.783 (47/60) and the guard 0.821 (46/56 kept), keeping 46
   of 47 correct links (0.979). It missed the absolute 0.85. The gain rests on four lost links (one right, three not), so it is small.
4. **`APPLIED_TO`** was measured against conservative development reference labels (recall-style: many correct relations count as
   misses), while `EVALUATED_ON` was measured on the E4 scale ("the shown abstract supports the stated relation"). 0.80 was
   unreachable on the first scale (informational E4-style sample after the decision: 29/30).
5. **`MEMBER_OF`.** Raw A/B kappa was 0.144. Adjudicator C was the same family as A and sided with A on all 14 disputes (12 were
   ELIXIR national-node items); B alone gives about 18/30. Because PART_OF v2 was not adopted, the 85 consortium pairs carry both
   PART_OF and `MEMBER_OF`.

**Decisions.**

- **PART_OF v2 rule: adopted on a relative criterion that is post hoc.** The criterion is "beats the v1 rule on the same development
  edges and keeps at least 95% of correct edges". It was chosen **after** the v2 development results were seen; those results
  (`reports/enrichment-v2/part-of-dev-check.json`: 0.778 against 0.592, 0.966 retained) satisfy it, and nothing is re-measured. The
  rule and class lists are the unchanged v2 ones (`configs/enrichment-v2.json`, order of checks unchanged). Consortium and
  association parents move from PART_OF to `MEMBER_OF`, so each pair carries exactly one of the two edges; non-organization, index,
  list and ranking targets and end-dated statements are dropped; `P749` is preferred; direction conflicts are resolved.
- **Link guard: adopted on the same post-hoc relative criterion** (0.821 against 0.783, 0.979 of correct links retained; unchanged
  guard `narrower_page`, `reject_narrower_page=True`, no fallback to another page).
- **`APPLIED_TO` single-paper same-sentence: re-declared on the E4 scale after the first result was seen.** Before any labeling: a
  fresh development sample of up to 40 candidate edges (single supporting paper, both endpoints entity nodes in the same sentence)
  drawn with seed 2026112503 from candidates whose paper is outside the 100 enrichment development papers, the 200 test papers and
  every paper in a v1 or v2 audit or development sample, excluding the 30 informational items. They are labeled **not by the building
  session** but by one fresh `claude-opus-5-5` subagent in an isolated directory with only the packet and the labeling guideline, on
  the E4 relation rubric. Adopt iff at least 0.80 are correct, unclear counted as incorrect for this decision. If fewer than 20
  candidates are available the rule is not adopted (too few to decide). The sample and packet are frozen, hashed and committed before
  labeling, and the labels are committed before the decision is computed. If adopted, the new edges carry
  `support_rule: "single_paper_same_sentence"` and `support_count: 1`; if not, v2 `APPLIED_TO` stays.
- **No threshold, class list or guard changes after this amendment is committed.** If one is needed, stop and report.

**What is and is not evidence.** Because the PART_OF and link criteria were chosen after the development results and the `APPLIED_TO`
criterion was re-declared after its first result, **the development checks are not evidence for v3.** The only accuracy claims for v3
come from a fresh E4 v3 audit on items nobody has seen: not v1-audited, not v2-audited, not in any v1, v2 or v3 development sample, and
not among the 30 informational `APPLIED_TO` items. The resulting figures are reported pass or fail against the original targets
(relation precision ≥0.80 with PART_OF 0.80, linking ≥0.85) whether or not they favour the rules.

**E4 v3 audit design (declared now).**

- Axes: PART_OF v3 kept edges, 50; `MEMBER_OF`, up to 30 excluding the 30 v2-audited pairs; linking v3, up to 100; `APPLIED_TO`
  single-paper new edges, up to 100 if adopted. Where fewer fresh items exist than asked, all are taken and the shortfall is reported.
  Seed 2026112504. Samples and packet hashes are committed before any judgment.
- Every item is judged by both A (fresh `claude-opus-5-5` context) and B (fresh `codex exec`, model recorded as logged), which
  allows Cohen's kappa **per axis**. **C, the adjudicator of disagreements, is a different family from A** (a fresh `codex exec`
  session separate from B's). C and B share a model family, which can favour B's reading; this is reported. The building session
  does not judge.
- Unclear is excluded from the primary figure and counted as incorrect in the sensitivity, as in v2. The single-paper rule: the
  shown paper supports the relation.
- **`MEMBER_OF` v2 re-adjudication:** the 14 v2 disputes go to the non-Claude adjudicator with the same packet. The v2 `MEMBER_OF`
  figure is then reported under three readings, A+C(Claude), A+C(non-Claude) and B alone; the original v2 figure stays in place.
- Axes whose rule v3 does not change (entities, paper edges, `RELATED_TO`, `EVALUATED_ON` single-paper 27) are carried over from v1
  and v2 and labelled so.

**Post-hoc adoption paragraph for the report.** A reviewer judged the v2 absolute criteria badly chosen. The PART_OF and link rules are
adopted on a relative criterion decided after the v2 development results were seen, and the `APPLIED_TO` criterion was re-declared on the
E4 scale after its first result. v3 accuracy therefore rests only on the fresh audit.

### Outcome of the enrichment v3 amendment (2026-11-25, same amendment)

- **Adopted:** the v2 PART_OF rule and the narrower-page link guard (post hoc, relative criterion) and single-paper same-sentence `APPLIED_TO` (38 of
  40 correct, 0.95, on the fresh E4-scale development sample, labels written by a fresh `claude-opus-5-5` subagent and committed before the decision).
  Config `configs/enrichment-v3.json`; graph `enriched-cb371912e308`; schema `0.4.0-enrichment`.
- **Fresh E4 v3 audit** (`reports/enrichment-v3/quality.md`): `PART_OF` 39/41 decided (0.951), 9 unclear (0.78 with unclear as incorrect, below 0.80);
  linking 68/76 (0.895, above 0.85); single-paper `APPLIED_TO` 59/60 (0.983); `MEMBER_OF` 13/13 decided with 13 of 26 unclear.
- **Limits.** The adjudicator (C) is the same model as B, so on `MEMBER_OF` and `PART_OF` it followed B's cautious reading; the report shows A-alone and
  B-alone figures. Fewer fresh items existed than requested on three axes (linking 76 of 100, `MEMBER_OF` 26 of 30, `APPLIED_TO` 60 of 100). The v2
  `MEMBER_OF` result (29/29 with the Claude adjudicator) is 19/30 with unclear counted as incorrect under the non-Claude one; no channel judged any
  `MEMBER_OF` item incorrect, so the evidence is of ambiguity about what "member of a national node" means, not of wrong edges.
- **Not changed:** no threshold, class list or guard after the amendment; v1, v2 graphs, audits and v4 untouched.

## D042 amendment — GraphRAG community hierarchy, review fixes and index rules (2026-11-25)

In M2 (`WORK-2026-11-25-004`), S3's level-1 contracted Leiden partition at resolution 0.25 barely coarsened N1 (3,029 → 2,973) and collapsed N2's core into one community of 1,837 of 2,047 organizations, so the S3 level-1 hierarchy is not usable as-is for GraphRAG. Recorded before generating GraphRAG reports:

- **Research-graph community hierarchy (for GraphRAG):** Build an undirected weighted co-occurrence graph of all 2,020 `Method`, `Task`, `Dataset`, and `Topic` nodes (edges weighted by shared distinct papers: 16,072 edges, LCC 2,016 nodes).
  - **Level 1 (coarse super-communities):** Leiden modularity (`RBConfigurationVertexPartition`, `resolution = 1.5`, `seed = 17`) on the LCC → **18** level-1 communities.
  - **Level 0 (fine leaf communities):** Recursive Leiden (`resolution = 1.2`, `seed = 17`) on the induced subgraph of each level-1 community with ≥25 nodes → **148** strictly nested leaf communities (**114** with ≥5 members, **73** with ≥10 members).
- **People and organization communities (kept from S3):** Retain N1 headline Leiden (`res = 1.0, seed = 17`, generating reports for communities with `size >= 50`, 89 communities) and N2 headline Leiden (`res = 1.0, seed = 17`, generating reports for communities with `size >= 10`, 15 communities; exposing `res = 0.8` and `1.2` as alternative partitions instead of the collapsed 0.25 level 1).
- **Minimum report threshold & grounding:** Generate community reports via `Qwen/Qwen3.5-4B` (`qwen3.5-4b-q4_k_m`, `enable_thinking: false`, `temperature: 0`, `seed: 0`, strict JSON schema) from structured graph inputs only for communities meeting size thresholds (research L1 ≥ 5, research L0 ≥ 5, N1 ≥ 50, N2 ≥ 10). Every cited paper ID and numeric figure in a report is checked against its input; failures retry once and are otherwise dropped and logged.
- **Embeddings:** Keep `sentence-transformers/all-MiniLM-L6-v2` (384-d, 22M, Apache-2.0, already used in v4/enrichment).
- **Analysis v2 review fixes (`configs/analysis-final-exam-v2.yaml`):** Application dashboards and RAG tools read `reports/final-exam/analysis-v2/` (v1 outputs preserved untouched): lift-ranked subject PPR with declared minimum paper counts, government-body exclusion with research guard in `PART_OF` roll-up, `"organization-anchored communities"` naming with `large` (>100) and topic disambiguation, single LCC `mode="zero"` clustering definition, N3 `in_corpus_citations` + sparsity note, and descriptive trend wording + display-only alias map.

## D042 amendment — K1 answer arm, citation labelling, post-hoc literature check, release redaction (2026-11-26)

Recorded in `WORK-2026-11-26-001`.

- **K1 answer-quality arm.** Protocol `configs/k1-answer-v1.yaml`, committed before any run: the qa-eval-v1 S4 pipeline and scorer on
  the 19 kept development questions; only the model changes. Result (development figures): Qwen3.5-4B 0.502, Gemma-4-E4B-it 0.469,
  Qwen3.5-9B (reference) 0.634. The 9B meets the §6.1 10-point margin at every hash seed (+0.112 to +0.152). **No model change:** §6.1
  also requires the team to accept the "9B" argument (9.65B total). That is a user decision, not yet taken.
- **Scorer determinism.** The qa-eval-v1 resolver iterates a Python `set`, so its scores depend on `PYTHONHASHSEED`. The frozen harness
  is not modified. K1 figures are written under `PYTHONHASHSEED=0`, and the spread is reported for K1 and as a dated note for qa-eval-v1.
- **Citation labelling (product, after qa-eval-v1).** `rag-answer-v4` and `rag-local-answer-v3`: aggregate claims point to `[step N]`.
  `evidence-labels-v1`: only a paper returned as its own row (`papers` tool) or as an abstract excerpt (local search) is a citation;
  other papers are "papers in this result". qa-eval-v1 is unchanged and carries a dated note. The faithfulness verifier now drops an
  unclosed parenthetical from list heads.
- **Supplementary literature-supported precision.** A post-hoc, AI-assessed check on existing qa-eval-v1 raw outputs only (S2 vs S4,
  hop-1/2 list items, 60 per system), reported next to the graph-agreement scores, never in their place.
- **Data release redaction.** The release bundle (`ops/release/build-data-release.py`) replaces the 14,222 `inferred_topic` evidence
  excerpts in graph v3 (abstract sentences) and 6 generated entity descriptions that quote abstracts with SHA-256 hashes. The build
  fails if any verbatim 10-word abstract window remains. Publication and a licence for project-authored data await the user.
- **v4 Explorer.** The focus label is now guaranteed in dense hub layouts (a second placement pass may overlap node discs), and the v4
  baseline specs refuse a backend that does not read the verified v4 graph. The baseline images are unchanged: they were captured
  against the production API on 11 November (110/166 nodes/edges), and refreshing them is a user decision.

## D042 amendment — K1 model decision, tracked abstract evidence, licences and draft data release (2026-11-26)

Recorded in [WORK-2026-11-26-002](work-log/2026-11-26-002-final-non-report-fixes-release.md). User decisions on the four open items from WORK-2026-11-26-001:

- **K1: keep Qwen3.5-4B.** Although `Qwen/Qwen3.5-9B` met the §6.1 development answer-accuracy margin (0.634 against 0.502 for `Qwen/Qwen3.5-4B`, +0.132 across all 20 hash seeds), its total parameter count is 9.65B (above the strict ≤9.0B eligibility rule). **Qwen3.5-4B** (4.66B total) remains the chosen language model; **Qwen3.5-9B** stays the **parameter-scale reference** only.
- **Abstract text in tracked files: accept and document.** Keep the 50 existing tracked v1–v4 audit and topic-review files unchanged (frozen receipts bind their bytes; no history rewrite). Those files contain abstract text or excerpts of papers whose abstracts are publicly available on the AAAI and IJCAI proceedings sites, retained strictly as audit evidence. **No new** abstract text may be committed to Git, and the public data release excludes all abstract text.
- **Licences: MIT for code, CC BY 4.0 for project-authored data.**
  - Repository code is licensed under the MIT License ([`LICENSE`](../LICENSE), `Copyright (c) 2026 Research Trend Navigator contributors`).
  - Project-authored data (enrichment entities/relations, analysis outputs, QA benchmark questions/references, evaluation results, and project-authored descriptions) is licensed under CC BY 4.0 ([`LICENSE-DATA.md`](../LICENSE-DATA.md)). Third-party data retains its own terms: OpenAlex (CC0 1.0), ROR (CC0 1.0), Wikidata (CC0 1.0), English Wikipedia lead excerpts (CC BY-SA 4.0 with per-record URL, revision ID and attribution), and AI-generated text explicitly labelled `"AI-generated from graph data"`.
- **Publish: push `main`, then create the data release as a draft.** Push `main` to `origin` after all verification checks pass, rebuild the data release bundle with the CC BY 4.0 / MIT licences, and create the GitHub release `data-v1` as a **draft** (`--draft`, not published).


## D043 — Production Navigator model exception and deployment (2026-11-29)

- User authorized deployment to the existing Azure VM and Cloudflare Pages project.
- OpenRouter's live model catalog has no `qwen/qwen3.5-4b` endpoint. The user explicitly chose `qwen/qwen3.5-9b` through `OPENROUTER_API_KEY` as a **production-only exception**. Its 9.65B total parameters exceed the course ≤9B limit; this deployment does not satisfy that K1 constraint.
- Qwen3.5-4B remains the selected course model; frozen evaluations, scores and cached demo provenance stay unchanged. The production model is identified separately through runtime metadata and deployment documentation. No new benchmark result is claimed.
- Use a new restored enriched database volume and immutable Navigator artifacts; retain the existing v4 production volume, image, artifacts and protected configuration for rollback. No v4 graph/audit/report files are edited.
- Related work: [WORK-2026-11-29-001](work-log/2026-11-29-001-production-deployment.md).

## D044 — Ask conversations: model scope check, minimal history, 50K-token limit (2026-11-29)

The user asked that unrelated messages stop getting research answers (decided by a language model, not rules), that Ask keep a very small conversation history, and that each conversation be limited to 50K tokens.

- **App only.** The new layer is `src/scientific_network/rag/conversation.py`, called by the Navigator service. `answer.stream_ask`, which the benchmark calls, and its prompts are unchanged; no frozen score or recorded demo changes.
- **Scope check.** One call reads the message alone and returns research question, small talk or out of scope. A failed call lets the message through. Other messages get a new response type, `mode: "chat"`: a short model reply with no graph search, plan, faithfulness badge or evidence, labelled as not based on graph data. A reply with a number other than 2021 or 2025, or no reply, becomes a fixed text.
- **History.** The browser sends the previous research question (as rewritten) and at most three names from its last result step, never answers, rows or off-topic messages. A second call rewrites a follow-up as a complete question; the app shows "Read as: …" and offers to ask the typed words instead. A rewrite that adds a number found in neither the message nor the history is dropped. Suggested follow-ups, examples and chosen candidates send no history. One earlier question replaced three and then two after the local model picked the wrong turn.
- **50K means total tokens:** prompt plus completion of every model call made for the conversation, retries included. Recorded answers use none. A new question is accepted only while 12K is left; the largest measured question used 10,814. This is a margin, not a proven bound.
- **Where it is enforced.** The server stays stateless: it reports usage as calls finish and refuses a request whose reported total leaves less than the reserve. The browser keeps the total. This limits conversation length. It does not protect cost: a new conversation starts at zero and a client can report any number.
- Not deployed. Production would add one paid call per research question and a second for follow-ups; Qwen3.5-9B through OpenRouter is untested with these prompts.
- Related work: [WORK-2026-11-29-002](work-log/2026-11-29-002-chat-history-and-token-limit.md).

## D045 — Tiered tests and a test-only request limit (2026-11-29)

The user asked for faster, tiered tests without rate-limit pauses.

- `EXPLORER_TEST_RATE_LIMIT_MAX_REQUESTS` replaces the per-client limit of 180 requests a minute on a test server; 0 turns it off. It is **ignored when `EXPLORER_PRODUCTION=true`**, both when settings are loaded and again where the limit is applied. The production default and compose file are unchanged.
- `apps/research-explorer/scripts/run_tests.py` defines the tiers `quick`, `browser`, `live` and `v4` and reports what a run left out. It starts its own servers on free ports and does not manage containers.
- Playwright no longer reuses a running server unless `PLAYWRIGHT_REUSE_SERVERS=1`, and its default UI port moved from 5173 to 5175: a reused server had let a stale API into a run, and another project uses 5173.
- CI workflows are unchanged. Related work: [WORK-2026-11-29-004](work-log/2026-11-29-004-tiered-tests.md).


## D046 — Ask correctness: attribution, whole-population counts, answers from rows, follow-ups (2026-11-29)

The user asked for Ask to be made correct and usable. App behaviour only: graph v4, graph v5, configs, `qa-eval-v1` outputs and `demo-cache.json` are unchanged.

- **Attribution.** A paper counts for an organization only when an author listed it on that paper (the `affiliation_observations` triples). Several organizations on a paper count once each; counts are of distinct papers and coverage (13,181 of 13,617 papers) is stated. The researcher-level join is never used as a substitute. Without the index, the question is reported as unavailable. Index v2 adds who listed each organization on each paper; with v1, organization counts are the same, a co-author breakdown is disclosed as such, and paper-filtered organization collaboration is unsupported.
- **Counting and metrics.** Counts and rankings cover the whole matching set before the list is cut. The requested measure orders the result; a measure that is not available is explained and no other one replaces it.
- **Plans.** Years and venue stated in the question are kept, including a venue written with its year. An open range ("since 2023") is not closed by the plan. A plan that cannot answer as asked runs nothing in its place; the old neighbourhood and rising-method fallbacks are gone.
- **Answers.** Rankings, comparisons, counts, paper lists, neighbourhoods, paths and trends are written from the rows, in English or Vietnamese. A model writes only what needs prose, and a failed check falls back to the rows.
- **Follow-ups.** Replaces D044's one-question history: up to three successful questions with IDs, names, order, metric and filters, never answers or rows. Entries shown after a short ranking are marked and are used only when a place is named. "The second one" is resolved by counting in code. The browser sends one question to a server that returns no context, because the earlier API refuses more.
- **Prompt versions:** `rag-plan-v5` (and `-retry`), `rag-answer-v6`, `rag-local-answer-v5`, `ask-follow-up-v2`. A Vietnamese instruction is added to community synthesis only for Vietnamese questions.
- **Benchmark scope.** `qa-eval-v1` results (2026-11-25, commit `36f0a65`) describe that code and those prompts. `qa-eval` calls the same pipeline, so a run on current code would be a different system; none was run and no new score is claimed. `configs/qa-eval-v1.yaml` and the evaluation reference queries are unchanged.
- **Recorded demos.** New recording `demo-cache-v2.json` (local Qwen3.5-4B, LLM cache off, `enriched-cb371912e308`, scripted demo questions only). The app prefers it and falls back to v1. It was recorded before the last plan-repair and follow-up fixes of this decision.
- **Models.** Unchanged: course and local configuration Qwen3.5-4B (`configs/rag-v1.yaml`); production Qwen3.5-9B through OpenRouter under D043. The new prompts were not run on the production model.
- **Not deployed.** `backend/config.py` changed, so the runtime-contract fingerprint changed: automatic delivery must refuse the new image until an operator approves a coordinated release.
- Related work: [WORK-2026-11-29-005](work-log/2026-11-29-005-ask-stabilization.md).

## D047 — Ask is one bounded tool-use loop with one writer and one result contract (2026-11-30)

The user asked for a simpler, general chatbot with no pipelines or behaviour that depend on how a question is worded. App behaviour only: graphs v4 and v5, configs, `qa-eval-v1` outputs, `demo-cache.json` and `demo-cache-v2.json` are unchanged.

- **One loop** (`rag/agent.py`). The model reads the message, a short structured history and the tool list, then replies with tool calls, "answer", a clarifying question or a refusal. Calls are validated and run, and their results go back to the model. Bounds: 5 replies, 8 calls (4 per reply), 120 s. One call does what the scope call, follow-up rewrite, parser and planner did (D044, D046). This replaces `planner.py`, `executor.py`, `answer_format.py`, question-shape routing, plan repairs, per-question-type answers and code that counted "the second one". No agent framework was added.
- **Tools** (`rag/catalog.py`): 11 read-only tools with typed parameters. An ID must come from a tool result or the conversation. Retrieval for broad questions is two of these tools; the local and global modes only require one of them to run.
- **Argument repairs.** General rules about how arguments are written, never about the question, each stated in the step's note where it changes what is computed: a bare ID is completed when only one known ID ends that way; filter IDs are filed by their own kind; an argument one level off (inside or beside `filters`) is moved; a list copied from the rows shown of a longer result, with or without the entity the search started from, means the whole result; a venue filter applies only if the venue is named in the message or conversation; in a growth comparison, a first year that leaves nothing before the split is read as the split year. The last three can misread an unusual intent, which is why they are disclosed.
- **One writer** (`rag/answer.py`). One prompt for every result and language. Numbers, names, citations, step references and row correspondence are checked against the results. An answer over non-empty rows must also name a row or give one of its values. A rejected answer is rewritten once; then the rows are laid out from their column definitions. The checks are lexical and cannot prove a sentence.
- **Result contract.** Each result carries its title, columns, chart description, graph nodes (role, metric, value, path position) and typed edges: stored, read from the shown papers (`paper_affiliation`), or counted by the query (`computed`, with any joint restriction). Stored organization links beside a filtered count are labelled as whole-corpus. The browser draws tables, charts and graphs from these fields alone.
- **Metric corrections.** Trend measures use only the requested period. A count-growth filter uses counts. A share with a zero denominator is undefined, not zero. Organization-scoped researcher shares use per-paper attribution above and below the line. Citation counts are read only when needed.
- **History and limit.** Up to three turns with IDs, names, order, restrictions and the calls that ran; no answers, rows or values, so a follow-up has to query again. The 50K limit stays. The reserve for one more question is raised from 12K to 20K because the largest measured question used 17,154 tokens; it is a margin, not a bound.
- **Prompt versions:** `ask-agent-v1`, `ask-answer-v1` (and `-retry`).
- **Cost, measured on the course model** (local Qwen3.5-4B, `enriched-cb371912e308`): on the same 17 turns, mean model calls went from 3.00 to 3.06, mean tokens from 2,093 to about 5,800, and median time from 3.5 s to about 7 s (slowest 31 s). The old figures buy less: 15 of its 17 answers were laid out by code, and several were wrong. Hosted production cost per question will rise.
- **Benchmark scope.** `qa-eval-v1` describes commit `36f0a65`. Its older grounding checker is kept in `evaluation/legacy_grounding.py`. No benchmark was run and no new score is claimed.
- **Recorded demos.** `demo-cache-v3.json`, recorded from this code (LLM cache off, scripted demo questions only). The app prefers v3, then v2, then v1. Prompt wording and argument repairs were adjusted while checking these demos and two sets of development questions, so none of them is independent evidence.
- **Models.** Unchanged. The new prompts have not been run on the production Qwen3.5-9B.
- **Not deployed.** Needs the coordinated release described in `ops/azure/navigator-deployment.md`, section 5.
- Related work: [WORK-2026-11-30-001](work-log/2026-11-30-001-ask-agent-loop.md).

## D048 — Redacted public data release and verified Neo4j import (2026-12-02)

The user requested correction and publication of the initial `data-v1` draft. The public export is
derived from `enriched-cb371912e308` and retains the original graph fingerprint and stable IDs. The
release manifest records a separate fingerprint of the redacted base layer and a checksum of the
compressed public graph. The `--public-manifest` import checks both and accepts the redacted topic
evidence schema. The canonical loader continues to require topic excerpts and the original fingerprint.

The release scan checks overlapping ten-word windows from the corpus. Exact known paper titles are
allowed in bibliographic fields. Generated descriptions with matches are replaced by hashes. Source
graphs, audit and evaluation artifacts stay frozen, and the source-specific licences still apply.

Make `data-v1` point to the exact release-builder commit. The data release runs independently of
the Azure API and Cloudflare Pages deployment workflows on `main`.

Related work: [WORK-2026-12-02-001](work-log/2026-12-02-001-public-data-release.md).

## D049 — Ask planning, grounding and evidence improvements (2026-12-06)

**Status** in progress. The user approved the [Ask improvement plan](final-exam/ask-improvement-plan.md).
The [audit](final-exam/ask-audit-2026-12-06.md) identified contradictions between answers and
their evidence, among other issues. W0 froze the blind suite and reproduced the unchanged
runtime baseline at local commit `d06ab74`. Measurements and checkpoints are recorded in
[WORK-2026-12-06-003](work-log/2026-12-06-003-ask-improvement.md).

W1 makes evidence selection explicit. Code uses the model's valid selection in
the order given, removing duplicates. A selection is valid when every number
names a successful, nonempty result other than a name lookup. The final payload
reports invalid numbers when the server uses the fallback. A later result
supersedes an earlier result in that fallback only if the tool, anchor, grouping
and measure match and the later scope preserves the earlier filters and period.
A path view draws the primary chain. Count rankings keep only computed support
edges. Representative papers are available in the inspector.

The selected result determines the primary evidence view. Layered and path
layouts require cross-column edges. A one-anchor neighborhood uses a radial
layout. Other connected shapes can use 45 bounded force iterations with anchors
held fixed. The layout allocates room for node radii and routes an obstructed
link along a quadratic arc. The render check measures intersected dots and
overlapping dots on desktop and phone, with a separate same-column check for
layered and path layouts. It records the historical 1 px horizontal count for
comparison. Grouped bars use the minimum scale bound of `1e-6` per measure.
The existing caps of 32 graph nodes, 90 edges, 8 line series and 3 compared bar
measures still apply. In a full yearly paper count, omitted years within the
same explicit period of at most 31 years are shown as zero. This rule requires
the returned row count to equal the total and applies to paper counts only.
Historical results use their original dependency-based selection because their
answers were written with that selection and carry no authoritative step list.

On 7 December the review found `is_core` expectations the tools could never
produce and an overly literal full-period filter check. Based on aggregate
counts alone, a mechanical script derived `holdout-v1.1` by removing that key.
The original `holdout-v1` stays frozen. The scorer uses the corpus year bounds
as defaults for missing bounds, so an explicit full period and omitted bounds
are equivalent and a narrower period still fails a full-period expectation.
This applies to both suites and the stored recordings. The runner checks the
expectation vocabulary and reports pending capabilities by key.

The enriched and base graphs are read-only for this revision. The course model remains
Qwen3.5-4B. Outstanding stages and their measurements will be recorded here as they pass.

The user accepted the W1 `cmp-1` shortfall on 7 December. The
`w1-dev-acceptance` replay selected share after the paper-count, citation and
share calls. W2.2 adds the intent sketch and W2.5 checks result coverage.
The `w1-review-dev` replay selected the broader step 3 in `collab-3` even
though the topic-filtered step 4 succeeded. This is open for W2.5. The user
authorized carrying it forward after reporting the result.
The W1 review dev run scored 36/67 structurally (W0 runs scored 35, 38 and
38) and 65/67 on render. Its two render misses were the selection issues above.
The two-size visual checks reported no layout defects across 429 dev edges.
The revised blind holdout scored 11/40 structurally and 40/40 on render.

On 7 December, R2 rebuilt from W1 on `ask-w2b`, using `ask-w2` at
`b1d9390` as a source of code. The fresh W1 dev control reproduced all
67 structural verdicts. Mention linking was tried in isolation and reverted
after both presentations failed the execution gate. The W3 port and later
stages await review. The [R2 checkpoint](work-log/2026-12-06-003-ask-improvement.md)
records the one-slot results and the restored runtime.

R3 requires a substantive query before the Ask writer can answer. Successful
name lookups remain available as candidates and the planner can try once more
within the existing budget. Neo4j and the fixture backend apply direction
only to directed predicates. The orientation of canonically stored
`COLLABORATED_WITH` and `COAUTHORED_WITH` pairs has no query meaning.

R3 accepted JSON name matches with separate ID and display fields, then the
W3 tool port with the W1 decision envelope. The grammar separates growth
aggregate arguments from ordinary counts and constrains graph ID prefixes.
The gate admitted the B retry at 38/67 against A′ at 40/67. The three repeats
each scored 40/67 with identical plans. The [R3 checkpoint](work-log/2026-12-06-003-ask-improvement.md)
records the dev-only measurements and open follow-up restrictions.

R4 gives the follow-up planner a bounded JSON record built from the earlier
answer's executed calls. Filters are serialized ahead of long anchor lists.
A truncated anchor set is represented by its size. Carried graph IDs are
verified, and the planner chooses which constraints carry forward. The
existing turn and conversation caps still apply. R4 passed the dev gate
and remains on `ask-w2b` for independent review.

R5 C tried one reconsideration before a zero-step clarification or decline,
plus one canonical-English retry after an empty non-English lookup. The
second candidate rejected a valid continuation before trying a query. C
was reverted under the pre-tool refusal gate. R4 remains the accepted
runtime, and the intent and coverage trial awaits review.

R6 recognizes a selected single-subject trend plotted as paper counts as
Year rows when it contains one nonnegative integer count per requested
calendar year. The count series and independent Neo4j year aggregation
agreed for the dev example. Share plots, incomplete periods, multiple
subjects and unselected steps do not qualify. The scorer commits are
`b74b1d9` and `7711ae2`. The selected subject must match the expected subject. Old and new scorers replayed the same stored inputs and renderer,
with aggregate-only output for `holdout-v1.1`. The three held-out structural
counts stayed at 11/40, 11/40 and 4/40, respectively. No live held-out run.

The R6 reviewer accepted C and carried `conv-A-4` forward as a known
pagination failure. The execution gate now uses the combined count of
answerable zero-step failures and forbids any case with previous tool
steps from losing all of them. D and E failed their bounded trials and
were reverted, leaving C as the accepted runtime.

R7 tested grouping and entity coverage without a row-kind or measure
sketch. Remaining gaps added a limitation sentence and kept the original
outcome. Both candidates exceeded the C token allowance, and the retry hit
the conversation cap. The next trial exposed one typed pagination action
for the latest ranking, including an aggregate offset. The model also
chose replay for scope edits, which lost venue and year filters. Both
trials were reverted. C remains the accepted runtime.

On 7 December 2026, R8 ran the accepted C runtime on OpenRouter `qwen/qwen3.5-9b` for one 67-turn dev diagnostic at US$0.038936633. This is production-model evidence outside the course limit under D043.

On 7 December 2026, R9 changed two Ask regression rules. A year dimension
needs selected rows or a selected series covering the requested years for
each requested group, defaulting to 2021–2025. Yearly-count equivalence uses
the same requested bounds. A dependency counts toward structural assertions
when the call consumes the earlier set through a full `$step` reference or
by passing the set as entity or filter IDs. When old traces lack the IDs
needed to prove a dependency, the scorer leaves it uncredited. The visual
check still uses the trace links to identify contextual edges.

`dev-v1` remains frozen. The committed derivation creates `dev-v1.1` from
it, with these AI-assessed changes based on the meaning of the questions.

- `conv-C-3` is stricter. “They” refers to the authors of the first paper
  discussed in the preceding turns. A selected paper query must filter on
  that author set and return at least one different paper. A subject search
  alone cannot resolve who wrote the other papers.
- `sector-1` is looser. The question asks for yearly paper counts comparing
  industry and academia. A result showing the two complete series supports
  that comparison even if it also shows other sectors. A result missing
  either of the two requested series cannot answer it.
- `entity-2` is looser. The question asks what contrastive learning is
  used for. Direct task evidence and relevant excerpts can both support a
  description of its uses. The selected evidence still has to cover the
  named contrastive-learning entity.
- `count-1` is looser about presentation. The question asks for the number
  of papers in the collection. A selected query reporting the population
  total over the full collection supports the answer even if it also
  lists example papers. Filtered populations and sample row counts cannot
  substitute for the collection total.

**W2 accepted by the user on 7 December 2026.** R9 measured 47/67
structural on each of three `dev-v1.1` repeats, against the 90% exit target.
Row kind matched 150/177 (85%) against the 95% target. Open W2 cases are
`conv-B-2`, `conv-D-3`, `rank-org-2`, `informal-1`, `edge-3`, `conv-A-4`
(paging), `collab-3`, `cite-2` and `conv-C-1`. The `count-2` writer defect
moves to W4. W7 retains result handles and pagination. The intent sketch
and coverage round remain reverted after two failed gated attempts.
Evidence is in the [R6 and R7 checkpoints](work-log/2026-12-06-003-ask-improvement.md#2026-12-07t2052480700--r7-checkpoint-completed)
and under `reports/runs/WORK-2026-12-06-003/r6/` and `r7/`.

On 7–8 December 2026, R10 on `ask-w4` committed the regression gate, writer-metrics and
writer-replay scripts (`a28aeba`, `7bb45ab`, `765ad19`). Both W4 writer implementations
(Step F1 `fdedfcf`/`11ee8ba` and Step F2 `ab0556f`/`4d139ae` for `ask-answer-v2`) failed the
writer gate after their bounded retry (`f2` missed `<5%` fallback at `4/67 = 5.97%` with `0`
misattributed values and `0` false rest/N-of-M claims; `f2-retry` regressed to `17/67`
fallbacks and hit the 50K cap on `conv-A-5`) and were reverted (`b7d64c7`, `7f14ec1`), keeping
the runtime identical to `main` (`a4a3375`). Blinded AI-assessed prose evaluation (two
Independent evaluators, 96.23% agreement) rated `r9/final` at 40/53 and 39/53 correct and
complete, versus 30/53 and 28/53 on the reverted `r10/f2` candidate (`count-2` gained; 12 lost
mostly from single-item rankings). See [R10 checkpoint](work-log/2026-12-06-003-ask-improvement.md#2026-12-08t0004460700--r10-checkpoint-w4-tooling-kept-f1--f2-reverted-after-bounded-retries-partial).

On 8 December 2026, R11 on `ask-w4` added list-coverage (`min(3, rows_shown)` entities/values on rankings/trends/lists) and writer-token tracking (`30116f1`), landed Step G1 (`558947d`: column meanings, `rows_shown` = UI table size separated from `rows_total`/`rows_in_prompt`, writer table-size ban, code `truncation_footer`, `count-2` `population_papers`, per-kind fallback), and landed Step G2 (`ec524e7`, `ask-answer-v2`). **W4.2 plan deviation:** R10 showed Qwen3.5-4B cannot reliably select item count or align multi-row/year references, so code deterministically renders `min(rows_shown, 5)` items (`render_step_items`, keying `series` by explicit `year` with missing years marked `missing`), while the writer outputs only a 1–2 sentence placeholder lead checked under a per-step `anyOf` JSON schema; text answers (`search_text`, `search_communities`) remain prose (`ask-answer-v1.1`). All structural and writer gates passed (`r11/final` ×3: `47/67` × 3 structural, `65/67` × 3 render, `4,010` median tokens [+12.26%], `25.37%` writer share, `0` misattributed, `0` false claims, `0` list-coverage failures, `1.49%` fallbacks), and `count-2` stayed fixed; however, blinded AI-assessed prose evaluation scored **28/53** and **27/53** (`κ=0.9109`) against reused `r9/final` (`40/53` and `39/53`), below the `>= 39` / `>= 38` acceptance threshold due to 4B lead-placeholder mis-mapping and omitted per-year breakdowns on `profile`/`trend`. W4 is recorded as **not accepted** and left committed on `ask-w4` (`ec524e7`) for reviewer disposition before W5 (`rag-v2`). See [R11 checkpoint](work-log/2026-12-06-003-ask-improvement.md#2026-12-08t0124510700--r11-checkpoint-w4-g1--g2-pass-structuralwriter-gates-prose-evaluation-not-accepted-ask-w4-at-ec524e7).

R12 tested free prose followed by code-rendered items for multi-row
rankings, comparisons, series, paper lists and neighborhoods. Profiles,
paths, single-row results and text retrieval kept prose only. This was a
trial alternative to W4.2 because the 4B writer misbound placeholders and
dropped list items. The retry passed the mechanical gates at 47/67 with
one fallback and zero raw labels or misattributions, but both fresh
AI-assessed evaluators scored it 34/53. Their required minima were 39 and
38 from R9. H1 was reverted in `6fe5432`. G1 remains the W4 runtime, with
H0's metrics and consistent prose bundles. W4 has a remaining prose and
raw-label shortfall. R13 is W5 `rag-v2`, pending review.

On 8 December 2026, R12b superseded R12's prose decision. The earlier
comparison mixed evaluator families and bundle formats. Two independent
`gpt-6.2-sol` evaluators at medium effort graded a shuffled pool of R9,
G1 and H1-retry using identical canonical inputs and one rubric.
AI-assessed correct and complete (A/B, out of 53) was R9 30/30, G1 26/25
and H1-retry 27/28. Pooled agreement was 138/159 (κ=0.768). The
predeclared threshold was 29/53 for each evaluator. H1 remains reverted
and the conditional live repeats were skipped. G1 remains on `ask-w4`,
with its raw-label gate failure open for review. The gate tooling and
stored measurements are unchanged. See the [R12b checkpoint](work-log/2026-12-06-003-ask-improvement.md#2026-12-08--r12b-pooled-prose-comparison-completed).

On 8 December 2026, R13 compared R9, H1-retry and H2 in a fresh blind
batch (seed 1301, 53 questions per system). Two independent
`gpt-6.2-sol` evaluators at medium effort gave AI-assessed complete
counts of 27/29, 26/27 and 25/28, respectively. Pooled agreement was
141/159 (κ=0.801). H2 missed the minimum of 26/28. Both candidates met
the R9-minus-three band and tied at 26.5. The recorded tie-break selected
the earlier qualified H1-retry runtime, restored in `129000f`.

W4.2 uses short checked prose and deterministic items for multi-row
results. The earlier placeholder writer misbound values and omitted
rows. H2's scoped caveats, tie expansion and absence check remained a
measured alternative. Its retry passed both mechanical gates and cut
median lead prose from 40 to 25 words, with rows named in the lead
falling from 63.8% to 21.3%. H1's accepted prose shortfall is 1 and 2
answers against pooled R9 and 16 and 15 against the plan's 42/53 target.
The committed closing runtime passed both mechanical gates in all three
live repeats, with 47/67 structural, 65/67 render, 67/67 identical plans,
one fallback per run and zero raw labels, misattributions or false
table claims. W4 closes on `ask-w4` for reviewer merge.
The H1 sample still loses ties at the cut, leaves some scope implicit
and can claim a dataset intersection is empty without measuring it.
W5 should distinguish evidence drawn from individual communities,
retrieve thematic evidence for overview questions, and preserve the
method, task and claim roles carried by the source evidence. See
[R13 receipts](../reports/runs/WORK-2026-12-06-003/r13/).

On 8 December 2026, R14 built `rag-v2` with 81,005 abstract windows
covering all 13,608 papers with abstracts in the text source. The cached
MiniLM revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` is pinned.
The CPU build took 721.6 s. The vector and FTS files total 132.3 MiB;
the prospective v1-plus-v2 artifact payload is 183.2 MiB.
`rag-v1` passed a byte-for-byte checksum comparison.

The [registered retrieval protocol](final-exam/rag-retrieval-evaluation.md)
covered four global-family QA development questions, including one trend
question, and four Ask text cases. The fifteen QA global test questions
remain outside this measurement. Macro Recall@10 was 3.12% with v1,
3.24% with v2 vector, 2.46% with first-pass hybrid and 2.88% with the
phrase-aware retry. The retry improved hybrid retrieval and reduced its
median latency from 130.3 to 83.8 ms. Its recall still fell below v1 on
the registered frame, so the hybrid switch cannot pass the R14 gate.
Both live candidates passed the general and writer gates at 47/67
structural. In each blind batch, both evaluators scored one fewer text
answer as correct and complete on hybrid than on the R13 baseline.
Restored the v1 Ask path in `7e6243d` and kept the v2 index build, hybrid
search and offline measurements. W5.3 can test linked-entity retrieval
before top-up, W5.5 still needs scoped community synthesis, and the
W5.6 reranker remains optional. See
[R14 receipts](../reports/runs/WORK-2026-12-06-003/r14/).

On 8 December 2026, R15 registered [retrieval protocol v2](final-exam/rag-retrieval-evaluation.md#r15-protocol-v2)
in `462f4ee` before measurement. R14 retained its original record.
Recall@10 on the large R14 reference sets had a low ceiling, and
its four global or aggregate questions required broader synthesis.
The 40-question R15 frame measures local text retrieval with graph
proxies and pooled, blinded AI-assessed chunk judgments.

Graph-guided v2 cleared the offline adoption rule with proxy P@10
51.25% versus 27.50% for v1, and judged nDCG@10 0.900 versus 0.669.
The paired difference was +0.231 (95% bootstrap CI [+0.134, +0.330]).
The two evaluators agreed on 97.9% of 1,221 pooled items (κ=0.961).
Ask's linker returned the template subject first in 35/36 cases. The
scoped pass requires the resolved subject links before a corpus
top-up, with shared MMR and a two-chunk limit per paper across passes.

The first guided live candidate passed both mechanical gates, but the
AI-assessed prose comparison missed the v1-minus-two rule for evaluator
A. Complete answers were 22/19 for v1 and 16/17 for v2 (A/B). The
bounded evidence-packing retry passed both mechanical gates with 47/67
structural and 65/67 render. Its 40 answers and frozen paired pool are
complete. The specified Codex workspace ran out of credits before any
retry verdicts were returned. `bb4a19c` restored v1 for Ask while keeping
the guided retriever and offline evaluation. Retry scoring and live
stability remain open. See
[R15 receipts](../reports/runs/WORK-2026-12-06-003/r15/).

On 8 December 2026, R15 retry grading completed (`sha256sum -c r15/retry-prose.sha256`
8/8 OK). Two fresh independent `research` subagent teams blindly graded the frozen
80-item retry pool (`AI-assessed`, pooled agreement 75/80 = 93.75%, κ=0.8846):
`rag-v1` scored 25/40 and 25/40 `correct_and_complete`, while the guided retry
(`e9ae248`) scored 22/40 and 25/40. Evaluator A missed the predeclared `>= 23`
(`rag-v1 - 2`) minimum (`accepted: false`). Ask stays on `rag-v1` (`bb4a19c`),
and the conditional `--runs 3` dev repeat was skipped. Per-case analysis showed
`text-2` (*"hallucination in language models"*) failed under guided retrieval
because `find_mentions` linked `"language models"` (`method:Q3621696`) while
leaving `"hallucination"` unlinked, over-scoping first-pass search.

On 8 December 2026, R16 implemented and adopted **W5.5 hierarchical parallel
global search** on `ask-w5` (`3cd47f3`, `12faa24`), preserving `rag-v1` local
search. A 12-question `global-dev-v1` benchmark (`6eef79671ee2...`) plus 3 dev
cases established baseline latency (**27.427 s** all-question median, **30.089 s**
`search_communities` median, p95 **58.673 s**) and **0.125** mean whole-corpus
Level-1 coverage. Selecting all 16 Level-1 research reports for whole-corpus
queries, Level-0 child communities for linked subjects, parallel `ThreadPoolExecutor`
map batches bounded by local model slots (2 locally), and typed community-scoped
numbers cut median global latency to **21.685 s** (`search_communities` **23.154 s**,
p95 **45.669 s**), raised whole-corpus L1 coverage to **1.000** (16/16), and
improved **AI-assessed** blinded prose `correct_and_complete` from **2/15 & 2/15**
to **5/15 & 5/15** (`28/30 = 93.33%` agreement, `κ=0.8522`). All live `dev-v1.1`
closing repeats (`r16/closing` ×3, 1 slot) passed both mechanical and writer gates
(`47/67 × 3` structural, `65/67 × 3` render, `67/67` same-plan, `0` raw labels /
misattributions / false claims / list misses, `6/201` fallbacks). Single-GPU
bandwidth sharing keeps 2-slot global median at ~21.7 s (vs the plan's 8–10 s
target). See [R15/R16 log](work-log/2026-12-06-003-ask-improvement.md).

**2026-12-08 — Reviewer correction to R16 coverage claim:** In R16,
`l1_coverage = 1.000` measured only input reports read by the map step. Because
R16 capped each batch of 8 at 4 claims, at most 8 communities (of 16 L1) reached
the writer, yielding `findings_coverage = 0.500` on whole-corpus queries and
`answer_coverage = 0.250` on `v1` (`0.1562` on `v2`). Prose graders also
flagged stripped scopes, community paper totals attached to sub-entities, and
loose second `search_communities` comparison queries. Additionally, the two
`collab-2` fallbacks per `r16/closing` run were valid grounding rejections where
the writer attached `5` to the wrong researcher (`Yixin Liu`).

On 8 December 2026, R17 implemented and adopted global-search completeness and
grounding fixes on `ask-w5` (`2dd6497`, bounded v1 retry `f03e045`) after
freezing the 12-question `global-dev-v2` confirmation set (`01119f4`,
`cf7f96dc6228...`, seed `1702`) and adding `findings_coverage`,
`answer_coverage`, and `stage_timings_s` to `ask_global_eval.py` (`19c4b34`).
R17 switches map to a compact 1-item-per-report schema (`GLOBAL_MAP_V5_SCHEMA`,
keeping up to 16 L1 and top 12 L0 reports), renders every surviving community in
code with clean titles and closed-set typed numbers from report/community fields,
checks prose sentences against sub-entity number misattribution
(`check_community_number_attribution`), and resolves two-sided comparisons
deterministically against L1 titles and top entities. Across 2-slot `v1` / `v2`
benchmarks, whole-corpus `findings_coverage` and `answer_coverage` rose to
**1.000** (`0.9720` / `0.8889` across all global turns), median latency fell to
**14.927 s** (`v1`, target `<= 15 s` met) and **17.868 s** (`v2`; `15.548 s`
combined vs `23.147 s` for `w55`), and blinded **AI-assessed** `correct_and_complete`
counts (54 items, 96.30% agreement, `κ=0.9301`) rose from **2/27 & 2/27** (`0/12
& 0/12` on `v2`) to **22/27 & 20/27** (**9/12 & 9/12** on `v2`, `κ=1.0`). All
three live `r17/closing` repeats (1 slot) passed both gates (`48/67 × 3`
structural, `64/67 × 3` render, `67/67` same-plan, `0` raw labels /
misattributions / false claims / list misses, `9/201` fallbacks). One footer
detail remains open: `findings_count_footer` reported mapped `side_counts`
rather than post-filter returned row counts on `gdev2-cmp-1..3`.

**2026-12-08 — R18 community grounding accepted.** Check numbers against
sentence-local community IDs and titles, with comparison clauses and
sub-entity checks preserving ownership. IDs, ordinals and hierarchy levels
are labels. The compact findings writer synthesizes the selected claims
while code renders the typed numbers. On the two global development sets
fallbacks decreased from 16/27 to 2/27, whole-corpus answer coverage stayed
1.000, and median latency went from 15.548 to 12.803 seconds. The same-batch
blind AI-assessed complete counts were 9/27 and 8/27 for R17 and 10/27 and
10/27 for R18 (pooled κ 0.927). Incorrect counts went from 0 and 0 to 2 and
3. The registered prose rule and both dev gates passed. Local text retrieval
continues to use `rag-v1`. See the [R18 log](work-log/2026-12-06-003-ask-improvement.md).

**2026-12-08 — W7 remains open after R18.** The frozen `conv-dev-v1` suite
(`1dc98a4`) rose from 5/18 passing follow-ups to 10/18 in both W7 attempts.
The bounded retry added support for the full remaining ranking and four of
five ordinal references. It also treated two requests for the next ten as
requests for the entire remainder. Its existing dev score fell to 47/67
from 48/67 and `conv-A-5` lost all tool steps. Both W7 commits were reverted.
The accepted R18 global writer and the conversation suite and replay tooling
remain on `ask-w5`. The frozen dialogue evidence is retained for review.

**2026-12-08 — R19 evaluation correction.** `conv-dev-v1.1` changes only
the first question of `tied-researcher`. The generator selects the
unfiltered, selected researcher publication-count ranking from the R18
baseline where displayed rank two has more than one row. Dongxiao He and
Warut Suksompong both have 29 papers. The new question specifies the measure.
The follow-up and every assertion retain their original bytes. On replay
the changed conversation is omitted when its original question differs.

The R18 `a-v2` recording preceded the retry implementation, so
`global-dev-v2` is no longer a clean confirmation set. Future global work
needs a fresh frozen set. The same R17 answers received 22 and 20 complete
judgments from the earlier evaluator family and 9 and 8 from the R18
family (AI-assessed). Compare counts only within one pool and one evaluator
family.

**2026-12-08 — W7 closed without adoption.** R19's first attempt scored
10/18 and the retry 16/18 on `conv-dev-v1.1`, against 6/18 on the fresh
baseline and the 90% adoption requirement. The retry passed the latency
gate but regressed two existing dev conversation cases and introduced
one writer grounding failure. All trial runtime changes were reverted.
The corrected dialogue suite and replay receipts are retained.

Under the user's delegated authority the reviewer approved, for R20,
the single `qa-eval-v1` test run on the final code, re-recording demo
cache v4 while preserving v3, and the paid regression on
`qwen/qwen3.5-9b`. That run must pin Prime Intellect on flex, disable
provider fallback, enforce a hard cap of 350,000 total tokens in code
and verify the served provider from usage data. R19 used only the local
4B development model.

**2026-12-08 — W8 release documentation, frozen runtime `fc7ef31`.**
W1 aligned the writer, tables, charts and graph on selected answer steps.
W2 retained the rebuilt planner with mention linking, lookup safeguards,
follow-up constraints and collaborator/set handling. W3 added profiles,
yearly series, sector and all-subject filters, path alternatives and
community ordering. W4 retained short checked prose with code-rendered
items, meanings and per-kind fallbacks. W5.1–W5.3 built and evaluated the
pinned `rag-v2` corpus index and hybrid/guided retrieval offline. W5.5,
R17 and R18 adopted parallel Level-1 maps, one typed finding per report,
two-sided resolution and sentence-local grounding. W6 retained the typed
tool catalog, bounded observations and versioned planner and writer
prompts. The placeholder writer, coverage-sketch planner, live W5.3 switch,
multilingual W5.4 embedding change, W5.6 reranking and W7 were left out.
W7's last trial showed paging and ordinal references were feasible
(6/7 and 5/5), but regressed `conv-C-1` and `conv-C-2` and added one
misattribution. Conversation grounding and pagination therefore remain
limited. Local text search continues to use `rag-v1`.

| Stored evidence | Structural | Median / p95 latency (s) | Median / p95 tokens | Writer or prose evidence |
| --- | ---: | ---: | ---: | --- |
| W0 baseline, original dev scorer, ×3 | 35/67, 38/67, 38/67 | 5.120 / 13.430 | 5,547 / 13,324 | Historical structural baseline |
| W1, original dev scorer | 36/67 | 4.784 / 23.665 | 4,315 / 14,153 | `cmp-1` remained open |
| W2 R9, `dev-v1.1`, ×3 | 47/67 each | 4.279 / 14.048 | 3,572 / 11,562 | Accepted shortfall against the 90% target |
| W4 R13, `dev-v1.1`, ×3 | 47/67 each | 4.418 / 13.402 | 3,463 / 12,729 | 1/67 fallback each, zero raw labels, misattributions or false table claims |
| R18, `dev-v1.1`, one slot | 48/67 | 4.605 / 13.277 | 3,446 / 12,708 | 0/67 fallbacks, zero raw labels, misattributions or false table claims |
| R18 global, two slots, 27 turns | Whole-corpus answer coverage 100% | 12.803 / 24.559 | — | 2/27 fallbacks, down from R17's 16/27 |

AI-assessed complete answers in the R13 blind pool were 26/53 and 27/53
for the accepted W4 writer, against 27/53 and 29/53 for R9 (pooled κ 0.801).
The R18 blind pool gave 10/27 and 10/27 to the global retry, against 9/27
and 8/27 for R17 (pooled κ 0.927). Compare AI-assessed counts only within
one pool and evaluator family. `global-dev-v2` was exposed before the R18
retry, so future global work needs a fresh confirmation set. The metric
and benchmark-version changes above limit direct W0/W1 comparisons with
later dev results.

**2026-12-08 — W8 release evidence.** All measurements use the
`fc7ef31` runtime. The local 4B dev comparator recorded 48/67 structural
passes, 64/67 render passes, 0 writer fallbacks and 0 misattributions.
The single production-model diagnostic completed 67 dev turns with
47 structural passes, 67 render passes, 2.481/4.809 s median/p95 and
3,745/6,140 median/p95 turn tokens. The public endpoint list selected
`primeintellect/flex` at US$0.039/M input, US$0.057/M output and
US$0.035/M cached input. All 157 responses confirmed Prime Intellect,
flex and `qwen/qwen3.5-9b`. The provider billed US$0.010274846 for
250,460 prompt and 21,738 completion tokens, within the 350,000-token
cap. All 87 schema responses passed local validation. There were no
parse failures or schema repairs. The general gate failed because
`edge-1` answered from corpus scope without querying it. The writer gate
failed at 7/67 fallbacks, driven by rejected out-of-row names, numbers and
step references. Neither finding established a necessary runtime change.
The 9.65B model remains production-only.

The literal `holdout-v1` preflight refused its 18 obsolete `is_core`
assertions before inference. The single live run used the same 40
questions in the same order with the already-versioned `holdout-v1.1`
correction. Its aggregate structural result is 12/40 (30.0%).
Per-question payloads were kept blind.

Cache v4 records seven demos and passes JSON and SSE cache checks
under the frozen loader's staged lookup name. The tracked v3 cache
is byte-identical. The local artifact export has 51 manifest entries
and 53,473,838 payload bytes, including the affiliation index v2 and
the active `rag-v1` vector store. R21 needs the coordinated section 5
rollout and must stage v4 under the frozen cache lookup name with
matching artifact hashes.

The one-time **Ask v2 (post-evaluation revision)** run covered all 69 kept
`qa-eval-v1` test questions with the local 4B, one slot and the LLM cache
disabled. It reused the S4 adapter and scored with `36f0a65`. Factual
mean was 0.4405 [0.3362, 0.5432] against the frozen 0.4273
[0.3132, 0.5403], with hop means 0.8597/0.3680/0.2030 against
0.4190/0.2532/0.6466. Mean factual/global latency was 7.401/10.240 s
against 9.780/20.778 s. The v2 automatic faithfulness flag was 69/69
against 60/69. It reflects the current checked output or code fallback
contract, so it cannot establish semantic accuracy. The frozen v1 run
had some cache reuse. These test results did not inform changes to Ask.

For the new candidate, independent fresh GPT-6.2-Sol medium contexts
applied the frozen citation and pairwise rubrics, with a fresh same-model
adjudicator. They judged 0/25 supported citations (Wilson 95% CI
[0.0000, 0.1332]) and 61 wins, 1 tie and 28 losses in 90 global
appearances (29/45 position-consistent wins). Candidate-only A/B κ was
0.2147 for citations and 0.8931 for global pairs. Frozen v1 reported
9/25 supported, 47 wins, 14 ties and 29 losses, and 22/45 consistent
wins. The v1 and v2 figures are AI-assessed from different evaluator
batches and families. They are descriptive and do not establish a
change in prose quality. The v1 artifacts are unchanged.

**2026-12-08 — R21 reviewer note.** The frozen 0/25 citation score uses
an abstract-support rubric. A/B returned unclear on 24/25 and 18/25
and unsupported on 1/25 and 2/25. The sampled claims are rendered
graph rows whose in-collection citation counts cannot be checked
against abstracts. The supplementary mechanical check, with no AI
judgments, confirmed 25/25 graph papers, 25/25 rendered row identities
and 25/25 exact citation counts against distinct citing papers in
`enriched-cb371912e308`. The original score stands.

Three-hop factual mean fell from 0.6466 to 0.2030. The measured overall
means remain 0.4273 and 0.4405, with overlapping intervals. No tuning
followed the test. The reviewer approved release with two known 9B
limitations: 7/67 writer fallbacks and a tool-free reply on `edge-1`.
The fallbacks rendered verified rows, with zero measured misattributions,
false table claims and raw labels. The runtime is frozen except for the
OpenRouter Qwen3.5-9B route pinned to Prime Intellect flex with no fallback.

**2026-12-08 — Ask v2 live.** Azure Actions run `48032700046` activated
`4657675`. The existing Cloudflare Pages project deployed the same commit.
The 51-file Navigator bundle uses affiliation index v2, `rag-v1` and
demo cache v4 at the frozen lookup name. Neo4j and Caddy kept their
containers and volumes. Six smoke checks used 22,944 tokens across 12
verified Prime Intellect flex responses. CAS returned 576 and IJCAI 2023
reinforcement learning returned 12. The follow-up listed the 2024 CAS papers
and added an all-years total. That scope error is one smoke failure and
falls below the rollback threshold. The reviewed writer remains frozen.
See the [production receipt](reference/navigator-ask-v2-production-2026-12-08.json).

**2026-12-08 — R22 reviewer release rule and capability protocol.**
The reviewer found that R12–R19 pushes updated Pages while Azure API
deploys failed the disk gate and lacked a guest receipt. Pages and API
therefore served different revisions from 7 to 8 December. Future pushes
and releases that touch API workflow paths belong to the reviewer, after
checking that the API deployment can succeed.

The exploratory 24-question audit is AI-assessed and excluded from the
new suites. `2450c82` froze 36 development and 12 confirmation questions
with different seeds and wording. Country gold counts use independent
read-only Cypher, joining the per-paper affiliation projection to graph
organization metadata and counting distinct papers. The candidate derived
country counts from the same per-paper attribution semantics. It measured
13,181 of 13,617 papers with a country through an observed affiliation,
and 2,047 of 2,312 organizations with country codes. The counts are lower
bounds. `7d788e4` normalized venue spelling in raw traces before measuring
the candidate, without changing either suite.

**2026-12-08 — R22 reverted under the registered gate.** The baseline
passed 2/36 capability questions with 10 substitutions. Trial
`4c665c7` passed 7/36 with six substitutions. The first-round decoding
schema omitted the scope record, so it could not enforce unsupported
conditions. Retry `cf832f1` wired the record into the grammar, reused
resolved country codes, and passed 12/36 with one substitution. It
declined all author-position and citing-direction cases correctly, but
classified the single-country counts as multi-country restrictions and
could still accept organization-year rows for country-year questions.
All four multi-country development cases got generic refusals.

Dev structural was 45/67 and 30/67 against 48/67. Median dev latency
rose from 4.6045 s to 6.0570 s and 5.6365 s. Both writer gates passed.
Dialogue follow-ups were 5/18 and 3/18 against a fresh 5/18 baseline.
The one final-candidate confirmation was 4/12 with one substitution,
below the 9/12 and zero-substitution requirements. Runtime returns to
`ef15686`; both frozen suites, the generator and the mechanical
evaluation are retained. No deployment followed this experiment.

**2026-12-08 — R22b reverted under the conversation gate.** `f9cce21`
froze `capability-confirm-v2` with 12 new questions, seed 409227 and
independent read-only Cypher expectations. Its SHA-256 is
`76b04ef9c5abe6a7693ff17679477116e86a88b989cfe00c52cbf584fca13419`.
`capability-dev-v1` stays frozen. The trial used an English and Vietnamese
lexicon, a sourced ISO 3166-1 table, code-side scope writes, and explicit
declines for unsupported conditions. Country counts and canonical pairs used
distinct papers linked through recorded author–paper–organization affiliations.
The planner grammar and ordinary system prompt stayed byte-identical.

The first trial and retry passed 26/36 and 32/36 on capability development,
against 2/36. Substitutions fell from 10 to zero in both. The retry passed
the single confirmation at 9/12 with zero substitutions. Country rankings
still failed all four development cases and the confirmation case. Standard
dev scored 47/67 and 48/67 against 48/67. Both general and writer gates passed,
with zero misattributions and fallbacks. Median latency rose by 2.06% and
1.20%, below the 10% cap. Both trials passed 5/18 dialogue follow-ups against a
fresh 6/18. `paper-scope-2` selected an organization ranking for a paper-list
request. The same subject also appeared as `method_all`, which the frozen
`keep_subject` check does not recognize. `7c8f046` restores the runtime
byte-for-byte to `db38a21`. The generator, suites and measurements remain.

**2026-12-08 — R22c stopped at the offline replay gate.** `14c1e15`
froze the 12-question `capability-confirm-v3` set, seed 764231,
before the trial. SHA-256 is
`654c81b242b8a4016a5d43684021ecff10943789ee1c14837112495ec517a7af`.
The candidate at `b98df41` kept the R22b rewrite behind the planner.
All 149 first request bodies matched `db38a21` byte-for-byte. All 86
writer requests on turns with no detected condition matched after
preserving inherited sector behavior on `conference-page-2`.
The six detector firings all named sectors explicitly.

The registered replay matched 33/36 capability expectations with zero
substitutions. Three country rankings had no stored calls in R22b:
`country_rank-1`, `country_rank-2` and `country_rank-4`. Earlier R22
recordings have calls for those cases under the earlier grammar.
The registered replay uses the R22b records. No live check or
confirmation ran. `54e366a` restored the baseline runtime. The
offline harness, evidence and unused confirm-v3 set remain available.

**2026-12-08 — R22c live close-out under the reviewer coverage rule.**
`da282dc` accepts the earlier baseline capability plans for gaps in the
R22b recording. Both recordings lacked calls for three country rankings.
The revised offline gate passed with 33 matched capability cases, zero
mismatches or substitutions and three coverage gaps. All 149 first planner
and 86 unaffected writer requests remained byte-identical.

The single one-slot run passed capability dev at 34/36 and confirm-v3 at
10/12, each with zero substitutions. Standard dev passed both gates at
48/67. Its 4.9830 s median was 8.22% above the 4.6045 s baseline. Dialogue
passed 5/18 against 6/18. The only changed follow-up, `paper-scope-2`,
received different planner input. The prior turn had the same first request
but its live plan omitted the stored `method_all` filter and explicit limit.
The follow-up selected an organization aggregate instead of a paper list.
The dialogue exception requires byte-identical follow-up input, so the
candidate was reverted in `c2fa77c`. The runtime matches `db38a21` and
confirm-v3 is spent.

**2026-12-08 — R22d adopted under the all-round parity and live gates.**
All-round replay (`ask_scope_replay.py`) against `db38a21` established 0
round-1 differences (149/149), 0 round-2+ differences (97 dev + 36
dialogue rounds), and 0 writer differences (57 dev + 29 dialogue) on
turns with no detected condition; `paper-scope-1` ran in `rounds=1`
under identical round-1 prompts. `12b645b` gated code-side scope
execution and post-processing behind `Conditions.active`, verified 36/36
capability replay identity with `b98df41` (33/36 matched, 0
substitutions, 3 coverage gaps), and passed the one-slot live gate:
`conv-dev-v1.1` 6/18 (4.08885 s median), `dev-v1.1` 48/67 with both gates
passing (4.33 s median, `-5.96%` vs baseline, 1 fallback = 1.49%, 0
misattributions), and `capability-dev-v1` 34/36 with 0 substitutions.
`capability-confirm-v3` (10/12, 0 substitutions) stands unchanged.
Deployment remains with the reviewer.

**2026-12-08 — R23 offline simplification.** Removed shadowed
`select_community_reports` in `retrieval.py` and duplicate grounding
checks in `answer.py`, moved `rag-v2` `chunk_index.py` into
`scientific_network.rag.experimental`, and extracted `ask_blind_pool.py`
and `ask_retrieval_common.py` for the evaluation scripts (`rag/` runtime
11,721 → 11,161 lines), with byte-identical dev, global, and all-round
scope replays against `df69d59` and zero live model runs.

**2026-12-08 — R24 code-side execution for remaining capability dimensions.**
Froze `capability-dev-v2` (52 cases, replacing `unsupported` on
`author_position`, `team_size`, `citing_direction`, `multi_country` with exact
Neo4j/byline-triple expectations plus 8 `co_sector` and 8 `venue_compare`
cases) and `capability-confirm-v4` (12 cases, seed `240812`) at `7d4c8dd`
before code edits. Implemented code-side execution in `constraints.py`,
`tools.py`, `agent.py`, and `answer.py` (`a64ba08`) while keeping planner
prompts, `catalog.py`, and all no-condition turns byte-identical (`0` R1,
`0` R2+, `0` writer diffs on `dev`, `conversation`, `global` in
`ask_scope_replay.py`; `52/52` Neo4j offline checks). One-slot live runs
passed `capability-dev-v2` at **49/52 (94.2%, 0 substitutions)**,
`capability-confirm-v4` at **11/12 (91.7%, 0 substitutions)**, and
`dev-v1.1` at **48/67** (`ask_regression_gate.py --writer-gate` `pass_gate:
true`, `0` misattributions, `0%` fallback, `3,552` median tokens; `5.2487 s`
median latency noted as wall-clock variance above `4.763 s` with 0 offline
diffs). Work stays local on `ask-w5` pending reviewer review.

**2026-12-08 — R24 paired latency check and R25a release preparation.**
R24 used two fixes after the first attempt (`4e56baf`, `a64ba08`) where one
was allowed; `capability-confirm-v4` (11/12, 0 substitutions) was run only
after the final fix (`a64ba08`). On `r24-paired/`, the reviewer's paired
same-session `dev-v1.1` check measured baseline `b757739` at median **4.804 s**
(`50/67`) and candidate `bf55851` at median **4.885 s** (`+1.7%`, `50/67`),
superseding the cross-session latency comparison (`bf55851` accepted). For
R25a release preparation on `azure_scientific-network`, 9 inactive Docker
images were archived, identity-verified, sha256-recorded, and removed under
`reports/runs/WORK-2026-12-06-003/r25/`, raising free `/` space from `5.5G`
(`5,896,699,904` B) to `11G` (`11,316,609,024` B / `10.54 GiB`). All
pre-flight activation gates (`r25/preflight.sh`) passed (`> 8 GiB` free,
runtime-contract `e4797f1ab6728d66f5860f173cc4cea30790c12618b6267fe53ff2b63a0261f9`
matching `.ci-approval.json`, explorer manifest `3b188311e1da...`, and 51/51
navigator artifacts under `/opt/scientific-network/navigator-artifacts/46576755`),
and `r25/smoke.py` (30,000-token cap, `qwen/qwen3.5-9b` via `primeintellect/flex`,
5 questions) was prepared and syntax-checked. No push, merge, or deploy was
performed.

**2026-12-08 — R27 model-driven planning + LLM self-check rejected on 4B A/B; reverted to `fe7f169`.**
Following the user's decision to reject rule-based regex/word-list question
parsing in favor of exposing graph options directly to the planner and adding a
post-execution LLM self-check, R27 froze `capability-paraphrase-v1` (30 natural
questions, sha256 `2747e0eed5b1...`) and `capability-confirm-v5` (12 questions,
sha256 `54f607c02bf6...`) at `e831e26`, exposed all executor filters on
`catalog.py`/`tools.py` (planner prompt `9,112 -> 9,795` chars, then `10,098`
after wording retry), added `self_check.py`, and removed `constraints.py`
(`-295` net runtime lines at `38f3dc4`). On the same-session 1-slot 4B A/B
against `fe7f169` (`capability-paraphrase-v1`), A scored **10/30** (`6`
wrong-number, `14` declined) while B scored **4/30** (`5` wrong-number, `21`
declined, `12` self-check firings, `1` fixed) and B-retry (`cbf6e6a`) scored
**7/30** (`10` wrong-number, `13` declined, `6` self-check firings, `0` fixed),
missing the `>= 13/30` adoption rule. Per the fixed rule, runtime and tests
were reverted to `fe7f169` at `5e181ab` (frozen suites `e831e26` retained).
The 4B model struggles to both select among the expanded filter schema and
judge executed plans without false positives; `capability-confirm-v5` was not
run.

**2026-12-08 — R28: model-driven planning without word lists or self-check, adopted on hosted 9B.**
The user rejected rule-based question parsing as naive and narrow. On the
production model (Qwen3.5-9B, OpenRouter Prime Intellect flex) removing the
word-list detectors (`constraints.py`) did not lose accuracy (paraphrase subset
6/12 rules vs 9/12, confirm-v5 9/12 vs 9/12, AI-assessed), unlike on local 4B
(R27). A prompt and tool audit then structured the planner prompt (tool choice,
one line per filter), removed the misleading `cited_by` alias, and fixed two
context bugs (two-item `series.years`; writer saw 5 of a series' rows). The
audited version scored 11/12 on confirm-v5 (no longer clean), 11/12 on the
paraphrase subset (AI-assessed) and 13/15 structural on the first 15 dev
questions, against 9, 6 and 11 for the rules version, and was released.
Code still verifies facts (IDs, filters, grounding); it no longer interprets
question wording. Course evidence on 4B (`qa-eval-v1`) is unchanged.

**2026-12-09 — R29: general fixes only; question-tuned prompt lines removed.**
The user asked that Ask stay robust, not over-engineered, not rule-based and
not tuned to particular question types. R29 removed the remaining wording
regexes (community comparison and trend detection, the community-search
question regex, unused country mentions); two themes now come only from the
planner's `compare_with`. It fixed context faults structurally: the writer no
longer sees table sizes (the production "20 of these 26" answer), coverage
notes are shown once by code, `series` reports its entities' own papers (it
reported the whole collection, 13,617), and rejected calls do not use the call
budget. It added general capabilities and corrective messages:
`organization_all`/`researcher_all`, one restriction-to-argument map, and
result notes for a skipped reference, an empty all-of query and an entity
listed twice. A neutral "what the tools compute" prompt in place of the R28
tool mapping regressed on 9B (the Vietnam count failed in three runs), so the
R28 mapping by what the answer needs was restored without its two
question-specific lines ("'who' means researchers"; the companies/universities
recipe). Hosted 9B, AI-assessed, against released R28: paraphrase subset
12/12 vs 11/12 (`2ecb402`); standard 15 structural 11/15 vs 13/15 (12/15
AI-assessed, losing the two cases those lines covered); fresh set written
before any run 5/6 vs 4/6 (`4ae401e` vs `6d52c45`, same day). Released.

## D050 — S3 "hạt nhân" is the network core: k-core decomposition and rich club, analysis v3 (2026-11-30)

Numbered D048 on branch `feature/s3-network-core`; renumbered D050 when merged into `main` on 2026-12-09, because `main` had taken D048 for the public data release. The note on the D046/D047 release window below is historical: D047 was released before this merge.

The user supplied the original Vietnamese rubric. Item S3 reads "Phát hiện cộng đồng và tìm hạt nhân trong mạng xã hội đã xây dựng":
detect communities and find the **nucleus (core)** of the network. The translation in `docs/final-exam/requirements.md` ("find individuals")
missed the core, and no core analysis existed. Analysis only: graphs v4 and v5, analysis v1 and v2 outputs, the app and the deployment are unchanged.

- **Method.** A `cores` stage in `final-analysis` on N1 (co-authorship) and N2 (organization collaboration): k-core decomposition on the
  undirected simple graph, the k-core profile, the innermost (k_max) core with its members, a strict variant on edges supported by at least two
  distinct papers, a normalized rich-club coefficient against 20 degree-preserving rewirings, and the nucleus of each headline Leiden community
  (members with the community's highest core number). Rules are declared in `configs/analysis-final-exam-v3.yaml` before the run.
- **Hyper-authorship check.** A paper with many authors makes a clique, so a co-authorship k_max core can be a single paper. Each innermost
  component reports the largest share of its members joined by one paper; a share of 1.0 is reported as one paper's clique. The strict variant is
  the repeated-collaboration reading.
- **Input.** This clone has no private data, so v3 reads the public graph of the draft `data-v1` release (same graph version
  `enriched-cb371912e308`; evidence excerpts replaced by hashes). Every other config section is copied from v2, and the v3 S1–S3 and trend
  outputs are compared with `analysis-v2` to show the structure is unchanged.
- **App.** The Navigator keeps reading `analysis-v2`. Showing the core in the app is separate work, to ship with the D046/D047 release window,
  because any push under `src/scientific_network/**` runs the API deploy workflow.
- **Translation notes corrected** in `docs/final-exam/requirements.md`: S3 core; K2 "prefer RAG methods that use graph representations,
  such as GraphRAG" (not "forum icons"); four application options, not five.
- Related work: [WORK-2026-11-30-002](work-log/2026-11-30-002-s3-network-core.md).

## D051 — Offline deterministic matching candidate and coverage audit (2026-12-09)

The user authorized a separate Phase 1 matching candidate from frozen roster v10 and
the original OpenAlex cache. Both acquisition paths use the same checks for DOI,
title, author count and year. For duplicate DOI candidates, retain the documented
unique official landing-page rule. A duplicate still needs every acceptance check
before its landing page can select it.

The author-position ledger retains every official position and records the existing
v4 identity and affiliation evidence. Report candidate graph coverage as a projection
of v4 onto retained matches, with no identity recovery or graph promotion. Keep
record-level output in ignored storage and the aggregate report under
[reports/data-quality-phase1-v2](../reports/data-quality-phase1-v2/data-quality-report.md).
Semantic quality metrics require independent reference evidence and are unmeasured.

## D052 — Phase 2 evidence-bound data recovery candidate (2026-12-09)

Phase 2 inherits D051 eligibility and the full official denominators. A
publisher byline and author-specific affiliation evidence may support an
individual triple withheld by the historical copy guard. A new OpenAlex
snapshot may supply a missing ID on the same validated work and unique byline
position. Conflicting identity evidence stays quarantined. Structured sector
types and source/identifier conflicts follow the versioned policy. Entity roles
and graph relationships are kept unless an explicit deterministic rule supports
a change.

Record-level changes are offline candidate inputs under
`data/processed/data-quality-phase2-v1-final/`. The base and enrichment graphs,
all 19 review-paper exclusions and production services are preserved. Semantic
correctness remains unmeasured. See the
[aggregate report](../reports/data-quality-phase2-v1/data-quality-report.md)
and [work log](work-log/2026-12-09-002-deterministic-recovery.md).

## D053 — Phase 2.1 corrective candidate (2026-12-09)

Phase 2.1 supersedes D052's affiliation proposals and sector patches for a
future candidate build. It inherits D051 paper eligibility and the vetted D052
authorship records. A new affiliation requires an exact DOI and complete
position-aligned publisher byline, plus an independently verified institution
identity. An explicit ROR must be unique and agree with the frozen organization
and source crosswalk. Exact registry or official names and aliases require
geographic or parent evidence where identity competes. The published first-page
author markers resolve attribution when structured publisher metadata conflicts.
Raw OpenAlex strings and ID mappings remain source leads. Separately named
affiliations may each qualify on their own evidence.

Frozen observation decisions use the exact observation ID and triple. Confirmed
bad observations may be removed or replaced in the projection. Existing correct
counterparts count once. Unresolved diagnostics carry a review action and
preserve the existing observation in the projection. Sector changes require
direct same-entity authoritative evidence and explicit conflict and temporal
checks. Funding, parent status and inactive-record successors do not enter the
classification rule.

The offline candidate is versioned under
`data/processed/data-quality-phase2-corrective-v1/`. Production v4 and enriched
v3 remain frozen. Semantic correctness is `not_measured`. See the
[report](../reports/data-quality-phase2-corrective-v1/data-quality-report.md)
and [work log](work-log/2026-12-09-003-corrective-data-quality.md).

## D054 — Offline Phase 3 materialization (2026-12-10)

D054 authorizes a separate offline candidate from D053 while preserving
frozen v4 and enriched v3. Rebuild coverage from official byline rows and exact
position states. Keep the original provider source fields and count eligible
supplementary ID recoveries separately.

Keep official proceedings metadata and exact official-title evidence on
work-review papers. Withhold ineligible work-dependent edges and evidence.
Materialize only the D053 observations, publisher and institution source
records, and five applicable organization-sector updates. The base keeps
an isolated organization with independently supported identity and removes
researcher nodes without accepted authored positions. Use the frozen base
derivation weights and thresholds.

Bind the migrated enrichment to the validated candidate base. Verify
historical extraction inputs and spans before applying the source exclusions.
Keep the existing minimum-paper thresholds, deterministic entity mapping,
organization provenance and role boundaries. Network comparisons use the
existing frozen parameters in local versioned output directories. Structural
acceptance and measured network differences leave semantic correctness
`not_measured`. Promotion, import, deployment and downstream index changes
require separate authorization.
[Phase 3 report](../reports/data-quality-phase3-v1/data-quality-report.md)

## D055 — Candidate release preparation and local staging (2026-12-10)

The Phase 4 candidate uses the exact D054 graph bytes. The local source package
admits official titles and accepted work abstracts. Eligible provider-title
variants keep their extraction offsets in separately identified snapshots.
Ineligible works supply only official titles. The evidence and affiliation
ledgers preserve exact support IDs, provenance and version linkage.

Complete the declared S1 sweep on the candidate. Reuse frozen S1 measurements
only when the historical inputs, method, seed and outputs verify. Candidate
retrieval uses deterministic graph summaries and the existing local MiniLM
revision. The candidate profile disables language-model generation and exposes
candidate evaluation as unavailable.

The graph and retrieval indexes may be staged using the dedicated loopback
Neo4j project. The local bundle manifest binds sources, coursework, runtime
and indexes. Approval of any public export or release remains a separate
decision. [Phase 4 report](../reports/data-quality-phase4-v1/data-quality-report.md)

## D056 — Phase 4 staging shutdown and literal evidence provenance (2026-12-10)

Stop the verified staging container with a 60-second timeout. Preserve the
creation identity, import receipt and old manifests. Record the observed stopped
state separately. A review bundle for the retained import may change only the
staging module hash.

Recover literal substrings only from the pinned candidate snapshot and offsets.
Preserve span boundaries and the graph’s stored mention surface. Use null for
the surface and equality flag on relation records with no stored surface.
Restrict literal rows to local storage and publish aggregate audit counts in
the repository. Candidate Ask remains disabled and semantic quality unmeasured.
[Phase 4.1 review](../reports/data-quality-phase4-review-v1/data-quality-report.md)

## D057 — Phase 5.1 systematic data quality evaluation framework (preparation only, 2026-12-10)

Phase 5.1 implements and verifies the evaluation protocol, deterministic
scorecard, probability sampling freeze, unlabeled reviewer packets, and metric
engine bound to the offline Phase 3/4/4.1 candidate (`release-phase3-candidate-558997c42d8162bd9d87c503`
and `enriched-eb4276f1526b`) without executing any semantic evaluation.

- **Hard preparation-only gate:** `evaluation_status=NOT_STARTED`,
  `real_review_labels=0`, `real_semantic_metrics=not_measured`,
  `targeted_risk_sample=none`, `pilot_status=NOT_RUN`. Live reviewer execution
  (`run-review`) is blocked until separate future authorization.
- **Probability sampling only:** 527 core claim units across 13 distinct tasks
  (including censuses for `evaluated_on` N=31, `related_to` N=16, and `Dataset`
  linking N=7), 100 stratified official papers across all 10 venue/year ×
  `has_topic` sub-strata, and a strictly disjoint 30-case residual pilot sample,
  drawn deterministically via `sha256_hash_rank_v1`.
- **Strict isolation & quarantine:** All 19 quarantined papers remain
  `official_title_only`. Blind paper reference packets exclude predictions and
  confidence scores; unlabeled packets and raw excerpts are stored in
  mode-`0700` gitignored `data/processed/data-quality-phase5-v1/`.
- **E4 §4.5 mapping:** Preserves E4 targets (`entity_precision>=0.85`,
  `relation_precision>=0.80`, `linking_accuracy>=0.85`) and records the
  optional coursework-compliance extension in
  `configs/evaluation-phase5-e4-extension-v1.yaml` (`NOT_EXECUTED`).
[Phase 5.1 preparation report](../reports/data-quality-phase5-v1/data-quality-report.md)

## D058 — Phase 5.1 preparation review (2026-12-10)

Adopt the reviewed preparation v2, preserving v1 and the same sample units, weights and strata. Blind annotation packets omit topic-derived sampling metadata; only the 16 taxonomy leaves are assigned as direct labels. Source packages and evidence references must validate. Unknown-sector abstentions are separate from known-sector correctness. No real review or semantic measurement is authorized; remaining evidence and scoring prerequisites are documented in the [v2 review](../reports/data-quality-phase5-v2/data-quality-report.md).

## D059 — Phase 5.2 evidence preparation and weighted scoring readiness (2026-12-10)

Adopt versioned preparation `phase5-eval-v3` (`configs/evaluation-phase5-v3.yaml` and `configs/evaluation-phase5-e4-extension-v2.yaml`) while keeping `v1`/`v2`, sample membership, strata, and weights unchanged (`evaluation_status=NOT_STARTED`, `real_review_labels=0`, `real_semantic_metrics=not_measured`, `pilot_status=NOT_RUN`, `targeted_risk_sample=none`):
- Bounded read-only HTTP acquisition (`<=350` requests; `328` issued, `260` ok, `68` `ojs.aaai.org` HTTP 520 unavailable) packaged offline into two-level evidence (`construction_source_fidelity` and `independent_corroboration`), enforcing `has_accessible_content=True` on decided verdicts.
- Occurrence-level character-offset entity scoring (`score_occurrence_entity_mentions`), stage-separated comparator inputs, immutable `annotation_text` blind packets (`phase5-blind-paper-packet-v3`), and design-weighted paper-level entity/topic scoring with stratified SRSWOR ratio linearization and explicit CI withholding for singleton noncensus strata.
- Machine-readable contract validators (`phase5_contracts.py`) for provenance, A/B reviewer independence, disagreement-only adjudication, 16-leaf paper annotations, and human-subset validation. See [v3 review](../reports/data-quality-phase5-v3/data-quality-report.md).

## D060 — Phase 5.3 corrective preparation and fail-closed validation (2026-12-10)

Adopt versioned preparation `phase5-eval-v4` ([evaluation-phase5-v4.yaml](../configs/evaluation-phase5-v4.yaml) and [evaluation-phase5-e4-extension-v3.yaml](../configs/evaluation-phase5-e4-extension-v3.yaml)) preserving `v1`/`v2`/`v3`, sample membership (`527` main claims, `100` main papers, `30` pilot units), strata, weights, and `data/raw/data-quality-phase5-v3-evidence/` unchanged (`0` new HTTP requests, `evaluation_status=NOT_STARTED`, `real_review_labels=0`, `real_semantic_metrics=not_measured`, `pilot_status=NOT_RUN`, `targeted_risk_sample=none`):
- **Neutral packets & honest availability:** Removed leaked `phase2_org_sector_decisions` and `projected-position-ledger` fields, hardcoded timestamps, and excerpt hashes in `raw_response_sha256`; resolved the recovered author's supplementary raw JSON record; fixed `nonprofit` in `sector_crosswalk_notes`; separated `transport_success`, `parsed_record_available`, `has_accessible_content`, `task_evidence_usable`, `same_source_refresh`, and `eligible_for_factual_correctness` (`0/40` `cites` ref lists, `48/80` aligned bylines / `0/80` unique ORCID, `59/80` author-specific affiliations, `40/40` same-source refresh / `0/40` independent legal/about docs for `organization_sector`).
- **Fail-closed scoring & strict contracts:** Enforced allowlisted prediction statuses, 64-hex `annotation_text_sha256` verification on both gold and predictions, fail-closed missing-prediction checks, explicit `has_accessible_content is True` and factual-correctness independent-evidence eligibility, 64-hex SHA-256 provenance, distinct `reviewer_id`/`run_id`/`session_id`/`model_family` for A/B and third-party adjudicators, blind-packet digest recomputation, and strict `validate` code/config/lockfile/input/output hash verification. See [v4 review](../reports/data-quality-phase5-v4/data-quality-report.md).

## D061 — Phase 5.4 final validation patch (2026-12-10)

Adopt versioned preparation `phase5-eval-v5` ([evaluation-phase5-v5.yaml](../configs/evaluation-phase5-v5.yaml) and [evaluation-phase5-e4-extension-v4.yaml](../configs/evaluation-phase5-e4-extension-v4.yaml)) preserving `v1`–`v4`, sample membership (`527` main claims, `100` main papers, `30` pilot units), strata, weights, and `data/raw/data-quality-phase5-v3-evidence/` unchanged (`0` new HTTP requests, `evaluation_status=NOT_STARTED`, `real_review_labels=0`, `real_semantic_metrics=not_measured`, `pilot_status=NOT_RUN`, `targeted_risk_sample=none`):
- **Strict manifest, topic, and run-binding enforcement:** `validate --mode strict` requires all mandatory manifest/provenance fields, non-empty pin maps, exact AST-walked source-module and config coverage, `candidate_inputs_sha256`, and `sample_freeze_sha256` (`--mode historical` explicitly non-strict); `score_weighted_paper_topics` (`strict=True`) requires `texts_by_paper` and/or manifest-bound `expected_text_hashes_by_paper`; strict verdict/independence/adjudication validators and CLI entrypoints require a file-verified `ResolvedRunBinding`.
- **In-source content & affiliation estimand distinction:** Strict verdict/adjudication/human-subset validators share `_validate_verdict_evidence_refs` requiring `has_accessible_content is True`, `task_evidence_usable is True`, concrete content, and lineage; `affiliation_observation` separates `59/80` main (`1/2` pilot) partial paper-author attribution from `0/80` (`0/2` pilot) full-triple canonical-organization linkage (`eligible_for_factual_correctness=False`). See [v5 review](../reports/data-quality-phase5-v5/data-quality-report.md).
