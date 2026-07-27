# realtime-app — CyclePro Support (GA OpenAI Realtime API)

Answers Azure Communication Services (ACS) phone calls for the CyclePro Support
bike-repair hotline and bridges the call's audio, live, to the **GA OpenAI
Realtime API** hosted on Azure AI Foundry (`gpt-realtime` audio-to-audio
model). This is one of two independent call-answering apps in this repo — see
`../voicelive-app` for the Azure VoiceLive variant, which binds to the
Foundry-hosted `bike-support` agent instead of driving tool-calling itself.

This app owns its own tool-calling: it exposes `check_repair_status` and
`submit_repair_job` as Realtime function tools (see `tools.py`) and dispatches
them against the static fixtures in `src/shared/bike_data.py`.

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
                 aiohttp app (this project)  ◀────────────▶  GA OpenAI Realtime API
                                                              (Azure AI Foundry, gpt-realtime)
```

- `main.py` — aiohttp entrypoint; routes for health, Event Grid/Call Automation
  webhooks, the media-streaming and (optional) transcription websockets, and a
  dev-only outbound-call trigger.
- `call_handler.py` — thin wrapper around `shared.acs_call_control` for
  answering/placing calls, wiring this app's own websocket + callback URLs,
  and (optionally) starting bring-your-own-storage recording.
- `realtime_bridge.py` — `RealtimeCallSession`: the actual audio bridge. Opens
  a realtime websocket connection with `openai.AsyncOpenAI(...).realtime.connect(...)`,
  configures the session (instructions, tools, PCM16 @ 24kHz audio in/out,
  server-side voice activity detection with barge-in), and pumps audio and
  events between ACS and the model concurrently via `asyncio.TaskGroup`.
- `tools.py` — the flat Realtime function-tool schemas plus the dispatcher
  that calls into `shared.bike_data`.
- `prompts.py` — the "Robin" CyclePro Support system prompt.

## Prerequisites

- Python 3.13
- An Azure AI Foundry project with a `gpt-realtime` deployment, an ACS
  resource with a phone number, and (for local dev) a way to expose this app
  publicly — [devtunnel](https://learn.microsoft.com/azure/developer/dev-tunnels/overview)
  is the simplest option since ACS must reach both the webhook and websocket
  routes over the public internet.
- The repo-root `.env` populated (see `../../.env.example`) — either by hand
  or via `azd up` (see the repo root `README.md`).

## Run locally

```bash
# from the repo root
python -m venv .venv && source .venv/bin/activate
pip install -r src/realtime-app/requirements.txt

# expose this app publicly, e.g.:
devtunnel user login                          # required once -- tunnel creation is never anonymous
devtunnel host -p 8080 --allow-anonymous      # --allow-anonymous only lets ACS *connect* without auth
# copy the printed https://*.devtunnels.ms URL into REALTIME_APP_URI in .env

python src/realtime-app/main.py
```

Then run `python -m scripts.register_call_events` (from the repo root, with
`ACS_CALL_ANSWERING_APP=realtime-app` in `.env`) to point the ACS Event Grid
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

- `azure.identity.aio.DefaultAzureCredential` obtains an Entra ID token for
  scope `https://ai.azure.com/.default`, sent as the Realtime websocket's
  `Authorization: Bearer` header (the GA `openai` SDK's ordinary `api_key`
  parameter doubles as that header, per Microsoft Learn's GA quickstart).
- ACS Call Automation, Event Grid, and Blob Storage (for BYOS recording) are
  all called with the same `DefaultAzureCredential` — no connection strings
  or keys anywhere in this app.
- In Azure, the container app's user-assigned managed identity is granted the
  necessary roles by `infra/main.bicep`. Locally, `DefaultAzureCredential`
  falls back to `az login` / VS Code sign-in.

**Known limitation**: the Entra ID token is fetched once per call at bridge
startup. Calls that outlive the token's lifetime (~60–90 minutes) would need
re-authentication, which isn't implemented — acceptable for this
accelerator's scope and consistent with Microsoft's own reference sample.

## Deploy

This app is built and deployed as an Azure Container App by
`scripts/build_and_push.py` and `scripts/deploy_container_apps.py` (invoked
via `azd`'s hooks, or directly — see the repo root `README.md` and
`.github/skills/ops/SKILL.md`). Build context is the **repo root** so the
Dockerfile can copy `src/shared`:

```bash
docker build -f src/realtime-app/Dockerfile -t realtime-app .
```
