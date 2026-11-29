"""Run only the synthetic demo on loopback with explicit opt-in."""

import os

import uvicorn


def main():
    if (os.getenv("APP_ENV") != "development"
            or os.getenv("RAG_ENGINE") != "legacy"
            or os.getenv("RAG_V2_PRIVATE_API_ENABLED") != "1"
            or os.getenv("RAG_V2_DEMO_MODE") != "1"):
        raise SystemExit("Demo requires explicit local enablement")
    uvicorn.run("app.rag_v2.private_demo:app", host="127.0.0.1", port=8769,
                proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
