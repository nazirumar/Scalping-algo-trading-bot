"""Confirmed continuation breaks and immutable structural snapshots."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from xauusd_scalper.domain.market import DataError, positive, utc
from xauusd_scalper.domain.swings import SwingPoint


class Direction(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


@dataclass(frozen=True, slots=True)
class StructureBreak:
    """BOS only in Phase 2; MSS needs later causal sweep/displacement evidence."""

    id: UUID
    direction: Direction
    broken_swing_id: UUID
    structural_level: float
    break_price: float
    timestamp: datetime
    close_beyond: float
    normalized_strength: float
    timeframe: int
    kind: Literal["BOS"] = "BOS"
    status: Literal["CONFIRMED"] = "CONFIRMED"
    displacement_id: UUID | None = None
    preceding_sweep_id: UUID | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "timestamp", utc(self.timestamp))
        if self.direction not in (Direction.BULLISH, Direction.BEARISH):
            raise DataError("a break must have direction")
        if not all(
            positive(x)
            for x in (
                self.structural_level,
                self.break_price,
                self.close_beyond,
                self.normalized_strength,
            )
        ):
            raise DataError("invalid structure break geometry")


@dataclass(frozen=True, slots=True)
class StructureSnapshot:
    timeframe: int
    direction: Direction
    reason: str
    highs: tuple[SwingPoint, ...] = ()
    lows: tuple[SwingPoint, ...] = ()
    observed_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class StructureUpdate:
    swings: tuple[SwingPoint, ...]
    breaks: tuple[StructureBreak, ...]
    snapshot: StructureSnapshot
