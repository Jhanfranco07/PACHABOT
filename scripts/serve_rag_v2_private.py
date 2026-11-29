"""Serve the isolated experimental app on loopback only, never the citizen app."""

import os

import uvicorn


def main():
    if (os.getenv("APP_ENV", "development") != "development"
            or os.getenv("RAG_ENGINE", "legacy") != "legacy"
            or os.getenv("RAG_V2_PRIVATE_API_ENABLED") != "1"
            or len(os.getenv("RAG_V2_PRIVATE_API_TOKEN", "")) < 32):
        raise SystemExit("Private API requires explicit local enablement and a strong token")
    uvicorn.run("app.rag_v2.private_api:app", host="127.0.0.1", port=8769,
                proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
