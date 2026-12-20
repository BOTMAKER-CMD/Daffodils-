"""Vercel entrypoint: exposes the FastAPI app as a serverless function."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app  # noqa: E402  (FastAPI app, ASGI)

# Vercel's Python runtime looks for `app` (ASGI) or `handler` (WSGI).
