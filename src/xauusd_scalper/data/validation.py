"""Point-in-time validation of explicitly contiguous M1 segments."""

from collections.abc import Sequence
from datetime import datetime, timedelta

from xauusd_scalper.domain.market import Candle, DataError, utc


def validate_next(
    bar: Candle,
    previous: Candle | None,
    *,
    as_of: datetime,
    expected_timeframe: int = 1,
) -> None:
    """Validate one closed candle before mutating stream state; M1 is the default."""
    if bar.timeframe != expected_timeframe:
        raise DataError(f"{expected_timeframe}-minute input required")
    if bar.closed_at > utc(as_of):
        raise DataError("candle is not closed")
    if previous is not None:
        difference = bar.opened_at - previous.opened_at
        if difference <= timedelta(0):
            raise DataError("duplicate or out-of-order sequence")
        if difference != timedelta(minutes=expected_timeframe):
            raise DataError("missing-bar gap; start an explicitly separate segment")


def validate_segment(bars: Sequence[Candle], *, as_of: datetime) -> None:
    """Reject empty or discontinuous segments; never synthesize missing prices."""
    if not bars:
        raise DataError("empty market-data segment")
    previous = None
    for bar in bars:
        validate_next(bar, previous, as_of=as_of)
        previous = bar
