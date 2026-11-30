from scientific_network.rag.answer import (
    check_step_references,
    label_answer_evidence,
)

P1 = "paper:aaai:2024:111"
P2 = "paper:ijcai:2023:222"
P3 = "paper:aaai:2022:333"


def _cooccurrence_steps():
    return [
        {
            "step": 1,
            "tool": "neighbors",
            "rows": [
                {"neighbor_id": "task:abc", "neighbor_name": "Image generation", "support_count": 40, "paper_ids": [P1, P2]},
            ],
            "paper_ids": [P1, P2],
        },
        {
            "step": 2,
            "tool": "papers",
            "rows": [{"id": P3, "name": "A diffusion paper", "year": 2022}],
            "paper_ids": [P3],
        },
    ]


def test_aggregate_paper_ids_move_to_step_reference():
    answer = f"Image generation co-occurs with diffusion models in 40 papers [{P1}, {P2}]."
    res = label_answer_evidence(answer, _cooccurrence_steps())
    assert P1 not in res["answer"] and P2 not in res["answer"]
    assert "[step 1]" in res["answer"]
    assert res["citations"] == []
    assert {m["paper_id"] for m in res["moved_inline_paper_ids"]} == {P1, P2}
    step1 = next(r for r in res["result_papers"] if r["step"] == 1)
    assert step1["paper_ids"] == [P1, P2]
    assert step1["role"] == "papers_in_result"


def test_paper_row_is_a_citation_for_its_sentence():
    answer = f"Image generation leads with 40 papers [{P1}]. One example is A diffusion paper from 2022 [{P3}]."
    res = label_answer_evidence(answer, _cooccurrence_steps())
    assert res["citations"] == [
        {"paper_id": P3, "step": 2, "sentence": f"One example is A diffusion paper from 2022 [{P3}]."}
    ]
    assert "[step 1]" in res["answer"]


def test_mixed_bracket_keeps_direct_and_moves_aggregate():
    answer = f"Examples [{P3}, {P1}]."
    res = label_answer_evidence(answer, _cooccurrence_steps())
    assert f"[{P3}]" in res["answer"] and "[step 1]" in res["answer"]
    assert [c["paper_id"] for c in res["citations"]] == [P3]


def test_an_excerpt_row_is_a_citation_and_other_papers_of_the_step_are_not():
    steps = [{"step": 1, "tool": "search_text", "paper_ids": [P1, P2],
              "rows": [{"id": P1, "name": "A diffusion paper", "type": "Paper", "excerpt": "We propose a model."}]}]
    answer = f"One paper proposes a diffusion model for images [{P1}]. Others relate [{P2}]."
    res = label_answer_evidence(answer, steps)
    assert [c["paper_id"] for c in res["citations"]] == [P1]
    assert P2 not in res["answer"]


def test_global_answer_has_no_citations():
    steps = [{"step": 1, "tool": "community_report", "rows": [{"claim": "x", "importance": 5, "paper_ids": [P1]}], "paper_ids": [P1]}]
    res = label_answer_evidence(f"Community A covers graph learning [{P1}].", steps)
    assert res["citations"] == []
    assert res["answer"] == "Community A covers graph learning [step 1]."


def test_step_reference_must_exist():
    assert check_step_references("Counts come from [step 2].", {1, 2}) == []
    assert check_step_references("Counts come from [step 3].", {1, 2}) == ["step 3 does not exist"]
    assert check_step_references("See [steps 1, 2].", {1, 2}) == []


def test_answer_without_brackets_is_unchanged():
    res = label_answer_evidence("No matching records were found.", [])
    assert res["answer"] == "No matching records were found."
    assert res["citations"] == [] and res["result_papers"] == []
