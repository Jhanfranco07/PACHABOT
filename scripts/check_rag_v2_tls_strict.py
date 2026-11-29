"""Read-only verify-full probe with the project's official Supabase CA.

Download the certificate from Supabase Dashboard > Database Settings > SSL
Configuration first. This script never prints the connection string or secrets.
"""
import argparse
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict

from app.rag_v2.db import get_database_url


def probe(ca_path, *, connect=psycopg.connect):
    ca = Path(ca_path).resolve(strict=True)
    if not ca.is_file() or ca.stat().st_size == 0:
        raise ValueError("A nonempty official CA certificate file is required")
    url = get_database_url()
    info = conninfo_to_dict(url)
    host = info.get("host", "")
    if not host or host.replace(".", "").isdigit():
        raise ValueError("A DNS hostname is required for verify-full")
    with connect(url, sslmode="verify-full", sslrootcert=str(ca), connect_timeout=10,
                 options="-c default_transaction_read_only=on -c statement_timeout=15000") as conn:
        with conn.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute("SELECT 1, current_setting('transaction_read_only')")
            if tuple(cursor.fetchone()) != (1, "on"):
                raise ValueError("Read-only TLS probe failed")
    return {"sslmode": "verify-full", "hostname_verified_by_libpq": True,
            "read_only_select_1": True}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ca", required=True, help="Local path to the CA downloaded from the project's Supabase Dashboard")
    args = parser.parse_args(argv)
    try:
        print(probe(args.ca))
    except Exception as error:
        # Driver exceptions can contain the DSN or host. Only the class is safe.
        print({"status": "failed", "error_type": type(error).__name__})
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
