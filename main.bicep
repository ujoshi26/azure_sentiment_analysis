param location string = resourceGroup().location
param prefix   string = 'tesla'

resource stg 'Microsoft.Storage/storageAccounts@2023-01-01' = {
  name: '${prefix}stg${uniqueString(resourceGroup().id)}'
  location: location
  sku: { name: 'Standard_LRS' }
  kind: 'StorageV2'
  properties: {
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
  }
}

resource ehns 'Microsoft.EventHub/namespaces@2022-10-01-preview' = {
  name: '${prefix}-ehns'
  location: location
  sku: { name: 'Standard', tier: 'Standard', capacity: 1 }
}

resource eh 'Microsoft.EventHub/namespaces/eventhubs@2022-10-01-preview' = {
  name: '${ehns.name}/${prefix}-feedback'
  properties: { partitionCount: 2, messageRetentionInDays: 1 }
}

resource lang 'Microsoft.CognitiveServices/accounts@2023-05-01' = {
  name: '${prefix}-language'
  location: location
  kind: 'TextAnalytics'
  sku: { name: 'S' }
  properties: { publicNetworkAccess: 'Enabled' }
}

resource search 'Microsoft.Search/searchServices@2023-11-01' = {
  name: '${prefix}-search'
  location: location
  sku: { name: 'basic' }
  properties: { replicaCount: 1, partitionCount: 1, hostingMode: 'default' }
}
