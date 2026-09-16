"""Immutable confirmed structural pivots and their confirmation evidence."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import NAMESPACE_URL, UUID, uuid5

from xauusd_scalper.domain.market import DataError, positive, utc


class SwingKind(StrEnum):
    HIGH = "HIGH"
    LOW = "LOW"


class Hierarchy(StrEnum):
    INTERNAL = "INTERNAL"
    EXTERNAL = "EXTERNAL"


@dataclass(frozen=True, slots=True)
class SwingStrength:
    """Observed window size and raw prominence; not a calibrated quality score."""

    left_bars: int
    right_bars: int
    prominence: float

    def __post_init__(self) -> None:
        if any(type(n) is not int or not 1 <= n <= 50 for n in (self.left_bars, self.right_bars)):
            raise DataError("pivot windows must be integers in [1,50]")
        if not positive(self.prominence):
            raise DataError("strict pivot prominence must be positive")


@dataclass(frozen=True, slots=True)
class SwingPoint:
    """A pivot is visible only at confirmed_at; historical instances never mutate."""

    id: UUID
    timestamp: datetime
    price: float
    kind: SwingKind
    timeframe: int
    hierarchy: Hierarchy
    confirmed_at: datetime
    strength: SwingStrength
    swept: bool = False
    swept_at: datetime | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "timestamp", utc(self.timestamp))
        object.__setattr__(self, "confirmed_at", utc(self.confirmed_at))
        if type(self.timeframe) is not int or self.timeframe not in (1, 5, 15, 60):
            raise DataError("invalid swing timeframe")
        if not isinstance(self.kind, SwingKind) or not isinstance(self.hierarchy, Hierarchy):
            raise DataError("invalid swing classification")
        if not isinstance(self.id, UUID) or not positive(self.price):
            raise DataError("invalid swing identity or price")
        earliest = self.timestamp + timedelta(
            minutes=self.timeframe * (self.strength.right_bars + 1)
        )
        if self.confirmed_at < earliest:
            raise DataError("pivot confirmation precedes required right-hand closes")
        if type(self.swept) is not bool or self.swept != (self.swept_at is not None):
            raise DataError("inconsistent swept state")
        if self.swept_at is not None:
            object.__setattr__(self, "swept_at", utc(self.swept_at))
            if self.swept_at < self.confirmed_at:
                raise DataError("sweep precedes pivot availability")

    @classmethod
    def create(
        cls,
        *,
        timestamp: datetime,
        price: float,
        kind: SwingKind,
        timeframe: int,
        hierarchy: Hierarchy,
        confirmed_at: datetime,
        strength: SwingStrength,
    ) -> "SwingPoint":
        """Derive replay-stable identity from the source location and detector definition."""
        key = (
            f"xauusd/pivot/{timeframe}/{hierarchy}/{kind}/{utc(timestamp).isoformat()}"
            f"/{strength.left_bars}/{strength.right_bars}"
        )
        return cls(
            uuid5(NAMESPACE_URL, key),
            timestamp,
            price,
            kind,
            timeframe,
            hierarchy,
            confirmed_at,
            strength,
        )
