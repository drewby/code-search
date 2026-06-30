# Code Search

Embedding-powered semantic code search with hybrid retrieval, code-aware chunking, and a built-in evaluation harness.

## Features

- **Hybrid search** — combines vector similarity with keyword matching (RRF fusion)
- **Code-aware chunking** — tree-sitter-based function-level splitting that respects AST boundaries
- **Summary enrichment** — LLM-generated natural-language descriptions of code chunks for conceptual retrieval
- **Cross-encoder reranking** — optional reranker stage for precision improvement
- **Pluggable embedders** — OpenAI, Azure OpenAI, or bring your own
- **Evaluation harness** — MRR/NDCG metrics with a curated dataset for measuring retrieval quality
- **Experiment framework** — run controlled experiments, track configs, compare results
- **Dashboard UI** — React frontend with pipeline status, search, eval results, and data explorer
- **Local-first** — SQLite storage, runs entirely on your machine; Azure is optional

## Architecture

The system follows a pipeline architecture with swappable strategy interfaces at each stage:

```
Sync → Chunk → Enrich → Embed → Index → Retrieve → Rank
```

Each stage is independently configurable via YAML. See [docs/plan/architecture.md](docs/plan/architecture.md) for full details.

## Getting Started

### Prerequisites

- Python 3.12+
- Node.js 18+ (for the frontend)
- [just](https://github.com/casey/just) task runner
- An OpenAI API key **or** Azure OpenAI endpoint

### Install

```bash
git clone https://github.com/your-org/code-search.git
cd code-search

# Create virtualenv and install dependencies
just setup

# Install frontend dependencies
cd frontend && npm install && cd ..
```

### Configure

```bash
cp .env.example .env
# Edit .env — set OPENAI_API_KEY (or Azure OpenAI vars)
```

### Run

```bash
# Index sample repos (pallets/click, tiangolo/fastapi)
just smoke

# Start the dashboard (API + frontend on port 8000)
just run

# Start frontend dev server with HMR (port 5173)
just frontend
```

### Verify

```bash
# Run evaluation harness
just eval

# Run tests
just test
```

## Task Runner

All commands are managed via `just`. Run `just --list` for the full list.

| Command | Description |
|---------|-------------|
| `just run` | Start dashboard on port 8000 |
| `just stop` | Stop the dashboard |
| `just smoke` | Run smoke-test indexing pipeline |
| `just index` | Run indexing with current config |
| `just eval` | Run the evaluation harness |
| `just test` | Run pytest |
| `just lint` | Run ruff linter |
| `just fmt` | Format code with ruff |
| `just frontend` | Vite dev server (HMR, port 5173) |
| `just setup` | Install/sync Python dependencies |
| `just status` | Show dashboard and data status |

## Deploy to Azure

Infrastructure is defined in Bicep templates under `infra/`:

```bash
# Deploy foundation resources
az deployment group create \
  --resource-group rg-codesearch-dev \
  --template-file infra/main.bicep \
  --parameters infra/main.bicepparam

# Collect env vars from deployed infra
just collect-env
```

See [docs/plan/infrastructure.md](docs/plan/infrastructure.md) for resource details.

## Configuration

YAML config files live in `configs/`. Each config specifies repos, chunking strategy, enrichments, embedder, and index target:

| Config | Purpose |
|--------|---------|
| `smoke-test.yaml` | Default — indexes sample repos for quick testing |
| `local-default.yaml` | Clean template for fresh runs |
| `exp-summary-enrichment.yaml` | Summary enrichment experiment |
| `exp7-code-reranker.yaml` | Cross-encoder reranking experiment |

Pass a config to any command: `just run configs/local-default.yaml`

## Project Structure

```
src/codesearch/       # Core library
  chunkers/           # Chunking strategies (tree-sitter, fixed-size)
  embedders/          # Embedding providers (OpenAI, Azure)
  enrichers/          # Enrichment stages (summary, identity)
  search/             # Retrieval and ranking
  server/             # FastAPI backend + API routes
  eval/               # Evaluation harness (MRR, NDCG)
  index/              # Index writers (SQLite, Azure AI Search)
configs/              # Pipeline configuration files
experiments/          # Experiment scripts and reports
frontend/             # React + Vite dashboard UI
eval/                 # Evaluation dataset
infra/                # Azure Bicep templates
docs/plan/            # Design documents
```

## Experiments

The `experiments/` directory contains reproducible experiment scripts that test specific retrieval improvements:

- **exp6** — Summary enrichment (LLM-generated descriptions)
- **exp7** — Cross-encoder reranking

Each experiment produces a report in `experiments/reports/`. See [docs/plan/experiments.md](docs/plan/experiments.md) for the experiment framework.

## Contributing

1. Fork the repo and create a feature branch
2. Run `just setup` to install dependencies
3. Make your changes with tests
4. Run `just lint` and `just test`
5. Submit a pull request

Please keep PRs focused on a single change. For larger features, open an issue first to discuss.

## License

MIT
