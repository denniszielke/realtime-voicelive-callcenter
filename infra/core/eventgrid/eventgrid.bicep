@description('Name of the Azure Communication Services resource that raises call events')
param communicationServiceName string
param location string
param tags object = {}

// Event Grid system topic that carries Communication Services call events
// (IncomingCall, CallStarted, CallEnded, RecordingFileStatusUpdated, ...).
resource eventGridSystemTopic 'Microsoft.EventGrid/systemTopics@2022-06-15' = {
  name: '${communicationServiceName}-system-topic'
  location: location
  tags: tags
  properties: {
    source: resourceId('Microsoft.Communication/CommunicationServices', communicationServiceName)
    topicType: 'Microsoft.Communication.CommunicationServices'
  }
}

// The event subscription that routes 'IncomingCall' to a call-answering app's
// webhook is intentionally NOT created here: Event Grid performs a validation
// handshake against the destination URL at subscription-creation time, but the
// container apps only start serving real traffic after `scripts/build_and_push.py`
// pushes the first application image (the placeholder image from
// core/host/app.bicep can't answer the handshake). Run
// `python -m scripts.register_call_events` after the apps are deployed to
// create/update the subscription pointing at whichever app should answer calls.
output systemTopicName string = eventGridSystemTopic.name
output systemTopicId string = eventGridSystemTopic.id
