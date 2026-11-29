"""Explicitly enabled local paid chat with browser-session cost confirmation."""

import os
from decimal import Decimal, InvalidOperation

import uvicorn

from app.rag_v2.private_api import PrivateFreeChat, create_private_app


app = create_private_app(chat_factory=PrivateFreeChat, real_chat=True)


def main():
    try:
        budget = Decimal(os.getenv("RAG_V2_REAL_BUDGET_USD", ""))
    except InvalidOperation:
        budget = Decimal("0")
    if (os.getenv("APP_ENV") != "development"
            or os.getenv("RAG_ENGINE") != "legacy"
            or os.getenv("RAG_V2_PRIVATE_API_ENABLED") != "1"
            or os.getenv("RAG_V2_REAL_CHAT_ENABLED") != "1"
            or not budget.is_finite() or not 0 < budget <= Decimal("25")
            or (budget > Decimal("0.10") and os.getenv("RAG_V2_ALLOW_HIGHER_BUDGET") != "1")):
        raise SystemExit("Private real chat needs an explicit finite budget; above USD 0.10 requires RAG_V2_ALLOW_HIGHER_BUDGET=1 (maximum USD 25)")
    uvicorn.run("scripts.serve_rag_v2_private_chat:app", host="127.0.0.1", port=8769,
                proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
