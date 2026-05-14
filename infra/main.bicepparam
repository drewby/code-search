using 'main.bicep'

// ============================================================================
// Code Search MVP — Step 0 Parameters
// ============================================================================
// Default values for dev environment deployment.
//
// Deploy:
//   az group create --name rg-codesearch-dev --location japaneast
//   az deployment group create -g rg-codesearch-dev -f infra/main.bicep -p infra/main.bicepparam \
//     -p postgresAdminPassword='<your-secure-password>'
// ============================================================================

param location = 'japaneast'
param environment = 'dev'
param projectName = 'codesearch'

// AI Search — Basic for multiple indexes and shadow indexing
param searchSku = 'basic'

// PostgreSQL — Burstable B1ms (smallest flexible server)
param postgresAdminLogin = 'csadmin'
param postgresAdminPassword = readEnvironmentVariable('CODESEARCH_PG_PASSWORD', '')
param postgresSku = 'Standard_B1ms'
param postgresStorageGb = 32
param postgresVersion = '16'
