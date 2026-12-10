# Phase 3 metric definitions

Use one official paper per roster ID and one official position per paper and
one-based byline ordinal. Each position belongs to exactly one venue-year
stratum and inherits paper-level eligibility. The eligibility boundary also
applies to the original provider source fields used in each projection.

| Published count or metric family | Definition |
| --- | --- |
| Official papers, matched papers, review papers, unmatched papers | All roster papers, partitioned by each scenario's work match state. No corpus exclusion changes this denominator. Original match state applies to v4. Phase 1 eligibility applies to the other three columns. |
| Exact DOI matches, accepted DOI mismatches, accepted year or author-count mismatches | Count accepted matches with the corresponding comparison to official metadata. A missing DOI does not count as an accepted DOI mismatch. |
| Duplicate accepted DOI papers | Accepted original works whose normalized provider DOI appears on more than one accepted original work. The candidate has zero. |
| Candidate check diagnostics | Duplicate DOI means more than one exact-DOI response. Candidate DOI, year or author-count mismatch means at least one observed candidate check carries that diagnostic. These categories can overlap and include reviewed alternatives. |
| Papers without any OpenAlex response / with missing metadata | Zero evaluated candidates / zero candidates or every candidate lacks at least one field required by the original Phase 1 diagnostic. |
| Official and matched author positions | All official byline positions / those whose paper has a matched work. Position counts use the official order even when a provider ID is absent. |
| Eligible original provider ID / missing eligible original provider ID | A retained original OpenAlex author ID, regardless of whether the graph accepted an identity / absent original ID among matched positions. |
| Provider ID / missing provider ID / matched positions missing provider ID | Eligible original or vetted supplementary ID / its complement over all official positions / its complement restricted to matched positions. |
| Recovered provider ID | A supplementary OpenAlex ID validated by exact work and ordered byline. Applies to the two Phase 2 scenarios. |
| Paper and profile ORCID observations | Raw paper-position and profile fields observed on eligible original work snapshots. An observed value is separate from an accepted node-level association. |
| Resolved, ambiguous, unresolved | An accepted authored position / eligible unresolved frozen conflict classification / all remaining positions. Recovery moves only unresolved positions. |
| Positions without resolved author | Ambiguous plus unresolved, equivalent to all official positions minus resolved positions. |
| Distinct authored researchers | Distinct internal researcher IDs borne by at least one accepted official position, counted once across the corpus. |
| Original source institution data / no institution data | Eligible original work position with structured institution data or IDs / its complement over all official positions. |
| Mapped institution IDs / multiple institutions | At least one original source ID maps to a frozen organization / more than one distinct original institution ID at a matched position. |
| Raw affiliation strings / duplicate source assignment | Historical aligned source position carries raw affiliation text / historical institution object or raw string–ID assignment repeats at that matched position. |
| Supplementary institution IDs | Recovered official position with at least one institution ID in the accepted supplementary work row. An ID is a source availability indicator. |
| Affiliated position / affiliation triples | At least one accepted unique paper–researcher–organization triple at a resolved official position / all distinct accepted triples across those positions. |
| With original institution data without affiliation / with any institution data without affiliation | Given original availability / given original or supplementary availability, there is zero accepted affiliation for that official position. |

The JSON and CSV preserve denominators as integers alongside ratios. Overall
DOI coverage divides by official papers, and accepted DOI agreement divides by
matched papers. Overall authorship and affiliation rates divide by official
positions. Conditional rates divide by matched positions for both authorship
and affiliation, or by resolved authorship positions for affiliation coverage
among authorships. A zero denominator yields null.
