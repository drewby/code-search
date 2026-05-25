"""Index writer strategies — write chunks + vectors to a search backend."""

from codesearch.index.base import IndexWriterStrategy, IndexWriterMetrics
from codesearch.index.sqlite_writer import SQLiteIndexWriter

INDEX_WRITER_REGISTRY: dict[str, type[IndexWriterStrategy]] = {
    "sqlite": SQLiteIndexWriter,
}

__all__ = [
    "INDEX_WRITER_REGISTRY",
    "IndexWriterStrategy",
    "IndexWriterMetrics",
    "SQLiteIndexWriter",
]
