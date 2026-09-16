"""Validated immutable market observations; timestamps always normalize to UTC."""

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


class DataError(ValueError):
    """Invalid, missing, stale or incompatible market data must stop processing."""


def utc(value: datetime) -> datetime:
    """Reject naive timestamps instead of guessing a broker timezone."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise DataError("timezone-aware timestamp required")
    return value.astimezone(UTC)


def positive(value: float) -> bool:
    """Accept finite positive numbers, excluding booleans."""
    return not isinstance(value, bool) and math.isfinite(value) and value > 0


@dataclass(frozen=True, slots=True)
class Candle:
    """Bid-price candle; spread is a price distance, not historical ask OHLC."""

    opened_at: datetime
    timeframe: int
    open: float
    high: float
    low: float
    close: float
    tick_volume: int
    spread: float
    symbol: str = "XAUUSD"

    def __post_init__(self) -> None:
        object.__setattr__(self, "opened_at", utc(self.opened_at))
        if type(self.timeframe) is not int or self.timeframe not in (1, 5, 15, 60):
            raise DataError("unsupported timeframe")
        if (
            self.opened_at.second
            or self.opened_at.microsecond
            or (self.opened_at.minute % self.timeframe)
        ):
            raise DataError("candle is not aligned to timeframe")
        if self.symbol != "XAUUSD":
            raise DataError("only XAUUSD is supported")
        if not all(positive(price) for price in (self.open, self.high, self.low, self.close)):
            raise DataError("prices must be positive and finite")
        if not self.low <= min(self.open, self.close) <= max(self.open, self.close) <= self.high:
            raise DataError("inconsistent OHLC")
        if type(self.tick_volume) is not int or not 0 <= self.tick_volume < 2**63:
            raise DataError("invalid tick volume")
        if not math.isfinite(self.spread) or self.spread < 0:
            raise DataError("invalid spread")

    @property
    def closed_at(self) -> datetime:
        """Earliest time this closed-bar fact may be consumed."""
        return self.opened_at + timedelta(minutes=self.timeframe)


@dataclass(frozen=True, slots=True)
class Tick:
    """A broker bid/ask observation with explicit freshness validation."""

    at: datetime
    bid: float
    ask: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "at", utc(self.at))
        if not positive(self.bid) or not positive(self.ask) or self.ask < self.bid:
            raise DataError("invalid bid/ask quote")

    def validate_at(self, as_of: datetime, *, max_age_seconds: float, max_spread: float) -> None:
        """Fail on future/stale quotes or abnormal spread using caller-owned limits."""
        if not positive(max_age_seconds) or not positive(max_spread):
            raise DataError("quote limits must be positive and finite")
        age = (utc(as_of) - self.at).total_seconds()
        if age < 0:
            raise DataError("future tick")
        if age > max_age_seconds:
            raise DataError("stale tick")
        if self.ask - self.bid > max_spread:
            raise DataError("spread limit exceeded")


@dataclass(frozen=True, slots=True)
class SymbolMetadata:
    """Verified broker alias of canonical XAUUSD."""

    broker_symbol: str
    point: float
    digits: int

    def __post_init__(self) -> None:
        if not self.broker_symbol or not positive(self.point):
            raise DataError("invalid symbol metadata")
        if type(self.digits) is not int or not 0 <= self.digits <= 10:
            raise DataError("invalid symbol digits")
