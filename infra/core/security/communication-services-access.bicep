@description('Name of the Azure Communication Services resource')
param communicationServiceName string
@description('Principal IDs (container app identities) that need to answer/place calls without keys')
param principalIds array

// https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles
// Communication and Email Service Owner - lets the caller use Call Automation
// (answer/create calls, media streaming, transcription, recording) via Entra ID
// instead of a connection string/access key.
var communicationServiceOwnerRole = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '09976791-48a7-449e-bb21-39d1a415f350')

@batchSize(1)
resource communicationServiceOwnerAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for principalId in principalIds: if (principalId != '') {
  scope: communicationService
  name: guid(subscription().id, resourceGroup().id, principalId, communicationServiceOwnerRole)
  properties: {
    roleDefinitionId: communicationServiceOwnerRole
    principalId: principalId
  }
}]

resource communicationService 'Microsoft.Communication/CommunicationServices@2023-04-01-preview' existing = {
  name: communicationServiceName
}
