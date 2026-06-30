"""Click CLI — codesearch sync, codesearch index, codesearch config validate."""

from __future__ import annotations

import logging
import sys

import click

log = logging.getLogger("codesearch")


def _setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stderr,
    )


@click.group()
@click.option("-v", "--verbose", is_flag=True, help="Enable debug logging")
def main(verbose: bool) -> None:
    """codesearch — Code search ingestion pipeline CLI."""
    _setup_logging(verbose)


@main.command()
@click.option("-c", "--config", "config_path", default="configs/local-default.yaml",
              help="Path to pipeline YAML config")
@click.option("--full", is_flag=True, help="Force full re-index (not incremental)")
def index(config_path: str, full: bool) -> None:
    """Run the full ingestion pipeline: sync → chunk → enrich → embed → write."""
    from codesearch.config import load_config
    from codesearch.pipeline import CliEventSink, run_pipeline

    try:
        config = load_config(config_path)
    except FileNotFoundError:
        click.echo(f"Error: Config file not found: {config_path}", err=True)
        raise SystemExit(1)

    click.echo(f"Running pipeline with config: {config_path}", err=True)
    click.echo(f"  Repos: {len(config.repos)}", err=True)
    click.echo(f"  Chunker: {config.chunker.strategy}", err=True)
    click.echo(f"  Embedder: {config.embedder.model_id}", err=True)
    click.echo(f"  Index target: {config.index.target}", err=True)

    # Initialize metadata DB for run tracking
    from codesearch.local_db import SQLiteMetadataStore
    meta_db = SQLiteMetadataStore(config.metadata_db)

    sink = CliEventSink()
    run = run_pipeline(config, incremental=not full, event_sink=sink, metadata_db=meta_db)

    summary = run.to_summary()
    click.echo("\n--- Pipeline Summary ---", err=True)
    click.echo(f"  Run ID:     {summary['run_id']}", err=True)
    click.echo(f"  Status:     {summary['status']}", err=True)
    click.echo(f"  Duration:   {summary['duration_seconds']:.1f}s", err=True)
    click.echo(f"  Repos:      {summary['repos_processed']}", err=True)
    click.echo(f"  Files:      {summary['files_processed']}", err=True)
    click.echo(f"  Chunks:     {summary['chunks_created']}", err=True)
    total_embeddings = summary['embeddings_computed'] + summary['embeddings_cached']
    if total_embeddings > 0:
        saved_pct = round(summary['embeddings_cached'] / total_embeddings * 100)
        click.echo(f"  Embeddings: {summary['embeddings_computed']} new, {summary['embeddings_cached']} cached ({saved_pct}% saved)", err=True)
    else:
        click.echo(f"  Embeddings: {summary['embeddings_computed']} new, {summary['embeddings_cached']} cached", err=True)
    if summary["errors"]:
        click.echo(f"  Errors:     {len(summary['errors'])}", err=True)
        for err in summary["errors"][:5]:
            click.echo(f"    - {err}", err=True)


@main.command()
@click.option("-c", "--config", "config_path", default="configs/local-default.yaml",
              help="Path to pipeline YAML config")
@click.option("--full", is_flag=True, help="Force full clone (not incremental)")
def sync(config_path: str, full: bool) -> None:
    """Sync repos only (clone/pull, no indexing)."""
    from codesearch.config import load_config
    from codesearch.sync.git_syncer import RepoSyncer

    try:
        config = load_config(config_path)
    except FileNotFoundError:
        click.echo(f"Error: Config file not found: {config_path}", err=True)
        raise SystemExit(1)

    syncer = RepoSyncer(config.sync)

    for repo in config.repos:
        click.echo(f"Syncing {repo.repo_id} ({repo.url})...", err=True)
        changeset = syncer.sync(repo, incremental=not full)
        click.echo(
            f"  {changeset.sync_mode}: {len(changeset.files)} files changed "
            f"(sha: {changeset.commit_sha[:8]})",
            err=True,
        )


@main.group()
def config() -> None:
    """Configuration commands."""
    pass


@config.command()
@click.option("-c", "--config", "config_path", default="configs/local-default.yaml",
              help="Path to pipeline YAML config")
def validate(config_path: str) -> None:
    """Validate a pipeline configuration file."""
    from codesearch.config import load_config, validate_config

    try:
        cfg = load_config(config_path)
    except FileNotFoundError:
        click.echo(f"Error: Config file not found: {config_path}", err=True)
        raise SystemExit(1)
    except Exception as e:
        click.echo(f"Error parsing config: {e}", err=True)
        raise SystemExit(1)

    issues = validate_config(cfg)
    if not issues:
        click.echo("Config is valid.", err=True)
    else:
        for issue in issues:
            click.echo(issue, err=True)
        errors = [i for i in issues if i.startswith("ERROR")]
        if errors:
            raise SystemExit(1)


# Register additional CLI commands (eval, query, serve, stats)
try:
    from codesearch.cli_extra import register_commands
    register_commands(main)
except ImportError:
    pass


if __name__ == "__main__":
    main()
