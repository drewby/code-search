// ============================================================================
// Code Search — Container App with Entra ID Authentication
// ============================================================================
// Deploys Azure Container App with built-in Easy Auth (Microsoft Entra ID).
// Requires an App Registration in Entra ID (created via az ad app create).
//
// Deploy:
//   az deployment group create -g rg-codesearch-dev \
//     -f infra/container-app.bicep \
//     -p infra/container-app.bicepparam
// ============================================================================

@description('Azure region')
param location string = resourceGroup().location

@description('Environment name')
@allowed(['dev', 'staging', 'prod'])
param environment string = 'dev'

@description('Project name')
param projectName string = 'codesearch'

@description('Container image (ACR or Docker Hub)')
param containerImage string

@description('Entra ID Application (client) ID for Easy Auth')
param entraClientId string

@description('Entra ID tenant ID')
param entraTenantId string = subscription().tenantId

@description('Azure OpenAI endpoint URL')
param openAiEndpoint string = ''

@description('Log Analytics workspace ID (from foundation deployment)')
param logAnalyticsWorkspaceId string = ''

// ============================================================================
// Variables
// ============================================================================

var resourcePrefix = '${projectName}-${environment}'
var containerAppEnvName = 'cae-${resourcePrefix}'
var containerAppName = 'ca-${resourcePrefix}'
var acrName = 'acr${projectName}${environment}'

var tags = {
  project: projectName
  environment: environment
  managedBy: 'bicep'
}

// ============================================================================
// Container Registry (to push our image)
// ============================================================================

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: acrName
  location: location
  tags: tags
  sku: {
    name: 'Basic'
  }
  properties: {
    adminUserEnabled: true
  }
}

// ============================================================================
// Container App Environment
// ============================================================================

resource containerAppEnv 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: containerAppEnvName
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: logAnalyticsWorkspaceId != '' ? {
        customerId: reference(logAnalyticsWorkspaceId, '2023-09-01').customerId
        sharedKey: listKeys(logAnalyticsWorkspaceId, '2023-09-01').primarySharedKey
      } : null
    }
  }
}

// ============================================================================
// Container App with Easy Auth
// ============================================================================

resource containerApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: containerAppName
  location: location
  tags: tags
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    managedEnvironmentId: containerAppEnv.id
    configuration: {
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
      }
      registries: [
        {
          server: acr.properties.loginServer
          username: acr.listCredentials().username
          passwordSecretRef: 'acr-password'
        }
      ]
      secrets: [
        {
          name: 'acr-password'
          value: acr.listCredentials().passwords[0].value
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'codesearch'
          image: containerImage
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: [
            {
              name: 'CODESEARCH_CONFIG'
              value: 'configs/smoke-test.yaml'
            }
            {
              name: 'AZURE_OPENAI_ENDPOINT'
              value: openAiEndpoint
            }
            {
              name: 'PYTHONUNBUFFERED'
              value: '1'
            }
          ]
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 1
      }
    }
  }
}

// ============================================================================
// Easy Auth — Microsoft Entra ID
// ============================================================================

resource authConfig 'Microsoft.App/containerApps/authConfigs@2024-03-01' = {
  parent: containerApp
  name: 'current'
  properties: {
    platform: {
      enabled: true
    }
    globalValidation: {
      unauthenticatedClientAction: 'RedirectToLoginPage'
    }
    identityProviders: {
      azureActiveDirectory: {
        enabled: true
        registration: {
          clientId: entraClientId
          openIdIssuer: 'https://sts.windows.net/${entraTenantId}/v2.0'
        }
        validation: {
          allowedAudiences: [
            'api://${entraClientId}'
            entraClientId
          ]
        }
      }
    }
  }
}

// ============================================================================
// Outputs
// ============================================================================

output containerAppUrl string = 'https://${containerApp.properties.configuration.ingress.fqdn}'
output containerAppName string = containerApp.name
output acrLoginServer string = acr.properties.loginServer
output acrName string = acr.name
output managedIdentityPrincipalId string = containerApp.identity.principalId
