#!/usr/bin/env bash
set -euo pipefail

# ============================================================================
# Code Search — Smoke Test Deployment
# ============================================================================
# Deploys the app to Azure Container Apps with Entra ID authentication.
# Prerequisites: az cli authenticated, Docker available
#
# Usage:
#   ./infra/deploy-smoke.sh
# ============================================================================

RESOURCE_GROUP="rg-codesearch-dev"
LOCATION="japaneast"
PROJECT="codesearch"
ENV="dev"
APP_NAME="CodeSearch Dev"

ACR_NAME="acr${PROJECT}${ENV}"
CONTAINER_APP="ca-${PROJECT}-${ENV}"
IMAGE_TAG="codesearch:$(git rev-parse --short HEAD 2>/dev/null || echo 'latest')"

echo "╔══════════════════════════════════════════════════════════╗"
echo "║  CodeSearch Smoke Test Deployment                        ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""

# --- Step 1: Get tenant info ---
echo "► Step 1: Checking Azure context..."
TENANT_ID=$(az account show --query tenantId -o tsv)
SUB_ID=$(az account show --query id -o tsv)
echo "  Tenant: $TENANT_ID"
echo "  Subscription: $SUB_ID"
echo ""

# --- Step 2: Register Entra ID App (idempotent) ---
echo "► Step 2: Registering Entra ID app..."
EXISTING_APP=$(az ad app list --display-name "$APP_NAME" --query "[0].appId" -o tsv 2>/dev/null || echo "")

if [ -n "$EXISTING_APP" ] && [ "$EXISTING_APP" != "None" ]; then
    CLIENT_ID="$EXISTING_APP"
    echo "  App already exists: $CLIENT_ID"
else
    CLIENT_ID=$(az ad app create \
        --display-name "$APP_NAME" \
        --sign-in-audience "AzureADMyOrg" \
        --web-redirect-uris "https://placeholder.azurecontainerapps.io/.auth/login/aad/callback" \
        --query appId -o tsv)
    echo "  Created app: $CLIENT_ID"

    # Create service principal
    az ad sp create --id "$CLIENT_ID" --only-show-errors > /dev/null 2>&1 || true
    echo "  Service principal created"
fi
echo ""

# --- Step 3: Build frontend ---
echo "► Step 3: Building frontend..."
(cd frontend && npm run build) > /dev/null 2>&1
echo "  Frontend built"
echo ""

# --- Step 4: Deploy infrastructure (Container App + ACR) ---
echo "► Step 4: Deploying Container App infrastructure..."

# Get Log Analytics workspace ID
LOG_WORKSPACE_ID=$(az monitor log-analytics workspace show \
    -g "$RESOURCE_GROUP" -n "log-${PROJECT}-${ENV}" \
    --query id -o tsv 2>/dev/null || echo "")

# Get OpenAI endpoint
OPENAI_ENDPOINT=$(az cognitiveservices account show \
    -g "$RESOURCE_GROUP" -n "oai-${PROJECT}-${ENV}" \
    --query "properties.endpoint" -o tsv 2>/dev/null || echo "")

# Deploy Bicep (creates ACR + Container App Environment first, app with placeholder image)
az deployment group create \
    -g "$RESOURCE_GROUP" \
    -f infra/container-app.bicep \
    --parameters \
        environment="$ENV" \
        projectName="$PROJECT" \
        containerImage="mcr.microsoft.com/k8se/quickstart:latest" \
        entraClientId="$CLIENT_ID" \
        entraTenantId="$TENANT_ID" \
        logAnalyticsWorkspaceId="$LOG_WORKSPACE_ID" \
        openAiEndpoint="$OPENAI_ENDPOINT" \
    --only-show-errors \
    -o none

echo "  Infrastructure deployed"
echo ""

# --- Step 5: Build and push container image ---
echo "► Step 5: Building and pushing container image..."
ACR_LOGIN_SERVER=$(az acr show -n "$ACR_NAME" -g "$RESOURCE_GROUP" --query loginServer -o tsv)

# Build directly in ACR (no local Docker needed)
az acr build \
    -r "$ACR_NAME" \
    -g "$RESOURCE_GROUP" \
    -t "$IMAGE_TAG" \
    --only-show-errors \
    . > /dev/null 2>&1

echo "  Image pushed: $ACR_LOGIN_SERVER/$IMAGE_TAG"
echo ""

# --- Step 6: Update Container App with real image ---
echo "► Step 6: Updating Container App with built image..."
az containerapp update \
    -n "$CONTAINER_APP" \
    -g "$RESOURCE_GROUP" \
    --image "$ACR_LOGIN_SERVER/$IMAGE_TAG" \
    --only-show-errors \
    -o none

echo "  Container updated"
echo ""

# --- Step 7: Get the app URL and update redirect URI ---
echo "► Step 7: Configuring auth redirect..."
APP_URL=$(az containerapp show -n "$CONTAINER_APP" -g "$RESOURCE_GROUP" \
    --query "properties.configuration.ingress.fqdn" -o tsv)

az ad app update --id "$CLIENT_ID" \
    --web-redirect-uris "https://${APP_URL}/.auth/login/aad/callback"
echo "  Redirect URI set: https://${APP_URL}/.auth/login/aad/callback"
echo ""

# --- Done ---
echo "╔══════════════════════════════════════════════════════════╗"
echo "║  ✅ Deployment Complete                                  ║"
echo "╠══════════════════════════════════════════════════════════╣"
echo "║  URL: https://$APP_URL"
echo "║  Auth: Entra ID (your org only)"
echo "║  Client ID: $CLIENT_ID"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""
echo "First visit will redirect to Microsoft login."
echo "Only users in tenant $TENANT_ID can access."
