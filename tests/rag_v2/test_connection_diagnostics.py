import json
import socket
import ssl
from types import SimpleNamespace
from unittest.mock import MagicMock

import psycopg
import pytest

from app.rag_v2 import connection_diagnostics as diagnostic


def test_pooler_error_classification_never_returns_driver_details():
    secrets = ["postgresql://hidden:password@example.invalid/db", "fake-private-user", "fake-private-host", "fake-password"]
    error = psycopg.OperationalError("FATAL: (ENOTFOUND) tenant/user " + " ".join(secrets) + " not found")
    result = diagnostic.error_summary(error)
    assert result == {"error_class": "OperationalError", "sqlstate": None,
                      "server_error_code": "ENOTFOUND", "category": "pooler_tenant_user_not_found"}
    assert all(s not in json.dumps(result) for s in secrets)


@pytest.mark.parametrize("message,category", [
    ("password authentication failed for user hidden", "password_authentication_failed"),
    ("could not translate host hidden", "dns_resolution_failed"),
    ("connection timeout for hidden", "connection_timeout"),
    ("SSL connection failed to hidden", "tls_connection_failed"),
    ("connection refused hidden", "connection_refused"),
    ("unknown driver error with hidden secrets", "unclassified_connection_error"),
])
def test_driver_text_is_classified_but_not_echoed(message, category):
    result = diagnostic.error_summary(psycopg.OperationalError(message))
    assert result["category"] == category
    assert "hidden" not in json.dumps(result)


def test_network_probe_emits_counts_and_families_not_hosts_or_addresses(monkeypatch):
    host, address = "private-host.example", "192.0.2.10"
    monkeypatch.setattr(diagnostic.socket, "getaddrinfo", lambda *args: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 5432)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 5432))])
    sock = MagicMock()
    monkeypatch.setattr(diagnostic.socket, "socket", lambda *args: sock)
    result = diagnostic.network_probe(host, 5432)
    assert result["dns"] == "ok" and result["ipv4_records"] == 1 and result["ipv6_records"] == 0
    assert result["tcp_probes"][0]["reachable"]
    assert host not in json.dumps(result) and address not in json.dumps(result)
    sock.close.assert_called_once()


def test_dns_failure_is_not_mislabelled_pooler_enotfound(monkeypatch):
    def fail(*args):
        raise socket.gaierror(11001, "private endpoint cannot be resolved")
    monkeypatch.setattr(diagnostic.socket, "getaddrinfo", fail)
    result = diagnostic.network_probe("private-host", 5432)
    assert result["dns"] == "failed" and result["error"]["category"] == "dns_resolution_failed"
    assert "private" not in json.dumps(result)


def test_tls_probe_never_disables_verification_and_sanitizes_certificate_failure(monkeypatch):
    sock = MagicMock()
    sock.recv.return_value = b"S"
    connection = MagicMock()
    connection.__enter__.return_value = sock
    monkeypatch.setattr(diagnostic.socket, "create_connection", lambda *args, **kwargs: connection)
    context = MagicMock()
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = True
    error = ssl.SSLCertVerificationError(1, "private certificate details")
    error.verify_code = 19
    context.wrap_socket.side_effect = error
    monkeypatch.setattr(diagnostic.ssl, "create_default_context", lambda: context)
    result = diagnostic.tls_probe({"host": "private-host", "port": "5432"})
    assert result["postgres_ssl_request_accepted"] and not result["certificate_verified"]
    assert result["error"]["certificate_verify_code"] == 19
    assert "private" not in json.dumps(result)
    context.wrap_socket.assert_called_once_with(sock, server_hostname="private-host")
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname is True


def test_startup_routing_failure_is_before_postgres_session():
    def fail():
        raise psycopg.OperationalError("FATAL: (ENOTFOUND) tenant/user secret not found")
    report = diagnostic.postgres_probe(fail)
    assert not report["ok"]
    assert report["stage"] == "startup_pooler_tenant_routing"
    assert report["postgres_session_established"] is False and report["select_1"] is None
    assert "secret" not in json.dumps(report)


def test_same_evaluation_connector_select1_and_pgvector_are_read_only(monkeypatch):
    connect = MagicMock()
    cursor = connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [(1, "on"), (1536,)]
    monkeypatch.setattr(diagnostic, "_connect", connect)
    report = diagnostic.postgres_probe()
    assert report["ok"] and report["select_1"] == 1 and report["read_only"]
    assert report["pgvector_dimensions"] == 1536
    sql = [call.args[0] for call in cursor.execute.call_args_list]
    assert len(sql) == 2 and all(s.startswith("SELECT ") for s in sql)
    assert not any(t in " ".join(sql).upper().split() for t in ["INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP"])


def test_error_after_connect_has_correct_stage_and_session_state():
    connect = MagicMock()
    cursor = connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.execute.side_effect = psycopg.OperationalError("query failed; private detail")
    report = diagnostic.postgres_probe(connect)
    assert not report["ok"] and report["stage"] == "select_1"
    assert report["postgres_session_established"] is True
    assert "private" not in json.dumps(report)


def test_unknown_connector_failure_does_not_assert_session_never_established():
    def fail():
        raise ValueError("could have failed in a session SET statement")
    report = diagnostic.postgres_probe(fail)
    assert report["postgres_session_established"] is None
    assert report["stage"] == "evaluation_connector"


def test_read_write_session_or_bad_dimensions_never_passes():
    connect = MagicMock()
    cursor = connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [(1, "off")]
    assert not diagnostic.postgres_probe(connect)["ok"]
    cursor.fetchone.side_effect = [(1, "on"), (512,)]
    result = diagnostic.postgres_probe(connect)
    assert not result["ok"] and result["stage"] == "pgvector_select"


def test_diagnostic_cli_returns_json_without_secrets_or_paid_clients(monkeypatch, capsys):
    from scripts import check_rag_v2_db as cli
    report = {"postgres_preflight_ok": False, "paid_requests": 0, "remote_writes": 0}
    monkeypatch.setattr(diagnostic, "diagnose", lambda root: report)
    def forbidden(*args, **kwargs):
        raise AssertionError("No OpenAI clients in a PostgreSQL diagnostic")
    monkeypatch.setattr("openai.OpenAI", forbidden)
    with pytest.raises(SystemExit) as error:
        cli.main(["--diagnose"])
    assert error.value.code == 1
    assert json.loads(capsys.readouterr().out) == report


def test_default_database_check_remains_backward_compatible(monkeypatch, capsys):
    from scripts import check_rag_v2_db as cli
    monkeypatch.setattr(cli, "check_connection", lambda: {"database": "example", "role": "example",
                                                        "postgres_version": "17", "pgvector_version": "0.8", "tables": ["documents", "chunks"]})
    cli.main([])
    assert "conexion OK" in capsys.readouterr().out
