"""Backend-agnostic index schema definition.

This module defines the canonical schema for the search index. It is the
contract between the IndexWriter and Retriever — both sides
must agree on these fields.

The schema drives:
  - SQLite table creation (Phase 1)
  - Azure AI Search index creation (Phase 2+)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class FieldDef:
    """Definition of a single field in the index schema."""

    name: str
    type: Literal[
        "text", "integer", "float", "boolean", "datetime",
        "json_array", "vector", "blob",
    ]
    primary_key: bool = False
    filterable: bool = False
    searchable: bool = False
    sortable: bool = False
    nullable: bool = False
    vector_dimensions: int | None = None
    analyzer: str | None = None  # For searchable text fields
    boost_weight: float = 1.0  # BM25 field weight


# --- Canonical index schema ---------------------------------------------------

INDEX_FIELDS: list[FieldDef] = [
    FieldDef(name="id", type="text", primary_key=True),
    FieldDef(name="repo_id", type="text", filterable=True),
    FieldDef(name="file_path", type="text", filterable=True, searchable=True,
             analyzer="path", boost_weight=2.0),
    FieldDef(name="language", type="text", filterable=True),
    FieldDef(name="content", type="text", searchable=True,
             analyzer="standard", boost_weight=1.0),
    FieldDef(name="summary", type="text", searchable=True, nullable=True,
             analyzer="english", boost_weight=1.5),
    FieldDef(name="start_line", type="integer"),
    FieldDef(name="end_line", type="integer"),
    FieldDef(name="token_count", type="integer"),
    FieldDef(name="parent_scope", type="text", filterable=True, nullable=True),
    FieldDef(name="node_type", type="text", filterable=True, nullable=True),
    FieldDef(name="imports", type="json_array", nullable=True),
    FieldDef(name="content_hash", type="text", filterable=True),
    FieldDef(name="commit_sha", type="text", filterable=True),
    FieldDef(name="embedding_model", type="text", filterable=True),
    FieldDef(
        name="content_vector", type="vector", nullable=True,
        vector_dimensions=1024,  # default; overridden per embedding model
    ),
    FieldDef(
        name="summary_vector", type="vector", nullable=True,
        vector_dimensions=1024,
    ),
    FieldDef(name="indexed_at", type="datetime", sortable=True, filterable=True),
]


def get_searchable_fields() -> list[FieldDef]:
    """Return fields that participate in BM25 full-text search."""
    return [f for f in INDEX_FIELDS if f.searchable]


def get_vector_fields() -> list[FieldDef]:
    """Return fields that hold embedding vectors."""
    return [f for f in INDEX_FIELDS if f.type == "vector"]


def get_filterable_fields() -> list[FieldDef]:
    """Return fields that can be used in query filters."""
    return [f for f in INDEX_FIELDS if f.filterable]


# --- SQLite DDL generation ----------------------------------------------------

_SQLITE_TYPE_MAP: dict[str, str] = {
    "text": "TEXT",
    "integer": "INTEGER",
    "float": "REAL",
    "boolean": "INTEGER",
    "datetime": "TEXT",
    "json_array": "TEXT",
    "vector": "BLOB",
    "blob": "BLOB",
}


def generate_sqlite_ddl(vector_dimensions: int = 1024) -> str:
    """Generate the full SQLite DDL for the index schema.

    Returns a string of SQL statements that creates the chunks table,
    FTS5 virtual table, sqlite-vec virtual tables, triggers, and indexes.
    """
    lines: list[str] = []

    # --- Main chunks table ---
    col_defs: list[str] = []
    for f in INDEX_FIELDS:
        if f.type == "vector":
            continue  # vectors live in virtual tables
        sql_type = _SQLITE_TYPE_MAP[f.type]
        parts = [f"    {f.name} {sql_type}"]
        if f.primary_key:
            parts.append("PRIMARY KEY")
        if not f.nullable and not f.primary_key:
            parts.append("NOT NULL")
        col_defs.append(" ".join(parts))

    lines.append("CREATE TABLE IF NOT EXISTS chunks (\n" + ",\n".join(col_defs) + "\n);")

    # --- Secondary indexes ---
    for f in INDEX_FIELDS:
        if f.filterable and not f.primary_key:
            lines.append(
                f"CREATE INDEX IF NOT EXISTS idx_chunks_{f.name} ON chunks({f.name});"
            )

    # --- FTS5 virtual table ---
    searchable = get_searchable_fields()
    fts_cols = ", ".join(f.name for f in searchable)
    lines.append(
        f"CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(\n"
        f"    {fts_cols},\n"
        f"    content='chunks', content_rowid='rowid',\n"
        f"    tokenize='porter unicode61'\n"
        f");"
    )

    # --- FTS5 sync triggers ---
    fts_col_names = ", ".join(f.name for f in searchable)
    new_vals = ", ".join(f"new.{f.name}" for f in searchable)
    old_vals = ", ".join(f"old.{f.name}" for f in searchable)

    lines.append(
        f"CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN\n"
        f"    INSERT INTO chunks_fts(rowid, {fts_col_names})\n"
        f"    VALUES (new.rowid, {new_vals});\n"
        f"END;"
    )
    lines.append(
        f"CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN\n"
        f"    INSERT INTO chunks_fts(chunks_fts, rowid, {fts_col_names})\n"
        f"    VALUES ('delete', old.rowid, {old_vals});\n"
        f"END;"
    )
    lines.append(
        f"CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN\n"
        f"    INSERT INTO chunks_fts(chunks_fts, rowid, {fts_col_names})\n"
        f"    VALUES ('delete', old.rowid, {old_vals});\n"
        f"    INSERT INTO chunks_fts(rowid, {fts_col_names})\n"
        f"    VALUES (new.rowid, {new_vals});\n"
        f"END;"
    )

    # --- sqlite-vec virtual tables ---
    for f in get_vector_fields():
        vec_table_name = f"vec_{f.name.replace('_vector', '')}"
        dims = vector_dimensions
        lines.append(
            f"CREATE VIRTUAL TABLE IF NOT EXISTS {vec_table_name} USING vec0(\n"
            f"    chunk_id TEXT PRIMARY KEY,\n"
            f"    embedding float[{dims}]\n"
            f");"
        )

    return "\n\n".join(lines)
