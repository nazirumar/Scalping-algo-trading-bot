"""Polling feed that delivers each closed candle once within a contiguous segment."""

from datetime import datetime
from typing import Protocol

from xauusd_scalper.data.resampling import Aggregator
from xauusd_scalper.domain.market import Candle, DataError, utc


class HistorySource(Protocol):
    """A complete, validated M1 historical segment provider."""

    def historical(self, start: datetime, end: datetime, *, as_of: datetime) -> list[Candle]: ...


class MT5Feed:
    """In-memory feed cursor; restart recovery is a later execution-phase responsibility."""

    def __init__(self, source: HistorySource, *, start: datetime) -> None:
        self._cursor = utc(start)
        if self._cursor.second or self._cursor.microsecond:
            raise DataError("feed start must align to minutes")
        self._source = source
        self._aggregator = Aggregator()
        self._halted = False

    def poll(self, as_of: datetime) -> tuple[Candle, ...]:
        """Higher timeframes precede their closing M1 bar; repeated polls are empty."""
        if self._halted:
            raise DataError("feed halted; reconcile and start a new segment")
        as_of = utc(as_of)
        end = as_of.replace(second=0, microsecond=0)
        if end < self._cursor:
            raise DataError("feed clock moved backwards")
        if end == self._cursor:
            return ()
        try:
            bars = self._source.historical(self._cursor, end, as_of=as_of)
            if not bars or bars[0].opened_at != self._cursor or bars[-1].closed_at != end:
                raise DataError("incomplete feed segment")
            results: list[Candle] = []
            for bar in bars:
                results.extend(self._aggregator.ingest(bar, as_of=as_of))
                results.append(bar)
            self._cursor = end
            return tuple(results)
        except DataError:
            self._halted = True
            raise
