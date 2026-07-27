"""Entry point for the `bike-support` Foundry-hosted agent.

Built with the Microsoft **Agent Framework** (`agent_framework.foundry`) so
neither the model-calling loop nor the hosting protocol is hand-rolled:

- `FoundryChatClient` talks to the Azure AI Foundry project's chat
  deployment and drives tool-calling automatically.
- `.as_agent(...)` wraps that client with a name, persona, and the
  `bike-support` tools (`tools.py`) into a runnable `Agent`.
- `InvocationsHostServer` serves that agent over the Invocations protocol
  (the contract Azure AI Foundry uses to talk to hosted agent containers,
  and the same protocol `src/voicelive-app` drives this agent through via
  VoiceLive's `agent_name`/`project_name` binding).

This agent is **not** deployed as a plain container app -- see
`README.md` and `scripts/deploy_hosted_agent.py` for how it's registered
with the Foundry project instead.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

_SRC_ROOT = Path(__file__).resolve().parents[2]
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from agent_framework.foundry import FoundryChatClient, InvocationsHostServer
from azure.identity.aio import DefaultAzureCredential

from shared.env import load_repo_env, require_env  # noqa: E402
from shared.telemetry import configure_observability  # noqa: E402

from prompts import SYSTEM_PROMPT  # noqa: E402
from tools import BIKE_SUPPORT_TOOLS  # noqa: E402

load_repo_env()
configure_observability("bike-support-agent")
logger = logging.getLogger(__name__)


def build_agent():
    """Construct the `bike-support` Agent Framework agent."""
    chat_client = FoundryChatClient(
        project_endpoint=require_env("AZURE_AI_PROJECT_ENDPOINT"),
        model=os.environ.get("AZURE_AI_CHAT_DEPLOYMENT_NAME", "gpt-4o-mini"),
        credential=DefaultAzureCredential(),
    )
    return chat_client.as_agent(
        name=os.environ.get("BIKE_SUPPORT_AGENT_NAME", "bike-support"),
        description="CyclePro Support bike repair hotline agent.",
        instructions=SYSTEM_PROMPT,
        tools=BIKE_SUPPORT_TOOLS,
    )


def main() -> None:
    agent = build_agent()
    host = InvocationsHostServer(agent)
    logger.info("Starting bike-support InvocationsHostServer")
    host.run()  # binds 0.0.0.0:$PORT (default 8088)


if __name__ == "__main__":
    main()
