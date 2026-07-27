"""Copy the azd-provisioned outputs into the repo-root `.env` after
`azd provision` / `azd up`.

Usage:
    python3 -m scripts.save_env

azd writes each environment's resolved output values to
`.azure/$AZURE_ENV_NAME/.env`; this script copies that file over the repo
root `.env` so every app and script (which all read the *root* `.env` only,
per repo-setup.md §6) picks up the freshly provisioned resource names,
endpoints, and connection strings. Wired as the first step of azd's
`postprovision` hook in azure.yaml, deliberately with **zero third-party
imports** (stdlib only) so it can run with the bare system `python3` before
`scripts.build_and_push`/etc.'s dependencies are even pip-installed.

Idempotent: always overwrites the root `.env` with the latest azd output,
which is exactly the desired behavior after every `azd provision` run.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    env_name = os.environ.get("AZURE_ENV_NAME")
    if not env_name:
        raise SystemExit(
            "AZURE_ENV_NAME is not set -- run this from an `azd` hook (or after "
            "`azd env select <name>`) so azd's own environment variables are present."
        )

    azd_env_file = _REPO_ROOT / ".azure" / env_name / ".env"
    if not azd_env_file.exists():
        raise SystemExit(f"No azd-generated env file found at {azd_env_file}. Run `azd provision` first.")

    root_env_file = _REPO_ROOT / ".env"
    shutil.copyfile(azd_env_file, root_env_file)
    print(f"Copied {azd_env_file} -> {root_env_file}")


if __name__ == "__main__":
    main()
