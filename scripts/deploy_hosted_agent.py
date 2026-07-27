"""Build the `bike-support` container image and register it with the Azure
AI Foundry project as a **hosted agent** served over the Invocations
protocol -- the same protocol `src/voicelive-app` talks to it through via
VoiceLive's `agent_name`/`project_name` binding.

Usage:
    python -m scripts.deploy_hosted_agent

Follows the hosted-agent registration contract of `azure-ai-projects`:
1. `az acr build` the image (delegated to `scripts.build_and_push`).
2. `client.agents.create_version(...)` with a `HostedAgentDefinition` that
   points at that image and declares the Invocations protocol.
3. `client.agents.update_details(...)` to activate the Invocations endpoint
   (a hosted agent isn't reachable until its endpoint config is set).
4. Grant the agent's own system-assigned managed identity the "Azure AI
   User" role at the project scope, so it can call the project's chat model
   deployment at runtime (mirrors the RBAC pattern used for every other
   identity in this repo -- no keys, ever).

Idempotent: `create_version` always creates a new version so re-running
after a code change is the normal "redeploy" workflow; `update_details` and
the role assignment are no-ops if nothing changed.
"""

from __future__ import annotations

from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import (
    AgentEndpointConfig,
    AgentEndpointProtocol,
    ContainerConfiguration,
    HostedAgentDefinition,
    InvocationsProtocolConfiguration,
    ProtocolConfiguration,
    ProtocolVersionRecord,
)
from azure.identity import DefaultAzureCredential

from scripts._common import get_env, load_repo_env, require_env, az_role_assignment_create
from scripts.build_and_push import build_and_push

# Built-in role definition ID for "Azure AI User" (lets a principal call
# model deployments and connected tools within an AI Foundry project).
_AZURE_AI_USER_ROLE_ID = "53ca6127-db72-4b80-b1b0-d745d6d5456d"


def _agent_identity_principal_id(agent_details) -> str | None:
    """The exact attribute holding the hosted agent's system-assigned
    identity varies across service/SDK preview revisions, so probe the
    handful of names Foundry has used for it rather than pinning to one.
    """
    for attr in ("identity", "system_assigned_identity", "agent_identity", "instance_identity"):
        identity = getattr(agent_details, attr, None)
        principal_id = getattr(identity, "principal_id", None) if identity else None
        if principal_id:
            return principal_id
    return None


def main() -> None:
    load_repo_env()

    image = build_and_push("bike-support")

    agent_name = require_env("BIKE_SUPPORT_AGENT_NAME")
    project_endpoint = require_env("AZURE_AI_PROJECT_ENDPOINT")
    project_id = require_env("AZURE_AI_PROJECT_ID")
    subscription_id = require_env("AZURE_SUBSCRIPTION_ID")
    resource_group = require_env("AZURE_RESOURCE_GROUP")
    ai_services_account = require_env("AZURE_AI_SERVICES_ACCOUNT_NAME")
    project_name = require_env("AZURE_AI_PROJECT_NAME")

    client = AIProjectClient(
        endpoint=project_endpoint,
        credential=DefaultAzureCredential(),
        allow_preview=True,
    )

    print(f"\n=== Registering hosted agent '{agent_name}' -> {image} ===")
    client.agents.create_version(
        agent_name=agent_name,
        description="CyclePro Support bike repair hotline agent (Agent Framework + Invocations).",
        definition=HostedAgentDefinition(
            cpu="1",
            memory="2Gi",
            protocol_versions=[
                ProtocolVersionRecord(protocol=AgentEndpointProtocol.INVOCATIONS, version="1.0.0"),
            ],
            container_configuration=ContainerConfiguration(image=image),
            environment_variables={
                "AZURE_AI_PROJECT_ENDPOINT": project_endpoint,
                "AZURE_AI_CHAT_DEPLOYMENT_NAME": require_env("AZURE_AI_CHAT_DEPLOYMENT_NAME"),
                "BIKE_SUPPORT_AGENT_NAME": agent_name,
                "APPLICATIONINSIGHTS_CONNECTION_STRING": get_env("APPLICATIONINSIGHTS_CONNECTION_STRING", ""),
                "LOG_LEVEL": get_env("LOG_LEVEL", "INFO"),
            },
        ),
    )

    print(f"=== Activating Invocations endpoint for '{agent_name}' ===")
    agent_details = client.agents.update_details(
        agent_name=agent_name,
        agent_endpoint=AgentEndpointConfig(
            protocol_configuration=ProtocolConfiguration(
                invocations=InvocationsProtocolConfiguration(),
            ),
        ),
    )

    principal_id = _agent_identity_principal_id(agent_details)
    if principal_id:
        project_scope = (
            f"/subscriptions/{subscription_id}/resourceGroups/{resource_group}"
            f"/providers/Microsoft.CognitiveServices/accounts/{ai_services_account}"
            f"/projects/{project_name}"
        )
        print(f"=== Granting 'Azure AI User' to agent identity {principal_id} ===")
        az_role_assignment_create(principal_id=principal_id, role=_AZURE_AI_USER_ROLE_ID, scope=project_scope)
    else:
        print(
            "WARNING: could not find the hosted agent's system-assigned identity on the "
            "response -- grant it 'Azure AI User' on the project manually before relying "
            "on tool-calling in production."
        )

    print(f"=== '{agent_name}' hosted agent ready ===")


if __name__ == "__main__":
    main()
