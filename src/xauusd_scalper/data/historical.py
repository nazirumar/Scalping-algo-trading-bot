"""Versioned, validated historical M1 artifacts."""

from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import pyarrow as pa

from xauusd_scalper.data.parquet_store import ParquetStore
from xauusd_scalper.data.validation import validate_segment
from xauusd_scalper.domain.market import Candle, DataError


def candle_schema(*, dataset_version: str, source: str) -> pa.Schema:
    """Define explicit UTC, price and provenance semantics for M1 data."""
    if not dataset_version.strip() or not source.strip():
        raise DataError("dataset version and source are required")
    return pa.schema(
        [
            pa.field("opened_at", pa.timestamp("us", tz="UTC"), nullable=False),
            pa.field("timeframe", pa.int32(), nullable=False),
            *[
                pa.field(name, pa.float64(), nullable=False)
                for name in ("open", "high", "low", "close")
            ],
            pa.field("tick_volume", pa.int64(), nullable=False),
            pa.field("spread", pa.float64(), nullable=False),
            pa.field("symbol", pa.string(), nullable=False),
        ],
        metadata={
            b"schema_version": b"candles-v1",
            b"dataset_version": dataset_version.encode(),
            b"source": source.encode(),
            b"price_basis": b"bid",
            b"spread_unit": b"price",
        },
    )


def write_candles(
    path: Path,
    bars: list[Candle],
    *,
    as_of: datetime,
    dataset_version: str,
    source: str,
) -> None:
    """Validate the entire segment before publishing one immutable artifact."""
    validate_segment(bars, as_of=as_of)
    schema = candle_schema(dataset_version=dataset_version, source=source)
    ParquetStore(schema).write(
        path, pa.Table.from_pylist([asdict(bar) for bar in bars], schema=schema)
    )


def read_candles(path: Path, *, dataset_version: str, source: str) -> list[Candle]:
    """Restore a validated segment; callers still gate availability during replay."""
    schema = candle_schema(dataset_version=dataset_version, source=source)
    rows = ParquetStore(schema).read(path).to_pylist()
    bars = [Candle(**row) for row in rows]
    if not bars:
        raise DataError("empty historical artifact")
    validate_segment(bars, as_of=bars[-1].closed_at)
    return bars
