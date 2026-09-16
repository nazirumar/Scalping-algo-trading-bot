from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from xauusd_scalper.data.historical import read_candles, write_candles
from xauusd_scalper.data.resampling import Aggregator
from xauusd_scalper.data.validation import validate_segment
from xauusd_scalper.domain.market import Candle, DataError, Tick

START = datetime(2026, 9, 14, 8, tzinfo=UTC)


def minute(index=0):
    return Candle(START + timedelta(minutes=index), 1, 2500, 2502, 2499, 2501, 10, 0.2)


@pytest.mark.parametrize(
    "change",
    [
        {"high": 2499},
        {"low": 2501},
        {"close": float("nan")},
        {"open": 0},
        {"opened_at": datetime(2026, 9, 14)},
        {"timeframe": 3},
        {"tick_volume": -1},
        {"spread": -0.1},
        {"symbol": "EURUSD"},
        {"opened_at": START + timedelta(seconds=1)},
    ],
)
def test_bad_candle_cannot_enter_pipeline(change):
    with pytest.raises(DataError):
        replace(minute(), **change)


def test_validation_rejects_unclosed_duplicate_and_missing_bars():
    with pytest.raises(DataError, match="closed"):
        validate_segment([minute()], as_of=START)
    with pytest.raises(DataError, match="sequence"):
        validate_segment([minute(), minute()], as_of=START + timedelta(hours=1))
    with pytest.raises(DataError, match="gap"):
        validate_segment([minute(), minute(2)], as_of=START + timedelta(hours=1))


def test_aggregation_waits_for_all_constituent_closes():
    aggregator = Aggregator()
    for i in range(4):
        assert aggregator.ingest(minute(i), as_of=minute(i).closed_at) == ()
    result = aggregator.ingest(minute(4), as_of=minute(4).closed_at)
    assert len(result) == 1
    bar = result[0]
    assert (bar.timeframe, bar.open, bar.high, bar.low, bar.close, bar.tick_volume) == (
        5,
        2500,
        2502,
        2499,
        2501,
        50,
    )
    assert bar.opened_at == START
    assert bar.closed_at == START + timedelta(minutes=5)


def test_partial_initial_bucket_never_appears_complete():
    aggregator = Aggregator()
    results = []
    for i in range(2, 10):
        results.extend(aggregator.ingest(minute(i), as_of=minute(i).closed_at))
    assert [(bar.timeframe, bar.opened_at) for bar in results] == [
        (5, START + timedelta(minutes=5))
    ]


def test_gap_requires_new_segment_and_cannot_silently_recover():
    aggregator = Aggregator()
    aggregator.ingest(minute(), as_of=minute().closed_at)
    with pytest.raises(DataError, match="gap"):
        aggregator.ingest(minute(2), as_of=minute(2).closed_at)
    with pytest.raises(DataError, match="halted"):
        aggregator.ingest(minute(3), as_of=minute(3).closed_at)


def test_prefix_replay_equivalence_and_simultaneous_order():
    def replay(count):
        aggregator = Aggregator()
        outputs = []
        for i in range(count):
            outputs.extend(aggregator.ingest(minute(i), as_of=minute(i).closed_at))
        return outputs

    prefix, full = replay(30), replay(60)
    assert prefix == [bar for bar in full if bar.closed_at <= START + timedelta(minutes=30)]
    assert [bar.timeframe for bar in full[-3:]] == [60, 15, 5]


def test_ticks_require_valid_fresh_quotes():
    with pytest.raises(DataError):
        Tick(START, 2501, 2500)
    tick = Tick(START, 2500, 2500.2)
    with pytest.raises(DataError, match="stale"):
        tick.validate_at(START + timedelta(seconds=10), max_age_seconds=2, max_spread=1)
    with pytest.raises(DataError, match="future"):
        tick.validate_at(START - timedelta(seconds=1), max_age_seconds=2, max_spread=1)
    with pytest.raises(DataError, match="spread"):
        tick.validate_at(START, max_age_seconds=2, max_spread=0.1)


def test_historical_parquet_round_trip(tmp_path):
    path = tmp_path / "segment.parquet"
    candles = [minute(i) for i in range(5)]
    write_candles(
        path,
        candles,
        as_of=START + timedelta(minutes=5),
        dataset_version="fixture-v1",
        source="fixture",
    )
    assert read_candles(path, dataset_version="fixture-v1", source="fixture") == candles
    with pytest.raises(ValueError, match="schema"):
        read_candles(path, dataset_version="different", source="fixture")
