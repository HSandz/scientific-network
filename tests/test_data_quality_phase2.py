from collections import defaultdict
import json

import pytest

from scientific_network.quality.phase2 import validate_proposals
from scientific_network.quality.phase2_metadata import entity_format_patch, sector_choice
from scientific_network.quality.phase2_papers import (
    Sources, affiliation_support, choose_provider, openalex_position_check, publisher_byline,
)


def test_exact_author_attribution_excludes_paper_level_copying():
    work = {"doi": "10.0000/example", "roster": {"authors": ["A Doe", "B Roe"]}}
    item = {"DOI": work["doi"], "affiliation": [{"name": "University X"}],
            "author": [{"given": "A", "family": "Doe"}, {"given": "B", "family": "Roe"}]}
    parse = lambda: publisher_byline(json.dumps({"message": item}), "crossref_affiliation", work)
    fields = parse()
    institution = {"id": "https://openalex.org/I1", "display_name": "University X"}
    a = {"institutions": [institution, {"id": "https://openalex.org/I2", "display_name": "Laboratory Y"}],
         "raw_affiliation_strings": ["University X", "Laboratory Y"]}
    org = "organization:I1"
    orgs = {org: {"properties": {}}}
    names, rors = defaultdict(set, {"university x": {org}}), defaultdict(set)
    assert affiliation_support(a, fields[0][0], orgs, names, rors) == {}
    item["author"][0]["affiliation"] = [{"name": "University X"}]
    fields = parse()
    assert affiliation_support(a, fields[0][0], orgs, names, rors) == {org: (0, "publisher_author_exact_institution")}
    assert affiliation_support(a, fields[1][0], orgs, names, rors) == {}
    names["university x"].add("organization:I3")
    assert affiliation_support(a, fields[0][0], orgs, names, rors) == {}
    item["author"].reverse()
    assert parse() is None


def test_provider_identity_requires_same_work_and_unique_full_position():
    work = {"doi": "10.0000/example", "year": 2024, "roster": {"authors": ["Alice Doe", "Bob Roe"]},
            "openalex": {"id": "https://openalex.org/W1", "title": "Title",
                         "authorships": [{"author": {"id": None}}, {"author": {"id": "https://openalex.org/A2"}}]}}
    fresh = {"doi": work["doi"], "publication_year": 2024, "title": "Title", "id": work["openalex"]["id"],
             "authorships": [{"raw_author_name": "Doe, Alice", "author": {"id": "https://openalex.org/A1"}},
                             {"raw_author_name": "Bob Roe", "author": {"id": "https://openalex.org/A2"}}]}
    assert openalex_position_check(work, fresh) is None
    assert openalex_position_check(work, {**fresh, "id": "https://openalex.org/W2"}) == "different_work_version"
    assert openalex_position_check(work, {**fresh, "authorships": list(reversed(fresh["authorships"]))}) == "unaligned_or_ambiguous_byline"
    fresh["authorships"][1]["author"]["id"] = "https://openalex.org/A3"
    assert openalex_position_check(work, fresh) == "previous_provider_ids_disagree"
    fresh["authorships"][1]["author"]["id"] = "https://openalex.org/A1"
    assert openalex_position_check(work, fresh) == "invalid_or_duplicate_provider_id"


def test_ambiguous_and_conflicting_identifiers_are_withheld():
    assert choose_provider(set(), set(), {"o"}, False, {}, {}) == (None, "provider_identifier_unavailable")
    assert choose_provider({"A1", "A2"}, set(), set(), False, {}, {}) == (None, "conflicting_position_identifiers")
    assert choose_provider({"A1"}, set(), {"o"}, False, {"o": {"A1", "A2"}}, {}) == (None, "orcid_crosswalk_not_unique")
    assert choose_provider({"A1"}, set(), {"o1"}, False, {}, {"A1": {"o2"}}) == (None, "conflicting_or_malformed_orcid")
    assert choose_provider({"A1"}, {"A1"}, set(), False, {}, {})[0] is None


def test_unsupported_sector_and_conflicting_types_do_not_patch():
    policy = {"openalex": {"education": "academia"}, "ror": {"company": "industry"},
              "wikidata_p31": {"university": "academia", "government agency": "government"}}
    evidence = lambda provider, kind, eligible=True: {"provider": provider, "types": [kind], "eligible": eligible}
    for items in ([evidence("ror", "hospital")], [evidence("wikidata_p31", "government agency", False)],
                  [evidence("wikidata_p31", "university")],
                  [evidence("wikidata_p31", "government agency"), evidence("ror", "company")]):
        assert sector_choice(items, policy)[0] is None
    assert sector_choice([evidence("ror", "company")], policy)[0] == "industry"


def test_entity_normalization_does_not_change_role_or_collapse_duplicates():
    node = {"id": "method:Q1", "label": "Method",
            "properties": {"wikidata_qid": "https://www.wikidata.org/entity/Q1", "wikipedia_revision_id": 7}}
    link = {"wikibase_item": "Q1", "linked": True, "revision_id": 7}
    assert entity_format_patch(node, link, 1)["new"] == "Q1"
    assert entity_format_patch(node, link, 2) is None
    assert entity_format_patch({**node, "id": "task:Q1"}, link, 1) is None
    assert entity_format_patch(node, {**link, "wikibase_item": "Q2"}, 1) is None


def test_duplicate_unsupported_and_quarantined_proposals_fail():
    p = {"paper_id": "p", "official_position": 1, "candidate_matched": True,
         "candidate_retains_v4_authorship": True, "candidate_retains_v4_affiliation": False,
         "v4_resolved_researcher_id": "r", "mapped_v4_organization_ids": ["o"], "provider_author_id": "A1"}
    triple = {"paper_id": "p", "official_position": 1, "researcher_id": "r", "organization_id": "o",
              "publisher_evidence": ["proof"], "openalex_source": "source"}
    eligible = {"p": {"candidate_status": "matched"}}
    validate_proposals(eligible, [p], [triple], [], {"o"}, {"r"})
    with pytest.raises(ValueError, match="duplicate"):
        validate_proposals(eligible, [p], [triple, triple], [], {"o"}, {"r"})
    with pytest.raises(ValueError, match="unsupported"):
        validate_proposals(eligible, [p], [{**triple, "publisher_evidence": []}], [], {"o"}, {"r"})
    with pytest.raises(ValueError, match="quarantined"):
        validate_proposals({"p": {"candidate_status": "review"}}, [p], [triple], [], {"o"}, {"r"})
    author = {"paper_id": "p", "official_position": 1, "proposed_provider_id": "A1",
              "proposed_researcher_id": "researcher:openalex:A1", "decision_reason": "support_new_openalex_researcher",
              "external_identifier_evidence": []}
    missing = {**p, "candidate_retains_v4_authorship": False, "provider_author_id": None}
    with pytest.raises(ValueError, match="unsupported"):
        validate_proposals(eligible, [missing], [], [author], {}, {})


def test_missing_or_invalid_source_objects_fail(tmp_path):
    source = Sources.__new__(Sources)
    source.inputs = {}
    sha = "a" * 64
    with pytest.raises(FileNotFoundError):
        source.body(tmp_path, sha)
    objects = tmp_path / "objects"
    objects.mkdir()
    (objects / sha).write_bytes(b"tampered")
    with pytest.raises(ValueError, match="hash mismatch"):
        source.body(tmp_path, sha)
    with pytest.raises(ValueError, match="invalid source SHA"):
        source.body(tmp_path, "../outside")
