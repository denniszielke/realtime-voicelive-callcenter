Your task is to modernize and refactor the existing codebase, infrastructure, deployment instructions and documentation.

ThIS REPO IS AN ACCELERATOR ON HOW TO BUILD REALTIME AND VOICELIVE CALL CENTER scenario.

The scenario should be about bike support with a single agent. All required data can be static. The use cases are about checking bike repair status jobs and submitting new bike repair status jobs for registered bikes: https://github.com/denniszielke/voice-product-support 

1. Repo structure and setup according to repo-setup.md

2. REmove all services and code that are no longer needed. Core infrastructure is about ACS, ACA, Foundry, EventGrid, ACR, Azure Monitor, Application Insights. AI Search is no longer needed. REplace OpenaI with Foundry. 

3. Update and make sure the infrastructure is set up and can be deployed with azd and all ai resources, using scripts and automations.

4. The whole app should run locally with devtunnel and in an azure container app. https://github.com/Azure-Samples/communication-services-python-quickstarts/blob/main/callautomation-openai-sample/readme.md.  The scripts should support local test runs and remote deployments. The whole app should work without keys and use managed identity everywhere. The app should run on unauthenticated endpoints.

5. The core focus on the app should be about receiving calls via ACS and connect to them via realtime model from foundry. I also want the option to record the call:https://learn.microsoft.com/en-gb/azure/communication-services/concepts/voice-video-calling/call-recording and generate a transcript:  https://learn.microsoft.com/en-gb/azure/communication-services/how-tos/call-automation/real-time-transcription-tutorial. The realtime app should be using native realtime api and no longer the rtclient. Check this out: https://github.com/Azure-Samples/communication-services-python-quickstarts/pull/70/changes This is still using the beta sdk which is already GA and you should is thits one instead.

6. I want a secondary app that can received calls and conenct them to voicelive endpoitns on a foundry hosted agent. Here I want the voicelive app to connect to the voicelive stream and handle the conversation in foundry hosted agent that is using invocation api. Look for sample code on how to do that here: https://github.com/denniszielke/voicelive-agents-to-reachy and here: https://github.com/denniszielke/voice-product-support

All code and scripts should be in python 3.13 using Microsoft SDK and Microsoft Agent Framework where needed. Do not write low level code for event processing by yourself if there is an SDK for it.


Some relevant hints: 
- do not use client.beta.realime because it is now GA
- do not build cusotm silent-detection but instead use serverside vad
- make sure that the sampling rate are a match between the realtime (default is PCM 24kHz Mono) and the ACS (expects 16kHZ Mono). Make sure that these are aligned
- use webrtc if available instead of websockets
- do not implement sleep to wait
- make sure that the code is instrumented and can be observed via application insights
- use proper threading that is native to 3.13 python runtime

