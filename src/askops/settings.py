"""Settings from the environment. A local ``.env`` file is loaded if present."""

from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()


def require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"{name} is not set; copy .env.example to .env and fill it in")
    return value
