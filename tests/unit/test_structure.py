from datetime import UTC, datetime, timedelta

import pytest

from xauusd_scalper.domain.market import Candle, DataError
from xauusd_scalper.domain.swings import Hierarchy, SwingKind, SwingPoint, SwingStrength
from xauusd_scalper.structure.bos import BosDetector
from xauusd_scalper.structure.config import PivotParameters, StructureSettings
from xauusd_scalper.structure.hierarchy import StructureEngine
from xauusd_scalper.structure.pivots import PivotDetector

START = datetime(2026, 9, 14, 8, tzinfo=UTC)


def bar(i, high=14, low=11, close=12, timeframe=1):
    return Candle(
        START + timedelta(minutes=i * timeframe),
        timeframe,
        (high + low) / 2,
        high,
        low,
        close,
        10,
        0.1,
    )


def pivot_detector(timeframe=1):
    return PivotDetector(timeframe, Hierarchy.INTERNAL, PivotParameters(left_bars=1, right_bars=1))


def test_pivot_does_not_exist_until_right_bar_closes():
    detector = pivot_detector()
    assert detector.on_bar(bar(0, high=13), as_of=bar(0).closed_at) == ()
    assert detector.on_bar(bar(1, high=15), as_of=bar(1).closed_at) == ()
    final = bar(2, high=14)
    pivots = detector.on_bar(final, as_of=final.closed_at)
    assert len(pivots) == 1
    pivot = pivots[0]
    assert pivot.kind == SwingKind.HIGH
    assert pivot.timestamp == START + timedelta(minutes=1)
    assert pivot.confirmed_at == START + timedelta(minutes=3)
    assert pivot.price == 15
    assert pivot.strength.prominence == 1


def test_delayed_observation_does_not_backdate_confirmation():
    detector = pivot_detector()
    detector.on_bar(bar(0, high=13), as_of=bar(0).closed_at)
    detector.on_bar(bar(1, high=15), as_of=bar(1).closed_at)
    pivots = detector.on_bar(bar(2), as_of=START + timedelta(minutes=10))
    assert pivots[0].confirmed_at == START + timedelta(minutes=10)


def test_equal_highs_are_not_strict_pivots():
    detector = pivot_detector()
    result = []
    for i, high in enumerate([13, 15, 15, 14]):
        candle = bar(i, high=high)
        result.extend(detector.on_bar(candle, as_of=candle.closed_at))
    assert result == []


def test_low_pivot_mirrors_high_rule():
    detector = pivot_detector()
    result = ()
    for i, low in enumerate([10, 8, 9]):
        candle = bar(i, low=low)
        result = detector.on_bar(candle, as_of=candle.closed_at)
    assert len(result) == 1
    assert (result[0].kind, result[0].price, result[0].strength.prominence) == (SwingKind.LOW, 8, 1)


@pytest.mark.parametrize("invalid", ["open", "gap", "duplicate", "wrong_tf", "clock"])
def test_invalid_stream_halts_pivot_processor(invalid):
    detector = pivot_detector()
    detector.on_bar(bar(0), as_of=START + timedelta(minutes=5))
    candle = bar(1)
    as_of = START + timedelta(minutes=6)
    if invalid == "open":
        as_of = candle.opened_at
    elif invalid == "gap":
        candle = bar(2)
    elif invalid == "duplicate":
        candle = bar(0)
    elif invalid == "wrong_tf":
        candle = bar(1, timeframe=5)
    else:
        as_of = candle.closed_at
    with pytest.raises(DataError):
        detector.on_bar(candle, as_of=as_of)
    with pytest.raises(DataError, match="halted"):
        detector.on_bar(bar(2), as_of=START + timedelta(minutes=10))


def swing(index, kind, price):
    return SwingPoint.create(
        timestamp=START + timedelta(minutes=index),
        price=price,
        kind=kind,
        timeframe=1,
        hierarchy=Hierarchy.INTERNAL,
        confirmed_at=START + timedelta(minutes=index + 2),
        strength=SwingStrength(left_bars=1, right_bars=1, prominence=1),
    )


def prepared_bos(bullish=True):
    detector = BosDetector(1, volatility_window=3, break_buffer=0.1)
    prices = [12, 8, 14, 10] if bullish else [12, 8, 10, 6]
    for i, price in enumerate(prices):
        detector.observe(
            swing(i, SwingKind.HIGH if i % 2 == 0 else SwingKind.LOW, price),
            as_of=START + timedelta(minutes=5),
        )
    for i in range(5, 8):
        candle = bar(i) if bullish else bar(i, high=9, low=6, close=8)
        assert detector.on_bar(candle, as_of=candle.closed_at) == ()
    return detector


@pytest.mark.parametrize("bullish", [True, False])
def test_bos_requires_close_uses_prior_scale_and_only_fires_once(bullish):
    detector = prepared_bos(bullish)
    candle = bar(8, high=20, low=10, close=14.5) if bullish else bar(8, high=10, low=1, close=5.5)
    breaks = detector.on_bar(candle, as_of=candle.closed_at)
    assert len(breaks) == 1
    result = breaks[0]
    assert result.kind == "BOS"
    assert result.direction == ("BULLISH" if bullish else "BEARISH")
    assert result.close_beyond == pytest.approx(0.5)
    assert result.normalized_strength == pytest.approx(1 / 6)
    next_bar = bar(9, high=20, low=10, close=15) if bullish else bar(9, high=10, low=1, close=5)
    assert detector.on_bar(next_bar, as_of=next_bar.closed_at) == ()


def test_wick_break_is_not_bos():
    detector = prepared_bos()
    candle = bar(8, high=20, low=11, close=13)
    assert detector.on_bar(candle, as_of=candle.closed_at) == ()


def test_opposing_break_invalidates_structure_without_inventing_mss():
    detector = prepared_bos()
    previous = detector.snapshot
    candle = bar(8, high=13, low=8, close=9)
    assert detector.on_bar(candle, as_of=candle.closed_at) == ()
    assert detector.snapshot.direction == "NEUTRAL"
    assert detector.snapshot.reason == "OPPOSING_CLOSE_REQUIRES_MSS"
    assert previous.direction == "BULLISH"


def test_future_swing_is_rejected():
    detector = BosDetector(1, volatility_window=3, break_buffer=0.1)
    with pytest.raises(DataError, match="future"):
        detector.observe(swing(0, SwingKind.HIGH, 14), as_of=START)


def test_swing_observation_cannot_move_behind_the_processed_bar_clock():
    detector = prepared_bos()
    with pytest.raises(DataError, match="clock"):
        detector.observe(swing(4, SwingKind.HIGH, 16), as_of=START + timedelta(minutes=7))
    with pytest.raises(DataError, match="halted"):
        detector.on_bar(bar(8), as_of=bar(8).closed_at)


def test_no_bos_without_directional_structure():
    detector = BosDetector(1, volatility_window=3, break_buffer=0.1)
    for i in range(4):
        candle = bar(i, high=20, low=10, close=19)
        assert detector.on_bar(candle, as_of=candle.closed_at) == ()
    assert detector.snapshot.direction == "NEUTRAL"


def test_no_late_bos_when_price_was_already_beyond_level_during_warmup():
    detector = BosDetector(1, volatility_window=3, break_buffer=0.1)
    for i, price in enumerate([12, 8, 14, 10]):
        detector.observe(
            swing(i, SwingKind.HIGH if i % 2 == 0 else SwingKind.LOW, price),
            as_of=START + timedelta(minutes=5),
        )
    for i in range(5, 10):
        candle = bar(i, high=16, low=13, close=15)
        assert detector.on_bar(candle, as_of=candle.closed_at) == ()


def test_hierarchy_routes_independent_timeframes():
    settings = StructureSettings(
        m1=PivotParameters(left_bars=1, right_bars=1), h1=PivotParameters(left_bars=1, right_bars=1)
    )
    engine = StructureEngine(settings)
    result = None
    for i, high in enumerate([13, 15, 14]):
        candle = bar(i, high=high, timeframe=60)
        result = engine.on_bar(candle, as_of=candle.closed_at)
    assert result.swings[0].hierarchy == Hierarchy.EXTERNAL
    assert result.swings[0].timeframe == 60
    assert engine.snapshot(1).direction == "NEUTRAL"


@pytest.mark.parametrize(
    "config",
    [
        {"volatility_window": 0},
        {"break_buffer": -1},
        {"break_buffer": float("nan")},
        {"m1": {"left_bars": 0}},
        {"m1": {"right_bars": True}},
        {"unknown": 1},
    ],
)
def test_invalid_structure_configuration_rejected(config):
    with pytest.raises(ValueError):
        StructureSettings.model_validate(config)
