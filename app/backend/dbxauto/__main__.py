"""Run the backend locally: python -m dbxauto (binds to 127.0.0.1 only).

Loads the root .env first (created from .env.example only if it is missing). The port comes from
DBXAUTO_BACKEND_PORT (default 8000).
"""
import os

import uvicorn

from .api import serve_app

if __name__ == "__main__":
    app = serve_app()
    port = int(os.environ.get("DBXAUTO_BACKEND_PORT", "8000") or "8000")
    uvicorn.run(app, host="127.0.0.1", port=port)
