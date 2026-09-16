"""Explicit read-only historical-download command. Never submits orders."""

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path

from xauusd_scalper.data.historical import write_candles
from xauusd_scalper.execution.mt5_adapter import MT5DataAdapter


def download_segment(
    adapter: MT5DataAdapter,
    *,
    start: datetime,
    end: datetime,
    as_of: datetime,
    output: Path,
    dataset_version: str,
    source: str,
    broker_symbol: str | None,
) -> int:
    """Resolve the instrument and publish only a complete validated M1 segment."""
    adapter.resolve_symbol(broker_symbol)
    bars = adapter.historical(start, end, as_of=as_of)
    write_candles(output, bars, as_of=as_of, dataset_version=dataset_version, source=source)
    return len(bars)


def main() -> None:
    """Download one explicitly requested contiguous interval from the configured terminal."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=datetime.fromisoformat, required=True)
    parser.add_argument("--end", type=datetime.fromisoformat, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dataset-version", required=True)
    parser.add_argument("--source", required=True, help="Non-secret broker/source identifier")
    parser.add_argument("--broker-symbol")
    args = parser.parse_args()
    adapter = MT5DataAdapter.installed()
    try:
        expected_login = os.environ.get("MT5_LOGIN")
        adapter.connect(
            path=os.environ.get("MT5_TERMINAL_PATH"),
            expected_login=int(expected_login) if expected_login else None,
            expected_server=os.environ.get("MT5_SERVER"),
        )
        count = download_segment(
            adapter,
            start=args.start,
            end=args.end,
            as_of=datetime.now(UTC),
            output=args.output,
            dataset_version=args.dataset_version,
            source=args.source,
            broker_symbol=args.broker_symbol,
        )
        print(json.dumps({"rows": count, "output": str(args.output), "orders_submitted": 0}))
    finally:
        adapter.disconnect()


if __name__ == "__main__":
    main()
