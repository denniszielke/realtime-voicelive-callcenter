---
name: ops
description: >
  Operations runbook for cyclepro-support. USE THIS SKILL when the user asks to
  deploy, build, provision, ingest, index, register, or clean up any part of
  the project. Covers the full lifecycle: provision → build → index → ingest →
  deploy → register → clean up.
---

# CyclePro Support — operations runbook

CyclePro Support is a two-app bike-repair hotline accelerator on Azure
Communication Services: `src/realtime-app` (GA OpenAI Realtime API) and
`src/voicelive-app` (Azure AI VoiceLive bound to the Foundry-hosted
`src/agents/bike-support` agent). See [`visuals/architecture.md`](../../../visuals/architecture.md)
for the full system diagram.

**Every command below runs from the repo root.** Configuration comes from a
single `.env` in the repo root (git-ignored; `.env.example` documents every
variable). After `azd provision`, that file is written automatically by
`azd`'s outputs plus `scripts/save_env.py` -- never hand-edit resource names
that azd/scripts already populate.

## Prerequisites

- [Azure Developer CLI (azd)](https://learn.microsoft.com/azure/developer/azure-developer-cli/install-azd) >= 1.11
- [Azure CLI (az)](https://learn.microsoft.com/cli/azure/install-azure-cli), logged in (`az login`) with the `eventgrid` and `containerapp` extensions available (azd/az install these automatically on first use)
- Python 3.13
- An Azure subscription with quota for Azure AI Foundry (Realtime + chat model deployments), Azure Communication Services, and Container Apps

Activate a virtual environment and install the **scripts-only** root
dependencies before running anything in `scripts/` by hand (this is done for
you automatically inside the `azd` hooks, see azure.yaml):

```bash
python3 -m venv .venv
source .venv/bin/activate        # .venv\Scripts\Activate.ps1 on Windows
pip install -r requirements.txt
```

Each `src/<app>` has its own independent `requirements.txt` -- only install
those inside that app's own container image / local dev venv, never into the
root one (repo-setup.md §4).

## Full happy path

```bash
azd auth login
azd up
```

`azd up` = `azd provision` (creates all infra via `infra/main.bicep`) +
`azd deploy` (a no-op here -- there are no azd-native `services:`) followed
by the `postprovision` hooks in `azure.yaml`, which run, in order:

1. `scripts.save_env` -- copies `.azure/$AZURE_ENV_NAME/.env` to the repo root `.env`.
2. Create `.venv` and `pip install -r requirements.txt`.
3. `scripts.build_and_push` -- `az acr build`s all three images (realtime-app, voicelive-app, bike-support).
4. `scripts.deploy_container_apps` -- points the two Container Apps at their freshly built images.
5. `scripts.register_call_events` -- creates the Event Grid `IncomingCall` subscription against whichever app `ACS_CALL_ANSWERING_APP` selects.
6. `scripts.deploy_hosted_agent` -- rebuilds+registers `bike-support` as a Foundry hosted agent and grants it the "Azure AI User" role.

After it completes, dial the ACS phone number in `ACS_SOURCE_PHONE_NUMBER`
(or trigger an outbound test call, see each app's README) to talk to the
bike-repair hotline.

## Lifecycle stages (manual / granular)

**Every stage below is independently runnable and idempotent.** None of them
depend on `azd up` (or any other stage) having just run, so once the initial
deploy exists you can execute any single step -- or a subset -- on its own for
continuous updates, without re-provisioning or re-running the whole
`postprovision` hook chain. The common inner loop after changing app code is
just rebuild + redeploy the one app that changed:

```bash
# Ship a code change to a single app and roll out a new Container App revision
python3 -m scripts.build_and_push voicelive-app        # rebuild only the changed app
python3 -m scripts.deploy_container_apps voicelive-app  # roll out a new revision

# For the Foundry hosted agent, one script rebuilds its image and re-registers it
python3 -m scripts.deploy_hosted_agent
```

The numbered stages below document each step in isolation.

### 1. Provision infrastructure

```bash
azd provision
python3 -m scripts.save_env   # normally automatic via the postprovision hook
```

Re-run `azd provision` any time you change a `.bicep` file; it's idempotent
(incremental ARM deployment).

### 2. Build

Builds container images remotely with `az acr build` (no local Docker
required) using the **repo root** as build context, since every Dockerfile
does `COPY src/shared` alongside its own app folder:

```bash
python3 -m scripts.build_and_push                       # all three images
python3 -m scripts.build_and_push realtime-app           # just one
python3 -m scripts.build_and_push voicelive-app bike-support
```

Each build's resulting image tag is written back into `.env`
(`REALTIME_APP_IMAGE_NAME`, `VOICELIVE_APP_IMAGE_NAME`,
`BIKE_SUPPORT_AGENT_IMAGE_NAME`).

### 3. Index / Ingest

Not applicable to this project -- there is no document corpus, vector index,
or ingestion pipeline. CyclePro Support's bike/repair-job data is static
in-memory fixtures (`src/shared/bike_data.py`, mirrored for reference in
`data/`).

### 4. Deploy

```bash
python3 -m scripts.deploy_container_apps                 # both apps
python3 -m scripts.deploy_container_apps realtime-app     # just one
```

Runs `az containerapp update --image ...` against the Container Apps
provisioned by Bicep, rolling out a new revision with the image built above.

### 5. Register

Two independent registration steps:

```bash
# Point the ACS IncomingCall webhook at whichever app should answer calls
# (reads ACS_CALL_ANSWERING_APP from .env -- "realtime-app" or "voicelive-app")
python3 -m scripts.register_call_events

# Build + register the bike-support agent with the Foundry project over the
# Invocations protocol, and grant its managed identity "Azure AI User"
python3 -m scripts.deploy_hosted_agent
```

To switch which app answers calls, edit `ACS_CALL_ANSWERING_APP` in `.env`
and re-run `scripts.register_call_events` -- both apps stay deployed and
running; only the Event Grid subscription's target endpoint moves.

### 6. Clean up / teardown

```bash
python3 -m scripts.teardown     # deletes the Event Grid subscription + hosted agent registration
azd down --purge                # deletes every Bicep-provisioned resource
```

`scripts.teardown` removes the two things that live outside of ARM/Bicep (the
Event Grid subscription and the Foundry hosted-agent registration) so
`azd down` doesn't leave them orphaned. Both commands are safe to re-run --
every step tolerates the resource already being gone.

## Troubleshooting

- **Event Grid subscription creation fails with a validation error**: the
  target Container App must already be running the real application image
  (not the Bicep placeholder) so it can answer Event Grid's handshake --
  run `scripts.build_and_push` + `scripts.deploy_container_apps` before
  `scripts.register_call_events`.
- **Hosted agent can't call the chat model**: check that
  `scripts.deploy_hosted_agent` printed the "Granting 'Azure AI User'"
  message; if it warned that it couldn't find the agent's identity, grant
  the role manually via the Azure Portal (Foundry project → Access control (IAM)).
- **Wrong app answering calls**: `ACS_CALL_ANSWERING_APP` in `.env` and the
  Event Grid subscription can drift apart if you edited `.env` without
  re-running `scripts.register_call_events` -- re-run it to resync.
