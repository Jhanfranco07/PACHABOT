from unittest.mock import MagicMock

import pytest
from langchain_core.documents import Document

from app.config import Settings
from app.rag_v2.embeddings.openai import DIMENSIONS, create_embeddings, validate_vectors
from app.rag_v2.ingestion.adapter import prepare_sources
from app.rag_v2.ingestion.pipeline import ingest
from app.rag_v2.repositories.postgres import PostgresRepository
from scripts import ingest_rag_v2 as cli


@pytest.fixture
def corpus(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "ordenanza_227_2019.txt").write_text(
        "TITULO I\nREGLAMENTO\nARTICULO 57.- Texto incompleto.\n", encoding="utf-8"
    )
    (raw / "unknown.txt").write_text("Texto sin vigencia verificada.", encoding="utf-8")
    return Settings(raw_data_dir=raw, chunk_size=700, chunk_overlap=120)


def test_adapter_preserves_metadata_and_does_not_write(corpus):
    before = {p: p.read_bytes() for p in corpus.raw_data_dir.parent.rglob("*") if p.is_file()}
    sources = prepare_sources(corpus)
    chunks = [c for s in sources for c in s.chunks]
    assert len(sources) == 2
    assert chunks and all(isinstance(c, Document) for c in chunks)
    for c in chunks:
        assert c.metadata["requires_review"]
        assert c.metadata["excluded"]
        assert c.metadata["validity_status"] == "pending_review"
        assert c.metadata["source_trace"]
        assert {"article_label", "section_title", "tipo_contenido", "vigencia"} <= c.metadata.keys()
    truncated = next(c for c in chunks if c.metadata["article_label"] == "57")
    assert any(rule["target_article"] == "57"
               and rule["verification"].startswith("vigencia_no_verificable")
               for rule in truncated.metadata["modification_rules"])
    after = {p: p.read_bytes() for p in corpus.raw_data_dir.parent.rglob("*") if p.is_file()}
    assert before == after
    assert [c.id for c in chunks] == [c.id for s in prepare_sources(corpus) for c in s.chunks]


@pytest.mark.parametrize("vectors,count", [([], 1), ([[1.0] * 1535], 1),
    ([[float("nan")] * 1536], 1), ([[float("inf")] * 1536], 1),
    ([[0.0] * 1536], 1), ([[True] * 1536], 1), ([["1"] * 1536], 1)])
def test_invalid_vectors(vectors, count):
    with pytest.raises(ValueError):
        validate_vectors(vectors, count)


def test_valid_dimensions():
    validate_vectors([[1.0] * DIMENSIONS], 1)


def test_pipeline_uses_fake_embeddings(corpus):
    sources = prepare_sources(corpus)
    count = sum(len(s.chunks) for s in sources)
    embeddings = MagicMock()
    embeddings.embed_documents.return_value = [[1.0] * DIMENSIONS for _ in range(count)]
    repository = MagicMock()
    repository.save.return_value = count
    assert ingest(sources, embeddings, repository) == count
    repository.save.assert_called_once()


def test_invalid_embedding_never_writes(corpus):
    embeddings, repository = MagicMock(), MagicMock()
    embeddings.embed_documents.return_value = [[1.0]]
    with pytest.raises(ValueError):
        ingest(prepare_sources(corpus), embeddings, repository)
    repository.save.assert_not_called()


def test_repository_repeated_ingestion_is_idempotent(corpus):
    sources = prepare_sources(corpus)
    # Stateful DB mock emulates the two existing UNIQUE conflict targets.
    documents, chunks = {}, {}
    connection = MagicMock()
    cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
    def execute(query, params=None):
        if "INSERT INTO rag_v2.documents" in query:
            assert "ON CONFLICT (source_key) DO UPDATE" in query
            documents.setdefault(params[0], f"doc-{len(documents)}")
            cursor.fetchone.return_value = (documents[params[0]],)
        elif "INSERT INTO rag_v2.chunks" in query:
            assert "ON CONFLICT (source_chunk_id) DO UPDATE" in query
            chunks[params[1]] = params
    cursor.execute.side_effect = execute
    repo = PostgresRepository(connect=lambda: connection)
    count = sum(len(s.chunks) for s in sources)
    vectors = [[1.0] * DIMENSIONS for _ in range(count)]
    assert repo.save(sources, vectors) == count
    assert repo.save(sources, vectors) == count
    assert len(documents) == len(sources)
    assert len(chunks) == count
    for values in chunks.values():
        assert values[10] == "pending_review"
        assert values[11:13] == (True, True)
        assert values[6] == "text-embedding-3-small"


def test_repository_rejects_vectors_before_connecting(corpus):
    connect = MagicMock()
    with pytest.raises(ValueError):
        PostgresRepository(connect).save(prepare_sources(corpus), [])
    connect.assert_not_called()


def test_repository_failure_rolls_back(corpus):
    sources = prepare_sources(corpus)
    conn = MagicMock()
    cursor = conn.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.execute.side_effect = RuntimeError("simulated failure")
    count = sum(len(s.chunks) for s in sources)
    with pytest.raises(RuntimeError):
        PostgresRepository(lambda: conn).save(sources, [[1.0] * DIMENSIONS for _ in range(count)])
    assert conn.__exit__.call_args.args[0] is RuntimeError


@pytest.mark.parametrize("arguments", [[], ["--dry-run"]])
def test_preview_has_no_network_or_writes(corpus, monkeypatch, capsys, arguments):
    monkeypatch.setattr(cli, "get_settings", lambda: corpus)
    def forbidden(*args, **kwargs):
        raise AssertionError("Network call attempted")
    monkeypatch.setattr("psycopg.connect", forbidden)
    monkeypatch.setattr("openai.resources.embeddings.Embeddings.create", forbidden)
    monkeypatch.setattr("app.rag_v2.repositories.postgres.PostgresRepository.save", forbidden)
    cli.main(arguments)
    assert "DRY-RUN" in capsys.readouterr().out


def test_execute_reports_errors_without_details(corpus, monkeypatch, capsys):
    monkeypatch.setattr(cli, "get_settings", lambda: corpus)
    monkeypatch.setattr("app.rag_v2.db.get_database_url", lambda: (_ for _ in ()).throw(ValueError("SECRET")))
    with pytest.raises(SystemExit):
        cli.main(["--execute"])
    assert "SECRET" not in capsys.readouterr().out


def test_openai_configuration_without_requests(monkeypatch):
    factory = MagicMock()
    monkeypatch.setattr("langchain_openai.OpenAIEmbeddings", factory)
    create_embeddings("test-key-not-real")
    assert factory.call_args.kwargs["model"] == "text-embedding-3-small"
    assert factory.call_args.kwargs["dimensions"] == 1536
    assert factory.call_args.kwargs["base_url"] == "https://api.openai.com/v1"
