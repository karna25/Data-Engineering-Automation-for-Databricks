"""Run the backend locally: python -m dbxauto (binds to 127.0.0.1 only)."""
import uvicorn

from .api import create_app

if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=8000)
