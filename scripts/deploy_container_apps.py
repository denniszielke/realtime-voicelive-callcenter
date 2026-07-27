"""Update the two ACS call-answering Container Apps to run the images most
recently built by `scripts.build_and_push`.

Usage:
    python -m scripts.deploy_container_apps [realtime-app|voicelive-app ...]

Bicep provisions both Container Apps with a placeholder `mcr.microsoft.com/
k8se/quickstart:latest` image (see infra/core/host/app.bicep) because the
real images don't exist yet on first `azd provision`. This script performs
the `az containerapp update --image ...` that swaps in the real image --
run it once after `scripts.build_and_push` (or let azd's `postdeploy` hook
chain both, see azure.yaml).

Idempotent: re-running with the same image tag is a no-op revision-wise;
with a new tag it rolls out a new revision.
"""

from __future__ import annotations

import sys

from scripts._common import get_env, load_repo_env, require_env, run

# app key -> (Container App resource-name env var, image-tag env var)
_TARGETS: dict[str, tuple[str, str]] = {
    "realtime-app": ("REALTIME_APP_NAME", "REALTIME_APP_IMAGE_NAME"),
    "voicelive-app": ("VOICELIVE_APP_NAME", "VOICELIVE_APP_IMAGE_NAME"),
}


def deploy_container_app(target: str) -> None:
    name_var, image_var = _TARGETS[target]
    app_name = require_env(name_var)
    image = require_env(image_var)
    resource_group = require_env("AZURE_RESOURCE_GROUP")

    print(f"\n=== Deploying {target} ({app_name}) -> {image} ===")
    run(
        "az", "containerapp", "update",
        "--name", app_name,
        "--resource-group", resource_group,
        "--image", image,
    )

    uri = get_env(f"{target.upper().replace('-', '_')}_URI")
    if uri:
        print(f"=== {target} live at {uri} ===")


def main(argv: list[str]) -> None:
    load_repo_env()
    targets = argv or list(_TARGETS)
    unknown = [t for t in targets if t not in _TARGETS]
    if unknown:
        raise SystemExit(f"Unknown deploy target(s): {unknown}. Valid: {list(_TARGETS)}")

    for target in targets:
        deploy_container_app(target)


if __name__ == "__main__":
    main(sys.argv[1:])
