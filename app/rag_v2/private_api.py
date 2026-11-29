"""Separate localhost-only experimental ASGI app; never mounted on citizen routes."""

import json
from hashlib import sha256
import os
import secrets
import ssl
import socket
from pathlib import Path
from threading import Lock
from types import SimpleNamespace

import certifi
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.config import BASE_DIR, get_settings
from app.rag_v2.evaluation.budget import (DisabledAsyncResource, GuardedChatResource,
                                          GuardedEmbeddingsResource, RunBudget)
from app.rag_v2.evaluation.real_corpus import (CHAT_MODEL, MODEL, Catalog, ExperimentalGraph,
                                               ExperimentalPgStore, ParentRetriever, build_plan,
                                               free_preflight, limits_from_plan)
from app.rag_v2.embeddings.openai import create_embeddings, validate_vectors
from app.rag_v2.orchestration.generator import create_answer_generator
from app.rag_v2.orchestration.graph import ABSTENTION


PLAN_ID = "98bb0f74ef81aadcfcdf07bbde1f37b37ff046fef5cbd05d660c951b1291935f"
BUNDLE = Path("data/rag_v2_candidates/etapa7_4/v1-e85b8874a0d4ccb4")
PLAN_FILE = Path("data/rag_v2_candidates/etapa7_4/evaluation/v1-98bb0f74ef81aadc/evaluation_plan.json")
NOTICE = "EXPERIMENTO DOCUMENTAL NO VALIDADO JURIDICAMENTE"


class PrivateQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    case_id: str = Field(pattern=r"^CA(0[1-9]|1[0-8])$")


def _public_openai_tls():
    context = ssl.create_default_context(cafile=certifi.where())
    with socket.create_connection(("api.openai.com", 443), timeout=10) as plain:
        with context.wrap_socket(plain, server_hostname="api.openai.com") as secure:
            issuer = " ".join(value for part in secure.getpeercert()["issuer"] for _, value in part)
            if "norton" in issuer.lower():
                raise ValueError("Intercepted TLS is not authorized")


class PrivateExperiment:
    """One bounded process session, fixed benchmark questions and no retries."""

    def __init__(self):
        plan_dir = (BASE_DIR / PLAN_FILE).parent
        saved = None
        if plan_dir.exists():
            checksums = json.loads((plan_dir / "checksums.json").read_text(encoding="utf-8"))
            if set(checksums) != {"evaluation_cases.jsonl", "evaluation_plan.json", "offline_report.json"}:
                raise ValueError("Experimental plan export inventory mismatch")
            if not all(sha256((plan_dir / name).read_bytes()).hexdigest() == expected
                       for name, expected in checksums.items()):
                raise ValueError("Experimental plan export checksum mismatch")
            saved = json.loads((BASE_DIR / PLAN_FILE).read_text(encoding="utf-8"))
        plan, cases, pool = build_plan(BASE_DIR, BASE_DIR / BUNDLE,
                                       verification_mode="published", max_context_bytes=7000)
        if ((saved is not None and plan != saved) or plan["plan_id"] != PLAN_ID
                or get_settings().rag_engine != "legacy"):
            raise ValueError("Experimental plan or legacy boundary changed")
        if plan["max_retries"] != 0 or plan["embedding_request_upper_bound"] != 13 or plan["llm_request_upper_bound"] != 11:
            raise ValueError("Experimental request caps changed")
        _public_openai_tls()
        free_preflight(plan, pool)
        self.plan, self.cases, self.pool = plan, {case["id"]: case for case in cases}, pool
        self.budget = RunBudget(plan, "0.10")
        self.seen = set()
        self.graph = None

    def _graph(self):
        if self.graph is None:
            settings = get_settings()
            provider = create_embeddings(settings.openai_api_key, max_retries=0,
                                         check_embedding_ctx_length=False)
            provider.client = GuardedEmbeddingsResource(provider.client, self.budget, MODEL)
            provider.async_client = DisabledAsyncResource()
            generator = create_answer_generator(settings.openai_api_key, CHAT_MODEL)
            limits = limits_from_plan(self.plan)
            generator.client = SimpleNamespace(chat=SimpleNamespace(completions=GuardedChatResource(
                generator.client.chat.completions, self.budget, CHAT_MODEL, limits.max_output_tokens)))
            vectors = provider.embed_documents([item["page_content"] for item in self.pool])
            validate_vectors(vectors, len(self.pool))
            catalog = Catalog(self.pool, self.plan["manifest_id"])
            store = ExperimentalPgStore(catalog, vectors)
            self.graph = ExperimentalGraph(provider, ParentRetriever(store, catalog), generator,
                                           catalog, list(self.cases.values()), limits)
        return self.graph

    def answer(self, case_id):
        if case_id not in self.cases or case_id in self.seen:
            raise ValueError("Unknown or already attempted experimental case")
        self.seen.add(case_id)  # No repeat even after an uncertain provider failure.
        case = self.cases[case_id]
        if not case["conclusive"]:
            return {"status": "abstained", "answer": ABSTENTION, "references": [],
                    "notice": NOTICE, "cost_usd": str(self.budget.actual)}
        if self.budget.halted:
            raise ValueError("Experimental budget halted")
        state = self._graph().invoke(case["question"])
        refs = [{key: ref.get(key) for key in ("source_id", "title", "article_label", "section_title")}
                for ref in state["references"]]
        return {"status": state["status"], "answer": state["answer"], "references": refs,
                "notice": NOTICE, "cost_usd": str(self.budget.actual)}


def create_private_app(service_factory=PrivateExperiment):
    app = FastAPI(title="PachaBot RAG v2 private local experiment", docs_url=None,
                  redoc_url=None, openapi_url=None)
    lock = Lock()
    holder = {"service": None, "disabled": False}

    def authorize(request, authorization):
        settings = get_settings()
        enabled = os.getenv("RAG_V2_PRIVATE_API_ENABLED") == "1"
        token = os.getenv("RAG_V2_PRIVATE_API_TOKEN", "")
        local = request.client and request.client.host in {"127.0.0.1", "::1", "testclient"}
        if (holder["disabled"] or not enabled or settings.app_env != "development"
                or os.getenv("APP_ENV", settings.app_env) != "development"
                or settings.rag_engine != "legacy"
                or os.getenv("RAG_ENGINE", settings.rag_engine) != "legacy" or not local):
            raise HTTPException(status_code=404, detail="Unavailable")
        if len(token) < 32 or not authorization or not secrets.compare_digest(authorization, f"Bearer {token}"):
            raise HTTPException(status_code=401, detail="Unauthorized")

    @app.post("/experimental/query")
    async def query(request: Request, authorization: str | None = Header(default=None)):
        authorize(request, authorization)
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 4096:
                raise HTTPException(status_code=413, detail="Request too large")
        try:
            payload = PrivateQuery.model_validate_json(bytes(body))
        except ValidationError:
            raise HTTPException(status_code=422, detail="Invalid experimental input") from None

        def execute():
            with lock:
                if holder["service"] is None:
                    holder["service"] = service_factory()
                return holder["service"].answer(payload.case_id)

        try:
            return await run_in_threadpool(execute)
        except ValueError:
            raise HTTPException(status_code=422, detail="Case rejected or preflight unavailable") from None
        except Exception:
            raise HTTPException(status_code=503, detail="Experimental service unavailable") from None

    @app.post("/experimental/disable")
    def disable(request: Request, authorization: str | None = Header(default=None)):
        authorize(request, authorization)
        with lock:
            holder["disabled"] = True
        return {"status": "disabled"}

    return app


app = create_private_app()
