targetScope = 'subscription'

@minLength(1)
@maxLength(64)
@description('Name of the environment which is used to generate a short unique hash used in all resource names.')
param environmentName string

@minLength(1)
@description('Primary location for all resources')
param location string

@description('Location for AI Foundry resources, if different from the primary location (realtime + hosted-agent models are only available in a subset of regions).')
param aiResourceLocation string = ''

@description('Id of the local user or service principal to assign development/debugging roles to. Leave empty to skip.')
param principalId string = ''

@description('Principal type of principalId')
@allowed(['User', 'ServicePrincipal'])
param principalType string = 'User'

@description('Name of the resource group to create/use')
param resourceGroupName string = ''

@description('Name of the Azure Communication Services resource')
param acsServiceName string = ''

@description('Data location for the Azure Communication Services resource (call recordings/transcripts at rest)')
param acsDataLocation string = 'Europe'

@description('Name of the AI Foundry project')
param aiFoundryProjectName string = ''

@description('AI Foundry model deployments to create, as a JSON array string (name/model/sku per deployment). Must include a realtime-capable model for the realtime-app and a chat model for the bike-support agent.')
param aiProjectDeploymentsJson string = '[{"name":"gpt-realtime","model":{"name":"gpt-realtime","format":"OpenAI","version":"2025-08-28"},"sku":{"name":"GlobalStandard","capacity":10}},{"name":"gpt-5.4-nano","model":{"name":"gpt-5.4-nano","format":"OpenAI","version":"2026-03-17"},"sku":{"name":"GlobalStandard","capacity":100}}]'

@description('Deployment name (must exist in aiProjectDeploymentsJson) the realtime-app connects to -- has to be a realtime-capable model, e.g. gpt-realtime')
param realtimeModelDeploymentName string = 'gpt-realtime'
@description('Deployment name (must exist in aiProjectDeploymentsJson) the bike-support agent uses for tool-calling reasoning')
param chatModelDeploymentName string = 'gpt-5.4-nano'

@description('Name of the shared user-assigned managed identity used by both call-answering container apps')
param identityName string = ''
@description('Name of the shared Azure Container Registry')
param containerRegistryName string = ''
@description('Name of the Container Apps environment')
param containerAppsEnvironmentName string = ''
@description('Name of the storage account that receives Bring-Your-Own-Storage call recordings')
param storageAccountName string = ''
@description('Name of the Log Analytics workspace')
param logAnalyticsName string = ''
@description('Name of the Application Insights instance')
param applicationInsightsName string = ''

@description('Container image for the realtime-app container app. Left as a placeholder until scripts/build_and_push.py pushes the first real image.')
param realtimeAppImageName string = ''
@description('Container image for the voicelive-app container app. Left as a placeholder until scripts/build_and_push.py pushes the first real image.')
param voiceliveAppImageName string = ''

@description('Start Bring-Your-Own-Storage call recording by default for every answered call')
param acsEnableRecording bool = false
@description('Start ACS real-time speech-to-text transcription (compliance/logging) by default for every answered call')
param acsEnableTranscription bool = false

var abbrs = loadJsonContent('./abbreviations.json')
var resourceToken = toLower(uniqueString(subscription().id, environmentName, location))
var tags = { 'azd-env-name': environmentName, app: 'cyclepro-support-hotline' }

var modelDeployments = json(aiProjectDeploymentsJson)

resource resourceGroup 'Microsoft.Resources/resourceGroups@2021-04-01' = {
  name: !empty(resourceGroupName) ? resourceGroupName : '${abbrs.resourcesResourceGroups}${environmentName}'
  location: location
  tags: tags
}

// Single user-assigned identity shared by both call-answering container apps.
// They need identical permissions (ACS, AI Foundry, storage, ACR pull), so one
// identity keeps the infrastructure simple; see infra/core/security for the
// role assignments granted to it.
module identity './core/host/identity.bicep' = {
  name: 'identity'
  scope: resourceGroup
  params: {
    name: !empty(identityName) ? identityName : '${abbrs.managedIdentityUserAssignedIdentities}aca-apps-${resourceToken}'
    location: location
    tags: tags
  }
}

module monitoring './core/monitor/monitoring.bicep' = {
  name: 'monitoring'
  scope: resourceGroup
  params: {
    location: location
    tags: tags
    logAnalyticsName: !empty(logAnalyticsName) ? logAnalyticsName : '${abbrs.operationalInsightsWorkspaces}${resourceToken}'
    applicationInsightsName: !empty(applicationInsightsName) ? applicationInsightsName : '${abbrs.insightsComponents}${resourceToken}'
  }
}

module containerAppsEnvironment './core/host/container-apps-environment.bicep' = {
  name: 'container-apps-environment'
  scope: resourceGroup
  params: {
    name: !empty(containerAppsEnvironmentName) ? containerAppsEnvironmentName : '${abbrs.appManagedEnvironments}${resourceToken}'
    location: location
    tags: tags
    logAnalyticsWorkspaceName: monitoring.outputs.logAnalyticsWorkspaceName
  }
}

// AI Foundry: AI Services account + project, realtime & chat model deployments,
// the Agents capability host (so the project can run the bike-support hosted
// agent container), and a connected Azure Container Registry.
module aiProject './core/ai/ai-project.bicep' = {
  name: 'ai-project'
  scope: resourceGroup
  params: {
    location: !empty(aiResourceLocation) ? aiResourceLocation : location
    tags: tags
    aiFoundryProjectName: !empty(aiFoundryProjectName) ? aiFoundryProjectName : '${abbrs.machineLearningServicesWorkspaces}${resourceToken}'
    principalId: principalId
    principalType: principalType
    deployments: modelDeployments
    enableMonitoring: false // App Insights is provisioned once above via the `monitoring` module and shared across apps + project
    enableHostedAgents: true
    enableRegistryConnection: true
    containerRegistryName: !empty(containerRegistryName) ? containerRegistryName : '${abbrs.containerRegistryRegistries}${resourceToken}'
  }
}

module communicationService './core/communicationservice/communication-services.bicep' = {
  name: 'communicationservice'
  scope: resourceGroup
  params: {
    communicationServiceName: !empty(acsServiceName) ? acsServiceName : '${abbrs.azureCommunicationService}${resourceToken}'
    dataLocation: acsDataLocation
    tags: tags
  }
}

module eventGrid './core/eventgrid/eventgrid.bicep' = {
  name: 'eventgrid'
  scope: resourceGroup
  params: {
    communicationServiceName: communicationService.outputs.communicationServiceName
    location: communicationService.outputs.location
    tags: tags
  }
}

// Bring-Your-Own-Storage destination for ACS call recordings (optional feature,
// enabled per-call by the apps via ACS_ENABLE_RECORDING).
module storage './core/storage/storage.bicep' = {
  name: 'storage'
  scope: resourceGroup
  params: {
    location: location
    tags: tags
    resourceName: !empty(storageAccountName) ? storageAccountName : '${abbrs.storageStorageAccounts}${resourceToken}'
    principalId: principalId
    principalType: principalType
    dataContributorPrincipalIds: [
      identity.outputs.principalId
    ]
  }
}

// Grants the shared app identity (and, for local dev, the deploying user)
// access to AI Foundry, the Communication Services resource, and the ACR —
// everything both apps need to run without a single key or connection string.
module security './core/security/security-main.bicep' = {
  name: 'security'
  scope: resourceGroup
  params: {
    aiServicesAccountName: aiProject.outputs.aiServicesAccountName
    communicationServiceName: communicationService.outputs.communicationServiceName
    principalIds: [
      identity.outputs.principalId
      principalId
    ]
  }
}

var sharedAppEnv = [
  { name: 'AZURE_CLIENT_ID', value: identity.outputs.clientId }
  { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: monitoring.outputs.applicationInsightsConnectionString }
  { name: 'AZURE_AI_PROJECT_ENDPOINT', value: aiProject.outputs.AZURE_AI_PROJECT_ENDPOINT }
  { name: 'AZURE_OPENAI_ENDPOINT', value: aiProject.outputs.AZURE_OPENAI_ENDPOINT }
  { name: 'AZURE_AI_SERVICES_ENDPOINT', value: aiProject.outputs.aiServicesEndpoint }
  { name: 'AZURE_AI_REALTIME_DEPLOYMENT_NAME', value: realtimeModelDeploymentName }
  { name: 'AZURE_AI_CHAT_DEPLOYMENT_NAME', value: chatModelDeploymentName }
  { name: 'ACS_ENDPOINT', value: communicationService.outputs.endpoint }
  { name: 'AZURE_STORAGE_ENDPOINT', value: storage.outputs.blobEndpoint }
  { name: 'AZURE_STORAGE_RECORDINGS_CONTAINER', value: storage.outputs.recordingsContainerName }
  { name: 'ACS_ENABLE_RECORDING', value: string(acsEnableRecording) }
  { name: 'ACS_ENABLE_TRANSCRIPTION', value: string(acsEnableTranscription) }
  { name: 'PORT', value: '8080' }
]

// Each app needs its own public base URL at startup (call_handler builds
// callback/websocket URLs from it). The Container Apps FQDN is deterministic
// (`<appName>.<defaultDomain>`), so we can compute it here and inject it as an
// env var without creating a circular dependency on the app's own output.
var realtimeAppName = '${abbrs.appContainerApps}realtime-${resourceToken}'
var voiceliveAppName = '${abbrs.appContainerApps}voicelive-${resourceToken}'
var realtimeAppUri = 'https://${realtimeAppName}.${containerAppsEnvironment.outputs.defaultDomain}'
var voiceliveAppUri = 'https://${voiceliveAppName}.${containerAppsEnvironment.outputs.defaultDomain}'

module realtimeApp './core/host/app.bicep' = {
  name: 'realtime-app'
  scope: resourceGroup
  params: {
    name: realtimeAppName
    location: location
    tags: union(tags, { 'azd-service-name': 'realtime-app' })
    containerAppsEnvironmentName: containerAppsEnvironment.outputs.name
    containerRegistryName: aiProject.outputs.containerRegistryName
    identityName: identity.outputs.identityName
    imageName: realtimeAppImageName
    targetPort: 8080
    readinessProbePath: '/healthz'
    minReplicas: 1 // stay warm: ACS calls the webhook/websocket synchronously when a call comes in
    maxReplicas: 3
    envJson: string(union(sharedAppEnv, [
      { name: 'REALTIME_APP_URI', value: realtimeAppUri }
    ]))
  }
}

module voiceliveApp './core/host/app.bicep' = {
  name: 'voicelive-app'
  scope: resourceGroup
  params: {
    name: voiceliveAppName
    location: location
    tags: union(tags, { 'azd-service-name': 'voicelive-app' })
    containerAppsEnvironmentName: containerAppsEnvironment.outputs.name
    containerRegistryName: aiProject.outputs.containerRegistryName
    identityName: identity.outputs.identityName
    imageName: voiceliveAppImageName
    targetPort: 8080
    readinessProbePath: '/healthz'
    minReplicas: 1
    maxReplicas: 3
    envJson: string(union(sharedAppEnv, [
      { name: 'VOICELIVE_APP_URI', value: voiceliveAppUri }
      { name: 'VOICELIVE_ENDPOINT', value: aiProject.outputs.aiServicesEndpoint }
      { name: 'VOICELIVE_AGENT_NAME', value: 'bike-support' }
      { name: 'VOICELIVE_PROJECT_NAME', value: aiProject.outputs.aiServicesProjectName }
    ]))
  }
}

// Outputs — azd writes these into the root .env (see repo-setup.md §6), and
// scripts/*.py + the two apps read them from there.
output AZURE_LOCATION string = location
output AZURE_RESOURCE_GROUP string = resourceGroup.name
output AZURE_TENANT_ID string = tenant().tenantId
output AZURE_PRINCIPAL_ID string = principalId

output AZURE_CLIENT_ID string = identity.outputs.clientId
output AZURE_IDENTITY_NAME string = identity.outputs.identityName

output APPLICATIONINSIGHTS_CONNECTION_STRING string = monitoring.outputs.applicationInsightsConnectionString
output APPLICATIONINSIGHTS_NAME string = monitoring.outputs.applicationInsightsName

output AZURE_AI_PROJECT_ENDPOINT string = aiProject.outputs.AZURE_AI_PROJECT_ENDPOINT
output AZURE_AI_PROJECT_NAME string = aiProject.outputs.aiServicesProjectName
output AZURE_AI_PROJECT_ID string = aiProject.outputs.projectId
output AZURE_OPENAI_ENDPOINT string = aiProject.outputs.AZURE_OPENAI_ENDPOINT
output AZURE_AI_SERVICES_ENDPOINT string = aiProject.outputs.aiServicesEndpoint
output AZURE_AI_SERVICES_ACCOUNT_NAME string = aiProject.outputs.aiServicesAccountName
output AZURE_AI_REALTIME_DEPLOYMENT_NAME string = realtimeModelDeploymentName
output AZURE_AI_CHAT_DEPLOYMENT_NAME string = chatModelDeploymentName
output AZURE_CONTAINER_REGISTRY_NAME string = aiProject.outputs.containerRegistryName
output AZURE_CONTAINER_REGISTRY_ENDPOINT string = aiProject.outputs.containerRegistryLoginServer

output ACS_ENDPOINT string = communicationService.outputs.endpoint
output ACS_SERVICE_NAME string = communicationService.outputs.communicationServiceName
output ACS_EVENTGRID_SYSTEM_TOPIC string = eventGrid.outputs.systemTopicName

output AZURE_STORAGE_ACCOUNT string = storage.outputs.storageAccountName
output AZURE_STORAGE_ENDPOINT string = storage.outputs.blobEndpoint
output AZURE_STORAGE_RECORDINGS_CONTAINER string = storage.outputs.recordingsContainerName

output REALTIME_APP_NAME string = realtimeApp.outputs.name
output REALTIME_APP_URI string = realtimeApp.outputs.uri
output VOICELIVE_APP_NAME string = voiceliveApp.outputs.name
output VOICELIVE_APP_URI string = voiceliveApp.outputs.uri
