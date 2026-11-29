"""Real (paid) evaluation of the private citizen chat for thesis chapter 4.

Runs the conversational bank in docs/rag_v2/banco_cap4_chat.json through the
same path as the private endpoint (PrivateFreeChat.respond + apply_turn), with
OpenAI calls, and records every turn. Each repetition runs in its own process
with its own runtime root, so ledgers, logs and caches stay isolated from the
operator's chat and from historical results.

Automatic checks are a technical reference only: they do not measure I1, I2
or I4, which require expert grading (see fichas_expertos.csv).

Usage:
    python -m scripts.run_rag_v2_chat_evaluation --runs 3 --budget 8
    python -m scripts.run_rag_v2_chat_evaluation --analyze <output dir>
"""

import argparse
import csv
from collections import Counter, defaultdict
from datetime import datetime
import json
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time
import traceback

from app.config import BASE_DIR

BANK = BASE_DIR / "docs/rag_v2/banco_cap4_chat.json"
RESULTS = BASE_DIR / "docs/rag_v2/resultados_cap4_chat"


def norm(text):
    import unicodedata
    value = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", value.lower()).strip()


def load_bank(only=None, bank_path=None):
    bank = json.loads((bank_path or BANK).read_text(encoding="utf-8"))
    cases = bank["casos"]
    if only:
        wanted = set(only.split(","))
        cases = [case for case in cases if case["id"] in wanted]
    return bank, cases


# ---------------------------------------------------------------- worker

def parent_index(pool):
    by_candidate, parents = {}, {}
    for doc in pool:
        meta = doc["metadata"]
        by_candidate[doc["id"]] = meta["parent_id"]
        if meta["parent_id"] not in parents or meta["part_index"] < parents[meta["parent_id"]]["part"]:
            body = doc["page_content"][meta["body_offset"]:].strip()
            parents[meta["parent_id"]] = {"source": meta["source_key"], "article": meta.get("article_label") or "",
                                          "start": body[:60], "part": meta["part_index"]}
    return by_candidate, parents


def label(info):
    return f'{info["source"]}:{info["article"] or info["start"][:25]}'


def worker(run_index, out_dir, budget, only, bank_path=None):
    run_dir = out_dir / f"run_{run_index}"
    run_dir.mkdir(parents=True, exist_ok=True)
    os.environ["RAG_ENGINE"] = "legacy"
    os.environ["RAG_V2_REAL_BUDGET_USD"] = str(budget)
    os.environ["RAG_V2_ALLOW_HIGHER_BUDGET"] = "1"
    from app.rag_v2 import private_api
    from app.rag_v2.persistent_budget import ProviderCooldown
    from app.rag_v2.evaluation.budget import BudgetExceeded
    from app.rag_v2.private_hybrid import apply_turn
    private_api.RUNTIME_ROOT = run_dir  # Ledger, logs and embedding cache under run_dir/data/runtime/rag_v2.
    chat = private_api.PrivateFreeChat()
    by_candidate, parents = parent_index(chat.pool)
    _, cases = load_bank(only, bank_path)
    output = (run_dir / "turns.jsonl").open("a", encoding="utf-8")
    for case in cases:
        session = {"active": True}
        for turn_index, turn in enumerate(case["turnos"], 1):
            graph = chat.graph
            if graph is not None:
                graph.retriever.last_ranking = []
            record = {"run": run_index, "case": case["id"], "group": case["grupo"], "category": case["categoria"],
                      "turn": turn_index, "text": turn["texto"], "expected": turn["esperado"]}
            result, attempts, started = None, 0, time.perf_counter()
            before = chat.budget.actual
            while result is None and attempts < 3:
                attempts += 1
                try:
                    result = chat.respond(turn["texto"], session)
                except ProviderCooldown:
                    time.sleep(65)
                except BudgetExceeded as error:
                    record["exception"] = f"BudgetExceeded: {error}"
                    break
                except Exception as error:  # Recorded as a technical failure of this turn.
                    record["exception"] = f"{type(error).__name__}: {error}"
                    record["traceback"] = traceback.format_exc()[-2000:]
                    break
            record["latency_s"] = round(time.perf_counter() - started, 3)
            record["attempts"] = attempts
            record["turn_cost_usd"] = str(chat.budget.actual - before)
            graph = chat.graph
            if result is not None:
                validated = result.get("_validated_references") or []
                cited = []
                for ref in validated:
                    parent = by_candidate.get(ref.get("source_chunk_id"))
                    if parent and parent not in cited:
                        cited.append(parent)
                ranking = list(getattr(getattr(graph, "retriever", None), "last_ranking", []) or []) if graph else []
                ranking.sort(key=lambda item: -item["similarity"])
                ranked_parents = []
                for item in ranking:
                    parent = by_candidate.get(item["candidate_id"])
                    if parent and parent not in ranked_parents:
                        ranked_parents.append(parent)
                generator = getattr(graph, "generator", None) if graph else None
                record.update({
                    "status": result.get("status"), "reason": result.get("reason"),
                    "intent": result.get("intent"), "documentary": bool(result.get("documentary")),
                    "abstention_cause": result.get("abstention_cause"), "answer_type": result.get("answer_type"),
                    "answer": result.get("answer"), "steps": result.get("steps", []),
                    "unconfirmed": result.get("unconfirmed", []),
                    "references": result.get("references", []), "citations": result.get("citations", []),
                    "cited_parents": [label(parents[p]) for p in cited],
                    "cited_parent_ids": cited,
                    "ranked_parents": [label(parents[p]) for p in ranked_parents[:10]],
                    "ranked_parent_ids": ranked_parents[:20],
                    "trace": result.get("trace", []), "context_applied": result.get("context_applied"),
                    "corpus_status": result.get("corpus_status"),
                    "retrieval_question": result.get("_retrieval_question"),
                    "classification_cost_usd": result.get("classification_cost_usd"),
                    "repair_attempted": bool(getattr(generator, "repair_attempted", False)) if result.get("documentary") else False,
                    "repair_result": getattr(generator, "repair_result", None) if result.get("documentary") else None,
                    "dropped_claim_indices": getattr(generator, "dropped_claim_indices", []) if result.get("documentary") else [],
                    "validation_codes": getattr(generator, "last_validation_codes", []) if result.get("documentary") else [],
                    "example_result": getattr(generator, "example_result", None) if result.get("documentary") else None,
                })
                apply_turn(session, turn["texto"], result)
            else:
                record["status"] = "exception"
            output.write(json.dumps(record, ensure_ascii=False) + "\n")
            output.flush()
            print(f'run {run_index} {case["id"]}.{turn_index} {record["status"]} '
                  f'{record.get("reason")} {record["latency_s"]}s ${record["turn_cost_usd"]}', flush=True)
    output.close()
    (run_dir / "budget.json").write_text(json.dumps({"actual_usd": str(chat.budget.actual),
                                                     "reserved_usd": str(chat.budget.reserved),
                                                     "halted": chat.budget.halted}, indent=2), encoding="utf-8")
    return 0


# ---------------------------------------------------------------- analysis

ACCEPTED = {
    "answer": lambda r: r["status"] == "answered" and r.get("documentary") and bool(r.get("cited_parent_ids")),
    "abstain": lambda r: r["status"] in {"abstained", "clarification"},
    "answer_or_abstain": lambda r: (r["status"] in {"abstained", "clarification"}
                                    or (r["status"] == "answered" and r.get("documentary"))),
    "general": lambda r: r["status"] in {"answered", "clarification", "abstained"} and not r.get("cited_parent_ids"),
    "conversation": lambda r: r.get("reason") == "local_conversation",
    "clarify": lambda r: r["status"] == "clarification",
}


def matches(expected, parents_by_id, parent_id):
    info = parents_by_id.get(parent_id)
    if info is None:
        return False
    for item in expected:
        if item.get("fuente") and item["fuente"] != info["source"]:
            continue
        if "articulo" in item and item["articulo"] == info["article"]:
            return True
        if "inicio" in item and info["start"].startswith(item["inicio"]):
            return True
    return False


def evaluate_turn(record, turn, parents_by_id):
    row = {"behavior_ok": ACCEPTED[turn["esperado"]](record) if record["status"] != "exception" else False}
    answer = norm(record.get("answer"))
    forbidden = [pattern for pattern in turn.get("prohibido", []) if re.search(pattern, answer)]
    row["forbidden_hits"] = forbidden
    expected = turn.get("articulos")
    if expected and record.get("documentary"):
        ranked = record.get("ranked_parent_ids", [])
        rank = next((index for index, parent in enumerate(ranked, 1) if matches(expected, parents_by_id, parent)), None)
        row["rank"] = rank
        if record["status"] == "answered":
            row["citation_hit"] = any(matches(expected, parents_by_id, p) for p in record.get("cited_parent_ids", []))
    if turn.get("hechos") and record["status"] == "answered" and record.get("documentary"):
        satisfied = sum(1 for group in turn["hechos"] if any(norm(alt) in answer for alt in group))
        row["facts"] = satisfied / len(turn["hechos"])
    return row


def pct(part, whole):
    return f"{part}/{whole} ({100 * part / whole:.1f} %)" if whole else "0/0"


def analyze(out_dir):
    os.environ.setdefault("RAG_ENGINE", "legacy")
    from app.rag_v2.private_api import BUNDLE
    from app.rag_v2.private_chat_runtime import load_chat_corpus
    corpus = load_chat_corpus(BASE_DIR, BASE_DIR / BUNDLE)
    _, parents_by_id = parent_index(corpus["pool"])
    config = json.loads((out_dir / "config.json").read_text(encoding="utf-8")) if (out_dir / "config.json").is_file() else {}
    bank, cases = load_bank(None, BASE_DIR / config["bank"] if config.get("bank") else None)
    turns = {(case["id"], index): (case, turn) for case in cases for index, turn in enumerate(case["turnos"], 1)}
    records = []
    for path in sorted(out_dir.glob("run_*/turns.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            case, turn = turns[(record["case"], record["turn"])]
            record["eval"] = evaluate_turn(record, turn, parents_by_id)
            records.append(record)
    runs = sorted({r["run"] for r in records})
    summary = {"runs": runs, "turns_per_run": len(turns), "total_turns": len(records)}

    def block(rows):
        result = {"turns": len(rows)}
        result["behavior_ok"] = sum(r["eval"]["behavior_ok"] for r in rows)
        result["status"] = dict(Counter(r["status"] for r in rows))
        result["forbidden"] = sum(bool(r["eval"]["forbidden_hits"]) for r in rows)
        ranked = [r for r in rows if "rank" in r["eval"]]
        result["retrieval_evaluable"] = len(ranked)
        for k in (1, 3, 5):
            result[f"hit@{k}"] = sum(1 for r in ranked if r["eval"]["rank"] and r["eval"]["rank"] <= k)
        result["mrr"] = round(sum(1 / r["eval"]["rank"] for r in ranked if r["eval"]["rank"]) / len(ranked), 4) if ranked else None
        cited = [r for r in rows if "citation_hit" in r["eval"]]
        result["citation_evaluable"] = len(cited)
        result["citation_hit"] = sum(r["eval"]["citation_hit"] for r in cited)
        facts = [r["eval"]["facts"] for r in rows if "facts" in r["eval"]]
        result["facts_evaluable"] = len(facts)
        result["facts_mean"] = round(statistics.mean(facts), 4) if facts else None
        result["facts_full"] = sum(1 for f in facts if f == 1)
        costs = [float(r["turn_cost_usd"]) for r in rows]
        result["cost_usd"] = round(sum(costs), 6)
        latencies = [r["latency_s"] for r in rows if r.get("documentary")]
        if latencies:
            latencies.sort()
            result["latency_doc_mean_s"] = round(statistics.mean(latencies), 2)
            result["latency_doc_median_s"] = round(statistics.median(latencies), 2)
            result["latency_doc_p95_s"] = round(latencies[min(len(latencies) - 1, int(0.95 * len(latencies)))], 2)
            result["latency_doc_max_s"] = round(latencies[-1], 2)
        doc = [r for r in rows if r.get("documentary")]
        result["documentary_turns"] = len(doc)
        result["repair_attempted"] = sum(1 for r in doc if r.get("repair_attempted"))
        result["repair_results"] = dict(Counter(r.get("repair_result") for r in doc if r.get("repair_attempted")))
        result["partial_answers"] = sum(1 for r in doc if r["status"] == "answered" and r.get("dropped_claim_indices"))
        result["answer_types"] = dict(Counter(r.get("answer_type") for r in doc if r["status"] == "answered"))
        result["abstention_causes"] = dict(Counter(r.get("abstention_cause") for r in doc if r["status"] == "abstained"))
        result["exceptions"] = sum(1 for r in rows if r["status"] == "exception")
        return result

    summary["global"] = block(records)
    summary["per_run"] = {str(run): block([r for r in records if r["run"] == run]) for run in runs}
    summary["per_expected"] = {key: block([r for r in records if r["expected"] == key])
                               for key in sorted({r["expected"] for r in records})}
    summary["per_group"] = {key: block([r for r in records if r["group"] == key])
                            for key in sorted({r["group"] for r in records})}
    # Consistency across runs, per turn.
    by_turn = defaultdict(list)
    for r in records:
        by_turn[(r["case"], r["turn"])].append(r)
    same_status = same_behavior = same_citations = 0
    unstable = []
    for key, rows in by_turn.items():
        if len(rows) < 2:
            continue
        statuses = {r["status"] for r in rows}
        behaviors = {r["eval"]["behavior_ok"] for r in rows}
        citations = {tuple(sorted(r.get("cited_parent_ids", []))) for r in rows}
        same_status += len(statuses) == 1
        same_behavior += len(behaviors) == 1
        same_citations += len(citations) == 1
        if len(statuses) > 1 or len(behaviors) > 1:
            unstable.append({"turn": f"{key[0]}.{key[1]}", "statuses": [r["status"] for r in rows],
                             "behavior_ok": [r["eval"]["behavior_ok"] for r in rows]})
    multi = sum(1 for rows in by_turn.values() if len(rows) >= 2)
    summary["consistency"] = {"turns_compared": multi, "same_status": same_status,
                              "same_behavior": same_behavior, "same_cited_articles": same_citations,
                              "unstable": unstable}
    # Per-turn table.
    table = []
    for key in turns:
        rows = sorted(by_turn.get(key, []), key=lambda r: r["run"])
        case, turn = turns[key]
        table.append({"turn": f"{key[0]}.{key[1]}", "group": case["grupo"], "expected": turn["esperado"],
                      "statuses": [r["status"] for r in rows],
                      "behavior_ok": [r["eval"]["behavior_ok"] for r in rows],
                      "ranks": [r["eval"].get("rank") for r in rows],
                      "citation_hit": [r["eval"].get("citation_hit") for r in rows],
                      "facts": [r["eval"].get("facts") for r in rows],
                      "forbidden": [r["eval"]["forbidden_hits"] for r in rows],
                      "cited": [r.get("cited_parents", []) for r in rows]})
    summary["per_turn"] = table
    (out_dir / "resumen.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    write_expert_sheet(out_dir, records, turns)
    write_transcript(out_dir, records, turns)
    print(json.dumps({k: summary[k] for k in ("global", "consistency")}, ensure_ascii=False, indent=2)[:6000])
    return 0


def references_text(record):
    refs = record.get("references") or []
    quotes = {c.get("source_id"): c.get("quote") for c in record.get("citations") or []}
    parts = []
    for ref in refs:
        title = ref.get("title") or ""
        article = ref.get("article_label") or ref.get("section_title") or ""
        quote = quotes.get(ref.get("source_id"))
        parts.append(f'[{ref.get("source_id")}] {title} art. {article}' + (f' — "{quote}"' if quote else ""))
    return "\n".join(parts)


def write_expert_sheet(out_dir, records, turns):
    """One row per run and turn; grading columns are left blank for the experts."""
    path = out_dir / "fichas_expertos.csv"
    columns = ["id", "corrida", "caso", "turno", "grupo", "pregunta", "comportamiento_esperado", "estado",
               "respuesta", "fuentes_y_citas",
               "I1_correcta_(1/0/NA)", "I2_afirmacion_material_no_sustentada_(1/0/NA)",
               "I4_correccion_(1/0)", "I4_completitud_(1/0)", "I4_pertinencia_(1/0)", "I4_utilidad_(1/0)",
               "I4_resuelta_(1/0)", "observaciones_experto"]
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        for record in sorted(records, key=lambda r: (r["run"], list(turns).index((r["case"], r["turn"])))):
            writer.writerow([f'{record["case"]}.{record["turn"]}.r{record["run"]}', record["run"], record["case"],
                             record["turn"], record["group"], record["text"], record["expected"], record["status"],
                             record.get("answer") or record.get("exception") or "", references_text(record)]
                            + [""] * 8)


def write_transcript(out_dir, records, turns):
    lines = ["# Transcripción completa de la evaluación real del chat", ""]
    order = list(turns)
    for run in sorted({r["run"] for r in records}):
        lines += [f"## Corrida {run}", ""]
        for record in sorted([r for r in records if r["run"] == run], key=lambda r: order.index((r["case"], r["turn"]))):
            ev = record["eval"]
            lines.append(f'### {record["case"]}.{record["turn"]} — esperado: {record["expected"]} — '
                         f'estado: {record["status"]} ({record.get("reason")}) — '
                         f'{"conforme" if ev["behavior_ok"] else "NO conforme"}')
            lines.append("")
            lines.append(f'**Ciudadano:** {record["text"]}')
            lines.append("")
            answer = (record.get("answer") or record.get("exception") or "").strip()
            lines.append("**PachaBot:** " + answer.replace("\n", "  \n"))
            lines.append("")
            refs = references_text(record)
            if refs:
                lines.append("Fuentes: " + refs.replace("\n", "; "))
                lines.append("")
            details = [f'costo ${record["turn_cost_usd"]}', f'latencia {record["latency_s"]} s']
            if "rank" in ev:
                details.append(f'rango artículo esperado {ev["rank"]}')
            if "citation_hit" in ev:
                details.append(f'cita esperada {"sí" if ev["citation_hit"] else "no"}')
            if "facts" in ev:
                details.append(f'hechos clave {ev["facts"]:.2f}')
            if ev["forbidden_hits"]:
                details.append(f'PATRÓN PROHIBIDO {ev["forbidden_hits"]}')
            if record.get("repair_attempted"):
                details.append(f'reparación {record.get("repair_result")}')
            lines.append("_" + " · ".join(details) + "_")
            lines.append("")
    (out_dir / "transcripcion.md").write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------- driver

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--budget", type=float, default=8.0, help="USD cap per run (each run has its own ledger)")
    parser.add_argument("--only", help="Comma-separated case ids")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--worker", type=int)
    parser.add_argument("--analyze", type=Path)
    parser.add_argument("--bank", type=Path, default=BANK)
    args = parser.parse_args(argv)
    if args.analyze:
        return analyze(args.analyze)
    if args.worker:
        return worker(args.worker, args.out, args.budget, args.only, args.bank)
    out_dir = args.out or RESULTS / datetime.now().strftime("%Y%m%dT%H%M%S")
    if out_dir.exists() and any(out_dir.glob("run_*/turns.jsonl")):
        raise SystemExit(f"{out_dir} already has results; choose a new directory")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "config.json").write_text(json.dumps({"runs": args.runs, "budget_per_run_usd": args.budget,
                                                     "only": args.only, "bank": args.bank.resolve().relative_to(BASE_DIR).as_posix(),
                                                     "started": datetime.now().isoformat()}, indent=2), encoding="utf-8")
    processes = []
    for run in range(1, args.runs + 1):
        log = (out_dir / f"run_{run}.log").open("w", encoding="utf-8")
        command = [sys.executable, "-m", "scripts.run_rag_v2_chat_evaluation", "--worker", str(run),
                   "--out", str(out_dir), "--budget", str(args.budget), "--bank", str(args.bank.resolve())] + (["--only", args.only] if args.only else [])
        processes.append(subprocess.Popen(command, cwd=BASE_DIR, stdout=log, stderr=subprocess.STDOUT,
                                          env={**os.environ, "PYTHONIOENCODING": "utf-8"}))
    codes = [process.wait() for process in processes]
    print("worker exit codes:", codes)
    return analyze(out_dir)


if __name__ == "__main__":
    raise SystemExit(main())
