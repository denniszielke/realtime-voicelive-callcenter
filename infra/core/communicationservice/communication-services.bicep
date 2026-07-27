@description('Name of the Azure Communication Services resource')
param communicationServiceName string
@description('Tags to apply to the resource')
param tags object = {}

// Data location controls where call recordings/transcripts and other customer
// content are stored at rest. Keep this aligned with where your workshops operate.
@description('Data location for the Communication Services resource')
param dataLocation string = 'Europe'

resource communicationService 'Microsoft.Communication/CommunicationServices@2023-04-01-preview' = {
  name: communicationServiceName
  location: 'global'
  tags: tags
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    dataLocation: dataLocation
  }
}

// No key-based outputs on purpose: both call-answering apps authenticate with
// their managed identity (see core/security/communication-services-access.bicep)
// so the resource works without secrets end-to-end.
output endpoint string = 'https://${communicationService.properties.hostName}'
output communicationServiceName string = communicationService.name
output location string = communicationService.location
output resourceId string = communicationService.id
