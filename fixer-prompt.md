You are a senior Python engineer specializing in real-time voice systems, Azure Communication Services (ACS) Call Automation, Azure OpenAI Realtime, asynchronous I/O, and production observability.

Your task is to comprehensively rework the main production project in this repository to improve the reliability of the ACS-to-Azure-OpenAI voice path. The main project is the only implementation in scope: ignore any minimal, sample, proof-of-concept, experimental, or archived implementations, and do not create or update a separate minimal implementation. Removing dead, unused, or superseded code from the main project — including any separate speech-to-text (STT) and text-to-speech (TTS) code paths that duplicate the realtime model — is explicitly in scope and must not be treated as unrelated refactoring. Do not blindly implement every item below. First verify each claim against the main project's code, pinned dependency versions, and current official Microsoft/OpenAI documentation. Clearly distinguish confirmed defects, plausible risks, and findings that are not applicable to the main project.

## Reference implementation

Use the Azure Realtime Call Center Solution Accelerator as an external architectural and implementation reference:

https://github.com/denniszielke/realtime-voicelive-callcenter/tree/main/src/realtime-app

https://github.com/denniszielke/realtime-voicelive-callcenter/tree/main/src/shared

Compare the main project with the accelerator's ACS callback and media-streaming flow, per-call realtime session handling, interruption/barge-in behavior, application structure, Azure Container Apps hosting, Bicep infrastructure, and `azd` deployment model. Reuse sound patterns where they address a verified problem, but do not copy the accelerator wholesale, replace the main project with it, or treat it as automatically correct. It is a sample rather than the production target and may use older APIs or dependencies. Validate every adopted pattern against the main project's requirements, current stable SDKs, and current official documentation. Record which patterns were adopted, adapted, or rejected and why.

## Production context

The system uses ACS Call Automation with bidirectional media streaming, a PSTN number, and an Azure OpenAI realtime model. Reported production symptoms include:

- sporadic missing audio on ACS egress;
- unexpected call termination;
- swallowed dialogue turns or model responses;
- non-deterministic latency;
- hallucinated content;
- incorrect participant/user association;
- `PlayCompleted` events even though the caller heard no audio;
- quality degradation under concurrent calls and during calls longer than four minutes.

Rework the production code path itself rather than building a parallel replacement or reducing the task to a demonstration. Preserve the main project's required features and external behavior unless a change is necessary to correct a verified defect.

## Confirmed directives (decided target state)

The items below have been confirmed against production behavior and are the intended target state, not open questions. Still verify each against the actual code and the current official Microsoft/OpenAI documentation for the versions you pin — but if your evidence contradicts one, stop and flag it explicitly rather than silently skipping it.

- **Delete dead and unused code.** Audit the entire call/media path and remove unreachable branches, abandoned experiments, and anything no longer wired into the live flow.
- **Remove separate STT/TTS services.** The realtime audio model owns the speech path in both directions, so any standalone speech-to-text (e.g. a separate `whisper-1` transcription service) or standalone text-to-speech call that duplicates or replaces it must be removed once you confirm nothing required depends on it. Note the exception: the Realtime API's built-in `input_audio_transcription` side-channel (which may name a whisper model but only emits a text transcript for logging/compliance and does **not** drive audio) is not a separate STT service — keep it if a transcript is required, otherwise disable it.
- **Adopt the GA Realtime SDK.** Stop using `client.beta.realtime`; move to the stable GA realtime client. Remove the deprecated `2024-10-01-preview` API version and pin a current stable API/model version for `gpt-realtime`.
- **Delete app-driven model interruption.** Do not hand-roll interruption against the Realtime API (manual response-cancel or `input_audio_buffer.clear`/stop sequencing) — it races with egress and drops buffered audio. Let **server-side VAD turn detection** (`interrupt_response`) truncate the model's in-flight response on barge-in instead. The exception: flushing ACS's *own* egress buffer by sending the documented ACS `StopAudio` control message on the media-streaming websocket when VAD reports `speech_started` is the correct ACS barge-in mechanism and is expected — it is not the anti-pattern.
- **Disable silence ("silent") detection.** This gpt-realtime feature pauses/stops the stream when it thinks the caller is silent, starving an app that assumes a continuous stream — disable it. It is distinct from server-side VAD turn detection, which stays **enabled** to drive barge-in. Confirm the exact field names for your pinned API version before toggling either.
- **No hand-rolled audio or protocol code.** Do not hand-build JSON or manually frame/encode audio for ACS media or the Realtime API. Use the ACS Call Automation SDK for the media session and the Realtime SDK for model audio and events, with their typed models — in `telephony_bridge.py` and everywhere else on the path.
- **Fix the sample-rate mismatch.** gpt-realtime uses 24 kHz mono PCM; ACS defaults to 16 kHz mono. Set ACS `Pcm24KMono` explicitly so both ends are 24 kHz, 16-bit, little-endian mono with no resampling (ACS 20 ms frames = 960 bytes at 24 kHz vs 640 bytes at 16 kHz). Keep 16 kHz only if a verified dependency requires it, and then add one tested streaming resampler at the boundary. Wrong chunk sizes cause dropouts — validate frame sizes.
- **Let the SDK own the WebSocket lifecycle.** Remove manual "websocket closed" checks, deadman switches, and keep-alive/sleep loops. Rely on the ACS SDK's managed media session, and document its reconnect semantics against current docs rather than assuming automatic reconnect.
- **Remove threads and blocking sleeps from the real-time path.** Replace multi-threaded coordination and `time.sleep`/thread sleeps with asyncio tasks, bounded queues, cancellation, and timeouts.
- **Move observability into the OpenTelemetry SDK.** Emit correlation-id / trace-id / span-id via OTEL from dedicated telemetry code, not from inside the protocol handlers.
- **Modernize runtime and hosting as a separate, reviewable change.** Move from Python 3.11 to ≥3.13, and from App Service (with its manual >4-minute keep-alive workaround) to Azure Container Apps. Keep this infra/runtime migration out of the first minimum code fix.

## Suspected implementation risks to investigate

Start with `telephony_bridge.py` and follow the actual call/session lifecycle from ACS callback through media streaming, model connection, audio response, shutdown, and cleanup.

1. The implementation may use raw WebSockets and hand-built JSON for ACS media and/or Azure OpenAI Realtime instead of supported SDK abstractions.
2. It may use deprecated APIs such as `client.beta.realtime` or API version `2024-10-01-preview`.
3. App-driven interruption against the Realtime API (manual response-cancel or `input_audio_buffer.clear`/stop sequencing) may race with egress playback and drop buffered audio. Remove it and let server-side VAD turn detection (`interrupt_response`) truncate the model response instead. Sending ACS its documented `StopAudio` control message on `speech_started` to flush ACS's own egress buffer is the correct barge-in mechanism, not the anti-pattern.
4. Silence ("silent") detection and server-side VAD are two different features. Silence detection can pause or truncate a stream the application assumes is continuous and should be disabled; server-side VAD turn detection should stay enabled to drive barge-in. Verify the exact field names for the API version you pin before changing either.
5. The model and ACS media formats may not match. For a direct ACS-to-Azure-OpenAI Realtime PCM bridge, prefer explicit PCM 24 kHz, 16-bit, little-endian mono end to end: Azure OpenAI Realtime expects 24 kHz PCM, ACS supports `Pcm24KMono`, and the referenced accelerator explicitly uses `AudioFormat.PCM24_K_MONO` and forwards audio without resampling. Do not use ACS's 16 kHz default merely because it is the default. Use 16 kHz only if a verified production dependency requires it, and then implement and test explicit streaming resampling at the boundary. Confirm both sides, byte order, frame duration, and chunk size. ACS sends 20 ms frames: 960 bytes at 24 kHz versus 640 bytes at 16 kHz.
6. A *separate* `whisper-1` STT service or a standalone text-to-speech API may still duplicate the realtime model, which owns the speech path in both directions. Confirm nothing required depends on them, then remove those separate code paths entirely, along with any other dead or unused code the audit uncovers. The Realtime API's built-in `input_audio_transcription` side-channel (transcript for logging only) is distinct and may stay if a transcript is required.
7. Realtime and ACS events may be parsed and emitted manually without schema validation or typed SDK models.
8. WebSocket liveness, reconnect, and cleanup may rely on custom closed checks, deadman switches, sleeps, or keep-alive loops.
9. Threads may call `sleep()` or block the asyncio event loop, creating backpressure and dropped/late audio frames.
10. Mutable state, conversation history, participant IDs, queues, or clients may be shared across calls, causing cross-call contamination.
11. The application may run on Python 3.11 and Azure App Service with workarounds for sessions longer than four minutes. Assess migration to Python 3.13 and Azure Container Apps, but keep infrastructure migration separate from the minimum code fix.
12. Logging may not carry one stable call correlation identifier through ACS events, WebSocket headers, model events, queues, and application spans.

## Required working method

### Phase 1: establish evidence

Before editing code:

- Read the repository instructions, dependency manifests, deployment configuration, tests, and the complete call/media lifecycle.
- Identify the exact Python, ACS SDK, OpenAI SDK, API, and model versions currently used.
- Map all mutable state by scope: process, worker, call, participant, and model session.
- Determine whether the application streams model audio directly to ACS, uses ACS `Play`, uses a separate TTS service, or mixes these paths.
- Trace `participantRawID` or its current equivalent and prove that inbound audio and conversation state are isolated per call and participant.
- Inspect cancellation, timeout, barge-in, reconnect, error, and cleanup paths.
- Verify ACS input/output audio configuration and model input/output audio configuration end to end. Do not rely on defaults.
- Check whether `Play`, `StopMediaStreaming`, stop-audio, and barge-in operations can overlap.
- Check for blocking calls, `time.sleep`, thread sleeps, unbounded queues, missing backpressure, and synchronous work on the event loop.
- Run the existing focused tests and record the baseline.

Create a dedicated `REWORK.md` file in the main project's repository root before changing any production code, tests, dependencies, runtime configuration, or infrastructure. Use it as the reviewable implementation plan and include:

- an executive summary and explicit in-scope/out-of-scope boundaries;
- a concise findings table with severity, evidence (`file:line`), production symptom explained, proposed fix, and a test that would falsify the diagnosis;
- the current and target architecture and call/session lifecycle;
- accelerator patterns that will be adopted, adapted, or rejected, with reasons;
- ordered implementation phases, affected files, dependencies, migration steps, risks, rollback strategy, and validation commands;
- decisions still requiring user input and any assumptions that could not be verified.

After writing `REWORK.md`, present a concise summary to the user and explicitly ask for approval to implement the plan. Stop at that approval gate. Do not modify production code, tests, dependencies, deployment files, or runtime configuration until the user has explicitly approved `REWORK.md`. Reading files and running non-mutating baseline checks are allowed before approval. After approval, implement the smallest coherent set of high-confidence fixes in the documented phases and keep `REWORK.md` updated when evidence changes the plan.

### Phase 2: implement the reliability fixes

Apply these principles where supported by the evidence:

- Give every call its own explicit session object containing ACS connection identifiers, participant identity, realtime client/session, audio queues, cancellation state, and telemetry context. No mutable call state may be global or shared between calls.
- Prefer the current stable ACS Call Automation and Azure OpenAI/OpenAI SDK APIs where they cover the required behavior. Raw WebSockets may remain only where the supported SDK requires an application-hosted media WebSocket or lacks equivalent functionality. Do not add LangChain or Microsoft Agent Framework merely as a wrapper; add a framework only if it removes concrete lifecycle or protocol code and is compatible with realtime audio.
- Remove deprecated beta/preview API usage and pin compatible stable package/API/model versions. Document any unavoidable preview dependency.
- Configure the same PCM sample rate, mono channel count, sample width, byte order, and frame duration explicitly on both ends. For the direct ACS-to-Azure-OpenAI Realtime path, use ACS `Pcm24KMono` and 24 kHz, 16-bit, little-endian mono PCM unless repository evidence proves that another production dependency requires 16 kHz. Prefer the accelerator's no-resampling pattern; otherwise implement one well-tested streaming resampler with bounded buffering at a clearly owned boundary.
- Validate audio frame sizes at the boundary. Log and count malformed, late, dropped, silent, and resampled frames without logging audio payloads or personal data.
- Replace blocking sleeps and ad hoc thread coordination with asyncio-native tasks, queues, cancellation, and timeouts. Bound queues and define an explicit overload/backpressure policy suitable for real-time audio.
- Model the call lifecycle explicitly, including connecting, active, caller-speaking, assistant-speaking, interrupting, closing, and closed states, or provide an equally deterministic mechanism. Make stop/barge-in operations idempotent and prevent stale events from affecting a newer response.
- Handle and observe at least `session.created`, session errors, audio delta events, response completion, ACS media start/stop, WebSocket close/error, `PlayCompleted`, and `PlayFailed` or their current equivalents.
- Treat `PlayCompleted` as an ACS-side completion signal, not proof that PSTN audio reached the caller. Capture the ACS correlation ID, call connection ID, relevant operation context, timestamps, and `X-Ms-Skype-Chain-Id` when available.
- Propagate call ID/correlation ID through structured logs and OpenTelemetry traces. Use spans and metrics for ACS ingress, app queueing, model first-audio latency, model completion, ACS egress, dropped frames, reconnects, and end-to-end turn latency. Keep monitoring concerns in dedicated telemetry code rather than protocol handlers.
- Handle shutdown and reconnect according to documented SDK/service semantics. Do not claim that an SDK reconnects automatically unless current documentation or its implementation proves it. Reconnect must never reuse another call's conversation or participant state.
- Remove separate Whisper or TTS calls only after proving they duplicate realtime model capabilities and no required fallback depends on them.
- Update the supported runtime to Python 3.13 only after verifying every dependency and deployment base image. Update CI, containers, type checking, and documentation together.
- Prepare an Azure Container Apps migration only as a separate, reviewable infrastructure change. Do not mix it into the first reliability patch unless the existing host is proven to cause the defect. Avoid manual keep-alive loops as a hosting strategy.

### Phase 3: verification

Add or update focused automated tests for:

- exact 16 kHz and 24 kHz PCM frame sizing and format negotiation;
- malformed and partial audio frames;
- two or more simultaneous calls with no state, participant, audio, or history leakage;
- participant filtering and stable mapping;
- caller barge-in during assistant audio;
- stop/play/media-streaming race conditions and stale completion events;
- model session errors, ACS/WebSocket disconnects, cancellation, reconnect, and cleanup;
- bounded queue behavior under slow model and slow ACS consumers;
- a call lasting more than four minutes without synthetic keep-alive hacks;
- telemetry propagation without audio payloads, secrets, or PII.

Where repository tooling permits, add deterministic integration coverage within the main project's existing test architecture using recorded/synthetic PCM and mocked ACS/realtime transports. Do not create a separate application, sample, or minimal implementation for testing.

Run the narrowest relevant tests after each change, then run the repository's full test, lint, type-check, and build commands. Report commands and outcomes. Do not weaken tests, hide exceptions, add arbitrary retries, or increase timeouts to make failures disappear.

## Acceptance criteria

- Each call and participant has isolated state and an independently cancellable lifecycle.
- Audio settings are explicit and compatible end to end; frame sizes are validated and tested.
- No blocking sleep or avoidable synchronous work exists in the real-time path.
- Deprecated API/model usage is removed or explicitly documented with a justified migration blocker.
- Stop, barge-in, disconnect, and cleanup paths are deterministic and idempotent.
- Raw protocol handling is reduced where supported stable SDK APIs provide equivalent behavior.
- Structured OpenTelemetry data can separate ACS latency, application queueing, model latency, and ACS egress behavior for one call.
- Failures retain the identifiers needed for Microsoft escalation without exposing audio, secrets, or PII.
- Concurrent-call, long-call, and failure-path tests pass.
- Deployment/runtime changes are documented and separated when they are not required for the immediate fix.

## Deliverables

1. Before implementation: a dedicated `REWORK.md` in the main project root containing the evidence-based diagnosis, architecture decisions, phased implementation plan, risks, rollback strategy, and validation plan.
2. An explicit approval request after `REWORK.md` is complete; no implementation changes before the user approves it.
3. After approval: focused code and configuration changes with no unrelated refactoring, including removal of the dead/unused and separate STT/TTS code identified in `REWORK.md`.
4. Automated unit and integration tests for the reworked main project.
5. Updated dependency/runtime/deployment documentation.
6. A final report containing changed files, verified fixes, unresolved risks, test results, and the exact correlation data still needed to escalate suspected ACS/PSTN service issues.

Be conservative with claims. If evidence contradicts an investigation note, explain why and follow the code and current official documentation. Fix root causes, preserve working behavior, and keep each patch small enough to review and roll back independently.