"""The checker the frozen QA benchmark was run with, kept unchanged for reproducing it (D047)."""

import json

from scientific_network.rag.llm import LLMResult
from scientific_network.evaluation.legacy_grounding import compose_grounded_answer, verify_answer_faithfulness


class _MockCfg:
    model = "mock-4b"


class _FakeLLM:
    def __init__(self, responses: list[dict | str]) -> None:
        self.responses = list(responses)
        self.calls: list[str] = []
        self.config = _MockCfg()

    def complete(self, *, prompt_version: str, system: str, user: str, schema=None, schema_name="answer", max_tokens=None):
        self.calls.append(prompt_version)
        val = self.responses.pop(0)
        raw = json.dumps(val) if isinstance(val, dict) else str(val)
        return LLMResult(
            content=raw,
            parsed=val if isinstance(val, dict) else None,
            prompt_tokens=10,
            completion_tokens=10,
            finish_reason="stop",
            cache_hit=False,
            attempts=1,
            input_sha256="in",
            output_sha256="out",
        )


def test_faithfulness_verifier_rejects_retry_and_fallback():
    trace = {"rows": [{"entity": "Peking University", "post_gt_2022_share": 1.0, "paper_id": "paper:aaai:2024:1"}]}
    assert verify_answer_faithfulness("Peking University reached 1.0 share [paper:aaai:2024:1].", trace, "Q") == []
    errs = verify_answer_faithfulness("Peking University reached 99% [paper:aaai:2024:999].", trace, "Q")
    assert len(errs) == 2

    llm = _FakeLLM(["Hallucinated 42 papers.", "Still hallucinated 77 papers."])
    res = compose_grounded_answer("How many?", trace, llm)
    assert res["faithfulness_passed"] is False
    assert "Could not compose a faithful answer" in res["answer"]


def test_faithfulness_verifier_placeholders_entities_and_tolerance():
    trace = {
        "steps": [{
            "step": 1,
            "tool": "aggregate",
            "rows": [
                {
                    "entity_id": "organization:cuhk",
                    "entity_name": "Chinese University of Hong Kong",
                    "pre_papers": "0 of 73",
                    "post_papers": "7 of 169",
                    "post_gt_2022_share": 0.0414,
                    "paper_ids": ["paper:aaai:2024:29823"],
                }
            ],
        }]
    }
    q = "Which organizations collaborating with Tsinghua University increased LLM share after 2022?"

    # 1. Placeholder / truncated citations rejected
    ph_errs = verify_answer_faithfulness(
        "* **Chinese University of Hong Kong**: 7 of 169 papers, share 0.0414 [paper:...].",
        trace,
        q,
    )
    assert any("placeholder" in e for e in ph_errs)
    assert any("placeholder" in e for e in verify_answer_faithfulness("See [...] and [paper:aaai:...].", trace, q))

    # 2. Invented organization rejected
    org_errs = verify_answer_faithfulness(
        "* **Mythical Quantum Institute**: share increased to 0.0414 [paper:aaai:2024:29823].",
        trace,
        q,
    )
    assert any("Mythical Quantum Institute" in e for e in org_errs)

    # 3. Correct grounded answer with real entity, real paper ID, and percentage within tolerance passes
    ok_errs = verify_answer_faithfulness(
        "* **Chinese University of Hong Kong**: 7 of 169 papers after 2022 (4.14% share) [paper:aaai:2024:29823].",
        trace,
        q,
    )
    assert ok_errs == []

    # 4. Number outside tolerance rejected
    num_errs = verify_answer_faithfulness(
        "* **Chinese University of Hong Kong**: 99 papers [paper:aaai:2024:29823].",
        trace,
        q,
    )
    assert any("99" in e for e in num_errs)

    # 5. Trailing period after paper ID or newline after entity does not cause false failures
    nl_errs = verify_answer_faithfulness(
        "Chinese University of Hong Kong\n\nSummary: see paper:aaai:2024:29823.",
        trace,
        q,
    )
    assert nl_errs == []

    # 6. Conjoined datasets ("X and Y") accepted only when both parts exist in trace
    ds_trace = {"steps": [{"step": 1, "tool": "rank", "rows": [{"name": "Camelyon16"}, {"name": "TCGA-NSCLC"}]}]}
    assert verify_answer_faithfulness("Evaluated on Camelyon16 and TCGA-NSCLC.", ds_trace, "Datasets?") == []
    fake_ds = verify_answer_faithfulness("Evaluated on Camelyon16 and FakeDataset.", ds_trace, "Datasets?")
    assert any("FakeDataset" in e for e in fake_ds)


def test_v5_percentage_wording_passes_faithfulness():
    trace = {
        "steps": [
            {
                "step": 2,
                "tool": "aggregate",
                "rows": [{"entity_name": "Shenzhen University", "post_papers": "5 of 140", "share_delta": 0.0357, "post_gt_2022_share": 0.0357}],
                "note": "threshold: post_total >= 10, post_subject >= 2",
            }
        ]
    }
    answer = (
        "Shenzhen University grew its share the most [step 2].\n"
        "- Shenzhen University: 5 of 140 papers after 2022, share 3.6%, share change +3.6 points"
    )
    assert verify_answer_faithfulness(answer, trace, "Which organizations increased their share after 2022?") == []


def test_list_head_with_colon_inside_parenthetical_names_the_entity():
    trace = {"steps": [{"step": 1, "tool": "rank", "rows": [{"name": "University of Lübeck", "lift": 22.1088}]}]}
    answer = "The organizations ranked by lift are [step 1]:\n1. University of Lübeck (lift: 22.1088)"
    assert verify_answer_faithfulness(answer, trace, "Which organizations specialize most in Causal inference by lift?") == []
    bad = "1. Invented Institute (lift: 22.1088)"
    assert verify_answer_faithfulness(bad, trace, "q") != []
