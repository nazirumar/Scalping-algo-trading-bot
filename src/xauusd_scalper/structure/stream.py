"""Fail-closed validation of one structural timeframe stream."""

from datetime import datetime

from xauusd_scalper.data.validation import validate_next
from xauusd_scalper.domain.market import Candle, DataError, utc


class StreamGuard:
    def __init__(self, timeframe: int) -> None:
        if type(timeframe) is not int or timeframe not in (1, 5, 15, 60):
            raise DataError("invalid structure timeframe")
        self.timeframe = timeframe
        self.previous: Candle | None = None
        self.as_of: datetime | None = None
        self.halted = False

    def accept(self, bar: Candle, as_of: datetime) -> None:
        """Validate clock and data order; a failure requires a new explicit segment."""
        if self.halted:
            raise DataError("structure stream halted")
        try:
            as_of = utc(as_of)
            if self.as_of is not None and as_of < self.as_of:
                raise DataError("availability clock moved backwards")
            validate_next(bar, self.previous, as_of=as_of, expected_timeframe=self.timeframe)
        except DataError:
            self.halted = True
            raise
        self.previous, self.as_of = bar, as_of
