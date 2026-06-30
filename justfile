# Code Search — Task Runner
# Usage: just <recipe>
# List all recipes: just --list

set dotenv-load := true
set shell := ["bash", "-euo", "pipefail", "-c"]

# Default config for the dashboard (has experiment data)
default_config := "configs/smoke-test.yaml"
port := "8000"

# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------

# Start the dashboard (API + frontend) on port 8000
run config=default_config:
    #!/usr/bin/env bash
    set -euo pipefail
    source .venv/bin/activate
    fuser -k {{port}}/tcp 2>/dev/null || true
    sleep 1
    echo "Starting dashboard on port {{port}} with config: {{config}}"
    CODESEARCH_CONFIG={{config}} nohup uvicorn codesearch.server.app:app \
        --host 0.0.0.0 --port {{port}} > /tmp/dashboard.log 2>&1 &
    sleep 2
    if curl -s -o /dev/null -w "" http://localhost:{{port}}/api/stats; then
        echo "✅ Dashboard running at http://localhost:{{port}}"
    else
        echo "⚠️  Starting up... check: just logs"
    fi

# Stop the dashboard
stop:
    fuser -k {{port}}/tcp 2>/dev/null && echo "✅ Dashboard stopped" || echo "Nothing running on port {{port}}"

# Show dashboard logs
logs:
    tail -50 /tmp/dashboard.log

# Follow dashboard logs in real-time
logs-follow:
    tail -f /tmp/dashboard.log

# ---------------------------------------------------------------------------
# Development
# ---------------------------------------------------------------------------

# Start frontend dev server (Vite HMR on port 5173)
frontend:
    cd frontend && npm run dev

# Build frontend for production (output served by FastAPI)
frontend-build:
    cd frontend && npm run build

# Run the indexing pipeline
index config=default_config:
    #!/usr/bin/env bash
    set -euo pipefail
    source .venv/bin/activate
    python -m codesearch.cli index --config {{config}}

# Run the smoke test pipeline
smoke:
    #!/usr/bin/env bash
    set -euo pipefail
    source .venv/bin/activate
    python -m codesearch.cli index --config configs/smoke-test.yaml

# ---------------------------------------------------------------------------
# Testing & Quality
# ---------------------------------------------------------------------------

# Run tests
test *args:
    source .venv/bin/activate && pytest {{args}}

# Run linter
lint:
    source .venv/bin/activate && ruff check src/

# Format code
fmt:
    source .venv/bin/activate && ruff format src/

# Run eval harness
eval config=default_config:
    #!/usr/bin/env bash
    set -euo pipefail
    source .venv/bin/activate
    python -m codesearch.cli eval --config {{config}}

# ---------------------------------------------------------------------------
# Environment
# ---------------------------------------------------------------------------

# Install/sync Python dependencies
setup:
    uv venv .venv --python 3.12 2>/dev/null || true
    source .venv/bin/activate && uv pip install -e ".[dev]"

# Collect Azure environment variables
collect-env:
    bash infra/collect-env.sh

# Show current config and data status
status:
    #!/usr/bin/env bash
    source .venv/bin/activate
    echo "=== Dashboard ==="
    if fuser {{port}}/tcp 2>/dev/null; then
        echo "  Running on port {{port}}"
        echo "  Config: $(grep CODESEARCH_CONFIG /tmp/dashboard.log 2>/dev/null || echo '{{default_config}}')"
    else
        echo "  Not running"
    fi
    echo ""
    echo "=== Data Files ==="
    for db in data/*.db; do
        if [ -f "$db" ]; then
            size=$(du -h "$db" | cut -f1)
            echo "  $db ($size)"
        fi
    done
    echo ""
    echo "=== Configs ==="
    ls configs/*.yaml
