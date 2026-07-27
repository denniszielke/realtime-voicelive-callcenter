targetScope = 'resourceGroup'

@description('The location used for all deployed resources')
param location string = resourceGroup().location

@description('Tags that will be applied to all resources')
param tags object = {}

@description('Storage account resource name')
param resourceName string

@description('Blob container that receives Bring-Your-Own-Storage call recordings')
param recordingsContainerName string = 'call-recordings'

@description('Id of the user or app to assign application roles')
param principalId string

@description('Principal type of user or app')
param principalType string

@description('Additional principal IDs (e.g. container app identities) that need to read/write recordings')
param dataContributorPrincipalIds array = []

@description('AI Services account name for the optional AI Foundry project connection')
param aiServicesAccountName string = ''

@description('AI project name for the optional AI Foundry project connection')
param aiProjectName string = ''

@description('Name for the AI Foundry storage connection')
param connectionName string = 'storage-connection'

resource storageAccount 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: resourceName
  location: location
  tags: tags
  sku: {
    name: 'Standard_LRS'
  }
  kind: 'StorageV2'
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    supportsHttpsTrafficOnly: true
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false // keyless: everything authenticates via Entra ID / managed identity
    minimumTlsVersion: 'TLS1_2'
    accessTier: 'Hot'
    encryption: {
      services: {
        blob: {
          enabled: true
        }
      }
      keySource: 'Microsoft.Storage'
    }
  }

  resource blobServices 'blobServices' = {
    name: 'default'
    properties: {
      deleteRetentionPolicy: {
        enabled: true
        days: 7
      }
    }

    resource recordingsContainer 'containers' = {
      name: recordingsContainerName
      properties: {
        publicAccess: 'None'
      }
    }
  }
}

// Storage Blob Data Contributor - required so Azure Communication Services'
// Bring-Your-Own-Storage recording feature and the apps' own identities can
// write/read recordings without an account key.
var storageBlobDataContributorRole = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'ba92f5b4-2d11-453d-a403-e96b0029c9fe')

@batchSize(1)
resource dataContributorRoleAssignments 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for principal in dataContributorPrincipalIds: if (principal != '') {
  name: guid(storageAccount.id, principal, storageBlobDataContributorRole)
  scope: storageAccount
  properties: {
    roleDefinitionId: storageBlobDataContributorRole
    principalId: principal
    principalType: 'ServicePrincipal'
  }
}]

resource userStorageRoleAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(storageAccount.id, principalId, storageBlobDataContributorRole)
  scope: storageAccount
  properties: {
    roleDefinitionId: storageBlobDataContributorRole
    principalId: principalId
    principalType: principalType
  }
}

resource aiAccount 'Microsoft.CognitiveServices/accounts@2025-04-01-preview' existing = if (!empty(aiServicesAccountName) && !empty(aiProjectName)) {
  name: aiServicesAccountName

  resource aiProject 'projects' existing = {
    name: aiProjectName
  }
}

resource projectStorageRoleAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(aiServicesAccountName) && !empty(aiProjectName)) {
  name: guid(storageAccount.id, aiAccount.id, 'ai-project-storage-contributor')
  scope: storageAccount
  properties: {
    roleDefinitionId: storageBlobDataContributorRole
    principalId: aiAccount::aiProject.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

module storageConnection '../ai/connection.bicep' = if (!empty(aiServicesAccountName) && !empty(aiProjectName)) {
  name: 'storage-connection-creation'
  params: {
    aiServicesAccountName: aiServicesAccountName
    aiProjectName: aiProjectName
    connectionConfig: {
      name: connectionName
      category: 'AzureStorageAccount'
      target: storageAccount.properties.primaryEndpoints.blob
      authType: 'AAD'
      isSharedToAll: true
      metadata: {
        ApiType: 'Azure'
        ResourceId: storageAccount.id
        location: storageAccount.location
      }
    }
  }
}

output storageAccountName string = storageAccount.name
output storageAccountId string = storageAccount.id
output storageAccountPrincipalId string = storageAccount.identity.principalId
output blobEndpoint string = storageAccount.properties.primaryEndpoints.blob
output recordingsContainerName string = recordingsContainerName
output recordingsContainerUrl string = '${storageAccount.properties.primaryEndpoints.blob}${recordingsContainerName}'
output storageConnectionName string = (!empty(aiServicesAccountName) && !empty(aiProjectName)) ? storageConnection.outputs.connectionName : ''
