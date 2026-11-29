"""LangGraph E2E demo: offline by default; --execute explicitly permits remote calls."""
import argparse
import json

from app.rag_v2.orchestration.graph import RAGOrchestrator


def offline_services():
    from app.config import get_settings
    from app.rag_v2.ingestion.adapter import prepare_sources
    from app.rag_v2.retrieval.contracts import RetrievalResult
    from app.rag_v2.retrieval.service import VectorRetriever
    keys = {"ordenanza_108_2012", "ordenanza_227_2019",
            "base_conocimiento_comercio_ambulatorio_pachacamac"}
    hits = []
    for source in prepare_sources(get_settings()):
        if source.key not in keys or not source.chunks:
            continue
        chunk = source.chunks[0]
        m = chunk.metadata
        # Preserve pending legal review; never approve the real corpus for a demo.
        hits.append(RetrievalResult(m["source_chunk_id"], source.key, m["source_chunk_id"],
            source.key, source.title, "corpus_local", None, None, chunk.page_content,
            m["article_label"], m["section_title"], m["tipo_contenido"], m["knowledge_layer"],
            m["modificado_por"], m, {"legal_review_status": "pending_review"}, 0.9))
    if not hits:
        raise ValueError("Local comercio ambulatorio corpus is required")
    class Embeddings:
        def embed_query(self, question):
            return [1.0] + [0.0] * 1535
    class Store:
        def search_vector(self, vector, options):
            return hits[:options.top_k]
    class Generator:
        def generate(self, question, context, *, max_output_tokens):
            raise AssertionError("Pending-review corpus must not reach the LLM")
    return Embeddings(), VectorRetriever(Store()), Generator()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true")
    mode.add_argument("--execute", action="store_true",
                      help="Autoriza 1 embedding OpenAI, 1 SELECT y hasta 1 llamada LLM pagada")
    parser.add_argument("--question", default="Que debo consultar para renovar una autorizacion de comercio ambulatorio?")
    args = parser.parse_args(argv)
    try:
        from app.config import get_settings
        settings = get_settings()
        if settings.rag_engine != "legacy":
            raise ValueError("RAG_ENGINE must remain legacy")
        if args.execute:
            from app.rag_v2.embeddings.openai import create_embeddings
            from app.rag_v2.repositories.vector_search import PostgresVectorStore
            from app.rag_v2.retrieval.service import VectorRetriever
            from app.rag_v2.orchestration.generator import create_answer_generator
            print("EXECUTE: hasta 2 llamadas pagadas; PostgreSQL solo lectura. Sin reintentos.", flush=True)
            services = (create_embeddings(settings.openai_api_key, max_retries=0, check_embedding_ctx_length=False),
                        VectorRetriever(PostgresVectorStore()),
                        create_answer_generator(settings.openai_api_key, settings.openai_model))
        else:
            services = offline_services()
        result = RAGOrchestrator(*services).invoke(args.question)
        print(json.dumps({"mode": "remote" if args.execute else "offline_simulated",
            "status": result["status"], "answer": result["answer"], "calls": result["calls"],
            "errors": result["errors"], "trace": result["trace"],
            "references": [{k: r[k] for k in ["source_id", "title", "article_label"]}
                           for r in result["references"]]}, ensure_ascii=True))
        if result["errors"]:
            raise SystemExit(1)
    except Exception as error:
        print(f"Prueba interrumpida ({type(error).__name__}); detalles sensibles omitidos.")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
