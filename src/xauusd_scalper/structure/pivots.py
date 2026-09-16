"""Strict L/R confirmed pivots; bounded memory and no historical backfilling."""

from collections import deque
from datetime import datetime

from xauusd_scalper.domain.market import Candle, utc
from xauusd_scalper.domain.swings import Hierarchy, SwingKind, SwingPoint, SwingStrength
from xauusd_scalper.structure.config import PivotParameters
from xauusd_scalper.structure.stream import StreamGuard


class PivotDetector:
    def __init__(self, timeframe: int, hierarchy: Hierarchy, parameters: PivotParameters) -> None:
        self._guard = StreamGuard(timeframe)
        self._hierarchy = hierarchy
        self._parameters = parameters
        self._window: deque[Candle] = deque(maxlen=parameters.left_bars + parameters.right_bars + 1)

    def on_bar(self, bar: Candle, *, as_of: datetime) -> tuple[SwingPoint, ...]:
        """Emit only the candidate whose full right-hand window is now available."""
        self._guard.accept(bar, as_of)
        self._window.append(bar)
        if len(self._window) != self._window.maxlen:
            return ()
        window = list(self._window)
        candidate = window[self._parameters.left_bars]
        neighbors = window[: self._parameters.left_bars] + window[self._parameters.left_bars + 1 :]
        high_prominence = candidate.high - max(item.high for item in neighbors)
        low_prominence = min(item.low for item in neighbors) - candidate.low
        result = []
        for kind, price, prominence in (
            (SwingKind.HIGH, candidate.high, high_prominence),
            (SwingKind.LOW, candidate.low, low_prominence),
        ):
            if prominence > 0:
                result.append(
                    SwingPoint.create(
                        timestamp=candidate.opened_at,
                        price=price,
                        kind=kind,
                        timeframe=bar.timeframe,
                        hierarchy=self._hierarchy,
                        confirmed_at=utc(as_of),
                        strength=SwingStrength(
                            self._parameters.left_bars, self._parameters.right_bars, prominence
                        ),
                    )
                )
        return tuple(result)
