"""Local fail-closed budget ledger for the private paid simulator."""

from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
from threading import RLock

from app.rag_v2.evaluation.budget import RunBudget


class PersistentRunBudget(RunBudget):
    def __init__(self, plan, limit, path: Path, *, max_limit=Decimal("0.10")):
        chosen = Decimal(limit)
        if not chosen.is_finite() or not 0 < chosen <= Decimal(max_limit):
            raise ValueError("Invalid private budget")
        super().__init__(plan, min(chosen, Decimal("0.10")))
        self.limit = chosen
        self.path = Path(path)
        self.plan_id = plan["plan_id"]
        self.max_limit = Decimal(max_limit)
        self._disk_lock = RLock()
        if self.path.exists():
            self._load()
            if self.limit != self._loaded_limit or self.halted:
                self._write()
        else:
            self._write()

    def _load(self):
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if (set(data) != {"version", "plan_id", "limit_usd", "reserved_usd", "actual_usd",
                          "calls", "tokens", "reported_tokens", "halted", "failure"}
                or data["version"] != 1 or data["plan_id"] != self.plan_id
                or set(data["calls"]) != set(self.calls)
                or set(data["tokens"]) != set(self.tokens)
                or set(data["reported_tokens"]) != set(self.reported_tokens)):
            raise ValueError("Private budget ledger invalid")
        stored_limit = Decimal(data["limit_usd"])
        self._loaded_limit = stored_limit
        reserved = Decimal(data["reserved_usd"])
        actual = Decimal(data["actual_usd"])
        if (not all(x.is_finite() for x in (stored_limit, reserved, actual))
                or not 0 < stored_limit <= Decimal("25")
                or not 0 <= actual <= reserved <= stored_limit
                or any(type(v) is not int or v < 0 or v > self.caps[k] for k, v in data["calls"].items())
                or any(type(v) is not int or v < 0 or v > self.token_caps[k] for k, v in data["tokens"].items())
                or any(type(v) is not int or v < 0 for v in data["reported_tokens"].values())
                or type(data["halted"]) is not bool):
            raise ValueError("Private budget ledger values invalid")
        # A deliberate local configuration change may raise the cap without
        # erasing previous reservations or reported usage.
        if reserved > self.limit:
            self.halted, self.failure = True, "configured_limit_below_prior_reservations"
        else:
            self.halted, self.failure = data["halted"], data["failure"]
        self.reserved, self.actual = reserved, actual
        self.calls, self.tokens, self.reported_tokens = data["calls"], data["tokens"], data["reported_tokens"]

    def _write(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"version": 1, "plan_id": self.plan_id, "limit_usd": str(self.limit),
                "reserved_usd": str(self.reserved), "actual_usd": str(self.actual),
                "calls": self.calls, "tokens": self.tokens, "reported_tokens": self.reported_tokens,
                "halted": self.halted, "failure": self.failure}
        fd, name = tempfile.mkstemp(prefix=".rag_v2_budget_", suffix=".tmp", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(data, stream, sort_keys=True)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def reserve(self, kind, input_tokens, output_tokens=0):
        with self._disk_lock:
            self._load()
            try:
                ticket = super().reserve(kind, input_tokens, output_tokens)
            except Exception:
                self._write()
                raise
            self._write()  # Must complete before the paid HTTP call.
            return ticket

    def can_reserve(self, kind, input_tokens, output_tokens=0):
        """Read-only precheck; reserve() remains authoritative before HTTP."""
        if (kind not in self.calls or any(type(n) is not int or n < 0
                                         for n in (input_tokens, output_tokens))):
            return False
        with self._disk_lock:
            self._load()
            cost = (Decimal(input_tokens) * self.rates["embedding_input" if kind == "embedding" else "chat_input"]
                    + Decimal(output_tokens) * (self.rates["chat_output"] if kind == "llm" else Decimal(0))) / Decimal(1_000_000)
            amounts = {"embedding": input_tokens} if kind == "embedding" else {
                "chat_input": input_tokens, "chat_output": output_tokens}
            return (not self.halted and self.calls[kind] < self.caps[kind]
                    and self.reserved + cost <= self.limit
                    and all(self.tokens[key] + amount <= self.token_caps[key]
                            for key, amount in amounts.items()))

    def settle(self, ticket, usage):
        with self._disk_lock:
            result = super().settle(ticket, usage)
            # Provider usage is validated by RunBudget.settle. A completed call
            # cannot later consume its unused worst-case allowance. Uncertain
            # calls keep the full reservation because they may have been billed.
            kind, upper_input, upper_output = ticket
            used_input = result["prompt_tokens"]
            used_output = result["completion_tokens"]
            unused_input = upper_input - used_input
            unused_output = upper_output - used_output
            input_rate = self.rates["embedding_input" if kind == "embedding" else "chat_input"]
            unused = (Decimal(unused_input) * input_rate
                      + Decimal(unused_output) * self.rates["chat_output"]) / Decimal(1_000_000)
            self.reserved -= unused
            self.tokens["embedding" if kind == "embedding" else "chat_input"] -= unused_input
            if kind == "llm":
                self.tokens["chat_output"] -= unused_output
            self._write()
            return result

    def halt(self, reason):
        with self._disk_lock:
            super().halt(reason)
            self._write()

    def report(self):
        with self._disk_lock:
            self._load()
            return super().report()

    def recover_legacy_chat_cap(self, historical_plan):
        """Preserve and unlock only a pre-HTTP halt caused by obsolete chat caps."""
        with self._disk_lock:
            self._load()
            old_embedding_cap = historical_plan["embedding_token_upper_bound"]
            remaining = old_embedding_cap - self.tokens["embedding"]
            if not (self.halted and self.failure == "budget_or_request_limit"
                    and self.reserved < self.limit / 2
                    and 0 <= remaining < 2000
                    and self.calls["embedding"] < historical_plan["embedding_request_upper_bound"]
                    and self.calls["llm"] < historical_plan["llm_request_upper_bound"]):
                return False
            original = self.path.read_bytes()
            backup = self.path.with_name("rag_v2_real_budget_before_chat_cap_recovery.json")
            with backup.open("xb") as stream:
                stream.write(original)
                stream.flush()
                os.fsync(stream.fileno())
            audit = self.path.with_name("rag_v2_real_budget_recoveries.jsonl")
            event = {"reason": "legacy_evaluation_embedding_token_cap",
                     "previous_ledger_sha256": sha256(original).hexdigest(),
                     "previous_failure": self.failure,
                     "previous_reserved_usd": str(self.reserved),
                     "previous_actual_usd": str(self.actual)}
            with audit.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(event, sort_keys=True) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            self.halted, self.failure = False, None
            self._write()
            return True
