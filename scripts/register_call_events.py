"""Create (or repoint) the Event Grid subscription that delivers ACS
`Microsoft.Communication.IncomingCall` events to whichever app should answer
inbound calls.

Usage:
    python -m scripts.register_call_events

Reads `ACS_CALL_ANSWERING_APP` (`realtime-app` or `voicelive-app`) from
`.env` and subscribes that app's `/api/events/incoming-call` route against
the Event Grid system topic provisioned in infra/core/eventgrid/eventgrid.bicep
(source = the Communication Services resource itself).

This step can't happen inside Bicep: Event Grid performs a synchronous
validation handshake against the destination webhook at subscription-creation
time, so the target Container App must already be running real application
code (not the placeholder image) before this script is run -- i.e. after
`scripts.build_and_push` + `scripts.deploy_container_apps`.

Idempotent: `az eventgrid system-topic event-subscription create` upserts by
name, so re-running (e.g. after switching ACS_CALL_ANSWERING_APP) simply
moves the subscription to the new endpoint.
"""

from __future__ import annotations

from scripts._common import load_repo_env, require_env, run

_SUBSCRIPTION_NAME = "incoming-call"
_INCOMING_CALL_EVENT = "Microsoft.Communication.IncomingCall"

# answering-app key -> URI env var holding its base HTTPS URL
_APP_URI_ENV: dict[str, str] = {
    "realtime-app": "REALTIME_APP_URI",
    "voicelive-app": "VOICELIVE_APP_URI",
}


def main() -> None:
    load_repo_env()

    answering_app = require_env("ACS_CALL_ANSWERING_APP")
    if answering_app not in _APP_URI_ENV:
        raise SystemExit(
            f"ACS_CALL_ANSWERING_APP must be one of {list(_APP_URI_ENV)}, got '{answering_app}'"
        )

    app_uri = require_env(_APP_URI_ENV[answering_app])
    endpoint = f"{app_uri.rstrip('/')}/api/events/incoming-call"
    system_topic = require_env("ACS_EVENTGRID_SYSTEM_TOPIC")
    resource_group = require_env("AZURE_RESOURCE_GROUP")

    print(f"Routing '{_INCOMING_CALL_EVENT}' -> {answering_app} ({endpoint})")
    run(
        "az", "eventgrid", "system-topic", "event-subscription", "create",
        "--name", _SUBSCRIPTION_NAME,
        "--system-topic-name", system_topic,
        "--resource-group", resource_group,
        "--endpoint", endpoint,
        "--endpoint-type", "webhook",
        "--included-event-types", _INCOMING_CALL_EVENT,
    )
    print("=== Event Grid subscription ready ===")


if __name__ == "__main__":
    main()
