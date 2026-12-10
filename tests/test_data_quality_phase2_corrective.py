import pytest

from scientific_network.quality.phase2_corrective import apply_affiliations
from scientific_network.quality.phase2_corrective_evidence import affiliation_support, sector_choice


def institution(identifier, name, country, ror):
    return {"id": "https://openalex.org/" + identifier, "display_name": name,
            "country_code": country, "ror": ror}


def crosswalk(*institutions):
    return {f"organization:{i['id'].split('/')[-1]}": {
        "names": [i["display_name"].casefold()], "countries": [i["country_code"]],
        "ror": i["ror"], "active": True, "source": {"sha256": "synthetic"},
    } for i in institutions}


def bind(institutions, claims, identities=None, ambiguity=None):
    registry = crosswalk(*institutions) if identities is None else identities
    owners = {v["ror"]: {k} for k, v in registry.items()}
    return affiliation_support({"institutions": institutions, "affiliations": [{
        "raw_affiliation_string": claims[0]["name"], "institution_ids": [institutions[0]["id"]],
    }]}, claims, registry, owners, ambiguity)


def test_vrain_raw_name_mapped_to_iiia_does_not_authorize_iiia():
    iiia = institution("I4210131846", "Artificial Intelligence Research Institute", "ES", "https://ror.org/03c0ach84")
    upv = institution("I60053951", "Universitat Politècnica de València", "ES", "https://ror.org/01460j859")
    result = bind([iiia, upv], [
        {"name": "Valencian Research Institute for Artificial Intelligence"},
        {"name": "Universitat Politècnica de València", "country": "ES"},
    ])
    assert set(result) == {"organization:I60053951"}


def test_augsburg_exact_upstream_string_requires_disambiguating_geography():
    us = institution("I119916105", "Augsburg University", "US", "https://ror.org/057ewhh68")
    de = institution("I179225836", "University of Augsburg", "DE", "https://ror.org/03p14d497")
    assert not bind([us, de], [{"name": "Augsburg University"}])
    assert not bind([us, de], [{"name": "Augsburg University", "country": "DE"}])
    assert set(bind([us, de], [{"name": "University of Augsburg", "country": "DE"}])) == {"organization:I179225836"}
    assert not bind([us, de], [{"name": "University of Augsburg", "country": "DE"}], crosswalk(de))
    assert set(bind([us, de], [{"name": "Augsburg University", "ror": de["ror"], "country": "DE"}])) == {
        "organization:I179225836"}


def test_exact_publisher_openalex_name_without_registry_and_competing_raw_bindings_fail():
    one = institution("I1", "College One", "CA", "https://ror.org/one")
    two = institution("I2", "College Two", "US", "https://ror.org/two")
    assert not bind([one], [{"name": "College One"}], {})
    assert not bind([one], [{"name": "College One"}], crosswalk(one, two),
                    {"college one": {"organization:I1", "organization:I2"}})


def test_multi_affiliation_requires_independent_claims_and_preserves_both():
    one = institution("I1", "College One", "CA", "https://ror.org/one")
    two = institution("I2", "Research Center Two", "CA", "https://ror.org/two")
    claims = [{"name": "College One", "source": {"locator": "marker 1"}},
              {"name": "Research Center Two", "source": {"locator": "marker 2"}}]
    result = bind([one, two], claims)
    assert {key: value[0]["attribution"]["source"]["locator"] for key, value in result.items()} == {
        "organization:I1": "marker 1", "organization:I2": "marker 2"}
    assert set(bind([one, two], claims[:1])) == {"organization:I1"}


def test_funder_and_wikidata_alone_do_not_overrule_amii_legal_status():
    nonprofit = {"sector": "nonprofit", "direct": True, "same_entity": True, "applicable": True}
    weak = {"sector": "government", "direct": False, "same_entity": True, "applicable": True}
    assert sector_choice([nonprofit, weak], {}) == "nonprofit"
    assert sector_choice([weak], {}) is None
    assert sector_choice([nonprofit, {**weak, "direct": True}], {}) is None
    assert sector_choice([nonprofit], {"inactive": True, "successor": "organization:new"}) is None
    assert sector_choice([nonprofit], {"scope_conflict": True}) is None
    assert sector_choice([{**nonprofit, "applicable": False}], {}) is None


def test_frozen_application_counts_existing_replacement_once_and_protects_exclusions():
    paper = "paper:1"
    frozen = {str(i): {"paper_id": paper, "researcher_id": "R", "organization_id": f"O{i}"}
              for i in (1, 2)}
    kept = {**frozen["2"], "official_position": 1, "evidence": ["source"]}
    change = {"observation_id": "1", "original_triple": [paper, "R", "O1"],
              "action": "replace", "replacement": kept}
    assert apply_affiliations(frozen, {paper}, [change], [], {(paper, 1): "R"}, {"O1", "O2"}) == {
        (paper, "R", "O2")}
    with pytest.raises(ValueError, match="duplicate"):
        apply_affiliations(frozen, {paper}, [change, change], [], {(paper, 1): "R"}, {"O1", "O2"})
    with pytest.raises(ValueError, match="ineligible"):
        apply_affiliations(frozen, set(), [change], [], {(paper, 1): "R"}, {"O1", "O2"})
    observed = {**kept, "researcher_id": "new", "official_position": 2}
    with pytest.raises(ValueError, match="unsupported"):
        apply_affiliations(frozen, {paper}, [], [observed], {}, {"O2"})
    with pytest.raises(ValueError, match="unsupported"):
        apply_affiliations(frozen, set(), [], [observed], {(paper, 2): "new"}, {"O2"})
    assert (paper, "new", "O2") in apply_affiliations(
        frozen, {paper}, [], [observed], {(paper, 2): "new"}, {"O2"})
