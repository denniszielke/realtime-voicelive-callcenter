"""GA Realtime API function-tool schemas + dispatch for the realtime-app.

Tool schemas are the flat shape the GA `openai` SDK expects directly under
`session.tools` (`RealtimeFunctionToolParam`): `{"type": "function", "name",
"description", "parameters"}` -- no nested "function" wrapper key like the
older Chat Completions tool format.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_SRC_ROOT = Path(__file__).resolve().parents[1]
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from shared.bike_data import (  # noqa: E402
    describe_status,
    get_bike,
    get_repair_job,
    list_repair_jobs_for_bike,
    submit_repair_job,
)

REALTIME_TOOLS: list[dict] = [
    {
        "type": "function",
        "name": "check_repair_status",
        "description": (
            "Look up the status of a bike repair job, either by its job id "
            "(e.g. 'JOB-3001') or, if the caller doesn't know it, by the "
            "bike's id (e.g. 'BIKE-1002') to list all jobs for that bike."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "job_id": {
                    "type": "string",
                    "description": "The repair job id, e.g. 'JOB-3001'. Omit if unknown.",
                },
                "bike_id": {
                    "type": "string",
                    "description": (
                        "The bike id, e.g. 'BIKE-1002'. Use this when the "
                        "caller doesn't know their job id."
                    ),
                },
            },
            "required": [],
        },
    },
    {
        "type": "function",
        "name": "submit_repair_job",
        "description": (
            "Log a new repair job for a bike that is already registered "
            "with CyclePro Support. Requires the bike id and a short "
            "description of the issue."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "bike_id": {
                    "type": "string",
                    "description": "The registered bike id, e.g. 'BIKE-1001'.",
                },
                "issue_description": {
                    "type": "string",
                    "description": "A short description of the problem, in the caller's words.",
                },
            },
            "required": ["bike_id", "issue_description"],
        },
    },
]


def _job_to_dict(job) -> dict:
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


async def dispatch_tool_call(name: str, arguments_json: str) -> str:
    """Execute a realtime function-tool call and return its JSON string
    result for `conversation.item.create` (`function_call_output`).

    The bike-data lookups are plain synchronous functions (no I/O, no
    database) so no thread offload is needed -- this stays `async` only so
    callers can `await` it uniformly regardless of tool.
    """
    try:
        arguments = json.loads(arguments_json) if arguments_json else {}
    except json.JSONDecodeError:
        return json.dumps({"error": "Could not parse tool arguments."})

    if name == "check_repair_status":
        job_id = (arguments.get("job_id") or "").strip()
        bike_id = (arguments.get("bike_id") or "").strip()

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

    if name == "submit_repair_job":
        bike_id = (arguments.get("bike_id") or "").strip()
        issue_description = (arguments.get("issue_description") or "").strip()
        job = submit_repair_job(bike_id, issue_description)
        if job is None:
            return json.dumps({"created": False, "message": f"No registered bike found with id {bike_id}."})
        return json.dumps({"created": True, "job": _job_to_dict(job)})

    return json.dumps({"error": f"Unknown tool '{name}'."})
