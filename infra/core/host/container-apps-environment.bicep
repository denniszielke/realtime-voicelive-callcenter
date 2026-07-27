param name string
param location string = resourceGroup().location
param tags object = {}

param logAnalyticsWorkspaceName string

@description('Optional. Name of an existing VNet to inject the environment into (see host/vnet.bicep). Leave empty for a public, non-VNet-integrated environment, which is all this accelerator needs.')
param vnetName string = ''

var isVnetIntegrated = !empty(vnetName)

resource vnet 'Microsoft.Network/virtualNetworks@2021-05-01' existing = if (isVnetIntegrated) {
  name: vnetName
}

resource logAnalyticsWorkspace 'Microsoft.OperationalInsights/workspaces@2022-10-01' existing = {
  name: logAnalyticsWorkspaceName
}

resource containerAppsEnvironment 'Microsoft.App/managedEnvironments@2025-07-01' = {
  name: name
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalyticsWorkspace.properties.customerId
        sharedKey: logAnalyticsWorkspace.listKeys().primarySharedKey
      }
    }
    vnetConfiguration: isVnetIntegrated ? {
      infrastructureSubnetId: '${vnet.id}/subnets/aca-apps'
      internal: false
    } : null
    workloadProfiles: [
      {
        name: 'Consumption'
        workloadProfileType: 'Consumption'
      }
    ]
  }
}

output defaultDomain string = containerAppsEnvironment.properties.defaultDomain
output name string = containerAppsEnvironment.name
output id string = containerAppsEnvironment.id
