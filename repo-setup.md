# Repository Setup Prompt

Use this document as a **prompt** for an AI coding agent (or as a checklist for a
human) when scaffolding a **new repository**. It encodes the conventions that must
be consistent across all of my repos. Follow it exactly; where a choice is not
specified, prefer the simplest option that satisfies the rules below.

---

## Prompt

> Scaffold a new repository that follows my standard structure and conventions.
> Create the top-level folder layout, the Bicep infrastructure, the Python
> deployment scripts, the per-project `src` layout, the shared `.env`-based
> configuration, the Docker/gitignore files, and the `ops` skill described below.
> Do not invent extra folders or frameworks. Keep everything wired to a single
> `.env` file in the repo root. When you finish, produce a short summary of what
> was created and how to provision + deploy.

---

## 1. Top-level folder layout

The repository **must** contain exactly these top-level folders (create empty
`.gitkeep` placeholders where a folder would otherwise be empty):

```
<repo-root>/
├── infra/        # Infrastructure as Code (Bicep). See §3.
├── scripts/      # Python deployment/automation scripts. See §4.
├── data/         # Sample data, fixtures, seed files, ingestion inputs.
├── src/          # Application source, one deployable per subfolder. See §5.
├── tests/        # Test suite (pytest). Mirrors src/ where practical.
├── visuals/      # Diagrams, slides, narrative/visualization markdown.
├── .github/
│   └── skills/
│       └── ops/  # Operations runbook skill. See §7.
├── .env                  # Single source of config. Git-ignored. See §6.
├── .gitignore            # See §2.
├── .dockerignore         # See §2.
├── azure.yaml            # azd project descriptor wiring infra + hooks.
├── requirements.txt      # Root deps for scripts + shared tooling. See §4.
└── repo-setup.md         # This file.
```

Rules:
- Do not add other top-level source folders. New code goes under `src/<name>/`.
- Keep the root clean: only config, manifests, and top-level markdown live there.

---

## 2. Docker and gitignore

- Every deployable in `src/<name>/` that ships as a container has its **own**
  `Dockerfile` in that subfolder. There is no monolithic root Dockerfile.
- Provide a root `.dockerignore` that excludes `.git`, `.venv`, `__pycache__`,
  `*.pyc`, `.env`, `.azure/`, `node_modules`, and test/output artifacts.
- Provide a root `.gitignore` that excludes at least:
  - `.env`, `.env.*` (but **keep** `.env.example`)
  - `.venv/`, `__pycache__/`, `*.pyc`, `.pytest_cache/`
  - `.azure/`, `*.log`, build output, and OS files (`.DS_Store`)
- Base container images should be pinned (no floating `:latest` for base images).

---

## 3. Infrastructure as Code (Bicep)

- All IaC lives under `infra/` and is written in **Bicep**.
- **One service per file.** Each Azure service/module gets its own `.bicep` file
  under `infra/core/<category>/` (e.g. `ai/`, `host/`, `monitor/`, `search/`,
  `storage/`). Modules are small, single-purpose, and parameterized.
- `infra/main.bicep` is the **only** orchestrator: it declares parameters and
  composes the per-service modules via `module` references. `main.bicep` does not
  inline resource definitions that belong in a module.
- Parameter values come from `infra/main.parameters.json` (azd-style
  `${AZURE_...}` substitutions bound to the same env vars as §6). Defaults live in
  `main.bicep`; environment-specific values live in `main.parameters.json`.
- Follow the [Azure resource naming guidelines](https://learn.microsoft.com/azure/cloud-adoption-framework/ready/azure-best-practices/resource-abbreviations):
  - Use standard resource-type abbreviations (`rg-`, `st`, `cr`, `kv-`, `ca-`,
    `id-`, `log-`, etc.). Keep an `infra/abbreviations.json` map and reference it.
  - Derive names from a single `environmentName` (+ a resource token) so names are
    deterministic and globally unique where required.
- `targetScope = 'subscription'` in `main.bicep`; create/use a resource group
  named `rg-${environmentName}` by default.
- Emit outputs from `main.bicep` for every value the scripts/app need; azd writes
  these into `.env` (§6).

---

## 4. Deployment scripts (Python)

- All provisioning/deployment automation lives in `scripts/` and is written in
  **Python** (invoked as modules: `python -m scripts.<name>`).
- Scripts cover deployment of **all** resources/assets that are not created by
  Bicep directly (indexes, agents, toolboxes, container image builds, data
  ingestion, registration, teardown).
- **Dependencies:**
  - A **root `requirements.txt`** lists the dependencies needed by the scripts and
    shared tooling for the whole repo.
  - **Each project** under `src/<name>/` has its **own `requirements.txt`** listing
    only that project's runtime dependencies.
  - Never leak a project's runtime deps into the root file, or vice versa.
- Scripts read configuration from the shared `.env` (§6) — no hard-coded
  resource names, endpoints, or secrets.
- Scripts are idempotent where possible and safe to re-run.

---

## 5. `src/` — individually deployable projects

- Each subfolder of `src/` is an **independently deployable** unit
  (service, agent, MCP server, ingestion job, etc.).
- Each project folder contains: its code, its own `requirements.txt`, its own
  `Dockerfile` (if containerized), and a `README.md` describing how to run/deploy
  it in isolation.
- Shared code lives in `src/shared/` and is imported by the projects; it is not a
  deployable on its own.
- A project must be buildable and deployable without depending on sibling
  projects being deployed first (beyond `src/shared/`).

---

## 6. Single `.env` configuration

- There is exactly **one** `.env` file, in the **repo root**. It is the single
  source of truth for configuration, consumed identically by:
  1. **Bicep** — via `main.parameters.json` `${AZURE_...}` bindings, and azd writes
     Bicep outputs back into `.env`.
  2. **Python scripts** — loaded at startup (e.g. `python-dotenv`).
  3. **Application code** in `src/` — loaded at startup.
- Provide a checked-in `.env.example` documenting every variable (names only, no
  secret values). The real `.env` is git-ignored (§2).
- Use consistent, prefixed variable names (e.g. `AZURE_ENV_NAME`,
  `AZURE_LOCATION`, `AZURE_RESOURCE_GROUP`, `AZURE_<SERVICE>_ENDPOINT`).
- No component reads config from anywhere but this `.env` (plus process env in
  cloud, which is populated from the same variable names).

---

## 7. `ops` skill

- Create a skill at `.github/skills/ops/SKILL.md` that automates and documents the
  **full lifecycle**: `provision → build → index → ingest → deploy → register →
  clean up`.
- Frontmatter:
  ```yaml
  ---
  name: ops
  description: >
    Operations runbook for <repo-name>. USE THIS SKILL when the user asks to
    deploy, build, provision, ingest, index, register, or clean up any part of
    the project. Covers the full lifecycle: provision → build → index → ingest →
    deploy → register → clean up.
  ---
  ```
- The runbook must:
  - State that all commands run from the **repo root** and env vars come from
    `./.env` (written by `azd up`).
  - Document venv activation and `pip install -r requirements.txt`.
  - List prerequisites (azd, az CLI, Python version).
  - Give copy-pasteable commands for each lifecycle stage, mapping to the concrete
    `scripts/*.py`, `scripts/*.sh`, `azd up/provision/deploy/down`, and hook calls
    wired in `azure.yaml`.
  - Include a **clean up / teardown** section.

---

## Wiring it together (`azure.yaml`)

- `azure.yaml` declares the azd project, points `infra.provider: bicep` /
  `infra.path: ./infra`, and defines `postprovision` / `postdeploy` hooks that
  invoke the Python scripts and container build script.
- Hooks copy `.azure/$AZURE_ENV_NAME/.env` to the repo root so all consumers share
  the same `.env` (§6).

---

## Acceptance checklist

- [ ] Top-level folders: `infra/ scripts/ data/ src/ tests/ visuals/` all present.
- [ ] Root `.gitignore` and `.dockerignore` present; `.env` ignored, `.env.example` kept.
- [ ] `infra/main.bicep` composes one-service-per-file modules under `infra/core/`.
- [ ] `infra/main.parameters.json` binds `${AZURE_...}` to the shared `.env`.
- [ ] Bicep names follow Azure abbreviation/naming guidelines via `abbreviations.json`.
- [ ] Root `requirements.txt` for scripts; per-project `requirements.txt` in each `src/<name>/`.
- [ ] Each `src/<name>/` is independently deployable with its own `Dockerfile` (if containerized).
- [ ] Every component reads config from the single root `.env`.
- [ ] `.github/skills/ops/SKILL.md` covers provision → build → index → ingest → deploy → register → clean up.
- [ ] `azure.yaml` wires infra + hooks and shares `.env` with all consumers.
