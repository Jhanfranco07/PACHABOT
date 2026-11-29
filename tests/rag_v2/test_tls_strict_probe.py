"""Portable TLS probe tests; no network or certificate substitution."""
from unittest.mock import MagicMock

import pytest

from scripts import check_rag_v2_tls_strict as tls


def test_probe_requires_existing_ca_before_connect(tmp_path, monkeypatch):
    connect = MagicMock()
    monkeypatch.setattr(tls, "get_database_url", lambda: "postgresql://user:secret@pooler.example.com:5432/postgres")
    with pytest.raises(FileNotFoundError):
        tls.probe(tmp_path / "missing.crt", connect=connect)
    connect.assert_not_called()


def test_probe_uses_verify_full_hostname_and_read_only_select(tmp_path, monkeypatch):
    ca = tmp_path / "official-from-dashboard.crt"
    ca.write_text("fixture only", encoding="utf-8")
    monkeypatch.setattr(tls, "get_database_url", lambda: "postgresql://user:secret@pooler.example.com:5432/postgres")
    connect = MagicMock()
    cursor = connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (1, "on")
    assert tls.probe(ca, connect=connect)["hostname_verified_by_libpq"] is True
    kwargs = connect.call_args.kwargs
    assert kwargs["sslmode"] == "verify-full" and kwargs["sslrootcert"] == str(ca)
    assert "default_transaction_read_only=on" in kwargs["options"]
    assert [call.args[0] for call in cursor.execute.call_args_list] == [
        "SET TRANSACTION READ ONLY", "SELECT 1, current_setting('transaction_read_only')"]


def test_probe_rejects_ip_address_for_hostname_check(tmp_path, monkeypatch):
    ca = tmp_path / "ca.crt"
    ca.write_text("fixture only", encoding="utf-8")
    monkeypatch.setattr(tls, "get_database_url", lambda: "postgresql://user:secret@127.0.0.1:5432/postgres")
    connect = MagicMock()
    with pytest.raises(ValueError, match="DNS hostname"):
        tls.probe(ca, connect=connect)
    connect.assert_not_called()
