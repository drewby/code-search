// ============================================================================
// Code Search MVP — Step 0 Foundation
// ============================================================================
// Deploys the baseline Azure resources for the code-search project.
// Deploy with:
//   az group create --name rg-codesearch-dev --location japaneast
//   az deployment group create -g rg-codesearch-dev -f infra/main.bicep -p infra/main.bicepparam \
//     -p postgresAdminPassword='<your-secure-password>'
// ============================================================================

@description('Azure region for all resources')
param location string = resourceGroup().location

@description('Environment name prefix (e.g., dev, staging, prod)')
@allowed(['dev', 'staging', 'prod'])
param environment string = 'dev'

@description('Project name used in resource naming')
param projectName string = 'codesearch'

@description('PostgreSQL administrator login name')
param postgresAdminLogin string = 'csadmin'

@description('PostgreSQL administrator password')
@secure()
param postgresAdminPassword string

@description('Azure AI Search SKU')
@allowed(['free', 'basic', 'standard'])
param searchSku string = 'basic'

@description('PostgreSQL SKU name')
param postgresSku string = 'Standard_B1ms'

@description('PostgreSQL storage size in GB')
param postgresStorageGb int = 32

@description('PostgreSQL version')
@allowed(['14', '15', '16'])
param postgresVersion string = '16'

// ============================================================================
// Variables
// ============================================================================

var resourcePrefix = '${projectName}-${environment}'
// Azure resource names have specific constraints — keep them short and lowercase
var searchServiceName = 'search-${resourcePrefix}'
var postgresServerName = 'pg-${resourcePrefix}'
var storageAccountName = replace('st${projectName}${environment}', '-', '')
var keyVaultName = 'kv-${resourcePrefix}'
var logAnalyticsName = 'log-${resourcePrefix}'
var appInsightsName = 'appi-${resourcePrefix}'
var openAiName = 'oai-${resourcePrefix}'

var tags = {
  project: projectName
  environment: environment
  managedBy: 'bicep'
  repository: 'code-search'
}

// ============================================================================
// Log Analytics Workspace
// ============================================================================

resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: logAnalyticsName
  location: location
  tags: tags
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
  }
}

// ============================================================================
// Application Insights (connected to Log Analytics)
// ============================================================================

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: appInsightsName
  location: location
  tags: tags
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logAnalytics.id
    RetentionInDays: 30
  }
}

// ============================================================================
// Azure AI Search
// ============================================================================

resource searchService 'Microsoft.Search/searchServices@2023-11-01' = {
  name: searchServiceName
  location: location
  tags: tags
  sku: {
    name: searchSku
  }
  properties: {
    replicaCount: 1
    partitionCount: 1
    hostingMode: 'default'
    disableLocalAuth: false  // required for listAdminKeys() to store key in Key Vault
  }
}

// ============================================================================
// Azure Database for PostgreSQL — Flexible Server
// ============================================================================

resource postgresServer 'Microsoft.DBforPostgreSQL/flexibleServers@2023-12-01-preview' = {
  name: postgresServerName
  location: location
  tags: tags
  sku: {
    name: postgresSku
    tier: 'Burstable'
  }
  properties: {
    version: postgresVersion
    administratorLogin: postgresAdminLogin
    administratorLoginPassword: postgresAdminPassword
    storage: {
      storageSizeGB: postgresStorageGb
    }
    backup: {
      backupRetentionDays: 7
      geoRedundantBackup: 'Disabled'
    }
    highAvailability: {
      mode: 'Disabled'
    }
  }
}

// Firewall rule: allow Azure services
resource postgresFirewallAzure 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2023-12-01-preview' = {
  parent: postgresServer
  name: 'AllowAzureServices'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

// Default database for metadata
resource postgresDatabase 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2023-12-01-preview' = {
  parent: postgresServer
  name: 'codesearch'
  properties: {
    charset: 'UTF8'
    collation: 'en_US.utf8'
  }
}

// ============================================================================
// Storage Account (Blob Storage for git clones, eval datasets)
// ============================================================================

resource storageAccount 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: storageAccountName
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: {
    name: 'Standard_LRS'
  }
  properties: {
    accessTier: 'Hot'
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
    supportsHttpsTrafficOnly: true
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: storageAccount
  name: 'default'
}

resource repoCloneContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'repo-clones'
  properties: {
    publicAccess: 'None'
  }
}

resource evalDataContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'eval-datasets'
  properties: {
    publicAccess: 'None'
  }
}

// ============================================================================
// Azure OpenAI
// ============================================================================

resource openAi 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: openAiName
  location: location
  tags: tags
  kind: 'OpenAI'
  sku: {
    name: 'S0'
  }
  properties: {
    customSubDomainName: openAiName
    publicNetworkAccess: 'Enabled'
    disableLocalAuth: false  // required for listKeys() to store key in Key Vault
  }
}

// text-embedding-3-small — cost-effective baseline embedder
resource embeddingSmallDeployment 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: openAi
  name: 'text-embedding-3-small'
  sku: {
    name: 'Standard'
    capacity: 120  // 120K tokens/min
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: 'text-embedding-3-small'
      version: '1'
    }
  }
}

// text-embedding-3-large — higher quality, higher cost
resource embeddingLargeDeployment 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: openAi
  name: 'text-embedding-3-large'
  dependsOn: [embeddingSmallDeployment]
  sku: {
    name: 'Standard'
    capacity: 120
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: 'text-embedding-3-large'
      version: '1'
    }
  }
}

// gpt-4o-mini — for summarization enrichment
resource gpt4oMiniDeployment 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: openAi
  name: 'gpt-4o-mini'
  dependsOn: [embeddingLargeDeployment]
  sku: {
    name: 'GlobalStandard'
    capacity: 30  // 30K tokens/min
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: 'gpt-4o-mini'
      version: '2024-07-18'
    }
  }
}

// ============================================================================
// Key Vault
// ============================================================================

resource keyVault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: keyVaultName
  location: location
  tags: tags
  properties: {
    sku: {
      family: 'A'
      name: 'standard'
    }
    tenantId: subscription().tenantId
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
    enabledForDeployment: false
    enabledForDiskEncryption: false
    enabledForTemplateDeployment: true
  }
}

// Store PostgreSQL connection string in Key Vault
resource pgConnectionStringSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'postgres-connection-string'
  properties: {
    value: 'host=${postgresServer.properties.fullyQualifiedDomainName};port=5432;database=codesearch;user=${postgresAdminLogin};password=${postgresAdminPassword};sslmode=require'
  }
}

// Store AI Search admin key in Key Vault
resource searchAdminKeySecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'search-admin-key'
  properties: {
    value: searchService.listAdminKeys().primaryKey
  }
}

// Store Storage Account connection string in Key Vault
resource storageConnectionStringSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'storage-connection-string'
  properties: {
    value: 'DefaultEndpointsProtocol=https;AccountName=${storageAccount.name};AccountKey=${storageAccount.listKeys().keys[0].value};EndpointSuffix=core.windows.net'
  }
}

// NOTE: Azure OpenAI API key is NOT stored in Key Vault during deployment
// because Cognitive Services defaults disableLocalAuth=true and Bicep cannot
// reliably override it. Use `./infra/collect-env.sh` after deployment to
// fetch the key via CLI (which re-enables local auth first).

// ============================================================================
// Outputs — connection info for the team
// ============================================================================

output searchServiceName string = searchService.name
output searchServiceEndpoint string = 'https://${searchService.name}.search.windows.net'

output postgresServerFqdn string = postgresServer.properties.fullyQualifiedDomainName
output postgresDatabaseName string = 'codesearch'

output storageAccountName string = storageAccount.name
output storageBlobEndpoint string = storageAccount.properties.primaryEndpoints.blob

output keyVaultName string = keyVault.name
output keyVaultUri string = keyVault.properties.vaultUri

output openAiEndpoint string = openAi.properties.endpoint
output openAiName string = openAi.name

output logAnalyticsWorkspaceId string = logAnalytics.properties.customerId
output appInsightsConnectionString string = appInsights.properties.ConnectionString
output appInsightsInstrumentationKey string = appInsights.properties.InstrumentationKey
