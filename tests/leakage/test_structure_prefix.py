from datetime import UTC, datetime, timedelta

from xauusd_scalper.domain.market import Candle
from xauusd_scalper.domain.swings import Hierarchy
from xauusd_scalper.structure.config import PivotParameters, StructureSettings
from xauusd_scalper.structure.hierarchy import StructureEngine
from xauusd_scalper.structure.pivots import PivotDetector


def replay(length):
    detector = PivotDetector(1, Hierarchy.INTERNAL, PivotParameters(left_bars=2, right_bars=2))
    outputs = []
    start = datetime(2026, 9, 14, tzinfo=UTC)
    for i in range(length):
        center = 2500 + [0, 1, 3, 1, 0, -2, 0][i % 7]
        candle = Candle(
            start + timedelta(minutes=i), 1, center, center + 1, center - 1, center, 1, 0.1
        )
        outputs.extend(detector.on_bar(candle, as_of=candle.closed_at))
    return outputs


def test_every_prefix_has_identical_pivots_without_future_confirmations():
    full = replay(50)
    start = datetime(2026, 9, 14, tzinfo=UTC)
    for count in range(1, 50):
        cutoff = start + timedelta(minutes=count)
        assert replay(count) == [pivot for pivot in full if pivot.confirmed_at <= cutoff]


def test_replay_ids_and_confirmations_are_reproducible():
    assert replay(50) == replay(50)
    assert len({pivot.id for pivot in replay(50)}) == len(replay(50))


def test_full_structure_prefix_equivalence_includes_actual_bos_events():
    prices = [
        (11, 9, 10),
        (12, 10, 11),
        (11, 9, 10),
        (10, 8, 9),
        (11, 9, 10),
        (14, 11, 13),
        (13, 11, 12),
        (12, 10, 11),
        (13, 11, 12),
        (16, 12, 15),
        (17, 14, 16),
    ]
    start = datetime(2026, 9, 14, tzinfo=UTC)
    settings = StructureSettings(
        m1=PivotParameters(left_bars=1, right_bars=1), volatility_window=3, break_buffer=0.1
    )

    def run(count, mirrored):
        engine = StructureEngine(settings)
        result = []
        for i, (high, low, close) in enumerate(prices[:count]):
            if mirrored:
                high, low, close = 30 - low, 30 - high, 30 - close
            candle = Candle(
                start + timedelta(minutes=i), 1, (high + low) / 2, high, low, close, 1, 0.1
            )
            result.append(engine.on_bar(candle, as_of=candle.closed_at))
        return result

    for mirrored in (False, True):
        full = run(len(prices), mirrored)
        breaks = [event for update in full for event in update.breaks]
        assert len(breaks) == 1
        assert breaks[0].direction == ("BEARISH" if mirrored else "BULLISH")
        for count in range(1, len(prices)):
            assert run(count, mirrored) == full[:count]
