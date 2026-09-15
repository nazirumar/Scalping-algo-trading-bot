"""Schema-checked immutable Parquet artifacts."""

import os
import tempfile
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq


class ParquetStore:
    """A store is bound to one exact versioned Arrow schema."""

    def __init__(self, schema: pa.Schema) -> None:
        if not (schema.metadata or {}).get(b"schema_version"):
            raise ValueError("schema_version metadata is required")
        self.schema = schema

    def _validate(self, table: pa.Table) -> None:
        if not table.schema.equals(self.schema, check_metadata=True):
            raise ValueError("Parquet schema mismatch")
        for field, column in zip(self.schema, table.columns, strict=True):
            if not field.nullable and column.null_count:
                raise ValueError(f"null values in required column {field.name}")

    def write(self, path: Path, table: pa.Table) -> None:
        """Publish a complete local file atomically; never overwrite existing research."""
        self._validate(table)
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(dir=path.parent, suffix=".parquet.tmp")
        os.close(descriptor)
        try:
            pq.write_table(table, temporary, compression="zstd")
            with open(temporary, "rb+") as stream:
                os.fsync(stream.fileno())
            # Hard-link publication is atomic and exclusive on NTFS/local POSIX filesystems.
            os.link(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)

    def read(self, path: Path) -> pa.Table:
        """Read a single artifact and reject incompatible schema metadata."""
        table = pq.ParquetFile(path).read()
        self._validate(table)
        return table
