FROM python:3.12-slim AS base

WORKDIR /app

# Install system dependencies for tree-sitter
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    git \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY pyproject.toml ./
RUN pip install --no-cache-dir . && pip install --no-cache-dir uvicorn[standard] fastapi azure-identity

# Copy source code
COPY src/ ./src/
COPY configs/ ./configs/
COPY frontend/dist/ ./frontend/dist/
COPY eval/ ./eval/

# Copy SQLite databases for smoke test
COPY data/*.db ./data/

ENV PYTHONPATH=/app/src
ENV PYTHONUNBUFFERED=1

EXPOSE 8000

CMD ["uvicorn", "codesearch.server.app:app", "--host", "0.0.0.0", "--port", "8000"]
