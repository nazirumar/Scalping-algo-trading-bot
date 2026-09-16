"""Compose independent timeframe processors without borrowing future structure."""

from datetime import datetime

from xauusd_scalper.domain.market import Candle, DataError, utc
from xauusd_scalper.domain.structure import StructureSnapshot, StructureUpdate
from xauusd_scalper.domain.swings import Hierarchy
from xauusd_scalper.structure.bos import BosDetector
from xauusd_scalper.structure.config import StructureSettings
from xauusd_scalper.structure.pivots import PivotDetector


class StructureEngine:
    """M1 micro/M5 setup internals, M15/H1 external structure; identical pivot rules."""

    def __init__(self, settings: StructureSettings) -> None:
        self._pivots = {
            timeframe: PivotDetector(
                timeframe,
                Hierarchy.EXTERNAL if timeframe >= 15 else Hierarchy.INTERNAL,
                settings.pivot_parameters(timeframe),
            )
            for timeframe in (1, 5, 15, 60)
        }
        self._bos = {
            timeframe: BosDetector(
                timeframe,
                volatility_window=settings.volatility_window,
                break_buffer=settings.break_buffer,
            )
            for timeframe in self._pivots
        }
        self._as_of: datetime | None = None
        self._halted = False

    def snapshot(self, timeframe: int) -> StructureSnapshot:
        """Return current immutable knowledge for a single timeframe."""
        return self._bos[timeframe].snapshot

    def on_bar(self, bar: Candle, *, as_of: datetime) -> StructureUpdate:
        """BOS reads old facts first; new pivot confirmations affect subsequent bars."""
        if self._halted:
            raise DataError("structure hierarchy halted")
        try:
            as_of = utc(as_of)
            if self._as_of is not None and as_of < self._as_of:
                raise DataError("hierarchy availability clock moved backwards")
            detector = self._bos[bar.timeframe]
            breaks = detector.on_bar(bar, as_of=as_of)
            swings = self._pivots[bar.timeframe].on_bar(bar, as_of=as_of)
            for swing in swings:
                detector.observe(swing, as_of=as_of)
            self._as_of = as_of
            return StructureUpdate(swings, breaks, detector.snapshot)
        except DataError:
            self._halted = True
            raise
