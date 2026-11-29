"""Reserve worst-case cost BEFORE each synchronous paid HTTP resource call.

No refunds after timeouts/errors: an uncertain request may have been billed.
The cap is per execution and assumes the pinned, reviewed provider tariffs.
"""
from decimal import Decimal
import json
from threading import Lock


class BudgetExceeded(ValueError):
    pass


def text_bound(text):
    if not isinstance(text, str) or not text:
        raise ValueError("Nonempty text input required")
    return len(text.encode("utf-8"))


def message_bound(messages):
    if (not isinstance(messages, list) or len(messages) != 2
            or [m.get("role") for m in messages] != ["system", "user"]):
        raise ValueError("Only the experimental text-only messages are supported")
    # One token per UTF-8 byte plus a conservative message framing margin.
    return sum(text_bound(m["content"]) for m in messages) + 256


class RunBudget:
    def __init__(self, plan, limit):
        self.limit = Decimal(limit)
        if not self.limit.is_finite() or not 0 < self.limit <= Decimal("0.10"):
            raise ValueError("Invalid execution budget")
        self.rates = {k: Decimal(v) for k, v in plan["reference_rates_usd_per_million"].items()}
        self.caps = {"embedding": plan["embedding_request_upper_bound"], "llm": plan["llm_request_upper_bound"]}
        self.token_caps = {"embedding": plan["embedding_token_upper_bound"],
                           "chat_input": plan["chat_input_token_upper_bound"],
                           "chat_output": plan["chat_output_token_upper_bound"]}
        self.calls = {"embedding": 0, "llm": 0}
        self.tokens = dict.fromkeys(self.token_caps, 0)
        self.reserved = Decimal("0")
        self.actual = Decimal("0")
        self.reported_tokens = {"embedding_input": 0, "chat_input": 0, "chat_output": 0}
        self.events = []
        self.halted = False
        self.failure = None
        self._lock = Lock()

    def halt(self, reason):
        with self._lock:
            self.halted, self.failure = True, reason

    def reserve(self, kind, input_tokens, output_tokens=0):
        if kind not in self.calls or any(type(n) is not int or n < 0 for n in [input_tokens, output_tokens]):
            raise ValueError("Invalid budget request")
        amounts = {"embedding": input_tokens} if kind == "embedding" else {"chat_input": input_tokens, "chat_output": output_tokens}
        cost = (Decimal(input_tokens) * self.rates["embedding_input" if kind == "embedding" else "chat_input"]
                + Decimal(output_tokens) * self.rates["chat_output"]) / Decimal(1_000_000)
        with self._lock:
            if (self.halted or self.calls[kind] >= self.caps[kind] or self.reserved + cost > self.limit
                    or any(self.tokens[k] + n > self.token_caps[k] for k, n in amounts.items())):
                self.halted, self.failure = True, "budget_or_request_limit"
                raise BudgetExceeded("Execution budget exhausted before HTTP request")
            self.reserved += cost
            self.calls[kind] += 1
            for key, n in amounts.items():
                self.tokens[key] += n
        return (kind, input_tokens, output_tokens)

    def settle(self, ticket, usage):
        kind, upper_input, upper_output = ticket
        if hasattr(usage, "model_dump"):
            usage = usage.model_dump()
        if not isinstance(usage, dict):
            self.halt("missing_provider_usage")
            raise BudgetExceeded("Provider usage is required")
        used_input = usage.get("prompt_tokens")
        used_output = 0 if kind == "embedding" else usage.get("completion_tokens")
        if (any(type(n) is not int or n < 0 for n in [used_input, used_output])
                or used_input > upper_input or used_output > upper_output):
            self.halt("provider_usage_outside_reserved_bound")
            raise BudgetExceeded("Provider usage outside reservation")
        cost = (Decimal(used_input) * self.rates["embedding_input" if kind == "embedding" else "chat_input"]
                + Decimal(used_output) * self.rates["chat_output"]) / Decimal(1_000_000)
        with self._lock:
            self.actual += cost
            self.reported_tokens["embedding_input" if kind == "embedding" else "chat_input"] += used_input
            self.reported_tokens["chat_output"] += used_output
        return {"prompt_tokens": used_input, "completion_tokens": used_output, "reported_cost_usd": str(cost)}

    def record_event(self, kind, *, usage=None, finish_reason=None, refused=False, failure=None):
        allowed = {"stop", "length", "content_filter", "tool_calls", "function_call"}
        with self._lock:
            self.events.append({"kind": kind, "usage": usage,
                                "finish_reason": finish_reason if finish_reason in allowed else None,
                                "refused": bool(refused), "failure": failure})

    def report(self):
        return {"limit_usd": str(self.limit), "reserved_upper_bound_usd": str(self.reserved),
                "reported_usage_cost_usd": str(self.actual), "http_requests": self.calls.copy(),
                "reserved_tokens": self.tokens.copy(), "halted": self.halted, "failure": self.failure,
                "reported_tokens": self.reported_tokens.copy(), "requests": [dict(e) for e in self.events],
                "scope": "this_execution_only_at_pinned_tariffs; no_provider_account_billing_cap"}


class GuardedEmbeddingsResource:
    def __init__(self, inner, budget, model):
        self.inner, self.budget, self.model = inner, budget, model

    def create(self, **kwargs):
        if (set(kwargs) - {"input", "model", "dimensions", "encoding_format"}
                or kwargs.get("model") != self.model or kwargs.get("dimensions") != 1536
                or not isinstance(kwargs.get("input"), list) or not 1 <= len(kwargs["input"]) <= 64):
            self.budget.halt("invalid_embedding_request")
            raise ValueError("Unsupported embedding request")
        ticket = self.budget.reserve("embedding", sum(text_bound(t) for t in kwargs["input"]))
        try:
            result = self.inner.create(**kwargs)
            data = result if isinstance(result, dict) else result.model_dump()
            if data.get("model") != self.model:
                raise ValueError("Unexpected embedding model")
            usage = self.budget.settle(ticket, data.get("usage"))
            self.budget.record_event("embedding", usage=usage)
            return result
        except Exception:
            self.budget.halt(self.budget.failure or "embedding_request_failed_or_uncertain")
            self.budget.record_event("embedding", failure=self.budget.failure)
            raise


class GuardedChatResource:
    def __init__(self, inner, budget, model, max_output):
        self.inner, self.budget, self.model, self.max_output = inner, budget, model, max_output

    def create(self, **kwargs):
        if (set(kwargs) != {"model", "max_completion_tokens", "response_format", "messages"}
                or kwargs["model"] != self.model or type(kwargs["max_completion_tokens"]) is not int
                or not 1 <= kwargs["max_completion_tokens"] <= self.max_output
                or kwargs["response_format"] != {"type": "json_object"}):
            self.budget.halt("invalid_chat_request")
            raise ValueError("Unsupported chat request")
        ticket = self.budget.reserve("llm", message_bound(kwargs["messages"]), kwargs["max_completion_tokens"])
        try:
            result = self.inner.create(**kwargs, reasoning_effort="none", service_tier="default")
            if result.model != self.model or getattr(result, "service_tier", "default") not in {None, "default"}:
                raise ValueError("Unexpected model or service tier")
            usage = self.budget.settle(ticket, result.usage)
            choice = result.choices[0] if getattr(result, "choices", None) else None
            self.budget.record_event("llm", usage=usage, finish_reason=getattr(choice, "finish_reason", None),
                                     refused=bool(getattr(getattr(choice, "message", None), "refusal", None)))
            return result
        except Exception:
            self.budget.halt(self.budget.failure or "chat_request_failed_or_uncertain")
            self.budget.record_event("llm", failure=self.budget.failure)
            raise


class DisabledAsyncResource:
    async def create(self, **kwargs):
        raise ValueError("Async execution is outside the guarded benchmark")
