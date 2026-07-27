"""ACS <-> Azure VoiceLive bridge, bound to the Foundry-hosted `bike-support` agent.

One instance of `VoiceLiveCallSession` is created per answered phone call. It
owns both ends of the audio path:

- the ACS bidirectional media-streaming websocket (`aiohttp.web.WebSocketResponse`,
  driven by `main.py`'s `/ws/media` handler), and
- an Azure VoiceLive connection opened with `azure.ai.voicelive.aio.connect(
  agent_name=..., project_name=...)`.

Unlike `src/realtime-app`, this bridge does **not** implement tool-calling
itself. Binding `connect()` to `agent_name`/`project_name` hands the whole
conversation -- reasoning *and* tool execution -- to the Foundry-hosted
`bike-support` agent (see `src/agents/bike-support`), which VoiceLive talks to
over the Invocations protocol internally. This bridge is therefore just an
audio pump plus barge-in handling; it never needs to see or dispatch a single
tool call.

Audio never touches disk or gets resampled: ACS streams PCM16 at 24kHz
(`AudioFormat.PCM24_K_MONO`, configured in `shared/acs_call_control.py`) and
VoiceLive's default `pcm16` format (`InputAudioFormat.PCM16`/
`OutputAudioFormat.PCM16`, no suffix) is also 24kHz, so bytes are forwarded
as-is, just base64-encoded/decoded at the boundary.

Turn-taking is entirely server-side VAD (`session.turn_detection`, type
`server_vad`) -- tasks.md: "do not build custom silent-detection but instead
use server-side vad". Barge-in is handled the same way as realtime-app:
`interrupt_response: true` lets VoiceLive truncate its own in-flight
response, and this bridge sends ACS a `StopAudio` message the moment
`input_audio_buffer.speech_started` fires so queued playback stops instantly.

Note VoiceLive's event *names* differ from the GA OpenAI Realtime API's even
though the concepts line up (`response.audio.delta` vs
`response.output_audio.delta`, `response.audio_transcript.delta` vs
`response.output_audio_transcript.delta`) -- this file intentionally does not
share event-handling code with `realtime_bridge.py` because the two wire
protocols are not interchangeable.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import sys
from pathlib import Path

from aiohttp import WSMsgType
from aiohttp.web import WebSocketResponse
from azure.ai.voicelive.aio import connect as voicelive_connect
from azure.core.credentials import AzureKeyCredential
from azure.core.credentials_async import AsyncTokenCredential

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

logger = logging.getLogger(__name__)

# VoiceLive's default `pcm16` audio format is fixed at 24kHz -- matches ACS's
# PCM24_K_MONO on both legs, so no resampling is ever needed.
_PCM_SAMPLE_RATE = 24000

_GREETING_INSTRUCTIONS = (
    "Greet the caller warmly, introduce yourself as Robin from CyclePro "
    "Support, and ask how you can help with their bike repair today."
)


class VoiceLiveCallSession:
    """Bridges one ACS phone call to one VoiceLive connection bound to the
    `bike-support` Foundry agent.
    """

    def __init__(
        self,
        *,
        acs_ws: WebSocketResponse,
        voicelive_endpoint: str,
        credential: AzureKeyCredential | AsyncTokenCredential,
        agent_name: str,
        project_name: str,
        call_connection_id: str,
    ) -> None:
        self._acs_ws = acs_ws
        self._voicelive_endpoint = voicelive_endpoint
        self._credential = credential
        self._agent_name = agent_name
        self._project_name = project_name
        self._call_connection_id = call_connection_id

    async def run(self) -> None:
        """Drive the call until either side hangs up. Both directions run
        concurrently in a single `asyncio.TaskGroup` (Python 3.13 native
        structured concurrency) so an unhandled error on either pump tears
        down the whole session instead of leaking a stuck task.
        """
        try:
            async with voicelive_connect(
                endpoint=self._voicelive_endpoint,
                credential=self._credential,
                agent_name=self._agent_name,
                project_name=self._project_name,
            ) as connection:
                await self._configure_session(connection)
                await connection.response.create(additional_instructions=_GREETING_INSTRUCTIONS)

                async with asyncio.TaskGroup() as tg:
                    tg.create_task(self._pump_acs_to_model(connection), name="acs-to-model")
                    tg.create_task(self._pump_model_to_acs(connection), name="model-to-acs")
        except* Exception as eg:  # noqa: F841 -- TaskGroup wraps exceptions in an ExceptionGroup
            for exc in eg.exceptions:
                logger.exception(
                    "VoiceLive bridge error on call %s", self._call_connection_id, exc_info=exc
                )
        finally:
            logger.info("VoiceLive bridge closed for call %s", self._call_connection_id)

    async def _configure_session(self, connection) -> None:
        """Configure transport-level session settings only. `instructions`
        and `tools` are deliberately omitted -- the bound `bike-support`
        agent supplies its own persona and tool set (per Microsoft Learn:
        "It may be omitted only when connecting through an Agent scenario, in
        which case the service will use the model associated with the
        Agent").
        """
        await connection.session.update(
            session={
                "modalities": ["audio", "text"],
                "input_audio_sampling_rate": _PCM_SAMPLE_RATE,
                "input_audio_format": "pcm16",
                "output_audio_format": "pcm16",
                "turn_detection": {
                    "type": "server_vad",
                    "threshold": 0.5,
                    "prefix_padding_ms": 300,
                    "silence_duration_ms": 500,
                    "create_response": True,
                    "interrupt_response": True,
                },
                "input_audio_noise_reduction": {"type": "azure_deep_noise_suppression"},
                "input_audio_echo_cancellation": {"type": "server_echo_cancellation"},
                "input_audio_transcription": {"model": "whisper-1"},
                "interim_response": {"type": "llm_interim_response", "triggers": ["latency", "tool"]},
            }
        )

    async def _pump_acs_to_model(self, connection) -> None:
        """Forward caller audio from the ACS websocket into VoiceLive's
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
        """Forward the agent's synthesized audio + log transcripts until the
        VoiceLive connection closes (call ended) or ACS's socket closes.
        """
        async for event in connection:
            match event.type:
                case "response.audio.delta":
                    audio_chunk = base64.b64decode(event.delta)
                    await self._acs_ws.send_str(build_outbound_audio_message(audio_chunk))

                case "input_audio_buffer.speech_started":
                    # Barge-in: stop whatever queued assistant audio ACS still
                    # has buffered. `interrupt_response` in the session config
                    # already told VoiceLive to truncate its own in-flight
                    # response server-side.
                    await self._acs_ws.send_str(build_stop_audio_message())

                case "conversation.item.input_audio_transcription.completed":
                    logger.info("Caller (call %s) said: %s", self._call_connection_id, event.transcript)

                case "response.audio_transcript.delta":
                    pass  # assistant's own speech transcript; not logged per-delta to avoid noise

                case "error":
                    logger.error(
                        "VoiceLive error on call %s: %s", self._call_connection_id, event.error.message
                    )

                case _:
                    pass
