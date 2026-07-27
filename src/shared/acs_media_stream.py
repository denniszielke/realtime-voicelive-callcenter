"""Typed helpers for the raw Azure Communication Services websocket streaming
payloads: bidirectional media streaming (audio in/out) and real-time
transcription.

Why this file exists: `azure-communication-callautomation` models the
control-plane (answer/start/stop, `MediaStreamingOptions`,
`TranscriptionOptions`, webhook events) but intentionally ships no parser for
the *data-plane* websocket JSON that ACS streams to the app while a call is
connected. That wire format is documented, not SDK-typed:

- Media streaming: https://learn.microsoft.com/azure/communication-services/how-tos/call-automation/audio-streaming-quickstart
- Real-time transcription: https://learn.microsoft.com/azure/communication-services/how-tos/call-automation/real-time-transcription-tutorial

This is the *only* hand-written protocol code in the repo. Everything else
(the OpenAI GA Realtime API, the VoiceLive API, the Invocations API) is
handled by its respective first-party SDK -- see src/realtime-app,
src/voicelive-app, and src/agents/bike-support.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from typing import Literal, Union

# --------------------------------------------------------------------------
# Bidirectional media streaming (the call audio itself)
# --------------------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class AudioMetadata:
    """First message ACS sends once the media-streaming websocket connects."""

    subscription_id: str
    encoding: str
    sample_rate: int
    channels: int
    length: int


@dataclass(slots=True, frozen=True)
class AudioData:
    """One chunk of caller audio (already base64-decoded to raw PCM bytes)."""

    data: bytes
    timestamp: str | None = None
    participant_raw_id: str | None = None
    silent: bool = False


@dataclass(slots=True, frozen=True)
class StopAudio:
    """ACS is done streaming (call ended or media streaming stopped)."""


MediaStreamingEvent = Union[AudioMetadata, AudioData, StopAudio]


def parse_media_streaming_message(raw: str | bytes) -> MediaStreamingEvent | None:
    """Parse one inbound media-streaming websocket frame from ACS.

    Returns ``None`` for message kinds this accelerator doesn't act on (e.g.
    ``DtmfData``) rather than raising, so the caller can simply ``continue``.
    """
    payload = json.loads(raw)
    kind = payload.get("kind")

    if kind == "AudioMetadata":
        meta = payload.get("audioMetadata", {})
        return AudioMetadata(
            subscription_id=meta.get("subscriptionId", ""),
            encoding=meta.get("encoding", "PCM"),
            sample_rate=meta.get("sampleRate", 24000),
            channels=meta.get("channels", 1),
            length=meta.get("length", 0),
        )

    if kind == "AudioData":
        data = payload.get("audioData", {})
        raw_data = data.get("data")
        return AudioData(
            data=base64.b64decode(raw_data) if raw_data else b"",
            timestamp=data.get("timestamp"),
            participant_raw_id=data.get("participantRawID"),
            silent=bool(data.get("silent", False)),
        )

    if kind == "StopAudio":
        return StopAudio()

    return None


def build_outbound_audio_message(pcm_audio: bytes) -> str:
    """Wrap raw PCM16 bytes (24kHz mono, matching ``AudioFormat.PCM24_K_MONO``)
    for sending back to ACS over the media-streaming websocket so the caller
    hears the model's response.
    """
    return json.dumps(
        {
            "kind": "AudioData",
            "audioData": {"data": base64.b64encode(pcm_audio).decode("ascii")},
        }
    )


def build_stop_audio_message() -> str:
    """Tell ACS to immediately stop playing queued audio (barge-in support:
    send this the moment server-side VAD reports the caller started talking
    over the assistant).
    """
    return json.dumps({"kind": "StopAudio", "stopAudio": {}})


# --------------------------------------------------------------------------
# Real-time transcription (optional, ACS_ENABLE_TRANSCRIPTION=true)
# --------------------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class TranscriptionMetadata:
    """First message ACS sends once the transcription websocket connects."""

    subscription_id: str
    locale: str
    call_connection_id: str
    correlation_id: str


@dataclass(slots=True, frozen=True)
class TranscriptionData:
    """One finalized or interim transcription segment."""

    text: str
    format: Literal["display", "lexical"]
    confidence: float
    participant_raw_id: str | None
    result_status: Literal["Intermediate", "Final"]


TranscriptionEvent = Union[TranscriptionMetadata, TranscriptionData]


def parse_transcription_message(raw: str | bytes) -> TranscriptionEvent | None:
    """Parse one inbound frame from ACS's real-time transcription websocket."""
    payload = json.loads(raw)
    kind = payload.get("kind")

    if kind == "TranscriptionMetadata":
        meta = payload.get("transcriptionMetadata", {})
        return TranscriptionMetadata(
            subscription_id=meta.get("subscriptionId", ""),
            locale=meta.get("locale", ""),
            call_connection_id=meta.get("callConnectionId", ""),
            correlation_id=meta.get("correlationId", ""),
        )

    if kind == "TranscriptionData":
        data = payload.get("transcriptionData", {})
        return TranscriptionData(
            text=data.get("text", ""),
            format=data.get("format", "display"),
            confidence=float(data.get("confidence", 0.0)),
            participant_raw_id=data.get("participantRawID"),
            result_status=data.get("resultStatus", "Intermediate"),
        )

    return None
