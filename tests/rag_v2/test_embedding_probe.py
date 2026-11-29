from copy import deepcopy
import json
from unittest.mock import MagicMock

import pytest

from app.config import Settings
from app.rag_v2.ingestion.adapter import prepare_sources
from app.rag_v2.ingestion.smoke import (
    PREFIX, environment_status, sample_sources, validate_plan, read_and_verify, run_probe,
)
from scripts import check_rag_v2_embeddings as cli


@pytest.fixture
def corpus(tmp_path):
    for index in range(4):
        (tmp_path / f"public_norm_{index}.txt").write_text(
            "TITULO I\nREGLAMENTO\nARTICULO 1.- Texto publico de prueba.\n"
            "ARTICULO 2.- Otro articulo de prueba.", encoding="utf-8")
    return Settings(raw_data_dir=tmp_path, rag_engine="legacy", openai_api_key="fake-key")


@pytest.mark.parametrize("limit", [1, 2, 3])
def test_bounded_copy_without_mutating_full_corpus(corpus, limit):
    original = prepare_sources(corpus)
    before = deepcopy(original)
    sample = sample_sources(original, limit)
    chunks, bound = validate_plan(sample)
    assert len(chunks) == limit and bound <= 3000
    assert original == before
    assert len(sample) == limit  # first chunk of each source, round-robin
    assert all(s.key.startswith(PREFIX) for s in sample)
    assert all(c.id.startswith(PREFIX) for c in chunks)
    assert sample == sample_sources(original, limit)


@pytest.mark.parametrize("limit", [0, -1, 4, 263, True, 1.5])
def test_invalid_limit_rejected(corpus, limit):
    with pytest.raises(ValueError):
        sample_sources(prepare_sources(corpus), limit)


def test_probe_rejects_budget_and_unisolated_keys(corpus):
    sample = sample_sources(prepare_sources(corpus))
    sample[0].chunks[0].page_content = "x" * 3001
    with pytest.raises(ValueError):
        validate_plan(sample)
    sample = sample_sources(prepare_sources(corpus))
    sample[0].key = "production-source"
    with pytest.raises(ValueError):
        validate_plan(sample)


def stored_rows(sample, vectors):
    pairs = [(s, c) for s in sample for c in s.chunks]
    rows = []
    for index, ((source, chunk), vector) in enumerate(zip(pairs, vectors)):
        rows.append((chunk.metadata["source_chunk_id"], f"chunk-{index}",
                     f"doc-{source.key}", f"doc-{source.key}", source.key,
                     json.dumps(vector), 1536, "text-embedding-3-small",
                     chunk.page_content, chunk.metadata["content_sha256"],
                     "pending_review", True, True, "pending_review", chunk.metadata))
    return rows


def reader(rows):
    conn = MagicMock()
    cur = conn.__enter__.return_value.cursor.return_value.__enter__.return_value
    cur.fetchall.return_value = rows
    return lambda: conn


def test_vector_readback_and_float4_tolerance(corpus):
    sample = sample_sources(prepare_sources(corpus))
    vectors = [[0.123456789] * 1536 for s in sample for _ in s.chunks]
    rows = stored_rows(sample, vectors)
    rows = [tuple(json.dumps([0.12345679] * 1536) if i == 5 else v
                  for i, v in enumerate(row)) for row in rows]
    assert len(read_and_verify(sample, vectors, reader(rows))) == 3


@pytest.mark.parametrize("column,value", [(3, "wrong-fk"), (6, 1535), (7, "wrong-model"),
    (8, "changed-content"), (9, "wrong-hash"), (10, "active"), (11, False),
    (12, False), (13, "active"), (14, {}), (5, json.dumps([9.0] * 1536))])
def test_readback_detects_corruption(corpus, column, value):
    sample = sample_sources(prepare_sources(corpus))
    vectors = [[1.0] * 1536 for s in sample for _ in s.chunks]
    rows = stored_rows(sample, vectors)
    row = list(rows[0])
    row[column] = value
    rows[0] = tuple(row)
    with pytest.raises(ValueError):
        read_and_verify(sample, vectors, reader(rows))


def test_readback_rejects_missing_or_duplicate_rows(corpus):
    sample = sample_sources(prepare_sources(corpus))
    vectors = [[1.0] * 1536 for s in sample for _ in s.chunks]
    rows = stored_rows(sample, vectors)
    for invalid in [rows[:-1], rows + [rows[0]]]:
        with pytest.raises(ValueError):
            read_and_verify(sample, vectors, reader(invalid))


def test_two_upserts_only_one_embedding_request(corpus):
    sample = sample_sources(prepare_sources(corpus))
    vectors = [[1.0] * 1536 for s in sample for _ in s.chunks]
    embedding, repo = MagicMock(), MagicMock()
    embedding.embed_documents.return_value = vectors
    repo.save.return_value = 3
    assert run_probe(sample, embedding, repo, reader(stored_rows(sample, vectors))) == 3
    embedding.embed_documents.assert_called_once()
    assert repo.save.call_count == 2
    assert repo.save.call_args_list[0] == repo.save.call_args_list[1]


def test_bad_vectors_never_reach_database(corpus):
    sample = sample_sources(prepare_sources(corpus))
    embedding, repo, connect = MagicMock(), MagicMock(), MagicMock()
    embedding.embed_documents.return_value = [[1.0]]
    with pytest.raises(ValueError):
        run_probe(sample, embedding, repo, connect)
    repo.save.assert_not_called()
    connect.assert_not_called()


def test_changed_ids_fail_idempotency(corpus, monkeypatch):
    sample = sample_sources(prepare_sources(corpus))
    embedding, repo = MagicMock(), MagicMock()
    embedding.embed_documents.return_value = [[1.0] * 1536 for _ in range(3)]
    repo.save.return_value = 3
    verifier = MagicMock(side_effect=[{"key": ("old-id", "doc")}, {"key": ("new-id", "doc")}])
    monkeypatch.setattr("app.rag_v2.ingestion.smoke.read_and_verify", verifier)
    with pytest.raises(ValueError, match="identifiers"):
        run_probe(sample, embedding, repo, MagicMock())


@pytest.mark.parametrize("args", [[], ["--dry-run"], ["--dry-run", "--max-chunks", "1"]])
def test_default_and_dry_run_never_access_network(corpus, monkeypatch, capsys, args):
    monkeypatch.setattr(cli, "get_settings", lambda: corpus)
    def forbidden(*args, **kwargs):
        pytest.fail("Offline preview attempted external I/O")
    monkeypatch.setattr("psycopg.connect", forbidden)
    monkeypatch.setattr("openai.resources.embeddings.Embeddings.create", forbidden)
    monkeypatch.setattr(cli, "run_probe", forbidden)
    monkeypatch.setenv("RAG_V2_DATABASE_URL", "postgresql://test:SECRET_SENTINEL@localhost/test?sslmode=require")
    cli.main(args)
    output = capsys.readouterr().out
    assert "DRY-RUN" in output
    assert "SECRET_SENTINEL" not in output and "fake-key" not in output


def test_environment_is_local_boolean_validation(corpus):
    status = environment_status(corpus, "postgresql://test:test@localhost/test?sslmode=require")
    assert all(status.values())
    assert not environment_status(corpus, "bad url")["RAG_V2_DATABASE_URL"]
    assert environment_status(corpus, "postgresql://test:test@localhost/test")["PostgreSQL_SSL"]
    assert not environment_status(corpus, "postgresql://test:test@localhost/test?sslmode=disable")["PostgreSQL_SSL"]


def test_execute_without_environment_cannot_embed(corpus, monkeypatch, capsys):
    monkeypatch.setattr(cli, "get_settings", lambda: corpus)
    monkeypatch.delenv("RAG_V2_DATABASE_URL", raising=False)
    probe = MagicMock()
    monkeypatch.setattr(cli, "run_probe", probe)
    with pytest.raises(SystemExit):
        cli.main(["--execute"])
    probe.assert_not_called()
    assert "fake-key" not in capsys.readouterr().out


def test_authorized_path_configuration_with_only_mocks(corpus, monkeypatch):
    monkeypatch.setattr(cli, "get_settings", lambda: corpus)
    monkeypatch.setenv("RAG_V2_DATABASE_URL", "postgresql://test:test@localhost/test")
    connection, factory, probe = MagicMock(), MagicMock(), MagicMock(return_value=3)
    monkeypatch.setattr("psycopg.connect", connection)
    monkeypatch.setattr("app.rag_v2.embeddings.openai.create_embeddings", factory)
    monkeypatch.setattr(cli, "run_probe", probe)
    cli.main(["--execute", "--max-chunks", "3"])
    assert connection.call_args.kwargs["sslmode"] == "require"
    assert factory.call_args.kwargs == {"max_retries": 0, "check_embedding_ctx_length": False}
    assert len(probe.call_args.args[0]) == 3
    probe.assert_called_once()
