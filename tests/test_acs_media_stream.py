"""Unit tests for `shared.acs_media_stream` -- the hand-rolled parser for
ACS's media-streaming and real-time-transcription websocket wire formats
(the one piece of this repo not covered by a first-party SDK type)."""

from __future__ import annotations

import base64
import json

from shared import acs_media_stream as ams


def test_parse_audio_metadata():
    raw = json.dumps(
        {
            "kind": "AudioMetadata",
            "audioMetadata": {
                "subscriptionId": "sub-123",
                "encoding": "PCM",
                "sampleRate": 24000,
                "channels": 1,
                "length": 640,
            },
        }
    )
    event = ams.parse_media_streaming_message(raw)
    assert isinstance(event, ams.AudioMetadata)
    assert event.subscription_id == "sub-123"
    assert event.sample_rate == 24000
    assert event.channels == 1


def test_parse_audio_data_decodes_base64_payload():
    pcm_bytes = b"\x01\x02\x03\x04"
    raw = json.dumps(
        {
            "kind": "AudioData",
            "audioData": {
                "data": base64.b64encode(pcm_bytes).decode("ascii"),
                "timestamp": "2025-06-02T12:00:00Z",
                "participantRawID": "participant-1",
                "silent": False,
            },
        }
    )
    event = ams.parse_media_streaming_message(raw)
    assert isinstance(event, ams.AudioData)
    assert event.data == pcm_bytes
    assert event.participant_raw_id == "participant-1"
    assert event.silent is False


def test_parse_audio_data_silent_frame_has_no_data():
    raw = json.dumps({"kind": "AudioData", "audioData": {"data": None, "silent": True}})
    event = ams.parse_media_streaming_message(raw)
    assert isinstance(event, ams.AudioData)
    assert event.data == b""
    assert event.silent is True


def test_parse_stop_audio():
    raw = json.dumps({"kind": "StopAudio", "stopAudio": {}})
    event = ams.parse_media_streaming_message(raw)
    assert isinstance(event, ams.StopAudio)


def test_parse_media_streaming_message_unknown_kind_returns_none():
    raw = json.dumps({"kind": "DtmfData", "dtmfData": {}})
    assert ams.parse_media_streaming_message(raw) is None


def test_build_outbound_audio_message_roundtrips_pcm_bytes():
    pcm_bytes = b"\xAA\xBB\xCC\xDD"
    message = ams.build_outbound_audio_message(pcm_bytes)
    payload = json.loads(message)
    assert payload["kind"] == "AudioData"
    assert base64.b64decode(payload["audioData"]["data"]) == pcm_bytes


def test_build_stop_audio_message():
    message = json.loads(ams.build_stop_audio_message())
    assert message == {"kind": "StopAudio", "stopAudio": {}}


def test_parse_transcription_metadata():
    raw = json.dumps(
        {
            "kind": "TranscriptionMetadata",
            "transcriptionMetadata": {
                "subscriptionId": "sub-456",
                "locale": "en-US",
                "callConnectionId": "call-1",
                "correlationId": "corr-1",
            },
        }
    )
    event = ams.parse_transcription_message(raw)
    assert isinstance(event, ams.TranscriptionMetadata)
    assert event.locale == "en-US"
    assert event.call_connection_id == "call-1"


def test_parse_transcription_data():
    raw = json.dumps(
        {
            "kind": "TranscriptionData",
            "transcriptionData": {
                "text": "My bike has a flat tire",
                "format": "display",
                "confidence": 0.93,
                "participantRawID": "participant-1",
                "resultStatus": "Final",
            },
        }
    )
    event = ams.parse_transcription_message(raw)
    assert isinstance(event, ams.TranscriptionData)
    assert event.text == "My bike has a flat tire"
    assert event.confidence == 0.93
    assert event.result_status == "Final"


def test_parse_transcription_message_unknown_kind_returns_none():
    raw = json.dumps({"kind": "SomethingElse"})
    assert ams.parse_transcription_message(raw) is None
