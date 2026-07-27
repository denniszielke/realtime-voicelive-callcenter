"""Build and push the container images for the two ACS call-answering apps.

Usage:
    python -m scripts.build_and_push [realtime-app|voicelive-app|bike-support ...]

With no arguments, builds all three images (the two Container Apps plus the
Foundry-hosted agent). Each image is built remotely with `az acr build`
(so no local Docker daemon is required) using the **repo root** as the build
context -- every Dockerfile under src/ does `COPY src/shared` alongside its
own app folder, so the context can't be narrowed to the app subfolder alone.

Idempotent: re-running just produces a new timestamped tag and leaves
previous images in the registry untouched. This script only builds and
pushes; it does NOT update the running Container Apps or the hosted agent
registration -- run `scripts.deploy_container_apps` / `scripts.deploy_hosted_agent`
afterwards (or let the azd `postdeploy` hook chain them, see azure.yaml).
"""

from __future__ import annotations

import sys
from pathlib import Path

from scripts._common import REPO_ROOT, az_acr_build, image_tag, load_repo_env, require_env, set_env_value

# app key -> (Dockerfile path, .env var to record the built image tag under)
_TARGETS: dict[str, tuple[Path, str]] = {
    "realtime-app": (REPO_ROOT / "src" / "realtime-app" / "Dockerfile", "REALTIME_APP_IMAGE_NAME"),
    "voicelive-app": (REPO_ROOT / "src" / "voicelive-app" / "Dockerfile", "VOICELIVE_APP_IMAGE_NAME"),
    "bike-support": (REPO_ROOT / "src" / "agents" / "bike-support" / "Dockerfile", "BIKE_SUPPORT_AGENT_IMAGE_NAME"),
}


def build_and_push(target: str) -> str:
    """Build+push a single target's image and record its tag in `.env`."""
    dockerfile, env_var = _TARGETS[target]
    registry_endpoint = require_env("AZURE_CONTAINER_REGISTRY_ENDPOINT")
    registry_name = registry_endpoint.split(".")[0]
    tag = image_tag(registry_endpoint, target)

    print(f"\n=== Building {target} -> {tag} ===")
    az_acr_build(registry_name=registry_name, image=tag, dockerfile=dockerfile)
    set_env_value(env_var, tag)
    print(f"=== {target} pushed as {tag} (saved to .env as {env_var}) ===")
    return tag


def main(argv: list[str]) -> None:
    load_repo_env()
    targets = argv or list(_TARGETS)
    unknown = [t for t in targets if t not in _TARGETS]
    if unknown:
        raise SystemExit(f"Unknown build target(s): {unknown}. Valid: {list(_TARGETS)}")

    for target in targets:
        build_and_push(target)


if __name__ == "__main__":
    main(sys.argv[1:])
