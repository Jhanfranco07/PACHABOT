"""Published evidence replay: no baseline, PDF import, network or paid calls."""
from dataclasses import replace
import json
from pathlib import Path
from unittest.mock import MagicMock

from app.rag_v2.evaluation.real_corpus import Catalog, ExperimentalGraph, ParentRetriever, _scope_allows
from app.rag_v2.orchestration.generator import _document_quote
from app.rag_v2.orchestration.graph import _allowed


ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / "data/rag_v2_candidates/etapa7_4/v1-e85b8874a0d4ccb4"
RESULT = ROOT / ("data/rag_v2_candidates/etapa7_4/evaluation/results/"
                 "paid_experimental-20261127T213721Z-585b6541e4b6/evaluation_results.json")


def test_published_ranking_keeps_all_documentary_reference_passages():
    docs = [json.loads(line) for line in (BUNDLE / "candidates.jsonl").read_text(encoding="utf-8").splitlines()]
    report = json.loads(RESULT.read_text(encoding="utf-8"))
    catalog = Catalog(docs, report["manifest_id"])
    known = {hit.source_chunk_id: hit for hit in catalog.hits()}

    class RecordedStore:
        def __init__(self, ranking):
            self.ranking = ranking

        def search_vector(self, _vector, options):
            return [replace(known[row["candidate_id"]], similarity=row["similarity"])
                    for row in self.ranking if row["candidate_id"] in known
                    and row["similarity"] >= options.min_similarity]

    for case in report["cases"]:
        if not case["conclusive"]:
            continue
        hits = ParentRetriever(RecordedStore(case["retrieval_ranking"]), catalog).retrieve(
            [], top_k=4, min_similarity=0.12, question=case["question"])
        assert len(hits) <= 4
        assert {h.source_chunk_id for h in hits} & set(case["expected_candidates"]), case["id"]
        assert any(case["reference_answer"] in h.content for h in hits), case["id"]
        payload = [{"source_id": f"S{i+1}", "content": h.content} for i, h in enumerate(hits)]
        assert len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) <= 8000
        by_parent = {}
        for hit in hits:
            by_parent.setdefault(hit.metadata["parent_id"], set()).add(hit.source_chunk_id)
        for parent, selected in by_parent.items():
            assert selected == {h.source_chunk_id for h in catalog.hits()
                                if h.metadata["parent_id"] == parent}
        assert all(h.metadata["excluded"] and h.metadata["legal_review_status"] == "pending_review"
                   for h in hits)
        assert all(_scope_allows(h, case["question"]) for h in hits)
        assert all(not _allowed(h, 0.12) for h in hits)


def _synthetic_doc(chunk_id, section, article, text):
    return {"id": chunk_id, "page_content": text, "metadata": {
        "document_id": "synthetic-document", "source_key": "synthetic_ordinance",
        "source_title": "Ordenanza sintética", "article_label": article,
        "section_title": section, "unit_kind": "synthetic_test",
        "modificado_por": "", "parent_id": chunk_id, "part_index": 1,
        "part_count": 1, "body_offset": 0,
        "legal_review_status": "pending_review", "excluded": True}}


def test_synthetic_general_question_rejects_transitory_evidence_in_langgraph():
    quote = "TRANSITORIA PRIMERA: golosinas requieren registro sanitario en este supuesto temporal."
    catalog = Catalog([_synthetic_doc("transitory", "DISPOSICIONES TRANSITORIAS", "", quote)], "synthetic")
    hit = catalog.hits()[0]
    embeddings, retriever, generator = MagicMock(), MagicMock(), MagicMock()
    embeddings.embed_query.return_value = [1.0] + [0.0] * 1535
    retriever.retrieve.return_value = [hit]
    generator.generate.return_value = {"sufficient_evidence": True,
                                       "excerpts": [{"source_id": "S1", "quote": quote}]}
    general = "¿El giro de golosinas exige registro sanitario?"
    graph = ExperimentalGraph(embeddings, retriever, generator, catalog,
                              [{"question": general, "conclusive": True}])
    state = graph.invoke(general)
    assert state["status"] == "abstained" and not state["references"]
    assert state["trace"] == ["validate", "embed", "retrieve", "evaluate", "abstain"]
    generator.generate.assert_not_called()

    explicit = "¿Qué dice la disposición transitoria Primera sobre golosinas?"
    graph = ExperimentalGraph(embeddings, retriever, generator, catalog,
                              [{"question": explicit, "conclusive": True}])
    state = graph.invoke(explicit)
    assert state["status"] == "answered" and state["references"][0]["source_chunk_id"] == "transitory"
    assert state["references"][0]["section_title"] == "DISPOSICIONES TRANSITORIAS"


def test_synthetic_retriever_expands_complete_article_without_transitory():
    docs = [_synthetic_doc("transitory", "DISPOSICIONES TRANSITORIAS", "",
                           "Golosinas con registro sanitario durante solicitudes temporales.")]
    for index, body in enumerate(("Artículo 21. Rubros permitidos.",
                                  "Golosinas envasadas con registro sanitario y vencimiento vigente.",
                                  "Otras condiciones de venta del artículo."), 1):
        doc = _synthetic_doc(f"article-{index}", "MODIFICATORIA", "21", body)
        doc["metadata"].update(parent_id="article-parent", part_index=index, part_count=3)
        docs.append(doc)
    catalog = Catalog(docs, "synthetic")
    hits = {h.source_chunk_id: h for h in catalog.hits()}

    class RankedStore:
        def search_vector(self, _vector, _options):
            return [replace(hits["transitory"], similarity=0.95),
                    replace(hits["article-2"], similarity=0.8)]

    retriever = ParentRetriever(RankedStore(), catalog)
    result = retriever.retrieve([], top_k=4, min_similarity=0.12,
                                question="¿Las golosinas exigen registro sanitario y vencimiento vigente?")
    assert [hit.source_chunk_id for hit in result] == ["article-1", "article-2", "article-3"]
    assert [hit.metadata["part_index"] for hit in result] == [1, 2, 3]
    assert retriever.last_ranking[0]["candidate_id"] == "transitory"


def test_synthetic_irrelevant_literal_quote_abstains_after_generation():
    quote = "ARTÍCULO 21. La tarifa anual administrativa se consulta en otra oficina."
    catalog = Catalog([_synthetic_doc("article", "MODIFICATORIA", "21", quote)], "synthetic")
    embeddings, retriever, generator = MagicMock(), MagicMock(), MagicMock()
    embeddings.embed_query.return_value = [1.0] + [0.0] * 1535
    retriever.retrieve.return_value = catalog.hits()
    generator.generate.return_value = {"sufficient_evidence": True,
                                       "excerpts": [{"source_id": "S1", "quote": quote}]}
    question = "¿Qué registro sanitario exigen las golosinas?"
    state = ExperimentalGraph(embeddings, retriever, generator, catalog,
                              [{"question": question, "conclusive": True}]).invoke(question)
    assert state["status"] == "abstained" and "citation_not_directly_relevant" in state["errors"]
    assert not state["references"] and state["calls"]["llm"] == 1


def test_abbreviated_quote_is_replaced_with_verbatim_source_line():
    content = "Artículo 21. Golosinas y afines, debidamente envasados con registro sanitario y con fecha de vencimiento vigente. CÓDIGO G 001\n"
    quote = _document_quote("Artículo 21. Golosinas y afines, ...", content)
    assert quote == content.splitlines()[0] and quote.endswith("CÓDIGO G 001") and "..." not in quote


def test_quote_resolution_rejects_fabrication_and_ambiguous_anchor():
    for proposed, source in [("Registro sanitario inventado...", "Texto sin ese dato"),
                             ("La misma frase larga literal...", "La misma frase larga literal A\nLa misma frase larga literal B"),
                             ("frase larga desde el medio...", "Inicio con frase larga desde el medio y una cláusula nueva"),
                             ("Este inicio literal es largo...", "Este inicio literal es largo " + "y" * 500)]:
        try:
            _document_quote(proposed, source)
        except ValueError:
            pass
        else:
            raise AssertionError("An unsupported quote was accepted")
