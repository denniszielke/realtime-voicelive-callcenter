@description('Name of the AI Foundry AI Services account (hosts the realtime + chat model deployments)')
param aiServicesAccountName string
@description('Principal IDs (container app / hosted agent identities) that need to call the AI Services account')
param principalIds array

// https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles
// Cognitive Services OpenAI User - lets the caller invoke chat/realtime model deployments
var cognitiveServicesOpenAiUserRole = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd')
// Cognitive Services User - broader data-plane access, required for the VoiceLive endpoint
var cognitiveServicesUserRole = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'a97b65f3-24c7-4388-baec-2e87135dc908')

// Role assignments must be sequential (batchSize(1)) to avoid concurrent write conflicts.
@batchSize(1)
resource openAiUserAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for principalId in principalIds: if (principalId != '') {
  scope: aiServicesAccount
  name: guid(subscription().id, resourceGroup().id, principalId, cognitiveServicesOpenAiUserRole)
  properties: {
    roleDefinitionId: cognitiveServicesOpenAiUserRole
    principalId: principalId
  }
}]

@batchSize(1)
resource cognitiveServicesUserAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for principalId in principalIds: if (principalId != '') {
  scope: aiServicesAccount
  name: guid(subscription().id, resourceGroup().id, principalId, cognitiveServicesUserRole)
  properties: {
    roleDefinitionId: cognitiveServicesUserRole
    principalId: principalId
  }
}]

resource aiServicesAccount 'Microsoft.CognitiveServices/accounts@2025-06-01' existing = {
  name: aiServicesAccountName
}
