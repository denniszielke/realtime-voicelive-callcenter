"""Shared code used by more than one deployable under `src/` (repo-setup.md §5).

This package is imported by `src/realtime-app`, `src/voicelive-app`, and
`src/agents/bike-support`. It is never deployed on its own -- each project's
Dockerfile copies it in alongside that project's own code (see each app's
Dockerfile: `COPY src/shared ./shared`).
"""
