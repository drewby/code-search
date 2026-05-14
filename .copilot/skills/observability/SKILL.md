---
name: "observability"
description: "Standards for structured logging, metrics, and distributed tracing using OpenTelemetry across the code-search pipeline."
domain: "observability, monitoring, telemetry"
confidence: "medium"
license: MIT
---

# Observability Standards

Standards for structured logs, metrics, and distributed traces using OpenTelemetry. Applies to all Python code in this project — pipeline stages, API endpoints, and CLI commands.

---

## 1. OpenTelemetry as the Foundation

**Rule:** All telemetry flows through OpenTelemetry SDKs. Never write directly to Application Insights, stdout JSON, or custom logging — instrument via OTel and let exporters handle the destination.

**Why:** The project runs in two modes (local SQLite and Azure). OTel abstracts the backend — console exporter locally, Azure Monitor exporter when deployed.

**Setup:**

```python
from opentelemetry import trace, metrics
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.metrics import MeterProvider

# Each module gets its own tracer and meter
tracer = trace.get_tracer("codesearch.pipeline")
meter = metrics.get_meter("codesearch.pipeline")
```

**Exporters by mode:**

| Mode | Traces | Metrics | Logs |
|------|--------|---------|------|
| Local | Console / OTLP to local collector | Console / Prometheus | Console (structured JSON) |
| Azure | Azure Monitor exporter → App Insights | Azure Monitor exporter | Azure Monitor exporter → Log Analytics |

**Sampling:** 100% — capture every trace. This is an experimentation platform, not a high-traffic production service. Every pipeline run and query matters for debugging and comparison.

Configure exporters at startup in `cli.py` or `app.py` — never inside individual modules.

---

## 2. Structured Logging

**Rule:** Use `structlog` or Python `logging` with OTel integration. Every log line is JSON with trace context.

**Required fields on every log entry:**

```json
{
  "timestamp": "2026-05-14T10:30:00Z",
  "level": "info",
  "message": "chunks_created",
  "trace_id": "abc123",
  "span_id": "def456",
  "service": "codesearch",
  "component": "chunker",
  "attributes": {}
}
```

**Naming convention:** Use snake_case for log event names. Use dot-separated hierarchy for component names: `codesearch.pipeline.chunker`, `codesearch.api.query`, `codesearch.eval.harness`.

**Log levels:**

| Level | When |
|-------|------|
| `ERROR` | Something failed and needs attention — API errors, index write failures, unhandled exceptions |
| `WARNING` | Recoverable issue — cache miss, retry, skipped file, rate limit hit |
| `INFO` | Normal operation milestones — stage started/completed, pipeline run started/finished, query served |
| `DEBUG` | Detailed internals — individual chunk processing, embedding batch details, cache lookups |

**Anti-patterns:**
- Never log secrets, API keys, or connection strings — even at DEBUG level
- Never use print() — use the configured logger
- Never log raw exception tracebacks at INFO — use ERROR with `exc_info=True`
- Never log per-item at INFO in a loop (e.g., per-chunk) — use DEBUG, then summarize at INFO when the stage completes

---

## 3. Metrics

**Rule:** Use OTel Metrics API. Define metrics at module level, record in functions.

### 3.1 Naming Convention

Follow OpenTelemetry semantic conventions:

```
codesearch.<component>.<metric_name>
```

- Use dots as separators
- Use snake_case for metric names
- Units in the metric name suffix: `_seconds`, `_bytes`, `_count`

### 3.2 Required Metrics

**Pipeline metrics (Parker's domain):**

| Metric | Type | Unit | Description |
|--------|------|------|-------------|
| `codesearch.pipeline.files_processed` | Counter | count | Files processed per run |
| `codesearch.pipeline.files_skipped` | Counter | count | Files filtered out |
| `codesearch.pipeline.chunks_created` | Counter | count | Chunks produced by chunker |
| `codesearch.pipeline.embeddings_computed` | Counter | count | New embedding API calls |
| `codesearch.pipeline.embeddings_cached` | Counter | count | Embedding cache hits |
| `codesearch.pipeline.summaries_computed` | Counter | count | New LLM summary calls |
| `codesearch.pipeline.summaries_cached` | Counter | count | Summary cache hits |
| `codesearch.pipeline.stage_duration_seconds` | Histogram | seconds | Duration per pipeline stage |
| `codesearch.pipeline.embedding_tokens` | Counter | count | Tokens sent to embedding API |
| `codesearch.pipeline.embedding_cost_usd` | Counter | USD | Estimated embedding cost |
| `codesearch.pipeline.run_duration_seconds` | Histogram | seconds | Total pipeline run duration |

**Query metrics (Kane + Lambert's domain):**

| Metric | Type | Unit | Description |
|--------|------|------|-------------|
| `codesearch.query.duration_seconds` | Histogram | seconds | End-to-end query latency |
| `codesearch.query.embed_duration_seconds` | Histogram | seconds | Query embedding time |
| `codesearch.query.retrieve_duration_seconds` | Histogram | seconds | Retrieval stage time |
| `codesearch.query.rerank_duration_seconds` | Histogram | seconds | Reranking stage time |
| `codesearch.query.results_count` | Histogram | count | Results returned per query |
| `codesearch.query.total` | Counter | count | Total queries served |

**Index metrics (Parker + Brett's domain):**

| Metric | Type | Unit | Description |
|--------|------|------|-------------|
| `codesearch.index.documents_written` | Counter | count | Documents upserted to index |
| `codesearch.index.documents_deleted` | Counter | count | Documents removed from index |
| `codesearch.index.batch_errors` | Counter | count | Failed batch operations |
| `codesearch.index.write_duration_seconds` | Histogram | seconds | Index write batch duration |

### 3.3 Attributes (Dimensions)

Use consistent attribute names for slicing:

| Attribute | Values | Applied To |
|-----------|--------|------------|
| `repo_id` | repo identifier | Pipeline, index metrics |
| `language` | python, typescript, etc. | Pipeline metrics |
| `strategy` | strategy_id | All stage metrics |
| `backend` | `azure_ai_search`, `sqlite` | Query, index metrics |
| `stage` | sync, chunk, summarize, embed, write | Pipeline stage metrics |
| `embedding_model` | model identifier | Embedding metrics |
| `cache_status` | `hit`, `miss` | Embedding, summary metrics |

---

## 4. Distributed Tracing

**Rule:** Create spans for every meaningful operation. Use OTel context propagation so traces flow across pipeline stages and API calls.

### 4.1 Span Hierarchy

```
codesearch.pipeline.run                          # root span for a pipeline run
├── codesearch.pipeline.sync                     # repo sync stage
│   └── codesearch.pipeline.sync.repo            # per-repo sync
├── codesearch.pipeline.chunk                    # chunking stage
│   └── codesearch.pipeline.chunk.file           # per-file chunking
├── codesearch.pipeline.summarize                # summarization stage
│   └── codesearch.pipeline.summarize.batch      # per-batch LLM call
├── codesearch.pipeline.embed                    # embedding stage
│   └── codesearch.pipeline.embed.batch          # per-batch API call
└── codesearch.pipeline.write                    # index write stage
    └── codesearch.pipeline.write.batch          # per-batch upsert

codesearch.query                                 # root span for a query
├── codesearch.query.embed                       # embed the query
├── codesearch.query.retrieve                    # retrieval stage
│   ├── codesearch.query.retrieve.bm25           # BM25 sub-retrieval
│   └── codesearch.query.retrieve.vector         # vector sub-retrieval
├── codesearch.query.fuse                        # RRF fusion
└── codesearch.query.rerank                      # reranking stage
```

### 4.2 Baggage Propagation

Use OTel baggage for run-level context that every span in a pipeline run should carry — without passing attributes explicitly through every function call.

```python
from opentelemetry import baggage, context

# At pipeline run start — set once, propagates to all child spans
ctx = baggage.set_baggage("run_id", run.run_id)
ctx = baggage.set_baggage("repo_id", repo.repo_id, context=ctx)
ctx = baggage.set_baggage("config_hash", config.hash(), context=ctx)
token = context.attach(ctx)

try:
    # All spans created during this pipeline run inherit baggage
    run_pipeline_stages(...)
finally:
    context.detach(token)
```

**Baggage fields (set at pipeline run start):**

| Key | Source | Purpose |
|-----|--------|--------|
| `run_id` | `IndexingRun.run_id` | Correlate all spans in a pipeline run |
| `repo_id` | Current repo being processed | Slice metrics by repo |
| `config_hash` | SHA of resolved pipeline config | Link traces to experiment config |
| `backend` | `sqlite` or `azure_ai_search` | Track which backend is active |

**Reading baggage in any span:**

```python
run_id = baggage.get_baggage("run_id")
```

A span processor can auto-copy baggage entries to span attributes so they appear in App Insights without manual `set_attribute` calls on every span.

### 4.3 Span Attributes

Every span MUST include stage-specific attributes in addition to baggage-propagated context:

```python
with tracer.start_as_current_span("codesearch.pipeline.chunk.file") as span:
    span.set_attribute("file_path", file_path)
    span.set_attribute("language", language)
    span.set_attribute("strategy", chunker.strategy_id)
    # run_id, repo_id, config_hash come from baggage automatically
    # ... do work ...
    span.set_attribute("chunks_created", len(chunks))
```

### 4.4 Error Recording

```python
try:
    result = embedder.embed(texts, config)
except Exception as e:
    span.set_status(trace.StatusCode.ERROR, str(e))
    span.record_exception(e)
    raise
```

Always re-raise after recording — tracing is observation, not error handling.

---

## 5. Implementation Pattern

**Use this pattern for instrumenting any pipeline stage:**

```python
from opentelemetry import trace, metrics

tracer = trace.get_tracer("codesearch.pipeline")
meter = metrics.get_meter("codesearch.pipeline")

# Define metrics at module level
chunks_counter = meter.create_counter(
    "codesearch.pipeline.chunks_created",
    description="Number of chunks produced",
)
stage_duration = meter.create_histogram(
    "codesearch.pipeline.stage_duration_seconds",
    unit="s",
    description="Duration of pipeline stage",
)

def chunk_file(file_path: str, content: str, language: str, config: dict) -> list[Chunk]:
    with tracer.start_as_current_span("codesearch.pipeline.chunk.file") as span:
        span.set_attribute("file_path", file_path)
        span.set_attribute("language", language)
        span.set_attribute("strategy", config["strategy"])

        start = time.monotonic()
        chunks = _do_chunking(file_path, content, language, config)
        duration = time.monotonic() - start

        span.set_attribute("chunks_created", len(chunks))
        chunks_counter.add(len(chunks), {"repo_id": config["repo_id"], "language": language})
        stage_duration.record(duration, {"stage": "chunk", "strategy": config["strategy"]})

        logger.info("file_chunked", file_path=file_path, chunks=len(chunks), duration_s=round(duration, 3))
        return chunks
```

---

## 6. Pipeline Event System Integration

The pipeline emits events for the UI (via EventSink). Telemetry and events are complementary:

| Concern | Mechanism | Consumer |
|---------|-----------|----------|
| Real-time UI progress | EventSink (SSE/WebSocket) | Frontend pipeline visualization |
| Operational monitoring | OTel metrics + traces | Azure Monitor / local console |
| Debugging | OTel traces + structured logs | Developer |
| Cost tracking | OTel metrics (tokens, API calls) | Brett's cost dashboard |
| Eval comparison | Stored metrics in metadata DB | Kane's eval harness |

**Rule:** Events and telemetry are emitted independently. A pipeline stage emits an event for the UI AND records a span/metric for observability. Don't couple them.

---

## 7. Local vs. Azure Telemetry Configuration

```python
# In cli.py or app.py startup
def configure_telemetry(mode: str):
    if mode == "local":
        # Console exporter — prints spans and metrics to stdout
        trace.set_tracer_provider(TracerProvider(
            resource=resource,
            sampler=ALWAYS_ON,
        ))
        trace.get_tracer_provider().add_span_processor(
            SimpleSpanProcessor(ConsoleSpanExporter())
        )
    elif mode == "azure":
        # Azure Monitor exporter — sends to Application Insights
        from azure.monitor.opentelemetry.exporter import (
            AzureMonitorTraceExporter,
            AzureMonitorMetricExporter,
        )
        trace.set_tracer_provider(TracerProvider(resource=resource))
        trace.get_tracer_provider().add_span_processor(
            BatchSpanProcessor(AzureMonitorTraceExporter(
                connection_string=os.environ["APPLICATIONINSIGHTS_CONNECTION_STRING"]
            ))
        )
```

**Rule:** Module code never imports exporters. Exporter setup is a startup concern only.

---

## 8. Dependencies

Add to `pyproject.toml`:

```toml
[project.dependencies]
opentelemetry-api = ">=1.20"
opentelemetry-sdk = ">=1.20"
opentelemetry-exporter-console = ">=0.41b0"      # local mode
azure-monitor-opentelemetry-exporter = ">=1.0"    # azure mode
opentelemetry-instrumentation-fastapi = ">=0.41b0" # auto-instrument API
opentelemetry-instrumentation-requests = ">=0.41b0" # auto-instrument HTTP calls
```

---

## 9. Azure Monitor Dashboards (KQL)

Brett owns the dashboards. These KQL queries go into an Azure Monitor Workbook or Log Analytics saved queries.

### Pipeline Run Overview

```kql
// Pipeline run durations and throughput (last 7 days)
dependencies
| where name startswith "codesearch.pipeline.run"
| where timestamp > ago(7d)
| extend run_id = tostring(customDimensions.run_id),
         repo_id = tostring(customDimensions.repo_id),
         backend = tostring(customDimensions.backend)
| summarize
    avg_duration_s = avg(duration / 1000),
    max_duration_s = max(duration / 1000),
    runs = dcount(run_id)
    by repo_id, backend, bin(timestamp, 1d)
| order by timestamp desc
```

### Embedding Cost Tracking

```kql
// Embedding API tokens consumed and estimated cost per run
customMetrics
| where name == "codesearch.pipeline.embedding_tokens"
| where timestamp > ago(7d)
| extend run_id = tostring(customDimensions.run_id),
         model = tostring(customDimensions.embedding_model)
| summarize
    total_tokens = sum(value),
    batches = count()
    by run_id, model, bin(timestamp, 1h)
| extend estimated_cost_usd = case(
    model == "text-embedding-3-small", total_tokens * 0.00000002,
    model == "text-embedding-3-large", total_tokens * 0.00000013,
    model startswith "voyage", total_tokens * 0.00000006,
    total_tokens * 0.0000001
)
| order by timestamp desc
```

### Cache Hit Rates

```kql
// Embedding and summary cache effectiveness
customMetrics
| where name in ("codesearch.pipeline.embeddings_computed",
                 "codesearch.pipeline.embeddings_cached",
                 "codesearch.pipeline.summaries_computed",
                 "codesearch.pipeline.summaries_cached")
| where timestamp > ago(7d)
| extend metric_type = case(
    name has "embedding", "embedding",
    name has "summar", "summary",
    "other"),
    cache_status = iff(name has "cached", "hit", "miss")
| summarize total = sum(value) by metric_type, cache_status, bin(timestamp, 1d)
| evaluate pivot(cache_status, sum(total))
| extend hit_rate = round(100.0 * hit / (hit + miss), 1)
| order by timestamp desc
```

### Query Latency Percentiles

```kql
// P50, P95, P99 query latency by retrieval strategy
requests
| where name == "POST /api/query"
| where timestamp > ago(7d)
| extend strategy = tostring(customDimensions.retriever_strategy),
         backend = tostring(customDimensions.backend)
| summarize
    p50 = percentile(duration, 50),
    p95 = percentile(duration, 95),
    p99 = percentile(duration, 99),
    count = count()
    by strategy, backend, bin(timestamp, 1h)
| order by timestamp desc
```

### Error Rate by Stage

```kql
// Pipeline stage error rates
exceptions
| where customDimensions.component startswith "codesearch"
| where timestamp > ago(7d)
| extend stage = tostring(customDimensions.component),
         run_id = tostring(customDimensions.run_id)
| summarize errors = count(), affected_runs = dcount(run_id)
    by stage, bin(timestamp, 1d)
| order by errors desc
```

---

## 10. Checklist — Before Merging Code

- [ ] Every new pipeline stage has a span wrapping its main function
- [ ] Every new API endpoint is covered by FastAPI auto-instrumentation
- [ ] Counters exist for items processed, cached, and errored
- [ ] Histograms exist for durations (stage, query, batch)
- [ ] Attributes use the standard names from Section 3.3
- [ ] No secrets in log output or span attributes
- [ ] No per-item INFO logging in loops (use DEBUG, summarize at INFO)
- [ ] Exporters are configured only at startup, not in module code
- [ ] Both local (console) and Azure (App Insights) modes tested
