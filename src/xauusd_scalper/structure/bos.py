"""Continuation-only close-confirmed BOS using already-known structural evidence."""

import math
from collections import deque
from datetime import datetime
from uuid import NAMESPACE_URL, UUID, uuid5

from xauusd_scalper.domain.market import Candle, DataError, utc
from xauusd_scalper.domain.structure import Direction, StructureBreak, StructureSnapshot
from xauusd_scalper.domain.swings import SwingKind, SwingPoint
from xauusd_scalper.structure.stream import StreamGuard


class BosDetector:
    def __init__(self, timeframe: int, *, volatility_window: int, break_buffer: float) -> None:
        self._guard = StreamGuard(timeframe)
        if type(volatility_window) is not int or not 2 <= volatility_window <= 1000:
            raise DataError("invalid volatility window")
        if isinstance(break_buffer, bool) or not math.isfinite(break_buffer) or break_buffer <= 0:
            raise DataError("invalid break buffer")
        self._ranges: deque[float] = deque(maxlen=volatility_window)
        self._buffer = break_buffer
        self._highs: deque[SwingPoint] = deque(maxlen=2)
        self._lows: deque[SwingPoint] = deque(maxlen=2)
        self._consumed: set[UUID] = set()
        self._last_confirmation: datetime | None = None
        self._last_observation: datetime | None = None
        self._snapshot = StructureSnapshot(
            timeframe, Direction.NEUTRAL, "INSUFFICIENT_CONFIRMED_SWINGS"
        )

    @property
    def snapshot(self) -> StructureSnapshot:
        """Return immutable evidence, preserving every previously returned snapshot."""
        return self._snapshot

    def observe(self, swing: SwingPoint, *, as_of: datetime) -> None:
        """Register a same-timeframe confirmation only when it is actually available."""
        if self._guard.halted:
            raise DataError("structure stream halted")
        as_of = utc(as_of)
        if swing.confirmed_at > as_of:
            raise DataError("future swing confirmation")
        if swing.timeframe != self._guard.timeframe:
            raise DataError("swing timeframe mismatch")
        latest_time = self._last_observation or self._guard.as_of
        if latest_time is not None and as_of < latest_time:
            raise DataError("swing observation clock moved backwards")
        for existing in (*self._highs, *self._lows):
            if existing.id == swing.id:
                if existing != swing:
                    raise DataError("conflicting swing identity")
                return
        if self._last_confirmation is not None and swing.confirmed_at < self._last_confirmation:
            raise DataError("out-of-order swing confirmation")
        (self._highs if swing.kind == SwingKind.HIGH else self._lows).append(swing)
        self._last_confirmation = swing.confirmed_at
        self._last_observation = as_of
        self._consumed.intersection_update(item.id for item in (*self._highs, *self._lows))
        direction, reason = Direction.NEUTRAL, "INSUFFICIENT_CONFIRMED_SWINGS"
        if len(self._highs) == len(self._lows) == 2:
            high_change = self._highs[1].price - self._highs[0].price
            low_change = self._lows[1].price - self._lows[0].price
            if high_change > 0 and low_change > 0:
                direction, reason = Direction.BULLISH, "HIGHER_HIGHS_AND_HIGHER_LOWS"
            elif high_change < 0 and low_change < 0:
                direction, reason = Direction.BEARISH, "LOWER_HIGHS_AND_LOWER_LOWS"
            else:
                reason = "MIXED_OR_EQUAL_STRUCTURE"
        self._snapshot = StructureSnapshot(
            self._guard.timeframe, direction, reason, tuple(self._highs), tuple(self._lows), as_of
        )

    def on_bar(self, bar: Candle, *, as_of: datetime) -> tuple[StructureBreak, ...]:
        """Evaluate only prior evidence and scale, then append the current range."""
        previous = self._guard.previous
        self._guard.accept(bar, as_of)
        as_of = utc(as_of)
        if self._last_observation is not None and as_of < self._last_observation:
            self._guard.halted = True
            raise DataError("bar observation precedes registered structure")
        result: tuple[StructureBreak, ...] = ()
        if len(self._ranges) == self._ranges.maxlen and previous is not None:
            scale = sum(self._ranges) / len(self._ranges)
            if scale > 0 and self._snapshot.observed_at is not None:
                if self._snapshot.observed_at <= bar.opened_at:
                    result = self._evaluate(bar, previous, scale, as_of)
        self._ranges.append(bar.high - bar.low)
        return result

    def _evaluate(
        self,
        bar: Candle,
        previous: Candle,
        scale: float,
        as_of: datetime,
    ) -> tuple[StructureBreak, ...]:
        direction = self._snapshot.direction
        if direction == Direction.NEUTRAL:
            return ()
        bullish = direction == Direction.BULLISH
        target = self._highs[-1] if bullish else self._lows[-1]
        protected = self._lows[-1] if bullish else self._highs[-1]
        sign = 1 if bullish else -1
        buffer = self._buffer * scale
        if sign * (bar.close - protected.price) < -buffer:
            self._highs.clear()
            self._lows.clear()
            self._consumed.clear()
            self._snapshot = StructureSnapshot(
                bar.timeframe, Direction.NEUTRAL, "OPPOSING_CLOSE_REQUIRES_MSS", observed_at=as_of
            )
            self._last_observation = as_of
            return ()
        distance = sign * (bar.close - target.price)
        if (
            target.id in self._consumed
            or target.confirmed_at > bar.opened_at
            or distance <= buffer
            or sign * (previous.close - target.price) > buffer
        ):
            return ()
        self._consumed.add(target.id)
        key = f"xauusd/bos/{target.id}/{bar.closed_at.isoformat()}"
        return (
            StructureBreak(
                uuid5(NAMESPACE_URL, key),
                direction,
                target.id,
                target.price,
                bar.close,
                as_of,
                distance,
                distance / scale,
                bar.timeframe,
            ),
        )
