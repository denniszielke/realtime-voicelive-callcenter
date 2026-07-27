"""voicelive-app entrypoint: an aiohttp server that answers ACS phone calls
and bridges them live to Azure VoiceLive, bound to the Foundry-hosted
`bike-support` agent.

Routes:
    GET  /healthz                     container app readiness probe
    POST /api/events/incoming-call    Event Grid `IncomingCall` subscription target
    POST /api/events/callbacks        Call Automation mid-call callback URL
    GET  /ws/media                    ACS bidirectional media-streaming websocket
    GET  /ws/transcription            ACS real-time transcription websocket (optional)
    POST /api/calls/outbound          local/dev helper to place a test outbound call

Run locally behind a devtunnel, or as an Azure Container App -- see README.md.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

_SRC_ROOT = Path(__file__).resolve().parents[1]
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from aiohttp import WSMsgType, web
from azure.identity.aio import DefaultAzureCredential

from shared.acs_call_control import (  # noqa: E402
    incoming_call_context,
    is_incoming_call_event,
    is_subscription_validation_event,
    parse_call_automation_events,
    parse_eventgrid_events,
    subscription_validation_response,
)
from shared.acs_media_stream import TranscriptionData, parse_transcription_message  # noqa: E402
from shared.env import get_bool_env, load_repo_env, require_env  # noqa: E402
from shared.telemetry import configure_observability  # noqa: E402

from call_handler import CallHandler  # noqa: E402
from voicelive_bridge import VoiceLiveCallSession  # noqa: E402

load_repo_env()
configure_observability("voicelive-app")
logger = logging.getLogger(__name__)


def _recordings_container_url() -> str | None:
    endpoint = os.environ.get("AZURE_STORAGE_ENDPOINT")
    container = os.environ.get("AZURE_STORAGE_RECORDINGS_CONTAINER")
    if not endpoint or not container:
        return None
    return f"{endpoint.rstrip('/')}/{container}"


async def healthz(_: web.Request) -> web.Response:
    return web.json_response({"status": "ok", "service": "voicelive-app"})


async def incoming_call_webhook(request: web.Request) -> web.Response:
    """Event Grid POSTs a JSON array here: either the one-time subscription
    validation handshake, or a real `Microsoft.Communication.IncomingCall`
    notification per inbound call.
    """
    payload = await request.json()
    for event in parse_eventgrid_events(payload):
        if is_subscription_validation_event(event):
            logger.info("Validating Event Grid subscription")
            return web.json_response(subscription_validation_response(event))
        if is_incoming_call_event(event):
            call_handler: CallHandler = request.app["call_handler"]
            await call_handler.answer_inbound_call(incoming_call_context(event))
    return web.Response(status=200)


async def call_automation_callback(request: web.Request) -> web.Response:
    """Call Automation POSTs mid-call lifecycle events (CallConnected,
    CallDisconnected, RecordingStateChanged, ...) here as a JSON array of
    CloudEvents.
    """
    payload = await request.json()
    call_handler: CallHandler = request.app["call_handler"]
    for event in parse_call_automation_events(payload):
        call_handler.handle_call_automation_event(event)
    return web.Response(status=200)


async def media_stream_ws(request: web.Request) -> web.WebSocketResponse:
    """ACS connects here as a websocket client once a call is answered. One
    `VoiceLiveCallSession` is created per connection and owns the bridge for
    the lifetime of the call.
    """
    ws = web.WebSocketResponse()
    await ws.prepare(request)

    call_id = request.query.get("callId", "unknown")
    session = VoiceLiveCallSession(
        acs_ws=ws,
        voicelive_endpoint=request.app["voicelive_endpoint"],
        credential=request.app["credential"],
        agent_name=request.app["agent_name"],
        project_name=request.app["project_name"],
        call_connection_id=call_id,
    )
    await session.run()
    return ws


async def transcription_ws(request: web.Request) -> web.WebSocketResponse:
    """ACS's real-time transcription websocket -- logs finalized segments
    for compliance/observability. This is independent of, and doesn't
    drive, the VoiceLive conversation itself.
    """
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    call_id = request.query.get("callId", "unknown")

    async for message in ws:
        if message.type != WSMsgType.TEXT:
            continue
        event = parse_transcription_message(message.data)
        if isinstance(event, TranscriptionData) and event.result_status == "Final":
            logger.info("Transcript (call %s): %s", call_id, event.text)
    return ws


async def place_outbound_call(request: web.Request) -> web.Response:
    """Local/dev test helper: `POST /api/calls/outbound {"target_number": "+1..."}`.
    Requires `ACS_SOURCE_PHONE_NUMBER` to be set to an ACS-acquired number.
    """
    body = await request.json()
    target_number = body.get("target_number")
    if not target_number:
        return web.json_response({"error": "target_number is required"}, status=400)

    source_number = require_env("ACS_SOURCE_PHONE_NUMBER")
    call_handler: CallHandler = request.app["call_handler"]
    call_properties = await call_handler.place_outbound_call(target_number, source_number)
    return web.json_response({"call_connection_id": call_properties.call_connection_id})


async def _close_credential(app: web.Application) -> None:
    await app["credential"].close()


async def create_app() -> web.Application:
    app = web.Application()

    app["credential"] = DefaultAzureCredential()
    app["voicelive_endpoint"] = require_env("AZURE_AI_SERVICES_ENDPOINT")
    app["agent_name"] = os.environ.get("VOICELIVE_AGENT_NAME", "bike-support")
    app["project_name"] = require_env("VOICELIVE_PROJECT_NAME")
    app["call_handler"] = CallHandler(
        acs_endpoint=require_env("ACS_ENDPOINT"),
        app_base_url=require_env("VOICELIVE_APP_URI"),
        enable_recording=get_bool_env("ACS_ENABLE_RECORDING"),
        enable_transcription=get_bool_env("ACS_ENABLE_TRANSCRIPTION"),
        recordings_container_url=_recordings_container_url(),
    )

    app.add_routes(
        [
            web.get("/healthz", healthz),
            web.post("/api/events/incoming-call", incoming_call_webhook),
            web.post("/api/events/callbacks", call_automation_callback),
            web.get("/ws/media", media_stream_ws),
            web.get("/ws/transcription", transcription_ws),
            web.post("/api/calls/outbound", place_outbound_call),
        ]
    )
    app.on_cleanup.append(_close_credential)
    return app


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    web.run_app(create_app(), host="0.0.0.0", port=port)
