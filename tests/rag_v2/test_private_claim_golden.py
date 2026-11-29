"""Golden faithful/unfaithful paraphrases for the private citizen validator.

Synthetic sentences in ordinance style; they are not legal text of Pachacámac.
Each case pins the exact verdict so false accepts and false rejects both fail.
"""

import json
from pathlib import Path

import pytest

from app.rag_v2.private_citizen_generation import PrivateValidationError, validate_citizen_draft


CASES = json.loads((Path(__file__).with_name("fixtures") / "claim_validation_golden.json")
                   .read_text(encoding="utf-8"))


def verdict(case):
    context = json.dumps([{"source_id": "S1", "content": "Texto previo. " + case["quote"] + " Texto final."}],
                         ensure_ascii=False)
    claim = {"statement": case["statement"], "source_id": "S1", "quote": case["quote"]}
    try:
        validate_citizen_draft({"sufficient_evidence": True, "claims": [claim]}, context)
    except PrivateValidationError as error:
        assert error.code == "paraphrase_unsupported" and error.claim_index == 0
        return error.detail
    return "accept"


def test_golden_inventory_covers_every_risk_category():
    assert len(CASES) >= 50 and len({case["id"] for case in CASES}) == len(CASES)
    expected = {case["expected"] for case in CASES}
    assert {"accept", "polarity", "modality", "permission_scope", "condition_omitted",
            "number_not_quoted", "scope_expanded"} <= expected
    accepts = sum(case["expected"] == "accept" for case in CASES)
    assert 0.3 <= accepts / len(CASES) <= 0.6  # Both error directions stay measured.


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_golden_claim_verdict(case):
    assert verdict(case) == case["expected"], case["category"]
