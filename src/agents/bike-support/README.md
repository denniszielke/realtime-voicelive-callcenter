# bike-support agent — CyclePro Support (Foundry-hosted, Agent Framework)

The single conversational "brain" behind CyclePro Support's bike repair
hotline: checks the status of an existing repair job, or logs a new one, for
bikes registered in `src/shared/bike_data.py`.

This agent is used two ways in this repo:

- **`src/voicelive-app`** binds to it directly over Azure VoiceLive
  (`connect(agent_name=, project_name=)`) — VoiceLive handles speech in/out
  and this agent handles reasoning + tool execution over the Invocations
  protocol, with no custom bridge code in between.
- **`src/realtime-app`** does *not* use this agent — it drives its own
  tool-calling loop directly against the GA OpenAI Realtime API instead (see
  `../../realtime-app/README.md`). The two call-answering apps are
  independent alternatives, not a pipeline.

## How it's built

- `agent.py` — entrypoint. Builds an `agent_framework.foundry.FoundryChatClient`
  pointed at the Foundry project's chat deployment, wraps it with
  `.as_agent(instructions=, tools=)` into a runnable `Agent`, and serves it
  with `agent_framework.foundry.InvocationsHostServer(agent).run()`. No
  protocol code (request parsing, session/streaming plumbing) is hand-rolled
  — the Agent Framework and `azure-ai-agentserver-invocations` (which it
  wraps) own that entirely.
- `tools.py` — `check_repair_status` / `submit_repair_job`, declared with the
  `@agent_framework.tool` decorator over the same `shared.bike_data` lookups
  `realtime-app` uses, so both apps answer identically from the same data.
- `prompts.py` — the "Robin" CyclePro Support persona (duplicated from, not
  imported from, `realtime-app/prompts.py` — this agent is registered and
  deployed completely independently; see repo-setup.md §5).
- `agent.yaml` — descriptive manifest (name, description, protocol version,
  resource sizing) consumed by `scripts/deploy_hosted_agent.py` when
  registering the built container image with the Foundry project.

## This is not a container app

Unlike `realtime-app`/`voicelive-app`, this agent is **not** deployed as an
Azure Container App via `azd`/Bicep. Azure AI Foundry hosts and runs the
container itself (project capability host, kind `Agents`). The workflow is:

1. `scripts/build_and_push.py` builds this image with `az acr build` and
   pushes it to the shared Azure Container Registry.
2. `scripts/deploy_hosted_agent.py` registers a new agent version with the
   Foundry project via `azure-ai-projects` (`AIProjectClient.agents.create_version`
   with a `HostedAgentDefinition` pointing at the pushed image, the
   Invocations protocol, and the environment variables below), then updates
   the agent's endpoint configuration to the Invocations protocol and grants
   the agent's own system-assigned identity the "Azure AI User" role on the
   project so it can call the chat deployment.
3. `src/voicelive-app` connects to it by name (`VOICELIVE_AGENT_NAME` /
   `VOICELIVE_PROJECT_NAME` in `.env`) — no endpoint URL needed.

## Environment variables

Read from the single repo-root `.env` (see `../../../.env.example`), injected
by `scripts/deploy_hosted_agent.py` at registration time:

| Variable | Purpose |
|---|---|
| `AZURE_AI_PROJECT_ENDPOINT` | Foundry project endpoint the chat client talks to |
| `AZURE_AI_CHAT_DEPLOYMENT_NAME` | Chat model deployment used for reasoning + tool-calling |
| `BIKE_SUPPORT_AGENT_NAME` | Name this agent registers itself under (`bike-support` by default) |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | Optional; enables Azure Monitor OpenTelemetry |
| `PORT` | Invocations server bind port (defaults to 8088) |

## Authentication

Keyless: `azure.identity.aio.DefaultAzureCredential` authenticates the
`FoundryChatClient` against the project's chat deployment. The agent's own
system-assigned managed identity (granted by `scripts/deploy_hosted_agent.py`
after registration) is what makes this work once hosted in Foundry; locally,
`DefaultAzureCredential` falls back to `az login`.

## Run locally

```bash
# from the repo root
python -m venv .venv && source .venv/bin/activate
pip install -r src/agents/bike-support/requirements.txt

python src/agents/bike-support/agent.py
# serves the Invocations protocol on http://0.0.0.0:8088
```

Exercise it directly without a phone call or VoiceLive:

```bash
curl -X POST http://localhost:8088/invocations \
  -H "Content-Type: application/json" \
  -d '{"message": "What is the status of job JOB-3001?"}'
```

## Deploy

Build context is the **repo root** so the Dockerfile can copy `src/shared`:

```bash
az acr build --registry <acr-name> --image bike-support-agent:latest \
  --file src/agents/bike-support/Dockerfile .
python -m scripts.deploy_hosted_agent
```

See `.github/skills/ops/SKILL.md` for the full provision → build → deploy →
register → clean up lifecycle.
