"""Read-only connection diagnostics with fixed messages and no secret output."""
import json
import os
from pathlib import Path
import re
import socket
import ssl
import struct

from dotenv import dotenv_values
import psycopg
from psycopg.conninfo import conninfo_to_dict

from app.rag_v2.db import get_database_url
from app.rag_v2.repositories.vector_search import _connect


def error_summary(error):
    """Never return driver text, URI, role, database name, endpoint or address."""
    message = str(error).lower()
    state = getattr(error, "sqlstate", None)
    state = state if isinstance(state, str) and re.fullmatch(r"[0-9A-Z]{5}", state) else None
    category, code = "unclassified_connection_error", None
    if "tenant/user" in message or "tenant or user not found" in message:
        category = "pooler_tenant_user_not_found"
        code = "ENOTFOUND" if "enotfound" in message else None
    elif state == "28P01" or "password authentication failed" in message:
        category = "password_authentication_failed"
    elif isinstance(error, socket.gaierror) or "could not translate host" in message or "getaddrinfo" in message:
        category = "dns_resolution_failed"
    elif "timeout" in message or "timed out" in message:
        category = "connection_timeout"
    elif isinstance(error, ssl.SSLCertVerificationError):
        category = "certificate_verification_failed"
    elif "ssl" in message or "tls" in message:
        category = "tls_connection_failed"
    elif "refused" in message:
        category = "connection_refused"
    result = {"error_class": type(error).__name__, "sqlstate": state,
              "server_error_code": code, "category": category}
    if isinstance(error, ssl.SSLCertVerificationError):
        result["certificate_verify_code"] = getattr(error, "verify_code", None)
    return result


def network_probe(host, port):
    result = {"dns": "not_checked", "ipv4_records": 0, "ipv6_records": 0, "tcp_probes": []}
    try:
        addresses = {(r[0], r[4]) for r in socket.getaddrinfo(host, port, socket.AF_UNSPEC, socket.SOCK_STREAM)}
    except OSError as error:
        return {**result, "dns": "failed", "error": error_summary(error)}
    result.update(dns="ok", ipv4_records=sum(f == socket.AF_INET for f, _ in addresses),
                  ipv6_records=sum(f == socket.AF_INET6 for f, _ in addresses))
    for family, address in sorted(addresses)[:4]:
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.settimeout(4)
        try:
            sock.connect(address)
            success, error = True, None
        except OSError as exc:
            success, error = False, error_summary(exc)
        finally:
            sock.close()
        result["tcp_probes"].append({"family": "IPv4" if family == socket.AF_INET else "IPv6",
                                      "reachable": success, "error": error})
    return result


def tls_probe(config):
    """Strict supplementary certificate check; never disable verification."""
    result = {"postgres_ssl_request_accepted": False, "certificate_verified": False}
    try:
        host, port = config["host"], int(config.get("port", 5432))
        with socket.create_connection((host, port), timeout=6) as sock:
            sock.sendall(struct.pack("!II", 8, 80877103))
            if sock.recv(1) != b"S":
                return result
            result["postgres_ssl_request_accepted"] = True
            context = ssl.create_default_context()
            root_cert = config.get("sslrootcert") or os.getenv("PGSSLROOTCERT")
            if root_cert and root_cert != "system":
                context.load_verify_locations(cafile=root_cert)
            with context.wrap_socket(sock, server_hostname=host) as secure:
                result.update(certificate_verified=True, tls_version=secure.version())
    except (OSError, ValueError) as error:
        result["error"] = error_summary(error)
    return result


def postgres_probe(connect=None):
    """The SAME connector used by experimental evaluation; no OpenAI import."""
    stage = "evaluation_connector"
    connected = False
    try:
        with (connect or _connect)() as conn:
            connected = True
            stage = "select_1"
            with conn.cursor() as cur:
                cur.execute("SELECT 1, current_setting('transaction_read_only')")
                one, read_only = cur.fetchone()
                if one != 1 or read_only != "on":
                    raise ValueError("Read-only validation failed")
                stage = "pgvector_select"
                cur.execute("SELECT extensions.vector_dims(%s::extensions.vector(1536))",
                            (json.dumps([1.0] + [0.0] * 1535),))
                dims = cur.fetchone()[0]
                if dims != 1536:
                    raise ValueError("pgvector dimensions mismatch")
        return {"ok": True, "stage": "completed", "postgres_session_established": True,
                "select_1": 1, "read_only": True, "pgvector_dimensions": dims}
    except Exception as error:
        summary = error_summary(error)
        # A pooler tenant lookup rejection is specifically a startup failure.
        # For other connector exceptions, _connect may have failed in its SET
        # statements: do not claim the PostgreSQL session was never established.
        if not connected and summary["category"] == "pooler_tenant_user_not_found":
            stage, established = "startup_pooler_tenant_routing", False
        else:
            established = True if connected else None
        return {"ok": False, "stage": stage, "postgres_session_established": established,
                "select_1": None, "error": summary}


def diagnose(root):
    from app.config import get_settings
    if get_settings().rag_engine != "legacy":
        raise ValueError("RAG_ENGINE must remain legacy")
    url = get_database_url()
    config = conninfo_to_dict(url)
    host = config.get("host", "")
    if not host or "," in host or "," in config.get("port", ""):
        raise ValueError("Single configured endpoint required")
    port = int(config.get("port", 5432))
    kind = "supavisor_session" if host.endswith(".pooler.supabase.com") and port == 5432 else (
        "supavisor_transaction" if host.endswith(".pooler.supabase.com") and port == 6543 else
        "supabase_direct" if host.startswith("db.") and host.endswith(".supabase.co") else "other")
    root_value = dotenv_values(Path(root) / ".env").get("RAG_V2_DATABASE_URL")
    network = network_probe(host, port)
    tls = tls_probe(config) if network["dns"] == "ok" else {"not_checked": "dns_failed"}
    postgres = postgres_probe()
    mode = config.get("sslmode", "unspecified")
    mode = mode if mode in {"unspecified", "disable", "allow", "prefer", "require", "verify-ca", "verify-full"} else "invalid"
    return {"configuration": {"connection_type": kind, "port": port,
                "effective_url_matches_root_dotenv": url == root_value,
                "sslmode_in_uri": mode,
                "effective_evaluation_sslmode": "require" if mode == "unspecified" else mode,
                "psycopg_version": psycopg.__version__, "libpq_version": psycopg.pq.version()},
            "network": network, "strict_tls_probe": tls, "postgres": postgres,
            "postgres_preflight_ok": postgres["ok"], "scope": "postgres_only; no_OpenAI_preflight_or_evaluation",
            "paid_requests": 0, "remote_writes": 0, "configured_url_modified": False}
