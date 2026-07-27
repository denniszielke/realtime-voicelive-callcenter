"""Shared helpers for the deployment/provisioning scripts in this folder.

Every script here is invoked as `python -m scripts.<name>` from the repo
root (repo-setup.md §4) and reads configuration exclusively from the single
root `.env` (repo-setup.md §6) -- never hard-coded resource names or secrets.
"""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

_SRC_ROOT = REPO_ROOT / "src"
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from shared.env import get_bool_env, load_repo_env, require_env  # noqa: E402  (re-exported below)

__all__ = [
    "REPO_ROOT",
    "get_bool_env",
    "load_repo_env",
    "require_env",
    "get_env",
    "set_env_value",
    "run",
    "image_tag",
    "az_acr_build",
    "az_role_assignment_create",
]


def get_env(name: str, default: str | None = None) -> str | None:
    """Fetch an optional environment variable (returns `default` if unset)."""
    import os

    return os.environ.get(name) or default


def set_env_value(name: str, value: str) -> None:
    """Persist `name=value` into the repo-root `.env` (creating it if needed)
    and into the current process environment, so later steps in the same
    script run see the freshly written value immediately.
    """
    import os

    from dotenv import set_key

    env_path = REPO_ROOT / ".env"
    env_path.touch(exist_ok=True)
    set_key(str(env_path), name, value, quote_mode="never")
    os.environ[name] = value


def run(*args: str, check: bool = True, capture_output: bool = False) -> subprocess.CompletedProcess:
    """Run a CLI command (typically `az ...`), printing it first for
    transparency/idempotent re-run auditing.
    """
    print(f"$ {' '.join(args)}")
    return subprocess.run(list(args), check=check, capture_output=capture_output, text=True)


def image_tag(registry_endpoint: str, image_name: str) -> str:
    """Build a timestamped image tag, e.g. `myregistry.azurecr.io/realtime-app:20250602120000`."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return f"{registry_endpoint}/{image_name}:{stamp}"


def az_acr_build(*, registry_name: str, image: str, dockerfile: Path) -> None:
    """Build a container image with `az acr build`, using the **repo root**
    as the build context (so `Dockerfile`s can `COPY src/shared`) and the
    given Dockerfile path (`--file` is relative to the context directory).
    """
    run(
        "az", "acr", "build",
        "--registry", registry_name,
        "--image", image,
        "--file", str(dockerfile.relative_to(REPO_ROOT)),
        "--platform", "linux/amd64",
        str(REPO_ROOT),
    )


def az_role_assignment_create(*, principal_id: str, role: str, scope: str) -> None:
    """Idempotent RBAC role assignment -- ignores 'already exists' errors so
    scripts stay safe to re-run (repo-setup.md §4).
    """
    result = run(
        "az", "role", "assignment", "create",
        "--assignee-object-id", principal_id,
        "--assignee-principal-type", "ServicePrincipal",
        "--role", role,
        "--scope", scope,
        check=False,
        capture_output=True,
    )
    if result.returncode != 0:
        stderr = result.stderr or ""
        if "RoleAssignmentExists" in stderr or "already exists" in stderr.lower():
            print("  Role assignment already exists -- skipping.")
            return
        raise RuntimeError(f"Role assignment failed: {stderr}")
