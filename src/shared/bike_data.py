"""Static bike + repair-job data for the CyclePro Support scenario.

tasks.md: "The scenario should be about bike support with a single agent.
All required data can be static. The use cases are about checking bike
repair status jobs and submitting new bike repair status jobs for
registered bikes." This module is the single source of truth for that data,
shared by:

- `src/realtime-app` -- the model calls these functions directly as GA
  Realtime API tools (no hosted agent involved).
- `src/agents/bike-support` -- the same functions, wrapped as Agent
  Framework tools (`@tool`) for the Foundry-hosted agent that
  `src/voicelive-app` binds to over VoiceLive.

Data lives in memory for the lifetime of the process. That's sufficient for
an accelerator: there's no database in this architecture, and `data/` holds
a human-readable copy of the same fixtures for reference (repo-setup.md
`data/` = "sample data, fixtures, seed files").
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

RepairStatus = Literal[
    "received",
    "in_progress",
    "waiting_for_parts",
    "ready_for_pickup",
    "completed",
]

_STATUS_DESCRIPTIONS: dict[RepairStatus, str] = {
    "received": "We've logged the bike and it's waiting to be looked at.",
    "in_progress": "A technician is actively working on the bike.",
    "waiting_for_parts": "Work is paused until a replacement part arrives.",
    "ready_for_pickup": "Repair is finished -- the bike is ready to collect.",
    "completed": "Repair finished and the bike has been picked up.",
}


@dataclass(slots=True, frozen=True)
class Bike:
    """A bike registered with the CyclePro Support hotline."""

    bike_id: str
    owner_name: str
    model: str
    bike_type: str
    color: str
    purchase_date: date


@dataclass(slots=True)
class RepairJob:
    """A repair ticket for a registered bike."""

    job_id: str
    bike_id: str
    issue_description: str
    status: RepairStatus
    created_on: date
    estimated_completion: date | None = None
    technician_notes: str = ""


# ---------------------------------------------------------------------------
# Seed data -- deliberately small and hand-curated so demo calls are easy to
# script (e.g. "check status of job JOB-3002" always returns the same story).
# ---------------------------------------------------------------------------

_TODAY = date(2025, 6, 2)

BIKES: dict[str, Bike] = {
    b.bike_id: b
    for b in [
        Bike("BIKE-1001", "Alice Nguyen", "Trek Marlin 7", "Mountain", "Matte Black", date(2023, 4, 12)),
        Bike("BIKE-1002", "Ben Carter", "Specialized Sirrus X 3.0", "Hybrid", "Storm Grey", date(2022, 9, 3)),
        Bike("BIKE-1003", "Priya Sharma", "Cannondale Synapse", "Road", "Cyan", date(2024, 1, 20)),
        Bike("BIKE-1004", "Diego Fernandez", "Rad Power RadCity 5", "E-bike", "Sand", date(2023, 11, 8)),
        Bike("BIKE-1005", "Emma Wilson", "Giant Talon 2", "Mountain", "Red", date(2021, 6, 30)),
        Bike("BIKE-1006", "Omar Haddad", "Brompton C Line", "Folding", "British Racing Green", date(2024, 5, 15)),
    ]
}

REPAIR_JOBS: dict[str, RepairJob] = {
    j.job_id: j
    for j in [
        RepairJob(
            "JOB-3001",
            "BIKE-1001",
            "Rear derailleur skipping gears under load",
            "in_progress",
            _TODAY - timedelta(days=2),
            _TODAY + timedelta(days=1),
            "Replaced derailleur hanger, tuning cable tension.",
        ),
        RepairJob(
            "JOB-3002",
            "BIKE-1002",
            "Front brake pads worn down to the wear indicator",
            "waiting_for_parts",
            _TODAY - timedelta(days=5),
            _TODAY + timedelta(days=4),
            "Correct pad compound is on backorder from supplier.",
        ),
        RepairJob(
            "JOB-3003",
            "BIKE-1004",
            "E-bike battery not holding charge past 10km",
            "received",
            _TODAY - timedelta(days=1),
            None,
            "",
        ),
        RepairJob(
            "JOB-3004",
            "BIKE-1005",
            "Annual service: chain, cassette, cable housing replacement",
            "ready_for_pickup",
            _TODAY - timedelta(days=6),
            _TODAY - timedelta(days=1),
            "All work complete, bike cleaned and ready at front desk.",
        ),
        RepairJob(
            "JOB-3005",
            "BIKE-1003",
            "Flat tire, sidewall puncture",
            "completed",
            _TODAY - timedelta(days=10),
            _TODAY - timedelta(days=9),
            "Tube and tire replaced, picked up by owner.",
        ),
    ]
}

_job_counter_lock = threading.Lock()
_next_job_number = max(int(j.job_id.split("-")[1]) for j in REPAIR_JOBS.values()) + 1


def _generate_job_id() -> str:
    """Thread-safe monotonically increasing job id (`JOB-3006`, `JOB-3007`, ...)."""
    global _next_job_number
    with _job_counter_lock:
        job_id = f"JOB-{_next_job_number}"
        _next_job_number += 1
    return job_id


# ---------------------------------------------------------------------------
# Lookup / mutation helpers -- the functions the agent tools call directly.
# ---------------------------------------------------------------------------


def get_bike(bike_id: str) -> Bike | None:
    """Look up a registered bike by id."""
    return BIKES.get(bike_id.strip().upper())


def get_repair_job(job_id: str) -> RepairJob | None:
    """Look up a repair job by id."""
    return REPAIR_JOBS.get(job_id.strip().upper())


def list_repair_jobs_for_bike(bike_id: str) -> list[RepairJob]:
    """All repair jobs (any status) for a given bike, most recent first."""
    bike_id = bike_id.strip().upper()
    jobs = [j for j in REPAIR_JOBS.values() if j.bike_id == bike_id]
    return sorted(jobs, key=lambda j: j.created_on, reverse=True)


def describe_status(status: RepairStatus) -> str:
    """Human-friendly, voice-assistant-ready explanation of a status value."""
    return _STATUS_DESCRIPTIONS[status]


def submit_repair_job(bike_id: str, issue_description: str) -> RepairJob | None:
    """Create a new repair job for a registered bike.

    Returns ``None`` if ``bike_id`` isn't registered so callers (tool
    functions) can turn that into a clear spoken response instead of a
    traceback.
    """
    bike = get_bike(bike_id)
    if bike is None:
        return None

    job = RepairJob(
        job_id=_generate_job_id(),
        bike_id=bike.bike_id,
        issue_description=issue_description.strip(),
        status="received",
        created_on=_TODAY,
        estimated_completion=None,
        technician_notes="",
    )
    REPAIR_JOBS[job.job_id] = job
    return job
