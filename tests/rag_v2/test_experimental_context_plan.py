"""Portable guards for the isolated experimental context setting."""
from copy import deepcopy

import pytest

from app.config import BASE_DIR
from app.rag_v2.evaluation.published_snapshot import BUNDLE
from app.rag_v2.evaluation.real_corpus import build_plan, limits_from_plan, offline, execute_experimental, CHAT_MODEL
from app.rag_v2.evaluation.budget import RunBudget, BudgetExceeded


@pytest.fixture(scope="module")
def plans():
    return build_plan(BASE_DIR, BASE_DIR / BUNDLE, verification_mode="published",
                      max_context_bytes=7000)


def test_limit_is_bound_to_distinct_plan_and_effective_graph(plans):
    new, new_cases, new_pool = plans
    assert limits_from_plan(new).max_context_bytes == 7000
    report = offline(new, new_cases, new_pool)
    assert report["passed"] == report["total"] == 18
    assert sum(row["status"] == "abstained" for row in report["questions"]) == 7
    assert all(len(str(row["context_sources"]).encode("utf-8")) <= 7000 for row in report["questions"])


def test_tampering_or_unauthorized_limit_fails_closed(plans):
    plan, cases, pool = plans
    with pytest.raises(ValueError, match="reference cost bound"):
        build_plan(BASE_DIR, BASE_DIR / BUNDLE, verification_mode="published",
                   max_context_bytes=8000)
    for key, value in (("max_context_bytes", 8000), ("cases_sha256", "0" * 64),
                       ("pool_sha256", "0" * 64), ("max_cost_usd", "1.00")):
        changed = deepcopy(plan)
        changed[key] = value
        with pytest.raises(ValueError):
            limits_from_plan(changed)
    with pytest.raises(ValueError):
        build_plan(BASE_DIR, BASE_DIR / BUNDLE, verification_mode="published", max_context_bytes=7500)
    with pytest.raises(BudgetExceeded):
        RunBudget(plan, "0.000001").reserve("llm", 100, 300)
    with pytest.raises(ValueError, match="context differs"):
        execute_experimental(BASE_DIR, BASE_DIR / BUNDLE, plan, cases, pool,
                             manifest_id=plan["manifest_id"], acknowledged=True,
                             max_cost_usd="0.10", model=CHAT_MODEL, plan_id=plan["plan_id"],
                             verification_mode="published", max_context_bytes=8000)
