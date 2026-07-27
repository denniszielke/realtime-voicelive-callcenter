# tests/

Pytest suite for `src/shared`, the library code every app and the hosted
agent import (repo-setup.md: "tests/ mirrors src/ where practical" -- shared
is the one module every deployable depends on, so it's the highest-value
thing to unit test here; the ACS/Realtime/VoiceLive integration itself can
only be verified against live services, which is out of scope for this repo's
static test suite).

## Run

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r tests/requirements.txt
pytest tests/
```

## What's covered

- `test_bike_data.py` -- bike/repair-job lookups, status descriptions, and
  `submit_repair_job`'s id generation + not-found handling.
- `test_acs_media_stream.py` -- the hand-rolled media-streaming and
  transcription websocket JSON parsing (the one piece of this repo that
  isn't backed by a first-party SDK type).
- `test_acs_call_control.py` -- Event Grid / Call Automation event
  classification helpers and the media-streaming/transcription option
  builders (audio format, transport type, etc.).
