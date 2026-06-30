"""Extra CLI commands for codesearch — eval, query, serve, stats, config.

cli.py provides sync and index. This module adds the remaining
commands and is imported by cli.py via `cli.add_command(...)`.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import click


# ---------------------------------------------------------------------------
# Shared options
# ---------------------------------------------------------------------------

def config_option(f):
    return click.option(
        "--config",
        "config_path",
        default="codesearch.yaml",
        type=click.Path(exists=True),
        help="Pipeline config file.",
    )(f)


# ---------------------------------------------------------------------------
# codesearch eval
# ---------------------------------------------------------------------------

@click.command("eval")
@config_option
@click.option("--dataset", "dataset_path", default=None, help="Eval dataset JSON file.")
@click.option("--compare", "compare_run_id", default=None, help="Previous run_id for delta comparison.")
@click.option("--output", "output_path", default=None, type=click.Path(), help="Write results to file.")
def eval_cmd(config_path: str, dataset_path: str | None, compare_run_id: str | None, output_path: str | None):
    """Run the eval harness against the current pipeline config."""
    from codesearch.config import load_config

    cfg = load_config(config_path)
    db = _get_db(cfg)

    click.echo("Running evaluation harness...")

    # Import eval harness
    try:
        from codesearch.eval import EvalHarness
    except ImportError:
        click.secho("Error: codesearch.eval module not available yet.", fg="red", err=True)
        raise SystemExit(1)

    run_id = db.create_eval_run(
        config_snapshot=cfg.model_dump() if hasattr(cfg, "model_dump") else {},
        dataset_version="v1",
        dataset_path=dataset_path,
    )

    try:
        harness = EvalHarness(cfg)
        results = harness.run(
            dataset_path=dataset_path or getattr(cfg, "eval", {}).get("dataset_path"),
            compare_to=compare_run_id,
        )

        db.complete_eval_run(
            run_id,
            status="completed",
            metrics_json=results.get("metrics", {}),
            per_query_json=results.get("per_query_type"),
            comparison_run_id=compare_run_id,
            comparison_json=results.get("comparison"),
        )

        _print_eval_results(results)

        if output_path:
            Path(output_path).write_text(json.dumps(results, indent=2, default=str))
            click.echo(f"Results written to {output_path}")

    except Exception as exc:
        db.complete_eval_run(run_id, status="failed", metrics_json={"error": str(exc)})
        click.secho(f"Eval failed: {exc}", fg="red", err=True)
        raise SystemExit(1)
    finally:
        db.close()


def _print_eval_results(results: dict) -> None:
    metrics = results.get("metrics", {})
    click.echo()
    click.secho("Eval Results", bold=True)
    click.echo("─" * 40)
    for key in ("mrr", "ndcg_at_5", "ndcg_at_10", "recall_at_10", "precision_at_10"):
        val = metrics.get(key)
        if val is not None:
            click.echo(f"  {key:<20s} {val:.4f}")
    for key in ("latency_p50_ms", "latency_p95_ms", "latency_p99_ms"):
        val = metrics.get(key)
        if val is not None:
            click.echo(f"  {key:<20s} {val}ms")

    comparison = results.get("comparison")
    if comparison:
        click.echo()
        click.secho("Delta vs baseline:", bold=True)
        for key in ("mrr_delta", "ndcg_at_10_delta"):
            val = comparison.get(key)
            if val is not None:
                sign = "+" if val >= 0 else ""
                click.echo(f"  {key:<20s} {sign}{val:.4f}")


# ---------------------------------------------------------------------------
# codesearch query
# ---------------------------------------------------------------------------

@click.command("query")
@click.argument("query_text")
@config_option
@click.option("--repo", default=None, help="Filter by repo label.")
@click.option("--language", default=None, help="Filter by language.")
@click.option("--path-prefix", default=None, help="Filter by file path prefix.")
@click.option("--retriever", default=None, help="Override retriever strategy.")
@click.option("--ranker", default=None, help="Override ranker strategy.")
@click.option("--top-k", default=10, type=int, help="Number of results.")
@click.option("--format", "output_format", default="table", type=click.Choice(["table", "json"]), help="Output format.")
def query_cmd(
    query_text: str,
    config_path: str,
    repo: str | None,
    language: str | None,
    path_prefix: str | None,
    retriever: str | None,
    ranker: str | None,
    top_k: int,
    output_format: str,
):
    """Execute a search query from the command line."""
    from codesearch.config import load_config

    cfg = load_config(config_path)

    # Import search module
    try:
        from codesearch.search import RETRIEVER_REGISTRY, RANKER_REGISTRY
    except ImportError:
        click.secho("Error: codesearch.search module not available yet.", fg="red", err=True)
        raise SystemExit(1)

    ret_id = retriever or getattr(getattr(cfg, 'retriever', None), 'strategy', 'sqlite_hybrid_rrf')
    rnk_id = ranker or getattr(getattr(cfg, 'ranker', None), 'strategy', 'passthrough')

    if ret_id not in RETRIEVER_REGISTRY:
        click.secho(f"Unknown retriever strategy: {ret_id}", fg="red", err=True)
        raise SystemExit(1)
    if rnk_id not in RANKER_REGISTRY:
        click.secho(f"Unknown ranker strategy: {rnk_id}", fg="red", err=True)
        raise SystemExit(1)

    retriever_obj = RETRIEVER_REGISTRY[ret_id](cfg)
    ranker_kwargs = {}
    if cfg and hasattr(cfg, "ranker"):
        model = getattr(cfg.ranker, "model", None)
        if model:
            ranker_kwargs["model_name"] = model
    ranker_obj = RANKER_REGISTRY[rnk_id](**ranker_kwargs)

    # Embed query for vector retrieval
    query_vector = None
    try:
        from codesearch.embedders import EMBEDDER_REGISTRY
        embedder_cls = EMBEDDER_REGISTRY.get(cfg.embedder.model_id)
        if embedder_cls:
            embedder = embedder_cls(cfg.embedder)
            query_vector = embedder.embed([query_text])[0]
    except Exception:
        pass

    t0 = time.perf_counter()
    candidates = retriever_obj.retrieve(
        query_text, query_vector, top_k=top_k * 3,
        repo_id=repo, language=language,
    )
    ranked = ranker_obj.rank(query_text, candidates, top_k=top_k)
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    if output_format == "json":
        output = {
            "query": query_text,
            "results": [_chunk_to_dict(c) for c in ranked],
            "latency_ms": elapsed_ms,
        }
        click.echo(json.dumps(output, indent=2, default=str))
    else:
        _print_results_table(query_text, ranked, elapsed_ms)


def _chunk_to_dict(chunk) -> dict:
    if hasattr(chunk, "model_dump"):
        return chunk.model_dump()
    if hasattr(chunk, "__dict__"):
        return {k: v for k, v in chunk.__dict__.items() if not k.startswith("_")}
    return dict(chunk)


def _print_results_table(query: str, results: list, elapsed_ms: int) -> None:
    click.echo()
    click.secho(f'Search: "{query}"', bold=True)
    click.echo(f"  {len(results)} results in {elapsed_ms}ms")
    click.echo("─" * 72)
    for i, chunk in enumerate(results, 1):
        d = _chunk_to_dict(chunk)
        file_path = d.get("file_path", "?")
        start = d.get("start_line", "?")
        end = d.get("end_line", "?")
        lang = d.get("language", "?")
        score = d.get("scores", {}).get("final_score") or d.get("final_score", "?")
        click.echo(f"  {i:>2}. {file_path}:{start}-{end}  [{lang}]  score={score}")
        summary = d.get("summary")
        if summary:
            click.echo(f"      {summary[:100]}")
        click.echo()


# ---------------------------------------------------------------------------
# codesearch serve
# ---------------------------------------------------------------------------

@click.command("serve")
@config_option
@click.option("--host", default="0.0.0.0", help="Bind address.")
@click.option("--port", default=8000, type=int, help="Port.")
@click.option("--reload", "auto_reload", is_flag=True, help="Enable auto-reload for dev.")
def serve_cmd(config_path: str, host: str, port: int, auto_reload: bool):
    """Start the FastAPI web server."""
    import uvicorn

    # Set config path as env var so the FastAPI app factory can read it
    import os
    os.environ["CODESEARCH_CONFIG"] = config_path

    click.echo(f"Starting codesearch server on {host}:{port}")
    uvicorn.run(
        "codesearch.server.app:create_app",
        host=host,
        port=port,
        reload=auto_reload,
        factory=True,
    )


# ---------------------------------------------------------------------------
# codesearch stats
# ---------------------------------------------------------------------------

@click.command("stats")
@config_option
@click.option("--format", "output_format", default="table", type=click.Choice(["table", "json"]), help="Output format.")
def stats_cmd(config_path: str, output_format: str):
    """Show index and pipeline statistics."""
    from codesearch.config import load_config

    cfg = load_config(config_path)
    db = _get_db(cfg)

    try:
        stats = db.get_stats()
    finally:
        db.close()

    if output_format == "json":
        click.echo(json.dumps(stats, indent=2, default=str))
        return

    repos = stats.get("repos", {})
    pipeline = stats.get("pipeline", {})
    eval_stats = stats.get("eval", {})

    click.echo()
    click.secho("Repositories", bold=True)
    click.echo(f"  Total: {repos.get('total', 0)}  Indexed: {repos.get('indexed', 0)}  Pending: {repos.get('pending', 0)}")
    for r in repos.get("repos", []):
        sha = (r.get("last_indexed_sha") or "—")[:8]
        click.echo(f"    {r['repo_id']:<25s} {r.get('status', '?'):<10s} sha={sha}")

    click.echo()
    click.secho("Pipeline", bold=True)
    click.echo(f"  Total runs: {pipeline.get('total_indexing_runs', 0)}")
    click.echo(f"  Embeddings computed: {pipeline.get('total_embeddings_computed', 0)}")
    click.echo(f"  Embeddings cached:  {pipeline.get('total_embeddings_cached', 0)}")
    click.echo(f"  Cache hit rate:     {pipeline.get('cache_hit_rate', 0):.1%}")

    click.echo()
    click.secho("Eval", bold=True)
    click.echo(f"  Total runs: {eval_stats.get('total_eval_runs', 0)}")
    mrr = eval_stats.get("last_mrr")
    if mrr is not None:
        click.echo(f"  Last MRR:       {mrr:.4f}")
    ndcg = eval_stats.get("last_ndcg_at_10")
    if ndcg is not None:
        click.echo(f"  Last NDCG@10:   {ndcg:.4f}")
    click.echo()


# ---------------------------------------------------------------------------
# codesearch config validate
# ---------------------------------------------------------------------------

@click.group("config")
def config_group():
    """Pipeline configuration commands."""
    pass


@config_group.command("validate")
@click.option(
    "--config",
    "config_path",
    default="codesearch.yaml",
    type=click.Path(),
    help="Pipeline config file.",
)
def config_validate_cmd(config_path: str):
    """Validate a pipeline configuration file."""
    from pathlib import Path as P

    config_file = P(config_path)
    checks: list[dict] = []
    errors: list[str] = []
    warnings: list[str] = []

    # Check file exists
    if not config_file.exists():
        click.secho(f"Config file not found: {config_path}", fg="red", err=True)
        raise SystemExit(1)

    # YAML syntax
    try:
        import yaml
        with open(config_file) as f:
            raw = yaml.safe_load(f)
        checks.append({"check": "yaml_syntax", "status": "pass"})
    except Exception as exc:
        checks.append({"check": "yaml_syntax", "status": "fail"})
        errors.append(f"YAML parse error: {exc}")
        _print_validation(checks, errors, warnings)
        raise SystemExit(1)

    if not isinstance(raw, dict):
        errors.append("Config must be a YAML mapping at the top level.")
        checks.append({"check": "structure", "status": "fail"})
        _print_validation(checks, errors, warnings)
        raise SystemExit(1)

    # Check required top-level keys
    required_keys = {"repos"}
    present = set(raw.keys())
    missing = required_keys - present
    if missing:
        errors.append(f"Missing required keys: {', '.join(sorted(missing))}")
        checks.append({"check": "required_keys", "status": "fail"})
    else:
        checks.append({"check": "required_keys", "status": "pass"})

    # Repos defined
    repos = raw.get("repos", [])
    if not repos:
        errors.append("No repos defined in config.")
        checks.append({"check": "repos_defined", "status": "fail"})
    else:
        checks.append({"check": "repos_defined", "status": "pass"})

    # Try Pydantic validation if available
    try:
        from codesearch.config import load_config
        load_config(config_path)
        checks.append({"check": "schema_validation", "status": "pass"})
    except ImportError:
        checks.append({"check": "schema_validation", "status": "skip"})
        warnings.append("codesearch.config module not available — skipped schema validation.")
    except Exception as exc:
        checks.append({"check": "schema_validation", "status": "fail"})
        errors.append(f"Schema validation: {exc}")

    _print_validation(checks, errors, warnings)
    if errors:
        raise SystemExit(1)


def _print_validation(checks: list[dict], errors: list[str], warnings: list[str]) -> None:
    click.echo()
    click.secho("Config Validation", bold=True)
    click.echo("─" * 40)
    for c in checks:
        status = c["status"]
        color = {"pass": "green", "fail": "red", "skip": "yellow"}.get(status, "white")
        click.echo(f"  {c['check']:<25s} ", nl=False)
        click.secho(status, fg=color)

    if errors:
        click.echo()
        click.secho("Errors:", fg="red")
        for e in errors:
            click.echo(f"  • {e}")

    if warnings:
        click.echo()
        click.secho("Warnings:", fg="yellow")
        for w in warnings:
            click.echo(f"  • {w}")

    if not errors:
        click.echo()
        click.secho("✓ Config is valid", fg="green")
    click.echo()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_db(cfg):
    """Create a MetadataStore from config. Prefers PostgreSQL, falls back to SQLite."""
    db_url = getattr(cfg, "database_url", None) or getattr(cfg, "db_url", None)

    if db_url and db_url.startswith("postgres"):
        from codesearch.db import PostgresMetadataStore
        store = PostgresMetadataStore(db_url, use_pool=False)
        store.initialize()
        return store

    # Fall back to SQLite (local_db)
    try:
        from codesearch.local_db import SQLiteMetadataStore
        db_path = getattr(cfg, "metadata_db", None) or getattr(cfg, "local_db_path", None) or "./data/codesearch.db"
        store = SQLiteMetadataStore(db_path)
        store.initialize()
        return store
    except ImportError:
        click.secho(
            "Error: No database configured. Set database_url in config or ensure local_db.py exists.",
            fg="red",
            err=True,
        )
        raise SystemExit(1)


# ---------------------------------------------------------------------------
# Registration helper — cli.py calls this
# ---------------------------------------------------------------------------

def register_commands(cli: click.Group) -> None:
    """Register all extra commands with the main CLI group."""
    cli.add_command(eval_cmd)
    cli.add_command(query_cmd)
    cli.add_command(serve_cmd)
    cli.add_command(stats_cmd)
    cli.add_command(config_group)
