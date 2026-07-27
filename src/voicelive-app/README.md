# voicelive-app — CyclePro Support (Azure VoiceLive + hosted agent)

Answers Azure Communication Services (ACS) phone calls for the CyclePro
Support bike-repair hotline and bridges the call's audio, live, to **Azure
VoiceLive**, connected directly to the Foundry-hosted `bike-support` agent
(see `../agents/bike-support`). This is one of two independent
call-answering apps in this repo — see `../realtime-app` for the GA OpenAI
Realtime API variant, which drives its own tool-calling instead of
delegating to a hosted agent.

Unlike `realtime-app`, this app owns **no** persona, prompt, or tools of its
own. Binding VoiceLive's `connect()` to `agent_name`/`project_name` hands the
whole conversation — reasoning, persona, and tool execution — to the
`bike-support` agent; VoiceLive talks to it over the Invocations protocol
internally. This app is purely an audio bridge plus barge-in handling.

## How it works

```
Caller ─ PSTN/VoIP ─▶ Azure Communication Services
                          │  Event Grid "IncomingCall"  ──▶ POST /api/events/incoming-call
                          │  answer_call(media_streaming=…)
                          ▼
                    bidirectional media-streaming websocket ──▶ GET /ws/media
                          │                                         │
                          │        PCM16 @ 24kHz, both directions   │
                          ▼                                         ▼
                 aiohttp app (this project)  ◀────────────▶  Azure VoiceLive
                                                              (bound to agent_name/project_name)
                                                                       │
                                                                       │ Invocations protocol
                                                                       ▼
                                                          bike-support agent (Foundry-hosted,
                                                          src/agents/bike-support)
```

- `main.py` — aiohttp entrypoint; routes for health, Event Grid/Call Automation
  webhooks, the media-streaming and (optional) transcription websockets, and a
  dev-only outbound-call trigger.
- `call_handler.py` — thin wrapper around `shared.acs_call_control` for
  answering/placing calls, wiring this app's own websocket + callback URLs,
  and (optionally) starting bring-your-own-storage recording. Deliberately
  mirrors `realtime-app/call_handler.py` — the two apps stay independently
  deployable and only share the pure helpers in `src/shared`.
- `voicelive_bridge.py` — `VoiceLiveCallSession`: the actual audio bridge.
  Opens a VoiceLive connection with `azure.ai.voicelive.aio.connect(agent_name=,
  project_name=)`, configures transport-level session settings only (audio
  format, sampling rate, server-side VAD, noise reduction, echo cancellation),
  and pumps audio and events between ACS and VoiceLive concurrently via
  `asyncio.TaskGroup`. It never sees a tool call — that happens entirely
  inside the bound agent.

## Prerequisites

- Python 3.13
- An Azure AI Foundry project with the `bike-support` agent deployed (see
  `../agents/bike-support/README.md`), an ACS resource with a phone number,
  and (for local dev) a way to expose this app publicly —
  [devtunnel](https://learn.microsoft.com/azure/developer/dev-tunnels/overview)
  is the simplest option since ACS must reach both the webhook and websocket
  routes over the public internet.
- The repo-root `.env` populated (see `../../.env.example`) — either by hand
  or via `azd up` (see the repo root `README.md`).

## Run locally

```bash
# from the repo root
python -m venv .venv && source .venv/bin/activate
pip install -r src/voicelive-app/requirements.txt

# expose this app publicly, e.g.:
devtunnel user login                          # required once -- tunnel creation is never anonymous
devtunnel host -p 8080 --allow-anonymous      # --allow-anonymous only lets ACS *connect* without auth
# copy the printed https://*.devtunnels.ms URL into VOICELIVE_APP_URI in .env

python src/voicelive-app/main.py
```

Then run `python -m scripts.register_call_events` (from the repo root, with
`ACS_CALL_ANSWERING_APP=voicelive-app` in `.env`) to point the ACS Event Grid
`IncomingCall` subscription at this app's devtunnel URL, and call the ACS
phone number.

To place a test outbound call instead of waiting for an inbound one (requires
`ACS_SOURCE_PHONE_NUMBER` to be set):

```bash
curl -X POST http://localhost:8080/api/calls/outbound \
  -H "Content-Type: application/json" \
  -d '{"target_number": "+1XXXXXXXXXX"}'
```

## Authentication

Everything is keyless / managed-identity based:

- `azure.identity.aio.DefaultAzureCredential` authenticates the VoiceLive
  websocket connection (default scope `https://ai.azure.com/.default`,
  matching Azure AI Foundry).
- ACS Call Automation, Event Grid, and Blob Storage (for BYOS recording) are
  all called with the same `DefaultAzureCredential` — no connection strings
  or keys anywhere in this app.
- In Azure, the container app's user-assigned managed identity is granted the
  necessary roles by `infra/main.bicep`. Locally, `DefaultAzureCredential`
  falls back to `az login` / VS Code sign-in.

## Deploy

This app is built and deployed as an Azure Container App by
`scripts/build_and_push.py` and `scripts/deploy_container_apps.py` (invoked
via `azd`'s hooks, or directly — see the repo root `README.md` and
`.github/skills/ops/SKILL.md`). Build context is the **repo root** so the
Dockerfile can copy `src/shared`:

```bash
docker build -f src/voicelive-app/Dockerfile -t voicelive-app .
```

The `bike-support` agent it depends on is deployed separately (it's not a
container app — see `../agents/bike-support/README.md` and
`scripts/deploy_hosted_agent.py`) and must exist before this app can hold a
successful conversation, though the container itself will still start and
answer calls without it.
