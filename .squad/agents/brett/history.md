# Brett — History

## Project Context

**Project:** code-search — A code search system with embedding pipelines, vector search, hybrid retrieval, and Azure infrastructure.
**User:** Drew Robbins
**Role:** Infra / Platform Engineer — Azure IaC, Container Apps, Service Bus, AI Search, monitoring, cost

## Learnings

### 2026-05-12 — Step 0 Foundation Bicep + Infrastructure Plan

**Deliverables created:**
- `docs/plan/infrastructure.md` — Full infrastructure plan with phased deployment, cost estimates, SKU rationale, security baseline, and team dependency map.
- `infra/main.bicep` — Step 0 Bicep template deploying 14 resources: AI Search (Basic), PostgreSQL Flexible Server (B1ms), Storage Account (Standard LRS), Key Vault, Log Analytics, Application Insights, plus blob containers, firewall rules, database, and Key Vault secrets.
- `infra/main.bicepparam` — Parameterized defaults for dev environment. PostgreSQL password sourced from `CODESEARCH_PG_PASSWORD` env var.

**Architecture decisions:**
- AI Search Basic (not Free): Kane needs multiple indexes for A/B experimentation and shadow indexing. Free tier limits to 3 indexes / 50 MB.
- PostgreSQL B1ms: Smallest Flexible Server SKU. Metadata-only DB — search index is in AI Search, not Postgres.
- Key Vault with RBAC authorization (not access policies): Modern best practice, works with managed identities.
- Soft delete on Key Vault set to 7 days (minimum) — keeps MVP cleanup easy.
- All secrets (PG connection string, Search admin key, Storage connection string) auto-stored in Key Vault at deploy time.
- Storage Account: `allowBlobPublicAccess: false`, `supportsHttpsTrafficOnly: true`, TLS 1.2 minimum.
- Bicep compiles clean to 14 ARM resources. Validated with `az bicep build`.

**Key file paths:**
- Infrastructure plan: `docs/plan/infrastructure.md`
- Bicep template: `infra/main.bicep`
- Bicep parameters: `infra/main.bicepparam`

**User preferences:**
- Drew wants incremental deployment — prove we can deploy first, add services over time.
- "Step 0" nomenclature for the foundation deploy.

### 2026-05-14 — Aspire Integration Design Doc

**Deliverables created:**
- `docs/plan/aspire-integration.md` — Full design doc for .NET Aspire orchestration of the code-search system. Covers AppHost design (TypeScript), ServiceDefaults equivalent for Python, observability integration, local vs Azure mode switching, phasing, and team responsibilities.
- Updated `docs/plan/infrastructure.md` — Added Section 7 (Aspire Orchestration) pointing to the full design doc, and updated file structure to include `apphost/` directory.

**Architecture decisions:**
- TypeScript AppHost (not C#): The project has zero .NET app code. TS AppHost natively supports `addUvicornApp` (FastAPI) and `addViteApp` (React) without MSBuild/.csproj overhead.
- Aspire does NOT provision Azure resources — Bicep remains the IaC tool. Aspire connects to existing Azure resources via injected environment variables.
- `CODESEARCH_MODE` parameter ("local" or "azure") controls backend selection. Local mode needs zero Azure resources; Azure mode injects connection strings from Bicep outputs.
- OTel OTLP exporter replaces console exporters locally — Aspire Dashboard becomes the primary debugging interface. In Azure mode, dual export to Aspire Dashboard + App Insights.
- Pipeline CLI reads `OTEL_EXPORTER_OTLP_ENDPOINT` when set, enabling pipeline traces in the Aspire Dashboard. Falls back gracefully when Aspire isn't running.
- Aspire integration is Week 1 work — minimal effort (~30 lines TS AppHost, 3-line health endpoint, one-time OTel config) with immediate observability payoff.

**Key file paths:**
- Aspire integration design: `docs/plan/aspire-integration.md`
- Infrastructure plan (updated): `docs/plan/infrastructure.md`
- Decision record: `.squad/decisions/inbox/brett-aspire-integration.md`
