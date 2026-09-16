"""Incremental complete-bucket aggregation shared by replay and live ingestion."""

from datetime import datetime

from xauusd_scalper.data.validation import validate_next
from xauusd_scalper.domain.market import Candle, DataError


class Aggregator:
    """A contiguous M1 segment; any bad input halts it until explicitly replaced."""

    def __init__(self) -> None:
        self._previous: Candle | None = None
        self._pending: dict[int, list[Candle]] = {60: [], 15: [], 5: []}
        self._halted = False

    def ingest(self, bar: Candle, *, as_of: datetime) -> tuple[Candle, ...]:
        """Emit H1/M15/M5 in that order only on their last constituent close."""
        if self._halted:
            raise DataError("aggregator halted; start a new validated segment")
        try:
            validate_next(bar, self._previous, as_of=as_of)
        except DataError:
            self._halted = True
            raise
        results = []
        for timeframe, bucket in self._pending.items():
            start = bar.opened_at.replace(minute=(bar.opened_at.minute // timeframe) * timeframe)
            if bucket and bucket[0].opened_at < start:
                bucket.clear()
            bucket.append(bar)
            if len(bucket) == timeframe and bucket[0].opened_at == start:
                results.append(
                    Candle(
                        start,
                        timeframe,
                        bucket[0].open,
                        max(item.high for item in bucket),
                        min(item.low for item in bucket),
                        bar.close,
                        sum(item.tick_volume for item in bucket),
                        max(item.spread for item in bucket),
                    )
                )
                bucket.clear()
        self._previous = bar
        return tuple(results)
