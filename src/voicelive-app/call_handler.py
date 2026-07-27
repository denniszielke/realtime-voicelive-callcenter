"""ACS call-answering control plane for the voicelive-app.

Wraps `shared.acs_call_control` with this app's own websocket routes (media
streaming on `/ws/media`, optional transcription on `/ws/transcription`) and
its own callback routes: `/api/events/incoming-call` (the Event Grid
`IncomingCall` subscription target) and `/api/events/callbacks` (the Call
Automation mid-call callback URL passed to `answer_call`/`create_call`).

Deliberately mirrors `src/realtime-app/call_handler.py` -- the two apps stay
independently deployable (repo-setup.md §5) and only share the pure control-
plane helpers in `src/shared/acs_call_control.py`, not each other's code.
"""

from __future__ import annotations

import logging
import sys
import uuid
from pathlib import Path

_SRC_ROOT = Path(__file__).resolve().parents[1]
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from azure.communication.callautomation import CallConnectionProperties, PhoneNumberIdentifier  # noqa: E402
from azure.core.messaging import CloudEvent  # noqa: E402

from shared.acs_call_control import (  # noqa: E402
    build_media_streaming_options,
    build_transcription_options,
    create_call_automation_client,
    start_call_recording,
)

logger = logging.getLogger(__name__)


class CallHandler:
    """Answers/places calls for the voicelive-app and reacts to Call
    Automation callback events (mainly for logging + starting recording).
    """

    def __init__(
        self,
        *,
        acs_endpoint: str,
        app_base_url: str,
        enable_recording: bool,
        enable_transcription: bool,
        recordings_container_url: str | None,
    ) -> None:
        self.client = create_call_automation_client(acs_endpoint)
        self._app_base_url = app_base_url.rstrip("/")
        self._enable_recording = enable_recording
        self._enable_transcription = enable_transcription
        self._recordings_container_url = recordings_container_url

    def _callback_url(self, call_id: str) -> str:
        return f"{self._app_base_url}/api/events/callbacks?callId={call_id}"

    def _ws_url(self, path: str, call_id: str) -> str:
        base = self._app_base_url.replace("https://", "wss://").replace("http://", "ws://")
        return f"{base}{path}?callId={call_id}"

    async def answer_inbound_call(self, incoming_call_context: str) -> CallConnectionProperties:
        """Answer an inbound call with bidirectional media streaming (and,
        if enabled, real-time transcription + recording) pointed at this
        deployment's own websocket routes.

        Mints a `call_id` correlation token *before* the call exists (ACS
        doesn't hand us `call_connection_id` until the `answer_call` response
        comes back) so the callback URL and both websocket URLs can all be
        tied together in logs.
        """
        call_id = uuid.uuid4().hex[:12]
        transcription = (
            build_transcription_options(self._ws_url("/ws/transcription", call_id))
            if self._enable_transcription
            else None
        )
        call_properties = await self.client.answer_call(
            incoming_call_context=incoming_call_context,
            callback_url=self._callback_url(call_id),
            media_streaming=build_media_streaming_options(self._ws_url("/ws/media", call_id)),
            transcription=transcription,
        )
        logger.info(
            "Answered inbound call %s, connection id=%s", call_id, call_properties.call_connection_id
        )
        await self._maybe_start_recording(call_properties)
        return call_properties

    async def place_outbound_call(
        self, target_phone_number: str, source_phone_number: str
    ) -> CallConnectionProperties:
        """Dial out to a phone number for local/dev testing (see README)."""
        call_id = uuid.uuid4().hex[:12]
        call_properties = await self.client.create_call(
            target_participant=PhoneNumberIdentifier(target_phone_number),
            callback_url=self._callback_url(call_id),
            source_caller_id_number=PhoneNumberIdentifier(source_phone_number),
            media_streaming=build_media_streaming_options(self._ws_url("/ws/media", call_id)),
        )
        logger.info(
            "Placed outbound call %s, connection id=%s", call_id, call_properties.call_connection_id
        )
        await self._maybe_start_recording(call_properties)
        return call_properties

    async def _maybe_start_recording(self, call_properties: CallConnectionProperties) -> None:
        if not (self._enable_recording and self._recordings_container_url):
            return
        try:
            await start_call_recording(self.client, call_properties, self._recordings_container_url)
            logger.info("Started BYOS recording for call %s", call_properties.call_connection_id)
        except Exception:
            logger.exception(
                "Failed to start call recording for call %s", call_properties.call_connection_id
            )

    def handle_call_automation_event(self, event: CloudEvent) -> None:
        """Log mid-call lifecycle events. Nothing else needs to react to
        these for this accelerator's scope -- the audio bridge itself is
        driven entirely by the media-streaming websocket, not by these
        callbacks.
        """
        call_connection_id = (event.data or {}).get("callConnectionId", "<unknown>")
        logger.info("Call automation event %s for call %s", event.type, call_connection_id)
