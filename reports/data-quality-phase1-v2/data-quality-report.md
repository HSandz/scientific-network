# Deterministic data quality Phase 1

The candidate reapplies work matching to the frozen OpenAlex cache. Candidate authorship and affiliation counts project the frozen v4 edges and triples onto retained work matches. The replay does not create new graph edges or identity decisions.

## Corpus comparison

| Metric | Frozen baseline | Candidate | Change |
| --- | ---: | ---: | ---: |
| Accepted OpenAlex works | 13,606 | 13,598 | -8 |
| Papers in review | 11 | 19 | +8 |
| Unmatched papers without a cached candidate | 0 | 0 | +0 |
| Accepted DOI disagreements | 7 | 0 | -7 |
| Papers sharing an accepted DOI | 0 | 0 | +0 |
| Accepted author-count disagreements | 0 | 0 | +0 |
| Accepted year disagreements | 1 | 0 | -1 |
| Official author positions | 65,507 | 65,507 | +0 |
| Resolved authorship positions | 50,437 | 50,414 | -23 |
| Positions with affiliation triples | 48,259 | 48,236 | -23 |
| Exact DOI match rate | 13,599/13,617 (99.8678%) | 13,598/13,617 (99.8605%) | -0.0073 pp |
| Exact DOI rate among accepted | 13,599/13,606 (99.9486%) | 13,598/13,598 (100.0000%) | +0.0514 pp |
| Authorship coverage | 50,437/65,507 (76.9948%) | 50,414/65,507 (76.9597%) | -0.0351 pp |
| Authorship coverage among matched | 50,437/65,469 (77.0395%) | 50,414/65,445 (77.0326%) | -0.0069 pp |
| Affiliation coverage | 48,259/65,507 (73.6700%) | 48,236/65,507 (73.6349%) | -0.0351 pp |
| Affiliation coverage among matched | 48,259/65,469 (73.7127%) | 48,236/65,445 (73.7046%) | -0.0081 pp |

## Venue and year

Authorship and affiliation use all official positions as the denominator. Matched-position rates and all counts are in the coverage CSV and summary JSON.

| Venue and year | Matched papers baseline → candidate / official | Author positions | Authorship baseline → candidate | Affiliation baseline → candidate |
| --- | ---: | ---: | ---: | ---: |
| AAAI 2021 | 1,648 → 1,647/1,654 | 7,110 | 5,938 → 5,936/7,110 | 5,689 → 5,687/7,110 |
| AAAI 2022 | 1,317 → 1,316/1,319 | 5,767 | 4,746 → 4,743/5,767 | 4,576 → 4,573/5,767 |
| AAAI 2023 | 1,577 → 1,576/1,578 | 7,571 | 5,982 → 5,979/7,571 | 5,725 → 5,722/7,571 |
| AAAI 2024 | 2,331 → 2,331/2,331 | 11,553 | 9,199 → 9,199/11,553 | 8,788 → 8,788/11,553 |
| AAAI 2025 | 3,027 → 3,027/3,028 | 15,976 | 11,958 → 11,958/15,976 | 11,335 → 11,335/15,976 |
| IJCAI 2021 | 585 → 584/586 | 2,532 | 2,042 → 2,041/2,532 | 1,999 → 1,998/2,532 |
| IJCAI 2022 | 678 → 676/678 | 3,018 | 2,456 → 2,448/3,018 | 2,346 → 2,338/3,018 |
| IJCAI 2023 | 639 → 639/639 | 2,904 | 2,331 → 2,331/2,904 | 2,245 → 2,245/2,904 |
| IJCAI 2024 | 790 → 790/790 | 3,880 | 1,917 → 1,917/3,880 | 1,841 → 1,841/3,880 |
| IJCAI 2025 | 1,014 → 1,012/1,014 | 5,196 | 3,868 → 3,862/5,196 | 3,715 → 3,709/5,196 |

## Evidence and interpretation

- Exact DOI confirmation requires an accepted normalized DOI equal to the official DOI. Duplicate accepted DOI counts are papers in a non-unique returned-DOI group. Duplicate candidate counts are papers with multiple cached records for the official DOI.
- Author-count and year disagreements are reported separately for accepted works and any cached candidate. Response absence and incomplete matching metadata have separate counts.
- Source institution data covers institution objects or IDs on the cached authorship. Mapped IDs join to frozen v4 organization nodes. Raw affiliation text and existing affiliation triples have separate counts. Repeated mappings are reported at the author position and deduplicated for coverage.
- Profile ORCID observations are copied as source fields. Ambiguous positions are unresolved v4 positions flagged by its frozen conflicting-ORCID review queue. Unresolved positions count other absences of a resolved author. Positions without a resolved author include both categories. Missingness indicators overlap and cannot be summed.
- Reviewed works need exact proceedings DOI metadata on a uniquely attributable OpenAlex record, a reconciled proceedings byline for count gaps, and proceedings/version-date evidence for year differences. Unresolved identities require paper-specific evidence. Affiliation gaps require position-specific evidence.
- Semantic correctness, precision, recall, identity correctness, and affiliation correctness are **not_measured**. No independent reference labels were used.

## Work review reasons

| Reason | Frozen baseline | Candidate |
| --- | ---: | ---: |
| `author_count_mismatch` | 2 | 2 |
| `doi_disagreement` | 0 | 7 |
| `duplicate_doi_works` | 9 | 10 |

Reasons in the table are decision-level. The paper CSV also records every failed check on each returned candidate, including unselected alternates.
