"""Private procedural ranking with published bytes and synthetic vector scores."""

from dataclasses import replace
from hashlib import sha256
import json

import pytest

from app.config import BASE_DIR
from app.rag_v2.evaluation.real_corpus import Catalog, build_plan, limits_from_plan
from app.rag_v2.private_api import BUNDLE, FreeQuestionGraph, PrivateProcedureRetriever


def test_private_procedure_selection_keeps_complete_canonical_articles():
    plan, _, pool = build_plan(BASE_DIR, BASE_DIR / BUNDLE,
                               verification_mode="published", max_context_bytes=7000)
    catalog = Catalog(pool, plan["manifest_id"])
    chosen = {
        ("ordenanza_108_2012", "34"): 0.72,
        ("ordenanza_108_2012", "39"): 0.71,
        ("ordenanza_108_2012", "1"): 0.69,
        ("ordenanza_108_2012", "31"): 0.49,
        ("ordenanza_108_2012", "32"): 0.63,
        ("ordenanza_227_2019", "30"): 0.53,
    }
    hits = []
    for hit in catalog.hits():
        for (document, article), similarity in chosen.items():
            if document in hit.source_chunk_id and hit.article_label == article:
                hits.append(replace(hit, similarity=similarity))
    hits.sort(key=lambda hit: -hit.similarity)

    class Store:
        def search_vector(self, vector, options):
            return hits

    retriever = PrivateProcedureRetriever(Store(), catalog)
    selected = retriever.retrieve([0.0], top_k=4, min_similarity=0.12,
                                  question="Quiero saber cómo tramitar mi permiso de comercio ambulatorio")
    selected_articles = {(hit.document_number, hit.article_label) for hit in selected}
    assert ("Ordenanza 108-2012-MDP/C", "31") in selected_articles
    assert ("Ordenanza 227-2019-MDP/C", "30") in selected_articles
    assert selected_articles == {("Ordenanza 108-2012-MDP/C", "31"),
                                 ("Ordenanza 108-2012-MDP/C", "32"),
                                 ("Ordenanza 227-2019-MDP/C", "30")}
    assert len(selected) <= 4
    assert all(catalog.accepts(hit) for hit in selected)
    graph = object.__new__(FreeQuestionGraph)
    graph.catalog = catalog
    graph.limits = limits_from_plan(plan)
    evaluated = graph._evaluate({"question": "Quiero saber cómo tramitar mi permiso de comercio ambulatorio",
                                 "retrieved_chunks": selected, "trace": []})
    context = json.loads(evaluated["context"])
    assert evaluated["retrieval_status"] == "ok"
    assert len(evaluated["context"].encode("utf-8")) <= plan["max_context_bytes"]
    assert len(context) == len(selected) == len(evaluated["references"])
    for item, hit, reference in zip(context, selected, evaluated["references"]):
        assert item["content"] == hit.content
        assert reference["source_chunk_id"] == hit.source_chunk_id
        assert reference["document_number"] == hit.document_number
        assert reference["article_label"] == hit.article_label
        assert sha256(item["content"].encode("utf-8")).digest() == sha256(hit.content.encode("utf-8")).digest()


@pytest.mark.parametrize("question", ["¿Cómo renuevo mi autorización?",
                                      "¿Cómo solicito la renovación?",
                                      "¿Cuánto cuesta solicitar la autorización?",
                                      "¿Cómo solicitar una sanción por vender sin autorización?"])
def test_non_procedural_query_preserves_existing_ranking(question):
    plan, _, pool = build_plan(BASE_DIR, BASE_DIR / BUNDLE,
                               verification_mode="published", max_context_bytes=7000)
    catalog = Catalog(pool, plan["manifest_id"])
    hit = next(item for item in catalog.hits() if item.article_label == "34"
               and "ordenanza_108_2012" in item.source_chunk_id)
    hit = replace(hit, similarity=0.7)

    class Store:
        def search_vector(self, vector, options):
            return [hit]

    retriever = PrivateProcedureRetriever(Store(), catalog)
    result = retriever.retrieve([0.0], top_k=4, min_similarity=0.12, question=question)
    assert [item.source_chunk_id for item in result] == [hit.source_chunk_id]
