"""Independent paraphrase inventory; does not claim vector recall without embeddings."""

import json
from pathlib import Path

from app.config import BASE_DIR
from app.rag_v2.evaluation.real_corpus import build_plan
from app.rag_v2.private_api import BUNDLE


FIXTURE = Path(__file__).with_name("fixtures") / "semantic_paraphrases.json"


def test_eight_intents_have_distinct_formal_colloquial_indirect_typo_variants():
    rows = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert len(rows) == 8
    assert len({row["intent"] for row in rows}) == 8
    questions = []
    for row in rows:
        assert row["condition"] and row["unconfirmed"] and row["anchors"]
        assert [style for style, _ in row["variants"]] == ["formal", "colloquial", "indirect", "typo"]
        questions.extend(question for _, question in row["variants"])
    assert len(questions) == len(set(questions)) == 32
    historical = json.loads((BASE_DIR / "docs/rag_v2/etapa7_4_questions.json").read_text(encoding="utf-8"))
    assert not set(questions) & {case["question"] for case in historical}


def test_expected_anchors_resolve_to_published_candidates_without_legal_approval():
    _, _, pool = build_plan(BASE_DIR, BASE_DIR / BUNDLE,
                            verification_mode="published", max_context_bytes=7000)
    rows = json.loads(FIXTURE.read_text(encoding="utf-8"))
    for row in rows:
        for anchor in row["anchors"]:
            document, article = anchor.split(":")
            assert any(f"ordenanza_{document}_" in item["id"]
                       and item["metadata"].get("article_label") == article for item in pool)
