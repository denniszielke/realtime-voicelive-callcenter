"""Azure Communication Services Call Automation helpers shared by both
call-answering apps (`src/realtime-app`, `src/voicelive-app`).

Everything here is thin, typed wiring around
`azure-communication-callautomation` -- answering/placing calls, requesting
bidirectional media streaming + optional real-time transcription, and
starting Bring-Your-Own-Storage recording. It intentionally does **not**
touch the data-plane websocket wire format; that's the one hand-rolled piece,
in `acs_media_stream.py`, because the SDK doesn't model it.

Both apps configure media streaming identically: PCM16 at 24kHz
(`AudioFormat.PCM24_K_MONO`) so the ACS call audio needs no resampling to
match the Realtime API / VoiceLive's native 24kHz PCM16 (tasks.md's
sample-rate-alignment hint).
"""

from __future__ import annotations

from azure.communication.callautomation import (
    AudioFormat,
    AzureBlobContainerRecordingStorage,
    CallConnectionProperties,
    MediaStreamingAudioChannelType,
    MediaStreamingContentType,
    MediaStreamingOptions,
    RecordingChannel,
    RecordingContent,
    RecordingFormat,
    RecordingProperties,
    StreamingTransportType,
    TranscriptionOptions,
)
from azure.communication.callautomation.aio import CallAutomationClient
from azure.core.credentials_async import AsyncTokenCredential
from azure.core.messaging import CloudEvent
from azure.eventgrid import EventGridEvent, SystemEventNames
from azure.identity.aio import DefaultAzureCredential

# The Event Grid `IncomingCall` subscription (created by
# `scripts/register_call_events.py` with the default Event Grid schema) is
# delivered as a JSON array of `EventGridEvent`s -- the SDK's own type, not a
# hand-rolled dict. The mid-call callback that Call Automation POSTs to the
# `callback_url` passed to `answer_call`/`create_call` is a *different*,
# fixed wire shape (a JSON array of `CloudEvent`s); both share this module so
# both apps parse each consistently.
ACS_INCOMING_CALL_EVENT = "Microsoft.Communication.IncomingCall"


def create_call_automation_client(
    endpoint: str, credential: AsyncTokenCredential | None = None
) -> CallAutomationClient:
    """Build a keyless, **async** `CallAutomationClient` (managed identity in
    Azure, `az login`/VS Code sign-in for local dev -- see
    `DefaultAzureCredential`) so answering/placing calls and starting
    recording never block the aiohttp event loop.
    """
    return CallAutomationClient(endpoint, credential or DefaultAzureCredential())


def build_media_streaming_options(websocket_url: str) -> MediaStreamingOptions:
    """Bidirectional media streaming: caller audio comes in, model audio goes
    out, over the same websocket -- no separate "play audio" REST calls
    needed.
    """
    return MediaStreamingOptions(
        transport_url=websocket_url,
        transport_type=StreamingTransportType.WEBSOCKET,
        content_type=MediaStreamingContentType.AUDIO,
        audio_channel_type=MediaStreamingAudioChannelType.MIXED,
        start_media_streaming=True,
        enable_bidirectional=True,
        audio_format=AudioFormat.PCM24_K_MONO,
    )


def build_transcription_options(websocket_url: str, locale: str = "en-US") -> TranscriptionOptions:
    """ACS's own real-time speech-to-text, independent of the model's audio
    pipeline -- used purely for a compliance/logging transcript
    (tasks.md's optional "generate a transcript" requirement), not to drive
    the conversation.
    """
    return TranscriptionOptions(
        transport_url=websocket_url,
        transport_type=StreamingTransportType.WEBSOCKET,
        locale=locale,
        start_transcription=True,
        enable_intermediate_results=False,
    )


def start_call_recording(
    client: CallAutomationClient,
    call_properties: CallConnectionProperties,
    recordings_container_url: str,
) -> RecordingProperties:
    """Start Bring-Your-Own-Storage recording for a just-answered call.

    Requires the app's managed identity to hold Storage Blob Data
    Contributor on the storage account (granted by `infra/core/storage/storage.bicep`).
    See https://learn.microsoft.com/azure/communication-services/concepts/voice-video-calling/call-recording

    This returns the (awaitable) coroutine from the async SDK client --
    callers `await` it.
    """
    return client.start_recording(
        server_call_id=call_properties.server_call_id,
        recording_content_type=RecordingContent.AUDIO,
        recording_channel_type=RecordingChannel.MIXED,
        recording_format_type=RecordingFormat.WAV,
        recording_storage=AzureBlobContainerRecordingStorage(recordings_container_url),
    )


def is_subscription_validation_event(event: EventGridEvent) -> bool:
    """True for the one-time Event Grid handshake sent when
    `scripts/register_call_events.py` creates the IncomingCall subscription.
    """
    return event.event_type == SystemEventNames.EventGridSubscriptionValidationEventName


def subscription_validation_response(event: EventGridEvent) -> dict:
    """Echo back the validation code so Event Grid activates the subscription."""
    return {"validationResponse": event.data["validationCode"]}


def is_incoming_call_event(event: EventGridEvent) -> bool:
    """True for the Event Grid notification ACS sends for every inbound call."""
    return event.event_type == ACS_INCOMING_CALL_EVENT


def incoming_call_context(event: EventGridEvent) -> str:
    """The opaque context string `answer_call` needs, taken from the
    IncomingCall event payload.
    """
    return event.data["incomingCallContext"]


def parse_eventgrid_events(payload: list[dict]) -> list[EventGridEvent]:
    """Parse the JSON array body Event Grid POSTs to the webhook route."""
    return [EventGridEvent.from_dict(item) for item in payload]


def parse_call_automation_events(payload: list[dict]) -> list[CloudEvent]:
    """Parse the JSON array body Call Automation POSTs to `callback_url`
    (CallConnected, CallDisconnected, RecordingStateChanged, ...).
    """
    return [CloudEvent.from_dict(item) for item in payload]
