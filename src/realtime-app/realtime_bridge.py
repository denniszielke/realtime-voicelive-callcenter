"""ACS <-> GA OpenAI Realtime API bridge.

One instance of `RealtimeCallSession` is created per answered phone call. It
owns both ends of the audio path:

- the ACS bidirectional media-streaming websocket (`aiohttp.web.WebSocketResponse`,
  driven by `main.py`'s `/ws/media` handler), and
- the GA Realtime API websocket connection, opened directly via the `openai`
  SDK's `AsyncOpenAI(...).realtime.connect(model=...)` -- **not**
  `client.beta.realtime` (that surface is pre-GA and removed from this
  accelerator per tasks.md).

Audio never touches disk or gets resampled: ACS streams PCM16 at 24kHz
(`AudioFormat.PCM24_K_MONO`, configured in `shared/acs_call_control.py`) and
the Realtime API's `audio/pcm` format is fixed at 24kHz too, so bytes are
forwarded as-is, just base64-encoded/decoded at the boundary.

Turn-taking is entirely server-side VAD (`session.audio.input.turn_detection`,
type `server_vad`) -- tasks.md: "do not build custom silent-detection but
instead use server-side vad". Barge-in (the caller talking over the
assistant) is handled by combining `interrupt_response: true` (the API
truncates its own in-flight response) with sending ACS a `StopAudio` message
the moment `input_audio_buffer.speech_started` fires, so queued playback
stops immediately instead of trailing off.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import sys
from pathlib import Path

from aiohttp import WSMsgType
from aiohttp.web import WebSocketResponse
from openai import AsyncOpenAI

_SRC_ROOT = Path(__file__).resolve().parents[1]
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from shared.acs_media_stream import (  # noqa: E402
    AudioData,
    AudioMetadata,
    StopAudio,
    build_outbound_audio_message,
    build_stop_audio_message,
    parse_media_streaming_message,
)

from prompts import SYSTEM_PROMPT  # noqa: E402
from tools import REALTIME_TOOLS, dispatch_tool_call  # noqa: E402

logger = logging.getLogger(__name__)

# The GA Realtime API's only supported PCM sample rate, on both legs.
_PCM_SAMPLE_RATE = 24000

_GREETING_INSTRUCTIONS = (
    "Greet the caller warmly, introduce yourself as Robin from CyclePro "
    "Support, and ask how you can help with their bike repair today."
)


def _build_realtime_client(endpoint: str, api_key_or_token: str) -> AsyncOpenAI:
    """Build the GA realtime-capable client for an Azure AI Foundry resource.

    Per Microsoft Learn's GA quickstart, this is the **plain** `AsyncOpenAI`
    client (not `AsyncAzureOpenAI`) pointed at the Foundry resource's unified
    `/openai/v1` endpoint via `websocket_base_url`, with the bearer token (or
    static API key) passed as `api_key` -- the OpenAI client's standard
    `Authorization: Bearer <api_key>` header is exactly what Entra ID token
    auth needs here.
    """
    websocket_base_url = endpoint.rstrip("/").replace("https://", "wss://") + "/openai/v1"
    return AsyncOpenAI(websocket_base_url=websocket_base_url, api_key=api_key_or_token)


class RealtimeCallSession:
    """Bridges one ACS phone call to one GA Realtime API connection."""

    def __init__(
        self,
        *,
        acs_ws: WebSocketResponse,
        realtime_endpoint: str,
        realtime_deployment: str,
        api_key_or_token: str,
        call_connection_id: str,
    ) -> None:
        self._acs_ws = acs_ws
        self._realtime_deployment = realtime_deployment
        self._call_connection_id = call_connection_id
        self._client = _build_realtime_client(realtime_endpoint, api_key_or_token)

    async def run(self) -> None:
        """Drive the call until either side hangs up. Both directions run
        concurrently in a single `asyncio.TaskGroup` (Python 3.13 native
        structured concurrency) so an unhandled error on either pump tears
        down the whole session instead of leaking a stuck task.
        """
        try:
            async with self._client.realtime.connect(model=self._realtime_deployment) as connection:
                await self._configure_session(connection)
                await connection.response.create(response={"instructions": _GREETING_INSTRUCTIONS})

                async with asyncio.TaskGroup() as tg:
                    tg.create_task(self._pump_acs_to_model(connection), name="acs-to-model")
                    tg.create_task(self._pump_model_to_acs(connection), name="model-to-acs")
        except* Exception as eg:  # noqa: F841 -- TaskGroup wraps exceptions in an ExceptionGroup
            for exc in eg.exceptions:
                logger.exception(
                    "Realtime bridge error on call %s", self._call_connection_id, exc_info=exc
                )
        finally:
            await self._client.close()
            logger.info("Realtime bridge closed for call %s", self._call_connection_id)

    async def _configure_session(self, connection) -> None:
        await connection.session.update(
            session={
                "type": "realtime",
                "instructions": SYSTEM_PROMPT,
                "output_modalities": ["audio"],
                "tools": REALTIME_TOOLS,
                "audio": {
                    "input": {
                        "format": {"type": "audio/pcm", "rate": _PCM_SAMPLE_RATE},
                        "turn_detection": {
                            "type": "server_vad",
                            "threshold": 0.5,
                            "prefix_padding_ms": 300,
                            "silence_duration_ms": 500,
                            "create_response": True,
                            "interrupt_response": True,
                        },
                        "transcription": {"model": "whisper-1"},
                    },
                    "output": {
                        "voice": "alloy",
                        "format": {"type": "audio/pcm", "rate": _PCM_SAMPLE_RATE},
                    },
                },
            }
        )

    async def _pump_acs_to_model(self, connection) -> None:
        """Forward caller audio from the ACS websocket into the model's
        input audio buffer. Server VAD takes it from there -- no manual
        `.commit()` needed.
        """
        async for message in self._acs_ws:
            if message.type != WSMsgType.TEXT:
                continue

            event = parse_media_streaming_message(message.data)
            if isinstance(event, AudioData):
                if event.silent:
                    continue
                await connection.input_audio_buffer.append(audio=base64.b64encode(event.data).decode("ascii"))
            elif isinstance(event, AudioMetadata):
                logger.info(
                    "ACS media stream started for call %s: %s Hz, %s channel(s)",
                    self._call_connection_id,
                    event.sample_rate,
                    event.channels,
                )
            elif isinstance(event, StopAudio):
                logger.info("ACS stopped media streaming for call %s", self._call_connection_id)
                return

    async def _pump_model_to_acs(self, connection) -> None:
        """Forward model audio + drive tool calls until the model connection
        closes (call ended) or ACS's socket closes.
        """
        async for event in connection:
            match event.type:
                case "response.output_audio.delta":
                    audio_chunk = base64.b64decode(event.delta)
                    await self._acs_ws.send_str(build_outbound_audio_message(audio_chunk))

                case "input_audio_buffer.speech_started":
                    # Barge-in: stop whatever queued assistant audio ACS still
                    # has buffered so the caller doesn't hear a stale reply
                    # trailing over their own speech. `interrupt_response` in
                    # the session config already told the API to truncate its
                    # own in-flight response server-side.
                    await self._acs_ws.send_str(build_stop_audio_message())

                case "response.function_call_arguments.done":
                    logger.info(
                        "Tool call on call %s: %s(%s)",
                        self._call_connection_id,
                        event.name,
                        event.arguments,
                    )
                    output = await dispatch_tool_call(event.name, event.arguments)
                    await connection.conversation.item.create(
                        item={
                            "type": "function_call_output",
                            "call_id": event.call_id,
                            "output": output,
                        }
                    )
                    await connection.response.create()

                case "conversation.item.input_audio_transcription.completed":
                    logger.info("Caller (call %s) said: %s", self._call_connection_id, event.transcript)

                case "error":
                    logger.error(
                        "Realtime API error on call %s: %s", self._call_connection_id, event.error.message
                    )

                case _:
                    pass
