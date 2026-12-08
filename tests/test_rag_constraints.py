import pytest

from scientific_network.rag.constraints import detect_conditions, unapplied_claims
from scientific_network.rag.countries import country_code


@pytest.mark.parametrize(("question", "condition"), [
    ("Which papers list her as lead author?", "author_position"),
    ("Trường nào có nhiều bài báo mà cô là tác giả đầu tiên?", "author_position"),
    ("Find the papers with the most authors.", "team_size"),
    ("Bài báo nào có số lượng tác giả lớn nhất?", "team_size"),
    ("Who cites this work?", "citing_direction"),
    ("Show papers cited by those studies.", "citing_direction"),
    ("Bài báo nào được trích dẫn bởi nhóm đó?", "citing_direction"),
    ("List international publications.", "multi_country"),
    ("Which papers have authors from more than one country?", "multi_country"),
    ("Tìm những bài báo có liên kết ở nhiều quốc gia.", "multi_country"),
])
def test_explicit_unsupported_conditions(question, condition):
    assert detect_conditions(question).unsupported == (condition,)


@pytest.mark.parametrize("question", [
    "Which papers have been most cited?",
    "Show the top coauthors and their publication counts.",
    "What are the common approaches in AI?",
    "Show cross-validation and team formation methods.",
    "Phương pháp nào được trích dẫn nhiều nhất?",
])
def test_ordinary_paper_questions_do_not_gain_a_constraint(question):
    conditions = detect_conditions(question)
    assert not (conditions.filters or conditions.grouping or conditions.unsupported)


def test_deterministic_affiliation_scope_uses_linked_name_boundaries():
    conditions = detect_conditions(
        "Compare Canadian universities with Beta Industrial Laboratory in Japan",
        ("Beta Industrial Laboratory",),
    )
    assert conditions.filters == {"country": ["CA", "JP"], "sector": ["academia"]}
    assert detect_conditions("Show work from VN and researchers at a company").filters == {
        "country": ["VN"], "sector": ["industry"],
    }
    assert detect_conditions("Bài báo theo năm ở Nhật Bản").grouping == "country_year"
    assert detect_conditions("How many organizations in Japan publish each year?").grouping is None
    assert detect_conditions("Which countries collaborate with Brazil?").grouping == "country_pair"
    assert country_code("French") == "FR"
    assert country_code("country:IN") == "IN"
    assert country_code("AI") is None


def test_unapplied_condition_claim_is_rejected():
    assert unapplied_claims("We counted only papers with a first author from France.")
    assert not unapplied_claims("We can't count papers with a first author from France.")
    assert not unapplied_claims("These papers have the most citations.")


def test_quantified_kind_and_country_population_are_distinct():
    assert detect_conditions("Rank the five countries with the most publications.").grouping == "country"
    assert detect_conditions("How many conference papers have an affiliation in Japan?").paper_total
    assert not detect_conditions("Which three organizations in Japan have the most papers?").paper_total
    assert not detect_conditions("How many papers per year came from Japan?").paper_total
