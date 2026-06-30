# Code Search — Experimentation Workbench

A learning and experimentation project for exploring code search techniques: embeddings, retrieval strategies, chunking, enrichment, and ranking. This is **not** a production system — it's a workbench for running controlled experiments and capturing what works.

The goal: make it trivially easy to change one thing in the retrieval pipeline, measure the impact, and record what you learned.

## Getting Started

The repo includes a [dev container](.devcontainer/devcontainer.json) with all dependencies pre-installed (Python, Node, `just`, `uv`, Azure CLI). Open it in **GitHub Codespaces** or **VS Code Dev Containers** for the fastest path — no local setup needed.

```bash
just setup    # Install Python deps into virtualenv
just run      # Start dashboard on port 8000
```

Then configure your API key:

```bash
cp .env.example .env
# Set AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY (or OPENAI_API_KEY)
```

Open `http://localhost:8000`, go to the Pipeline page, and click **Run Pipeline**. It will index the sample repos (pallets/click, tiangolo/fastapi), and you can watch progress in real time. Once indexing finishes, you can search, run eval, and explore the data — all from the UI.

> **CLI alternative:** `just smoke` does the same indexing from the command line if you prefer.

<details>
<summary>Running without the dev container</summary>

You'll need Python 3.12+, Node.js 18+, and [just](https://github.com/casey/just) installed locally.

</details>

## Architecture

The system follows a pipeline with swappable strategy interfaces at each stage:

```
Sync → Chunk → Enrich → Embed → Index → Retrieve → Rank
```

Each stage is independently configurable via YAML. Swap out one piece, keep everything else the same, measure the difference. See [docs/plan/architecture.md](docs/plan/architecture.md) for full details.

## Running Experiments

This is the core of the project. Each experiment is a self-contained Python script that:

1. States a **hypothesis** (what you think will improve and why)
2. Configures a **pipeline variant** (change one thing vs the baseline)
3. Runs the pipeline + **evaluation harness** (MRR, NDCG, Recall)
4. **Compares metrics** against the baseline or previous experiment
5. **Records results** in the DB (visible in the dashboard)

### Existing experiments

| Experiment | What it tests | Script |
|---|---|---|
| EXP-6 | LLM summary enrichment — do NL descriptions of code chunks improve conceptual recall? | `experiments/exp6_summary_enrichment.py` |
| EXP-7 | Code-aware cross-encoder — does a code-trained reranker beat a general-purpose one? | `experiments/exp7_code_reranker.py` |

Run an experiment:

```bash
source .env && python3 experiments/exp6_summary_enrichment.py
```

### Adding a new experiment

1. **Create the script:** `experiments/exp{N}_{name}.py`

   Follow the pattern from exp6/exp7:
   - Docstring with hypothesis, changes vs baseline, expected outcome
   - Load config → run pipeline → run eval → compare metrics → record to DB

2. **Create a config:** `configs/exp{N}-{name}.yaml`

   Copy an existing config (e.g., `configs/exp-summary-enrichment.yaml`) and change only the thing you're testing. This keeps experiments comparable.

3. **Run pipeline + eval:**

   ```bash
   source .env && python3 experiments/exp{N}_{name}.py
   ```

   The script handles everything: indexing, evaluation, comparison, and recording.

4. **Write a report:** `experiments/reports/exp{N}-report.md`

   Document what you found — did the hypothesis hold? What surprised you? What would you try next?

### What makes a good experiment

- **Change one thing.** If you change the chunker AND the ranker, you won't know which one helped.
- **Use the same eval dataset.** The dataset in `eval/dataset.json` is the consistent benchmark.
- **Compare to a known baseline.** EXP-6 compares to the raw BM25 baseline; EXP-7 compares to EXP-6.
- **Record it.** The experiment is tracked in the DB and shows up in the dashboard's Experiments page.

## Configuration

YAML config files live in `configs/`. Each config specifies repos, chunking strategy, enrichments, embedder, and index target:

| Config | Purpose |
|--------|---------|
| `smoke-test.yaml` | Default — indexes sample repos for quick testing |
| `local-default.yaml` | Clean template for fresh runs |
| `exp-summary-enrichment.yaml` | Summary enrichment experiment config |
| `exp7-code-reranker.yaml` | Cross-encoder reranking experiment config |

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
  index/              # Index writers (SQLite)
configs/              # Pipeline configuration files
experiments/          # Experiment scripts and reports
frontend/             # React + Vite dashboard UI
eval/                 # Evaluation dataset
infra/                # Azure Bicep templates (optional)
docs/plan/            # Design documents
```

## Task Runner

All commands via `just`. Run `just --list` for the full list.

### Core commands

| Command | Description |
|---------|-------------|
| `just setup` | Install/sync Python dependencies |
| `just smoke` | Run smoke-test indexing pipeline |
| `just run` | Start dashboard on port 8000 |
| `just stop` | Stop the dashboard |
| `just eval` | Run the evaluation harness |
| `just status` | Show dashboard and data status |

### Development commands

| Command | Description |
|---------|-------------|
| `just frontend` | Vite dev server with HMR (port 5173) |
| `just index` | Run indexing with current config |
| `just test` | Run pytest |
| `just lint` | Run ruff linter |
| `just fmt` | Format code with ruff |

## Development

If you're working on the React dashboard UI:

```bash
just frontend    # Starts Vite dev server on port 5173 with HMR
```

The frontend proxies API calls to the backend on port 8000, so run `just run` in another terminal first.

## Deploy to Azure (Optional)

Infrastructure is defined in Bicep under `infra/`. This is entirely optional — the project works fully locally with SQLite.

```bash
az deployment group create \
  --resource-group rg-codesearch-dev \
  --template-file infra/main.bicep \
  --parameters infra/main.bicepparam
```

See [docs/plan/infrastructure.md](docs/plan/infrastructure.md) for details.

---

This is a learning project — fork it, experiment, share what you find.

## License

MIT
