#!/usr/bin/env bash
set -euo pipefail
source .venv/bin/activate
set -a
source .env
set +a
exec python -m codesearch.cli index --config configs/smoke-test.yaml
