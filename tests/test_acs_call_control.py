"""Unit tests for `shared.acs_call_control` -- Event Grid / Call Automation
event classification helpers and the media-streaming/transcription/recording
option builders."""

from __future__ import annotations

from azure.communication.callautomation import (
    AudioFormat,
    MediaStreamingAudioChannelType,
    MediaStreamingContentType,
    StreamingTransportType,
)
from azure.core.messaging import CloudEvent
from azure.eventgrid import EventGridEvent, SystemEventNames

from shared import acs_call_control as acc


def _incoming_call_event(incoming_call_context: str = "opaque-context-value") -> EventGridEvent:
    return EventGridEvent(
        subject="incoming-call",
        event_type=acc.ACS_INCOMING_CALL_EVENT,
        data={"incomingCallContext": incoming_call_context, "from": {}, "to": {}},
        data_version="1.0",
    )


def _validation_event() -> EventGridEvent:
    return EventGridEvent(
        subject="",
        event_type=SystemEventNames.EventGridSubscriptionValidationEventName,
        data={"validationCode": "abc123"},
        data_version="1.0",
    )


def test_is_incoming_call_event_true_for_incoming_call():
    assert acc.is_incoming_call_event(_incoming_call_event()) is True


def test_is_incoming_call_event_false_for_other_events():
    assert acc.is_incoming_call_event(_validation_event()) is False


def test_incoming_call_context_extracts_opaque_context():
    event = _incoming_call_event("ctx-42")
    assert acc.incoming_call_context(event) == "ctx-42"


def test_is_subscription_validation_event():
    assert acc.is_subscription_validation_event(_validation_event()) is True
    assert acc.is_subscription_validation_event(_incoming_call_event()) is False


def test_subscription_validation_response_echoes_validation_code():
    response = acc.subscription_validation_response(_validation_event())
    assert response == {"validationResponse": "abc123"}


def test_parse_eventgrid_events_from_raw_payload():
    payload = [
        {
            "id": "evt-1",
            "subject": "incoming-call",
            "eventType": acc.ACS_INCOMING_CALL_EVENT,
            "eventTime": "2025-06-02T12:00:00Z",
            "data": {"incomingCallContext": "ctx-1"},
            "dataVersion": "1.0",
        }
    ]
    events = acc.parse_eventgrid_events(payload)
    assert len(events) == 1
    assert isinstance(events[0], EventGridEvent)
    assert acc.is_incoming_call_event(events[0])
    assert acc.incoming_call_context(events[0]) == "ctx-1"


def test_parse_call_automation_events_from_raw_payload():
    payload = [
        {
            "id": "evt-2",
            "source": "calling/callConnections/call-1",
            "type": "Microsoft.Communication.CallConnected",
            "specversion": "1.0",
            "data": {"callConnectionId": "call-1"},
        }
    ]
    events = acc.parse_call_automation_events(payload)
    assert len(events) == 1
    assert isinstance(events[0], CloudEvent)
    assert events[0].type == "Microsoft.Communication.CallConnected"


def test_build_media_streaming_options_uses_bidirectional_pcm24k():
    options = acc.build_media_streaming_options("wss://example.test/ws/media?callId=abc")
    assert options.transport_url == "wss://example.test/ws/media?callId=abc"
    assert options.transport_type == StreamingTransportType.WEBSOCKET
    assert options.content_type == MediaStreamingContentType.AUDIO
    assert options.audio_channel_type == MediaStreamingAudioChannelType.MIXED
    assert options.enable_bidirectional is True
    assert options.audio_format == AudioFormat.PCM24_K_MONO


def test_build_transcription_options_defaults_to_en_us():
    options = acc.build_transcription_options("wss://example.test/ws/transcription?callId=abc")
    assert options.transport_url == "wss://example.test/ws/transcription?callId=abc"
    assert options.locale == "en-US"
    assert options.start_transcription is True


def test_build_transcription_options_custom_locale():
    options = acc.build_transcription_options("wss://example.test/ws/transcription", locale="de-DE")
    assert options.locale == "de-DE"
