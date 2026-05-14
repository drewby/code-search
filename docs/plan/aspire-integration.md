# Code Search MVP — Aspire Integration Design

**Author:** Brett (Infrastructure / Platform Engineer)
**Date:** 2026-05-14
**Status:** Draft — pending team review
**PRD Reference:** [docs/prd-code-search-mvp.md](../prd-code-search-mvp.md)
**Architecture Reference:** [docs/plan/architecture.md](architecture.md)
**Infrastructure Reference:** [docs/plan/infrastructure.md](infrastructure.md)
**Observability Reference:** [.copilot/skills/observability/SKILL.md](../../.copilot/skills/observability/SKILL.md)

---

## 1. Why Aspire

The code-search project is a polyglot distributed app: a Python/FastAPI backend, a React/Vite frontend, and CLI pipeline tools — all needing coordinated startup, service discovery, environment variable injection, and observability. Without orchestration, every developer must manually:

1. Start uvicorn for the FastAPI backend
2. Start the Vite dev server for React
3. Set matching environment variables for both
4. Configure OpenTelemetry exporters to point somewhere useful
5. Open separate terminals, juggle ports, and hope nothing drifts

.NET Aspire solves this with a single `aspire start`. It launches all processes, wires service discovery, injects environment variables, and provides a built-in dashboard for traces, metrics, and logs — all from day one. The Aspire Dashboard replaces the need for a local Jaeger/Zipkin/Grafana stack.

**Key fit factors:**

- **TypeScript AppHost** natively supports `AddPythonApp`, `AddUvicornApp`, and `AddViteApp` — no C# ceremony needed for a Python + JS project.
- **Aspire does not replace our Bicep.** It's a dev-time orchestrator. Azure resources remain provisioned via `infra/main.bicep`. Aspire connects to them via injected connection strings.
- **OTel-native.** Aspire's dashboard is an OTLP collector. Our observability standards ([SKILL.md](../../.copilot/skills/observability/SKILL.md)) already mandate OTel — Aspire just gives us a zero-config destination for local development.

---

## 2. AppHost Design

### 2.1 Project Structure

```
code-search/
├── apphost/
│   ├── apphost.ts              # Aspire AppHost — the composition root
│   ├── package.json            # Aspire TS AppHost dependencies
│   └── tsconfig.json           # TypeScript config for AppHost
├── aspire.config.json          # Points Aspire CLI to the AppHost
├── src/
│   ├── codesearch/             # Python backend (FastAPI + CLI)
│   └── frontend/               # React/Vite frontend
├── infra/                      # Bicep (unchanged — Aspire doesn't touch this)
└── ...
```

**Decision: TypeScript AppHost (not C#).**

Rationale:
- The project has zero .NET application code. A C# AppHost would be the only .csproj in the repo, adding MSBuild, NuGet restore, and .NET SDK as dependencies for every developer.
- TypeScript AppHost has first-class support for `addUvicornApp` (Python/FastAPI) and `addViteApp` (React) — the exact two frameworks we use.
- The frontend team (Ash) and backend team (Lambert, Parker) both read TypeScript more fluently than C#.
- All Aspire CLI commands (`aspire start`, `aspire describe`, `aspire logs`) work identically with TS AppHosts.

### 2.2 aspire.config.json

At the repo root:

```json
{
  "$schema": "https://json.schemastore.org/aspire-8.0.json",
  "appHostPath": "apphost/apphost.ts"
}
```

### 2.3 AppHost Definition

```typescript
// apphost/apphost.ts
import { createBuilder } from './.modules/aspire.js';

const builder = await createBuilder();

// ─── Parameters ──────────────────────────────────────────────────────
// Mode parameter controls local vs Azure backend selection.
// Set via: aspire start -- --mode azure
// Default: "local"
const mode = builder.addParameter("mode", { default: "local" });

// ─── Python Backend (FastAPI via Uvicorn) ────────────────────────────
const backend = await builder
  .addUvicornApp("backend", "../src/codesearch", "codesearch.app:app")
  .withHttpEndpoint({ port: 8000, env: "PORT" })
  .withHttpHealthCheck("/health")
  .withEnvironment("CODESEARCH_MODE", mode)
  .withEnvironment("OTEL_SERVICE_NAME", "codesearch-backend");

// ─── React/Vite Frontend ─────────────────────────────────────────────
// AddViteApp auto-registers an HTTP endpoint and sets PORT.
// Do NOT call .withHttpEndpoint() — Vite handles it.
const frontend = await builder
  .addViteApp("frontend", "../src/frontend")
  .withReference(backend)
  .withEnvironment("VITE_API_BASE_URL", await backend.getEndpoint("http"))
  .waitFor(backend);

// ─── Azure Resources (connection references — not provisioned by Aspire) ─
// These are only injected when mode === "azure".
// The actual resources are deployed via infra/main.bicep.
//
// Connection strings come from environment variables or Key Vault.
// Aspire injects them into the backend process.

if (mode.value === "azure") {
  backend
    .withEnvironment("AZURE_SEARCH_ENDPOINT",
      builder.addParameter("azureSearchEndpoint"))
    .withEnvironment("AZURE_SEARCH_ADMIN_KEY",
      builder.addParameter("azureSearchAdminKey", { secret: true }))
    .withEnvironment("POSTGRES_CONNECTION_STRING",
      builder.addParameter("postgresConnectionString", { secret: true }))
    .withEnvironment("AZURE_STORAGE_CONNECTION_STRING",
      builder.addParameter("azureStorageConnectionString", { secret: true }))
    .withEnvironment("AZURE_KEY_VAULT_URI",
      builder.addParameter("azureKeyVaultUri"))
    .withEnvironment("APPLICATIONINSIGHTS_CONNECTION_STRING",
      builder.addParameter("appInsightsConnectionString"));
}

await builder.build().run();
```

### 2.4 Resource Summary

| Resource | Aspire Method | Port | Health Check | Notes |
|----------|---------------|------|--------------|-------|
| **backend** | `addUvicornApp` | 8000 | `/health` | FastAPI — the `codesearch serve` process |
| **frontend** | `addViteApp` | auto | — | Vite dev server — auto-registers endpoint |
| **Aspire Dashboard** | auto | 18888 (default) | — | OTel collector + trace/metric/log viewer |

### 2.5 Service Discovery

Aspire injects service discovery as environment variables. The frontend finds the backend by name:

| Variable | Injected Into | Value (example) |
|----------|---------------|-----------------|
| `services__backend__http__0` | frontend | `http://localhost:8000` |
| `VITE_API_BASE_URL` | frontend | `http://localhost:8000` (via `getEndpoint`) |

**Frontend usage:** The Vite app reads `VITE_API_BASE_URL` via `import.meta.env.VITE_API_BASE_URL` at build time. For the dev server, Vite picks up env vars on start. For production builds, use a runtime config endpoint pattern (see [javascript.md](../../.copilot/skills/aspire/javascript.md)).

**Backend usage:** The Python backend reads Aspire-injected env vars with `os.environ.get()`:

```python
import os

# Port (injected by Aspire via env: "PORT")
port = int(os.environ.get("PORT", "8000"))

# Mode (local or azure)
mode = os.environ.get("CODESEARCH_MODE", "local")

# Azure connection strings (only present in azure mode)
search_endpoint = os.environ.get("AZURE_SEARCH_ENDPOINT")
pg_conn = os.environ.get("POSTGRES_CONNECTION_STRING")
```

### 2.6 Startup Dependencies

```
frontend ──WaitFor──▶ backend
```

The `waitFor(backend)` call ensures the Vite dev server doesn't start until the FastAPI backend passes its `/health` check. This prevents the frontend from making API calls before the backend is ready.

No other WaitFor dependencies are needed — Azure resources are external and don't participate in Aspire's startup graph.

---

## 3. ServiceDefaults Equivalent for Python

.NET Aspire projects get cross-cutting concerns via the `ServiceDefaults` library: OTel, health checks, service discovery, resilience — all auto-wired. Python doesn't have this library. The backend must configure these manually.

### 3.1 OpenTelemetry Setup

The Python backend configures OTel SDK to export to the Aspire Dashboard's OTLP collector. Aspire injects the collector endpoint automatically via the `OTEL_EXPORTER_OTLP_ENDPOINT` environment variable.

```python
# src/codesearch/telemetry.py — called once at startup

import os
from opentelemetry import trace, metrics
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.sdk.resources import Resource

def configure_telemetry():
    """Configure OTel to export to Aspire Dashboard (local) and optionally App Insights (Azure)."""

    resource = Resource.create({
        "service.name": os.environ.get("OTEL_SERVICE_NAME", "codesearch-backend"),
    })

    # OTLP exporter — Aspire injects OTEL_EXPORTER_OTLP_ENDPOINT automatically
    otlp_endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")

    # Traces
    tracer_provider = TracerProvider(resource=resource)
    if otlp_endpoint:
        tracer_provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=otlp_endpoint, insecure=True))
        )
    trace.set_tracer_provider(tracer_provider)

    # Metrics
    readers = []
    if otlp_endpoint:
        readers.append(
            PeriodicExportingMetricReader(OTLPMetricExporter(endpoint=otlp_endpoint, insecure=True))
        )
    meter_provider = MeterProvider(resource=resource, metric_readers=readers)
    metrics.set_meter_provider(meter_provider)
```

**Key point:** When Aspire starts the backend, `OTEL_EXPORTER_OTLP_ENDPOINT` is set automatically (typically `http://localhost:18889`). The backend code doesn't need to know the Aspire dashboard's address — it reads the env var.

### 3.2 Dual Export (Azure Mode)

In Azure mode, telemetry flows to both the Aspire Dashboard AND Azure Monitor/Application Insights:

```python
# Additional Azure Monitor exporter (added when APPLICATIONINSIGHTS_CONNECTION_STRING is set)
from azure.monitor.opentelemetry.exporter import AzureMonitorTraceExporter, AzureMonitorMetricExporter

app_insights_conn = os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING")
if app_insights_conn:
    tracer_provider.add_span_processor(
        BatchSpanProcessor(AzureMonitorTraceExporter(connection_string=app_insights_conn))
    )
    readers.append(
        PeriodicExportingMetricReader(
            AzureMonitorMetricExporter(connection_string=app_insights_conn)
        )
    )
```

This gives us the best of both: Aspire Dashboard for real-time debugging during development, App Insights for persistent monitoring and KQL dashboards in Azure.

### 3.3 Health Check Endpoint

FastAPI must expose `/health` for Aspire readiness polling:

```python
# In the FastAPI app
from fastapi import FastAPI

app = FastAPI()

@app.get("/health")
async def health():
    return {"status": "healthy"}
```

Aspire calls this endpoint repeatedly until it returns 200. Only then does the resource transition to "Running" state, and downstream dependencies (frontend via `waitFor`) are unblocked.

**Richer health checks** (database connectivity, index availability) can be added later but are not required for Aspire integration. A simple 200 response is sufficient for orchestration readiness.

### 3.4 Summary: What Python Must Configure Manually

| Concern | .NET (auto via ServiceDefaults) | Python (manual) | Owner |
|---------|--------------------------------|-----------------|-------|
| OTel traces → Aspire Dashboard | `AddServiceDefaults()` | Configure OTLP exporter, read `OTEL_EXPORTER_OTLP_ENDPOINT` | Lambert |
| OTel metrics → Aspire Dashboard | `AddServiceDefaults()` | Configure OTLP metric exporter | Lambert |
| OTel logs → Aspire Dashboard | `AddServiceDefaults()` | Configure OTel log handler (or structured logging with trace context) | Lambert |
| Health check endpoint | Built-in middleware | `GET /health` returning 200 | Lambert |
| Service discovery | `AddServiceDiscovery()` | Read `services__<name>__http__0` env vars | Lambert |
| Connection strings | `builder.Configuration` | Read `ConnectionStrings__<name>` or custom env vars | Lambert |
| HTTP resilience | Auto retry + circuit breaker | Configure `httpx` or `aiohttp` retry policies manually (optional for MVP) | Lambert |

Reference the [observability skill](../../.copilot/skills/observability/SKILL.md) for the full OTel standards: metric names, span hierarchy, baggage propagation, and structured logging format.

---

## 4. Observability Integration

The observability standards defined in [SKILL.md](../../.copilot/skills/observability/SKILL.md) map directly to Aspire's telemetry infrastructure.

### 4.1 Local Mode: OTel → Aspire Dashboard

```
┌─────────────┐     OTLP/gRPC     ┌──────────────────┐
│  FastAPI     │ ────────────────▶ │  Aspire Dashboard │
│  backend     │                   │  (collector)       │
└─────────────┘                   │                    │
                                  │  • Traces          │
┌─────────────┐     (no OTel)     │  • Metrics         │
│  Vite        │                   │  • Structured Logs │
│  frontend    │                   └──────────────────┘
└─────────────┘

┌─────────────┐     OTLP/gRPC     ┌──────────────────┐
│  CLI         │ ────────────────▶ │  Aspire Dashboard │
│  (pipeline)  │                   │  (same collector)  │
└─────────────┘                   └──────────────────┘
```

- **Backend (FastAPI):** OTLP exporter → Aspire Dashboard collector. All traces, metrics, and logs from the observability skill standards are visible in the dashboard.
- **Frontend (Vite/React):** No server-side OTel. Browser-side telemetry is out of scope for MVP.
- **CLI pipeline:** When the AppHost is running, pipeline commands (`codesearch sync`, `codesearch index`, `codesearch eval`) also export OTel to the Aspire collector. The pipeline reads `OTEL_EXPORTER_OTLP_ENDPOINT` — if set, telemetry flows to the dashboard. If not set (pipeline run outside Aspire), telemetry falls back to console or is disabled.

**The Aspire Dashboard replaces console exporters** as the primary debugging interface for local development. Developers see distributed traces spanning pipeline stages, query execution, and API calls — all in one UI without installing Jaeger, Zipkin, or Grafana.

### 4.2 Azure Mode: OTel → Aspire Dashboard + App Insights

```
┌─────────────┐     OTLP/gRPC     ┌──────────────────┐
│  FastAPI     │ ────────────────▶ │  Aspire Dashboard │
│  backend     │                   └──────────────────┘
│              │
│              │     Azure Monitor  ┌──────────────────┐
│              │ ────────────────▶ │  Application       │
│              │     exporter       │  Insights          │
└─────────────┘                   │  (Log Analytics)   │
                                  │                    │
                                  │  → KQL dashboards  │
                                  │  → Alerts          │
                                  │  → Workbooks       │
                                  └──────────────────┘
```

- Aspire Dashboard provides real-time dev debugging (same as local).
- App Insights provides persistent monitoring, KQL queries, and the dashboards defined in the observability skill (pipeline metrics, query latency, cost tracking).
- Both exporters run simultaneously — the backend adds Azure Monitor exporters when `APPLICATIONINSIGHTS_CONNECTION_STRING` is present.

### 4.3 KQL Dashboard Mapping

The KQL dashboards referenced in the observability skill target Application Insights (Azure mode only). The metrics names are identical in both modes — they originate from the same OTel instrumentation code:

| Dashboard | OTel Metrics Used | Local Viewer | Azure Viewer |
|-----------|-------------------|--------------|--------------|
| Pipeline Health | `codesearch.pipeline.*` | Aspire Dashboard (Metrics tab) | App Insights → Workbooks |
| Query Performance | `codesearch.query.*` | Aspire Dashboard (Metrics tab) | App Insights → Workbooks |
| Cost Tracking | `codesearch.pipeline.embedding_cost_usd` | Aspire Dashboard (Metrics tab) | App Insights → KQL |
| Trace Explorer | All spans from §4 of observability skill | Aspire Dashboard (Traces tab) | App Insights → Transaction Search |

### 4.4 Pipeline CLI + Aspire Collector

When a developer runs pipeline commands while the AppHost is running:

```bash
# Terminal 1: Aspire is running
aspire start

# Terminal 2: Run pipeline — telemetry flows to Aspire Dashboard
export OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:18889
codesearch index --config config.yaml
```

The pipeline's OTel setup reads `OTEL_EXPORTER_OTLP_ENDPOINT` and exports traces/metrics to the Aspire collector. This means pipeline run traces appear alongside API traces in the dashboard — full visibility into the entire system from one UI.

**When the AppHost is not running:** The pipeline falls back gracefully. If `OTEL_EXPORTER_OTLP_ENDPOINT` is not set, OTel SDK silently drops telemetry (or exports to console if a console exporter is configured as fallback). No crash, no error.

---

## 5. Local vs Azure Mode

### 5.1 Mode Selection

The `CODESEARCH_MODE` environment variable controls which backends the system uses. Aspire injects it via the `mode` parameter.

| Mode | Index Backend | Metadata DB | Blob Storage | OTel Destination | Secrets |
|------|--------------|-------------|-------------|------------------|---------|
| `local` | SQLite + sqlite-vec | SQLite | Local filesystem | Aspire Dashboard | Env vars / .env file |
| `azure` | Azure AI Search | PostgreSQL | Azure Blob Storage | Aspire Dashboard + App Insights | Key Vault (via env vars) |

### 5.2 Local Mode

```bash
# Just start Aspire — that's it
aspire start
```

What happens:
1. Aspire starts the FastAPI backend via uvicorn on port 8000.
2. Aspire starts the Vite dev server (auto-assigned port).
3. `CODESEARCH_MODE=local` is injected into the backend.
4. Backend uses SQLite for index and metadata — no Azure dependency.
5. OTel traces/metrics flow to the Aspire Dashboard.
6. Frontend discovers backend via `VITE_API_BASE_URL`.

**No Azure resources, no connection strings, no Key Vault access needed.** A developer clones the repo, runs `aspire start`, and has a working system with full observability.

### 5.3 Azure Mode

```bash
# Option A: Set mode via parameter
aspire start -- --mode azure \
  --azureSearchEndpoint "https://search-codesearch-dev.search.windows.net" \
  --azureSearchAdminKey "..." \
  --postgresConnectionString "..." \
  --azureStorageConnectionString "..." \
  --azureKeyVaultUri "https://kv-codesearch-dev.vault.azure.net/" \
  --appInsightsConnectionString "..."

# Option B: Use environment variables (Aspire reads them as parameter defaults)
export AZURE_SEARCH_ENDPOINT="https://search-codesearch-dev.search.windows.net"
export AZURE_SEARCH_ADMIN_KEY="..."
# ... etc
aspire start -- --mode azure
```

What happens:
1. Same as local — FastAPI + Vite dev server start.
2. `CODESEARCH_MODE=azure` is injected into the backend.
3. Azure connection strings injected as environment variables.
4. Backend uses Azure AI Search, PostgreSQL, Blob Storage.
5. OTel traces/metrics flow to both Aspire Dashboard AND App Insights.

**The application code is identical in both modes.** The only difference is configuration. The backend's strategy pattern selects `SQLiteWriter` or `AzureSearchWriter` based on `CODESEARCH_MODE`.

### 5.4 Mode Comparison

| Aspect | Local | Azure |
|--------|-------|-------|
| First-run setup | `aspire start` | Deploy Bicep + configure secrets + `aspire start -- --mode azure` |
| Index backend | SQLite + sqlite-vec | Azure AI Search |
| Metadata store | SQLite | PostgreSQL |
| Embedding API | OpenAI API (direct, API key) | Azure OpenAI or OpenAI API |
| Cost | $0 (except embedding API calls) | ~$70–90/month (Bicep resources) |
| Observability | Aspire Dashboard | Aspire Dashboard + App Insights |
| Suitable for | Development, initial experiments | Full experiments, team-shared data, production-path testing |

---

## 6. Phasing

### 6.1 Integration with Existing Roadmap

Aspire is a **dev-time orchestration tool** — it wraps existing processes, it doesn't change them. This means it can be introduced early without disrupting pipeline or application development.

| Roadmap Phase | Aspire Work | Benefit |
|---------------|-------------|---------|
| **Phase 1 (Week 1)** | Brett creates AppHost, `aspire.config.json`. Lambert adds `/health` to FastAPI and configures OTLP exporter. | From day one, `aspire start` launches the full dev environment. OTel traces are visible in the Aspire Dashboard. |
| **Phase 1 (Week 2)** | Ash configures Vite app to work with Aspire service discovery. Parker ensures pipeline CLI reads `OTEL_EXPORTER_OTLP_ENDPOINT`. | Frontend + backend work together via `aspire start`. Pipeline traces appear in dashboard. |
| **Phase 2 (Week 3)** | Brett adds Azure mode parameters to AppHost. Backend connects to Azure resources via Aspire-injected env vars. | Team can switch between local and Azure with a parameter change. |
| **Phase 3+** | No Aspire changes needed — the orchestration is stable. AppHost only changes if new services are added. | Aspire is maintenance-free once set up. |

### 6.2 Aspire Setup as a Week 1 Task

**Recommended addition to Phase 1, Week 1:**

| Task | Owner | Dependencies | Deliverable |
|------|-------|-------------|-------------|
| Create TypeScript AppHost with backend + frontend resources | Brett | Repo structure exists | `apphost/apphost.ts`, `aspire.config.json` |
| Add `/health` endpoint to FastAPI | Lambert | FastAPI app skeleton | `GET /health` returns 200 |
| Configure OTLP exporter in Python backend | Lambert | OTel SDK in dependencies | Traces/metrics flow to Aspire Dashboard |
| Verify Vite dev server works under Aspire | Ash | Frontend project initialized | `aspire start` launches both services |
| Configure pipeline CLI to export OTel when `OTEL_EXPORTER_OTLP_ENDPOINT` is set | Parker | Pipeline CLI skeleton | Pipeline traces appear in Aspire Dashboard |

**Why Week 1:** The AppHost is ~30 lines of TypeScript. The `/health` endpoint is 3 lines of Python. The OTLP exporter setup is a one-time configuration. Total effort: less than a day across the team. The payoff is immediate — every developer gets `aspire start` and the Aspire Dashboard from their first pipeline run.

---

## 7. Team Responsibilities

| Person | Action Items | When |
|--------|-------------|------|
| **Brett** | Create `apphost/apphost.ts`, `aspire.config.json`, `apphost/package.json`. Add Azure mode parameters. Maintain the AppHost as resources evolve. | Week 1 (initial), ongoing |
| **Lambert** | Add `GET /health` endpoint to FastAPI. Configure OTel SDK with OTLP exporter (read `OTEL_EXPORTER_OTLP_ENDPOINT`). Read Aspire-injected env vars for connection strings and service discovery. | Week 1 |
| **Ash** | Ensure Vite dev server picks up `VITE_API_BASE_URL` from Aspire. Verify React app discovers backend via service discovery env var. | Week 1–2 |
| **Parker** | Ensure pipeline CLI (`codesearch sync`, `codesearch index`) reads `OTEL_EXPORTER_OTLP_ENDPOINT` and exports OTel when set. No changes to pipeline logic. | Week 1–2 |
| **Kane** | No changes required. Eval harness observability is handled by the same OTel setup Parker configures for the pipeline. | — |
| **Dallas** | Update roadmap with Aspire setup tasks in Week 1. Track Aspire integration as a dependency for observability. | Week 1 |

---

## 8. What Aspire Does NOT Do

To avoid confusion — Aspire's boundaries:

| Concern | Aspire's Role | Our Solution |
|---------|---------------|-------------|
| **Azure resource provisioning** | None — Aspire doesn't deploy Azure resources | `infra/main.bicep` (Brett's Bicep) |
| **Production deployment** | Aspire generates Dockerfiles, but we're not deploying via Aspire | Future: Container Apps via Bicep (Phase 3 of infra plan) |
| **Application logic** | None — Aspire is purely orchestration | Python backend, React frontend |
| **Test execution** | None | `pytest`, eval harness (Kane) |
| **CI/CD** | None | GitHub Actions (future) |
| **Secret management** | Injects env vars — doesn't store secrets | Key Vault (Azure mode), `.env` files (local mode) |

---

## 9. Risks and Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| TypeScript AppHost is newer than C# AppHost — fewer community examples | Low | Our AppHost is simple (~30 lines). The TS API mirrors C# exactly per the Aspire skill docs. |
| Aspire CLI not installed on developer machines | Medium | Document install in README. `aspire doctor` validates the environment. |
| OTLP exporter adds startup latency to Python | Low | BatchSpanProcessor is async — negligible impact. Disable if measurably slow. |
| Vite `import.meta.env` bakes variables at build time | Medium | In dev mode, Vite reads env vars on start (not build). For production, use runtime config endpoint pattern. |
| Pipeline CLI runs outside Aspire miss telemetry | Low | Acceptable — `OTEL_EXPORTER_OTLP_ENDPOINT` is optional. Document that running under Aspire gives richer debugging. |

---

## 10. Open Questions

1. **Aspire parameters vs `.env` file for Azure secrets:** Should Azure mode connection strings come from Aspire parameters (CLI flags), a `.env` file, or Key Vault CLI (`az keyvault secret show`)? Recommendation: `.env` file in dev, Key Vault in CI/CD.
2. **Pipeline CLI as an Aspire resource:** Should `codesearch index` be registered as a separate Aspire resource (background worker) or remain a manual CLI command? Recommendation: Keep it CLI-driven for now. Register as an Aspire resource only if we need Aspire to manage its lifecycle.
3. **Hot reload:** Uvicorn supports `--reload` for development. Does Aspire's `addUvicornApp` pass `--reload` by default? Need to verify — if not, add `--reload` via `withArgs`.

---
