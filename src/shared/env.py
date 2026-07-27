"""Loads the single repo-root `.env` (repo-setup.md §6) so every script and
app shares identical configuration, no matter which directory it's started
from (repo root, `src/realtime-app/`, inside a container, ...).
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import find_dotenv, load_dotenv

# src/shared/env.py -> src/shared -> src -> <repo root>
_REPO_ROOT = Path(__file__).resolve().parents[2]


def load_repo_env() -> None:
    """Load the repo-root `.env` once. Idempotent and safe to call from every
    entrypoint (apps, scripts, tests). Never overrides variables already
    present in the real process environment, so Azure Container Apps
    settings (written by Bicep) always take precedence over a stray local
    `.env` file baked into an image by mistake.
    """
    root_env = _REPO_ROOT / ".env"
    if root_env.exists():
        load_dotenv(dotenv_path=root_env, override=False)
        return

    # Fallback for callers with a different working directory / repo layout,
    # e.g. `pytest` invoked from within a src/<app> virtualenv.
    discovered = find_dotenv(usecwd=True)
    if discovered:
        load_dotenv(dotenv_path=discovered, override=False)


def get_bool_env(name: str, default: bool = False) -> bool:
    """Parse a boolean flag out of the environment (e.g. ACS_ENABLE_RECORDING)."""
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def require_env(name: str) -> str:
    """Fetch a required environment variable or raise a clear, actionable error."""
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(
            f"Required environment variable '{name}' is not set. "
            "Copy .env.example to .env and fill it in, or run `azd up` "
            "so the provisioned values are written back automatically."
        )
    return value
