"""Agent Framework tools for the `bike-support` hosted agent.

Wraps the same `shared.bike_data` lookups that `src/realtime-app/tools.py`
exposes as flat GA Realtime function-tool schemas, but here as
`agent_framework.tool`-decorated Python functions, since this agent's
tool-calling loop is executed by the Agent Framework runtime itself (not
hand-rolled event parsing) -- tasks.md: "use Microsoft Agent Framework
...instead of building calling functionality yourself".
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated

from agent_framework import tool

_SRC_ROOT = Path(__file__).resolve().parents[2]
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from shared.bike_data import (  # noqa: E402
    RepairJob,
    describe_status,
    get_bike,
    get_repair_job,
    list_repair_jobs_for_bike,
    submit_repair_job as _submit_repair_job,
)


def _job_to_dict(job: RepairJob) -> dict:
    return {
        "job_id": job.job_id,
        "bike_id": job.bike_id,
        "issue_description": job.issue_description,
        "status": job.status,
        "status_explained": describe_status(job.status),
        "created_on": job.created_on.isoformat(),
        "estimated_completion": job.estimated_completion.isoformat()
        if job.estimated_completion
        else None,
        "technician_notes": job.technician_notes,
    }


@tool(approval_mode="never_require")
def check_repair_status(
    job_id: Annotated[str, "The repair job id, e.g. 'JOB-3001'. Leave empty if unknown."] = "",
    bike_id: Annotated[
        str,
        "The bike id, e.g. 'BIKE-1002'. Use this when the caller doesn't know their job id.",
    ] = "",
) -> str:
    """Look up the status of a bike repair job, either by its job id or, if
    the caller doesn't know it, by the bike's id to list all jobs for that
    bike."""
    job_id = job_id.strip()
    bike_id = bike_id.strip()

    if job_id:
        job = get_repair_job(job_id)
        if job is None:
            return json.dumps({"found": False, "message": f"No repair job found with id {job_id}."})
        return json.dumps({"found": True, "job": _job_to_dict(job)})

    if bike_id:
        bike = get_bike(bike_id)
        if bike is None:
            return json.dumps({"found": False, "message": f"No registered bike found with id {bike_id}."})
        jobs = list_repair_jobs_for_bike(bike_id)
        return json.dumps(
            {
                "found": True,
                "bike_id": bike.bike_id,
                "owner_name": bike.owner_name,
                "jobs": [_job_to_dict(j) for j in jobs],
            }
        )

    return json.dumps({"found": False, "message": "Please provide a job id or a bike id."})


@tool(approval_mode="never_require")
def submit_repair_job(
    bike_id: Annotated[str, "The registered bike id, e.g. 'BIKE-1001'."],
    issue_description: Annotated[str, "A short description of the problem, in the caller's words."],
) -> str:
    """Log a new repair job for a bike that is already registered with
    CyclePro Support."""
    job = _submit_repair_job(bike_id.strip(), issue_description.strip())
    if job is None:
        return json.dumps({"created": False, "message": f"No registered bike found with id {bike_id}."})
    return json.dumps({"created": True, "job": _job_to_dict(job)})


BIKE_SUPPORT_TOOLS = [check_repair_status, submit_repair_job]
