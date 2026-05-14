# Code Search MVP — Infrastructure Plan

**Author:** Brett (Infrastructure / Platform Engineer)
**Date:** 2026-05-12
**Status:** Draft
**PRD Reference:** [docs/prd-code-search-mvp.md](../prd-code-search-mvp.md)
**Architecture Reference:** [docs/plan/architecture.md](architecture.md)

---

## 1. Step 0: Foundation Bicep — "Prove We Can Deploy"

The very first infrastructure milestone. One `az deployment group create` command deploys the baseline Azure resources the entire team can build against. No application code required — just a working resource group with services standing by.

**What gets deployed:**

| Resource | Azure Service | SKU | Why Step 0 |
|---|---|---|---|
| Resource Group | (created before deployment) | — | Container for everything |
| Azure AI Search | Microsoft.Search/searchServices | **Basic** | Kane needs multiple indexes + shadow indexing capacity. Free tier limits to 3 indexes, 50 MB. |
| PostgreSQL Flexible Server | Microsoft.DBforPostgreSQL/flexibleServers | **B1ms** (1 vCore, 2 GB, 32 GB storage) | Metadata DB: repos, indexing runs, caches, eval results |
| Storage Account | Microsoft.Storage/storageAccounts | **Standard LRS** | Git clones, eval datasets, pipeline artifacts |
| Key Vault | Microsoft.KeyVault/vaults | Standard | API keys, connection strings, managed identity access |
| Log Analytics Workspace | Microsoft.OperationalInsights/workspaces | Per-GB (free tier: 5 GB/month) | Foundation for all monitoring |
| Application Insights | Microsoft.Insights/components | Connected to Log Analytics | Application telemetry from day one |

**Deploy command:**
```bash
# Create resource group first
az group create --name rg-codesearch-dev --location eastus2

# Deploy foundation resources
az deployment group create \
  --resource-group rg-codesearch-dev \
  --template-file infra/main.bicep \
  --parameters infra/main.bicepparam
```

**Success criteria:** All resources provisioned, outputs show connection strings and endpoints, Key Vault accessible via managed identity.

---

## 2. Incremental Deployment Plan

### Phase 1: Core Services (Step 0 — Week 1)
Everything listed above. This is `infra/main.bicep` as delivered.

**Unblocks:**
- Kane: AI Search endpoint + admin key for index schema design and shadow indexing
- Ripley: PostgreSQL connection string for metadata DB schema
- Dallas: Blob Storage for git clone targets and eval datasets
- Lambert: Key Vault for secrets management pattern
- Everyone: Application Insights instrumented from first line of code

**Estimated cost:** ~$60–80/month
- AI Search Basic: ~$75/month
- PostgreSQL B1ms: ~$13/month (burstable, can stop when not in use)
- Storage (Standard LRS, <10 GB): ~$0.20/month
- Key Vault: ~$0.03/key/month (negligible)
- Log Analytics (5 GB free tier): $0/month
- Application Insights: included with Log Analytics

### Phase 2: Monitoring Enhancements (Week 3–4)
Extend the monitoring foundation as pipeline code starts producing telemetry.

**Additions:**
- Custom dashboards in Azure Portal for pipeline metrics
- Alert rules: PostgreSQL CPU > 80%, Search indexing errors, Storage capacity warnings
- Diagnostic settings on all resources → Log Analytics
- Workbooks for eval run trend visualization

**Estimated additional cost:** $0 (within free tier for MVP usage)

### Phase 3: Compute — Container Apps (Month 2, if needed)
Only required if the team moves beyond local dev execution.

**Additions:**
- Container Apps Environment (consumption plan)
- Container App for query interface (FastAPI + React)
- Container App for indexing worker (if long-running indexing needs to move off dev machines)
- Container Registry (Basic tier, ~$5/month)

**Estimated additional cost:** ~$20–40/month
- Container Apps (consumption): pay per vCPU-second and memory-second
- Container Registry Basic: ~$5/month

### Future Phases (Out of Scope for MVP)
Per PRD section 12, these are explicitly deferred:

- **VNet + Private Endpoints:** Network isolation for PostgreSQL, AI Search, Key Vault
- **GPU VMs (NC-series):** Self-hosted embedding models via TEI containers
- **Service Bus:** Event-driven ingestion pipeline (webhook → queue → worker)
- **Azure Event Grid:** Real-time GitHub webhook processing
- **Production redundancy:** Multi-region, zone-redundant deployments
- **Azure Front Door / API Management:** Production traffic management

---

## 3. Cost Summary

| Phase | Monthly Cost | Cumulative |
|---|---|---|
| Phase 1 (Step 0) | ~$70–90 | ~$70–90 |
| Phase 2 (Monitoring) | +$0 | ~$70–90 |
| Phase 3 (Compute) | +$20–40 | ~$90–130 |

**Within PRD target of $50–150/month.** The dominant ongoing cost is AI Search Basic at $75/month. If the team determines Free tier (3 indexes, 50 MB) is sufficient early on, that drops to $0 and total MVP cost falls to ~$15–20/month. However, Kane's shadow indexing workflow requires multiple simultaneous indexes, so Basic is the recommended starting point.

**Cost optimization levers:**
- Stop PostgreSQL Flexible Server when not actively developing (saves ~$13/month)
- Use AI Search Free tier for initial development, upgrade to Basic when index count or size requires it
- Blob Storage costs are negligible at MVP scale

---

## 4. SKU Decisions

### Azure AI Search: Basic (not Free)

| Factor | Free | Basic |
|---|---|---|
| Indexes | 3 | 15 |
| Storage | 50 MB | 2 GB |
| Replicas | 1 | 3 (max) |
| Cost | $0 | ~$75/month |

**Decision:** Basic. Kane's experimentation workflow requires running A/B index comparisons (e.g., `code-search-voyage35-treesitter` vs `code-search-openai-fixed`). Free tier's 3-index limit is too restrictive. The PRD's experiment workflow (section 10) assumes multiple indexes exist simultaneously.

### PostgreSQL: Burstable B1ms

| Factor | B1ms |
|---|---|
| vCores | 1 |
| RAM | 2 GB |
| Storage | 32 GB |
| Cost | ~$13/month |

**Decision:** B1ms is the smallest flexible server SKU. The metadata DB holds pipeline state, caches, and eval results — not the search index itself. 2 GB RAM and 32 GB storage are more than sufficient for MVP. Can be stopped when not in use.

### Storage Account: Standard LRS

**Decision:** Locally-redundant storage. We're storing git clones and eval datasets — all reproducible data. No need for geo-redundancy at MVP scale.

### Key Vault: Standard

**Decision:** Standard tier. No HSM-backed keys needed for an MVP research platform.

---

## 5. Security Baseline

### Secrets Management
- All API keys, connection strings, and credentials stored in Key Vault
- Application code retrieves secrets via Key Vault references, never from environment variables in plain text
- PostgreSQL admin password provided as secure parameter at deploy time, stored in Key Vault

### Managed Identities
- Key Vault access via Azure RBAC (Key Vault Secrets User role)
- Future Container Apps will use system-assigned managed identity to access Key Vault, Storage, and AI Search
- No shared API keys between team members — each developer uses their own Azure CLI identity for local dev

### Network Security (MVP)
- Public endpoints for all services (acceptable for non-production research platform)
- Key Vault firewall: allow Azure services + developer IPs (configurable post-deploy)
- PostgreSQL firewall: allow Azure services + developer IPs
- Future: VNet + private endpoints when moving toward production

### Access Control
- Azure RBAC for resource access (Contributor role for team, Reader for observers)
- AI Search admin keys stored in Key Vault, query keys distributed for read-only access
- PostgreSQL credentials in Key Vault, rotated manually for MVP

---

## 6. Dependencies — What the Team Needs from Infra

| Team Member | What They Need | When | How Delivered |
|---|---|---|---|
| **Kane** (Search/Retrieval) | AI Search endpoint, admin key, service name | Step 0 (Day 1) | Bicep outputs + Key Vault |
| **Ripley** (Dev Lead) | PostgreSQL connection string | Step 0 (Day 1) | Bicep outputs + Key Vault |
| **Dallas** (Ingestion) | Blob Storage connection string, container names | Step 0 (Day 1) | Bicep outputs + Key Vault |
| **Lambert** (API) | Key Vault URI, App Insights connection string | Step 0 (Day 1) | Bicep outputs |
| **Ash** (Frontend) | App Insights instrumentation key | Phase 2 | Bicep outputs |
| **Parker** (Eval) | PostgreSQL access for eval results, Blob for datasets | Step 0 (Day 1) | Bicep outputs + Key Vault |

**Key point:** Step 0 unblocks the entire team. Every developer gets connection info from Bicep deployment outputs and Key Vault. No one is blocked on infrastructure after Step 0 completes.

---

## 7. Aspire Orchestration

**Full design:** [docs/plan/aspire-integration.md](aspire-integration.md)

The project uses .NET Aspire as its local development orchestrator. Aspire does **not** provision Azure resources — that remains Bicep's job. Aspire's role is:

- **Dev-time process orchestration:** `aspire start` launches the FastAPI backend (uvicorn) and Vite dev server (React) together, with service discovery wired automatically.
- **Environment variable injection:** Aspire injects connection strings, API keys, and service discovery URLs into all processes. In Azure mode, it injects the connection strings from `infra/main.bicep` outputs.
- **Observability:** The Aspire Dashboard is the primary local debugging interface. All OTel traces, metrics, and logs from the Python backend and CLI pipeline flow to the dashboard via OTLP. In Azure mode, telemetry also flows to Application Insights (from `infra/main.bicep`'s App Insights resource).

**Key points for infra:**
- `infra/main.bicep` outputs (search endpoint, Key Vault URI, App Insights connection string, etc.) feed into Aspire's Azure mode parameters.
- No Bicep changes needed for Aspire — it's a dev tool, not a deployed resource.
- The AppHost lives in `apphost/apphost.ts` (TypeScript, to match the Python + JS project).

**Added:** 2026-05-14

---

## 8. File Structure

```
infra/
  main.bicep            # Step 0 foundation template
  main.bicepparam       # Default parameters
  modules/              # Future: per-resource modules as complexity grows
  README.md             # Future: deployment instructions
apphost/
  apphost.ts            # Aspire AppHost (TypeScript)
  package.json          # AppHost dependencies
aspire.config.json      # Points Aspire CLI to apphost/
```

---

## 8. Operational Runbook (MVP)

### Deploy
```bash
az group create --name rg-codesearch-dev --location eastus2
az deployment group create -g rg-codesearch-dev -f infra/main.bicep -p infra/main.bicepparam
```

### Tear Down (save costs overnight/weekend)
```bash
# Stop PostgreSQL (keeps data, stops billing compute)
az postgres flexible-server stop --resource-group rg-codesearch-dev --name <server-name>

# Restart when needed
az postgres flexible-server start --resource-group rg-codesearch-dev --name <server-name>
```

### Full Teardown
```bash
az group delete --name rg-codesearch-dev --yes --no-wait
```

### View Outputs
```bash
az deployment group show -g rg-codesearch-dev -n main --query properties.outputs
```
