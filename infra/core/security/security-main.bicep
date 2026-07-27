@description('Name of the AI Foundry AI Services account')
param aiServicesAccountName string
@description('Name of the Azure Communication Services resource')
param communicationServiceName string
@description('Principal IDs (container app / local dev identities) to grant access to')
param principalIds array

module aiServicesAccess './ai-services-access.bicep' = {
  name: '${deployment().name}-ai-services-access'
  params: {
    aiServicesAccountName: aiServicesAccountName
    principalIds: principalIds
  }
}

// NOTE: ACR pull access is intentionally NOT granted here. The shared
// container-app identity gets AcrPull in core/host/app.bicep (before the app is
// created, for image-pull ordering) and the deployer + project identity get it
// in core/host/acr.bicep. Assigning it again would duplicate the same
// (principal, role, scope) tuple and fail with RoleAssignmentExists.
module communicationServicesAccess './communication-services-access.bicep' = {
  name: '${deployment().name}-communication-services-access'
  params: {
    communicationServiceName: communicationServiceName
    principalIds: principalIds
  }
}
