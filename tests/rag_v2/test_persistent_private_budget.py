"""Paid HTTP reservations survive process restarts and fail closed."""

import json

import pytest

from app.config import BASE_DIR
from app.rag_v2.persistent_budget import PersistentRunBudget
from app.rag_v2.private_api import PLAN_FILE


def _plan():
    return json.loads((BASE_DIR / PLAN_FILE).read_text(encoding="utf-8"))


def test_reservations_usage_and_lower_limit_survive_restart(tmp_path):
    path = tmp_path / "budget.json"
    budget = PersistentRunBudget(_plan(), "0.10", path)
    ticket = budget.reserve("embedding", 100)
    budget.settle(ticket, {"prompt_tokens": 50})
    restarted = PersistentRunBudget(_plan(), "0.05", path)
    report = restarted.report()
    assert report["http_requests"]["embedding"] == 1
    assert report["reported_tokens"]["embedding_input"] == 50
    assert report["reserved_upper_bound_usd"] != "0"
    assert report["limit_usd"] == "0.05"
    assert PersistentRunBudget(_plan(), "0.10", path).report()["limit_usd"] == "0.10"


def test_successful_usage_releases_only_unused_reservation(tmp_path):
    path = tmp_path / "budget.json"
    budget = PersistentRunBudget(_plan(), "0.10", path)
    ticket = budget.reserve("llm", 1000, 200)
    reserved_before = budget.reserved
    budget.settle(ticket, {"prompt_tokens": 300, "completion_tokens": 50})
    expected_unused = (700 * budget.rates["chat_input"] + 150 * budget.rates["chat_output"]) / 1_000_000
    assert budget.reserved == reserved_before - expected_unused
    assert budget.reserved == budget.actual
    assert budget.tokens["chat_input"] == 300
    assert budget.tokens["chat_output"] == 50
    restarted = PersistentRunBudget(_plan(), "0.10", path)
    assert restarted.reserved == budget.reserved


def test_uncertain_call_keeps_full_reservation(tmp_path):
    path = tmp_path / "budget.json"
    budget = PersistentRunBudget(_plan(), "0.10", path)
    budget.reserve("llm", 1000, 200)
    before = budget.reserved
    budget.halt("uncertain_provider_error")
    restarted = PersistentRunBudget(_plan(), "0.10", path)
    assert restarted.reserved == before


def test_repair_precheck_is_read_only_and_blocks_insufficient_limit(tmp_path):
    path = tmp_path / "budget.json"
    budget = PersistentRunBudget(_plan(), "0.000001", path)
    original = path.read_bytes()
    assert budget.can_reserve("llm", 1000, 600) is False
    assert path.read_bytes() == original
    assert budget.calls["llm"] == 0 and budget.halted is False


def test_explicit_higher_private_budget_keeps_previous_reservations(tmp_path):
    path = tmp_path / "budget.json"
    budget = PersistentRunBudget(_plan(), "0.10", path)
    budget.reserve("embedding", 100)
    with pytest.raises(ValueError, match="budget"):
        PersistentRunBudget(_plan(), "0.50", path)
    raised = PersistentRunBudget(_plan(), "0.50", path, max_limit="25")
    assert raised.report()["limit_usd"] == "0.50"
    assert raised.report()["http_requests"]["embedding"] == 1
    assert raised.report()["reserved_upper_bound_usd"] != "0"


def test_corrupt_ledger_blocks_startup_and_halt_survives_restart(tmp_path):
    path = tmp_path / "budget.json"
    budget = PersistentRunBudget(_plan(), "0.10", path)
    budget.halt("uncertain_provider_error")
    assert PersistentRunBudget(_plan(), "0.10", path).report()["halted"] is True
    path.write_text('{"version":1}', encoding="utf-8")
    with pytest.raises(ValueError, match="ledger"):
        PersistentRunBudget(_plan(), "0.10", path)


def test_exhausted_reservation_is_persisted_before_any_http(tmp_path):
    path = tmp_path / "budget.json"
    budget = PersistentRunBudget(_plan(), "0.000001", path)
    with pytest.raises(ValueError):
        budget.reserve("embedding", 100)
    restarted = PersistentRunBudget(_plan(), "0.10", path)
    assert restarted.report()["halted"] is True
    assert restarted.report()["http_requests"]["embedding"] == 0


def test_legacy_chat_token_cap_recovery_preserves_ledger_and_uses_new_caps(tmp_path):
    plan = _plan()
    old_cap = plan["embedding_token_upper_bound"]
    path = tmp_path / "rag_v2_real_budget.json"
    old = PersistentRunBudget(plan, "0.10", path)
    old.reserve("embedding", old_cap - 1000)
    with pytest.raises(ValueError):
        old.reserve("embedding", 2000)
    original = path.read_bytes()
    chat_plan = dict(plan, embedding_request_upper_bound=256, llm_request_upper_bound=128,
                     embedding_token_upper_bound=2_000_000,
                     chat_input_token_upper_bound=3_000_000,
                     chat_output_token_upper_bound=128 * plan["max_output_tokens_per_call"])
    resumed = PersistentRunBudget(chat_plan, "0.10", path)
    assert resumed.recover_legacy_chat_cap(plan) is True
    assert resumed.report()["halted"] is False
    assert resumed.report()["http_requests"]["embedding"] == 1
    assert (tmp_path / "rag_v2_real_budget_before_chat_cap_recovery.json").read_bytes() == original
    assert resumed.recover_legacy_chat_cap(plan) is False
    assert resumed.reserve("embedding", 2000)
