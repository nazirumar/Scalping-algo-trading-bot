from datetime import UTC, datetime

import pyarrow as pa
import pytest

from xauusd_scalper.data.parquet_store import ParquetStore


def sample():
    schema = pa.schema(
        [
            pa.field("at", pa.timestamp("us", tz="UTC"), nullable=False),
            pa.field("value", pa.float64(), nullable=False),
        ],
        metadata={b"schema_version": b"test-v1"},
    )
    table = pa.Table.from_pylist(
        [{"at": datetime(2026, 9, 15, tzinfo=UTC), "value": 2500.0}], schema=schema
    )
    return schema, table


def test_parquet_round_trip_preserves_schema_and_refuses_overwrite(tmp_path):
    schema, table = sample()
    store = ParquetStore(schema)
    path = tmp_path / "data.parquet"
    store.write(path, table)
    assert store.read(path).equals(table, check_metadata=True)
    with pytest.raises(FileExistsError):
        store.write(path, table)


def test_wrong_schema_version_is_rejected(tmp_path):
    schema, table = sample()
    with pytest.raises(ValueError, match="schema"):
        ParquetStore(schema).write(tmp_path / "wrong.parquet", table.replace_schema_metadata({}))


def test_nonnullable_columns_cannot_contain_null(tmp_path):
    schema, _ = sample()
    bad = pa.Table.from_pylist([{"at": None, "value": 1.0}], schema=schema)
    with pytest.raises(ValueError, match="null"):
        ParquetStore(schema).write(tmp_path / "null.parquet", bad)
