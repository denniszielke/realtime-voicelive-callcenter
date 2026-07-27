# CyclePro Support — bike repair hotline on Azure Communication Services

CyclePro Support is an accelerator for building a phone-in bike repair
hotline with a real-time voice AI agent, on **Azure Communication Services
(ACS)**. It ships **two independent, side-by-side call-answering apps** so
you can compare two different ways to wire ACS to Azure's voice AI stack:

| App | Voice/AI service | Where the persona + tools live |
|---|---|---|
| [`src/realtime-app`](src/realtime-app) | GA **OpenAI Realtime API** on Azure AI Foundry | In the app itself |
| [`src/voicelive-app`](src/voicelive-app) | **Azure AI VoiceLive**, bound to a Foundry-hosted agent | In [`src/agents/bike-support`](src/agents/bike-support), a separate Foundry-hosted agent built with the Microsoft **Agent Framework** |

Only one app answers calls at a time (`ACS_CALL_ANSWERING_APP` in `.env`
selects which); both stay deployed so switching is a config change, not a
redeploy. See [`visuals/architecture.md`](visuals/architecture.md) for the
full system and sequence diagrams.

The scenario itself is intentionally simple and fully static (no database):
a caller can ask about the status of an existing bike repair job, or report a
new issue with a bike already registered with the shop. See
[`src/shared/bike_data.py`](src/shared/bike_data.py) / [`data/`](data) for the
fixture data both apps (and the hosted agent) share.

## Why two apps for the same scenario?

- **`realtime-app`** is the simplest possible bridge: one process owns
  the ACS call, the model connection, the system prompt, and the tool
  dispatch. Best starting point if you just need one voice experience.
- **`voicelive-app`** demonstrates re-using **one hosted agent** across
  entry points: the bridge app is a thin audio pipe, and all reasoning +
  tool-calling happens inside `bike-support`, reachable over the standard
  Invocations protocol. This is the shape to copy if you expect to expose the
  same agent through more than just a phone call later (chat, another voice
  channel, etc.).

Both apps share identical ACS plumbing (`src/shared/`) and stream **24 kHz
mono PCM16** end to end, matching the native sample rate of both the Realtime
API and VoiceLive — no audio resampling anywhere in the pipeline.

## Repo layout

```
infra/                  Bicep: one file per Azure resource, orchestrated by main.bicep
scripts/                Python provisioning/deployment automation (python -m scripts.<name>)
data/                   Human-readable copy of the bike/repair-job fixtures
src/
  shared/               ACS + config helpers shared by every app (imported, not deployed on its own)
  realtime-app/          ACS ⇄ GA OpenAI Realtime API bridge (own Dockerfile/requirements/README)
  voicelive-app/          ACS ⇄ Azure AI VoiceLive bridge, bound to the hosted agent below
  agents/bike-support/    Foundry-hosted agent (Agent Framework + Invocations protocol)
tests/                  pytest suite for src/shared
visuals/                architecture.md — system + sequence diagrams
.github/skills/ops/     Operations runbook (provision → build → deploy → register → clean up)
azure.yaml              azd project descriptor (infra + deployment hooks)
.env.example            Every configuration variable this repo reads, documented
requirements.txt        Root deps for scripts/ ONLY — each src/<app> pins its own
```

Every component — Bicep, every Python script, every app — reads its
configuration from the **single root `.env`** (git-ignored; copy from
`.env.example` or let `azd up` populate it for you).

## Quickstart

```bash
azd auth login
azd up
```

This provisions every Azure resource (`infra/main.bicep`), then — via
`azure.yaml`'s `postprovision` hooks — writes the provisioned values back
into `.env`, builds and pushes all three container images, deploys the two
Container Apps, points the ACS `IncomingCall` Event Grid subscription at
whichever app `ACS_CALL_ANSWERING_APP` selects, and registers the
`bike-support` hosted agent with the Foundry project. Full details, plus how
to run each stage individually, are in
[`.github/skills/ops/SKILL.md`](.github/skills/ops/SKILL.md).

Once it completes, call the ACS phone number in `ACS_SOURCE_PHONE_NUMBER` (or
place a test outbound call — see each app's README) to talk to the hotline.

## Updating a deployed app

You don't need to re-run `azd up` to ship changes. Every deployment step is a
standalone, idempotent `scripts.<name>` command that can be executed separately
for continuous updates — no re-provisioning and no re-running the whole hook
chain required. The typical loop after editing an app is just rebuild + redeploy
that one app:

```bash
python -m scripts.build_and_push voicelive-app         # rebuild only the changed app
python -m scripts.deploy_container_apps voicelive-app   # roll out a new revision
python -m scripts.deploy_hosted_agent                   # for bike-support agent changes
```

Each step (provision, build, deploy, register, teardown) is documented on its
own — including how to target a single app — in
[`.github/skills/ops/SKILL.md`](.github/skills/ops/SKILL.md).

## Local development

Each app is independently runnable with just its own `requirements.txt` and
[devtunnel](https://learn.microsoft.com/azure/developer/dev-tunnels/overview)
(so ACS can reach it over the public internet) — see
[`src/realtime-app/README.md`](src/realtime-app/README.md) and
[`src/voicelive-app/README.md`](src/voicelive-app/README.md) for exact steps.
The `bike-support` agent can also be exercised standalone over plain HTTP
without any of the call-answering machinery — see
[`src/agents/bike-support/README.md`](src/agents/bike-support/README.md).

## Authentication

Everything in this repo is **keyless**. Every Azure SDK client uses
`azure.identity`'s `DefaultAzureCredential`:

- In Azure, each container app / hosted agent authenticates as its managed
  identity, granted least-privilege RBAC roles by `infra/core/security/`.
- Locally, `DefaultAzureCredential` falls back to `az login` / VS Code
  sign-in — no connection strings, keys, or secrets appear anywhere in this
  repo, including `.env.example`.
- All Container App ingress is unauthenticated (ACS/Event Grid must reach it
  anonymously); authorization instead relies on the webhooks' opaque,
  unguessable per-call identifiers and Event Grid's own subscription
  validation handshake.

## Testing

```bash
pip install -r tests/requirements.txt
pytest tests/
```

Covers `src/shared`'s bike/repair-job lookups and the ACS media-streaming /
call-control helpers. Integration behavior against live ACS, the Realtime
API, VoiceLive, and Foundry can only be verified against real Azure
resources — see the "Local development" links above for exercising each app
end to end.

## Clean up

```bash
python -m scripts.teardown   # removes the Event Grid subscription + hosted agent registration
azd down --purge             # removes every Bicep-provisioned Azure resource
```
