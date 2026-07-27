# CyclePro Support — architecture

CyclePro Support is a bike-repair hotline accelerator built on Azure
Communication Services (ACS). It demonstrates **two independent, swappable
ways** to answer an inbound phone call with a voice AI agent:

1. **`realtime-app`** — ACS Call Automation bridged directly to the **GA
   OpenAI Realtime API** hosted on Azure AI Foundry. The app itself defines
   the persona and the two bike-support tools.
2. **`voicelive-app`** — ACS Call Automation bridged to **Azure AI VoiceLive**,
   bound to a single **Foundry-hosted agent** (`bike-support`, built with the
   Microsoft Agent Framework). VoiceLive drives the entire conversation
   *and* invokes the hosted agent's tools server-side — the bridge app never
   sees tool calls, only audio.

Only one of the two apps answers calls at a time (`ACS_CALL_ANSWERING_APP` in
`.env` selects which); both are deployed side by side so you can compare them
or switch instantly without redeploying.

## System diagram

```mermaid
flowchart TB
    caller(["📞 PSTN / VoIP caller"])

    subgraph acs["Azure Communication Services"]
        acsCall["Call Automation\n(answer, media streaming, recording)"]
        egSystemTopic["Event Grid system topic\nMicrosoft.Communication.IncomingCall"]
    end

    subgraph apps["Container Apps Environment"]
        realtimeApp["realtime-app\n(aiohttp bridge)"]
        voiceliveApp["voicelive-app\n(aiohttp bridge)"]
    end

    subgraph foundry["Azure AI Foundry project"]
        realtimeModel["GA Realtime API deployment\n(gpt-realtime)"]
        voiceliveSvc["Azure AI VoiceLive"]
        bikeAgent["bike-support hosted agent\n(Agent Framework + Invocations,\nchat deployment gpt-4o-mini)"]
    end

    storage[("Storage account\ncall recordings (BYOS)")]

    caller -->|PSTN| acsCall
    acsCall -->|IncomingCall event| egSystemTopic
    egSystemTopic -->|webhook| realtimeApp
    egSystemTopic -.->|webhook, if selected instead| voiceliveApp

    realtimeApp <-->|bidirectional media\nWebSocket, PCM16 24kHz| acsCall
    voiceliveApp <-->|bidirectional media\nWebSocket, PCM16 24kHz| acsCall

    realtimeApp <-->|Realtime API session\nWSS, tool calls handled in-app| realtimeModel
    voiceliveApp <-->|VoiceLive session\nbound to agent_name/project_name| voiceliveSvc
    voiceliveSvc <-->|Invocations protocol\nPOST /invocations| bikeAgent
    bikeAgent -->|reasoning + tool calls| bikeAgentModel["gpt-4o-mini\n(chat deployment)"]

    acsCall -.->|optional| storage
```

## Two call-answering paths, contrasted

| | `realtime-app` | `voicelive-app` |
|---|---|---|
| Voice/AI service | GA OpenAI Realtime API (`openai` SDK) | Azure AI VoiceLive (`azure-ai-voicelive` SDK) |
| Persona + tools | Defined **in the app** (`prompts.py`, `tools.py`) | Defined **in the hosted agent** (`src/agents/bike-support`); the bridge sends no `instructions`/`tools` |
| Tool execution | In-process, inside `realtime-app` | Server-side, inside the Foundry-hosted `bike-support` agent — invisible to the bridge |
| Data source | `shared.bike_data` called directly | `shared.bike_data` called by the hosted agent via its own `tools.py` |
| Best for | Simplest possible bridge; one deployable unit per voice experience | Reusing one hosted agent across multiple channels/entry points (VoiceLive today, potentially chat/other channels later) |

Both apps share the exact same ACS plumbing (`src/shared/acs_call_control.py`,
`acs_media_stream.py`) and both stream **24 kHz mono PCM16** end to end —
ACS's `AudioFormat.PCM24_K_MONO` matches the native sample rate of both the
Realtime API and VoiceLive, so neither bridge resamples audio.

## Call lifecycle (sequence)

```mermaid
sequenceDiagram
    participant Caller
    participant ACS as ACS Call Automation
    participant EG as Event Grid
    participant App as realtime-app / voicelive-app
    participant AI as Realtime API / VoiceLive (+ bike-support agent)

    Caller->>ACS: Dials ACS phone number
    ACS->>EG: Microsoft.Communication.IncomingCall event
    EG->>App: POST /api/events/incoming-call
    App->>ACS: answer_call(callback_url, media_streaming, transcription)
    ACS-->>App: 200 OK (call answered)
    ACS->>App: WebSocket connect /ws/media?callId=...
    App->>AI: Open realtime/VoiceLive session
    loop live conversation
        Caller->>ACS: Speaks (PSTN audio)
        ACS->>App: Media WebSocket frames (PCM16 24kHz)
        App->>AI: Forward audio
        AI-->>App: Response audio (+ tool calls, if realtime-app)
        App-->>ACS: Forward audio back
        ACS-->>Caller: Plays audio
    end
    Caller->>ACS: Hangs up
    ACS->>App: POST /api/events/callbacks (CallDisconnected)
    App->>AI: Close session
```

## Resource map (`infra/`)

| Bicep module | Resource | Purpose |
|---|---|---|
| `core/host/identity.bicep` | User-assigned managed identity | Single identity shared by both container apps (keyless everywhere) |
| `core/monitor/*.bicep` | Log Analytics + Application Insights | Observability for both apps and the hosted agent |
| `core/host/container-apps-environment.bicep` | Container Apps Environment | Hosts `realtime-app` and `voicelive-app` |
| `core/ai/ai-project.bicep` | AI Services account + Foundry project + capability host | Hosts the realtime + chat model deployments and the `bike-support` hosted agent |
| `core/communicationservice/communication-services.bicep` | Communication Services resource | Receives/places calls |
| `core/eventgrid/eventgrid.bicep` | Event Grid system topic | Carries ACS call events; the `IncomingCall` subscription itself is created post-deploy by `scripts/register_call_events.py` |
| `core/storage/storage.bicep` | Storage account + `call-recordings` container | Bring-your-own-storage call recording target |
| `core/security/security-main.bicep` | RBAC role assignments | Grants the shared identity least-privilege access to AI Services, ACR, and Communication Services — no keys anywhere |
| `core/host/app.bicep` (×2) | Container Apps | `realtime-app` and `voicelive-app`, provisioned with a placeholder image until `scripts/build_and_push.py` + `scripts/deploy_container_apps.py` push the real ones |

See the root [`README.md`](../README.md) for the end-to-end provisioning and
deployment flow, and [`.github/skills/ops/SKILL.md`](../.github/skills/ops/SKILL.md)
for the operations runbook.
