"""Remove the resources this repo's scripts create *outside* of Bicep, so a
plain `azd down` doesn't leave orphaned registrations behind (or so you can
tear down just the call-answering wiring without deleting the environment).

Usage:
    python -m scripts.teardown

Removes, in order:
1. The Event Grid subscription created by `scripts.register_call_events`.
2. The `bike-support` hosted agent registration created by
   `scripts.deploy_hosted_agent` (all versions, via `force=True`).

Safe to run before or instead of `azd down`; every step tolerates the
resource already being gone (already-deleted is treated as success).
"""

from __future__ import annotations

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential

from scripts._common import get_env, load_repo_env, run
from scripts.register_call_events import _SUBSCRIPTION_NAME


def _delete_event_subscription() -> None:
    system_topic = get_env("ACS_EVENTGRID_SYSTEM_TOPIC")
    resource_group = get_env("AZURE_RESOURCE_GROUP")
    if not (system_topic and resource_group):
        print("Skipping Event Grid cleanup -- ACS_EVENTGRID_SYSTEM_TOPIC/AZURE_RESOURCE_GROUP not set.")
        return

    print(f"Deleting Event Grid subscription '{_SUBSCRIPTION_NAME}' on topic '{system_topic}'...")
    run(
        "az", "eventgrid", "system-topic", "event-subscription", "delete",
        "--name", _SUBSCRIPTION_NAME,
        "--system-topic-name", system_topic,
        "--resource-group", resource_group,
        "--yes",
        check=False,
    )


def _delete_hosted_agent() -> None:
    agent_name = get_env("BIKE_SUPPORT_AGENT_NAME")
    project_endpoint = get_env("AZURE_AI_PROJECT_ENDPOINT")
    if not (agent_name and project_endpoint):
        print("Skipping hosted agent cleanup -- BIKE_SUPPORT_AGENT_NAME/AZURE_AI_PROJECT_ENDPOINT not set.")
        return

    print(f"Deleting hosted agent '{agent_name}' from {project_endpoint}...")
    client = AIProjectClient(
        endpoint=project_endpoint,
        credential=DefaultAzureCredential(),
        allow_preview=True,
    )
    try:
        client.agents.delete(agent_name, force=True)
    except Exception as exc:  # noqa: BLE001 -- best-effort cleanup, log and continue
        print(f"  Could not delete hosted agent (may already be gone): {exc}")


def main() -> None:
    load_repo_env()
    _delete_event_subscription()
    _delete_hosted_agent()
    print("=== Teardown of non-Bicep resources complete ===")
    print("Run `azd down --purge` to remove the rest of the provisioned infrastructure.")


if __name__ == "__main__":
    main()
