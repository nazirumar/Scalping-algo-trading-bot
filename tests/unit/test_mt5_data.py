from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from xauusd_scalper.domain.market import DataError
from xauusd_scalper.execution.mt5_adapter import MT5DataAdapter

START = datetime(2026, 9, 14, 8, tzinfo=UTC)


def symbol(name="XAUUSD.a", base="XAU", quote="USD"):
    return SimpleNamespace(
        name=name, currency_base=base, currency_profit=quote, point=0.01, digits=2, chart_mode=0
    )


class TerminalFixture:
    """External SDK boundary fixture; adapter outputs, not mock calls, are asserted."""

    TIMEFRAME_M1 = 1

    def __init__(self):
        self.symbols = [symbol()]
        self.connected = True
        self.server = "fixture-a"
        self.rates = [
            dict(
                time=int(START.timestamp()),
                open=2500,
                high=2502,
                low=2499,
                close=2501,
                tick_volume=10,
                spread=20,
                real_volume=0,
            )
        ]

    def initialize(self, *args, **kwargs):
        return True

    def shutdown(self):
        self.connected = False

    def terminal_info(self):
        return SimpleNamespace(connected=self.connected)

    def account_info(self):
        return SimpleNamespace(login=123, server=self.server)

    def symbols_get(self):
        return self.symbols

    def symbol_select(self, name, visible):
        return True

    def copy_rates_range(self, *args):
        return self.rates

    def symbol_info_tick(self, name):
        return SimpleNamespace(
            time=int(START.timestamp()),
            time_msc=int(START.timestamp() * 1000),
            bid=2500,
            ask=2500.2,
            last=0,
            volume=0,
            flags=6,
            volume_real=0,
        )


def connected(terminal=None):
    adapter = MT5DataAdapter(terminal or TerminalFixture())
    adapter.connect(expected_login=123)
    return adapter


def test_suffix_resolution_and_spread_price_conversion():
    adapter = connected()
    assert adapter.resolve_symbol().broker_symbol == "XAUUSD.a"
    bars = adapter.historical(
        START, START + timedelta(minutes=2), as_of=START + timedelta(minutes=1)
    )
    assert len(bars) == 1
    assert bars[0].spread == pytest.approx(0.2)
    assert bars[0].symbol == "XAUUSD"
    assert bars[0].opened_at == START


def test_ambiguous_symbols_require_explicit_mapping():
    terminal = TerminalFixture()
    terminal.symbols.append(symbol("XAUUSD.b"))
    adapter = connected(terminal)
    with pytest.raises(DataError, match="ambiguous"):
        adapter.resolve_symbol()
    assert adapter.resolve_symbol("XAUUSD.b").broker_symbol == "XAUUSD.b"


def test_wrong_currency_mapping_rejected():
    terminal = TerminalFixture()
    terminal.symbols = [symbol("GOLD", quote="EUR")]
    with pytest.raises(DataError):
        connected(terminal).resolve_symbol("GOLD")


def test_disconnection_and_account_mismatch_fail_closed():
    terminal = TerminalFixture()
    adapter = connected(terminal)
    terminal.connected = False
    with pytest.raises(DataError, match="connected"):
        adapter.resolve_symbol()
    with pytest.raises(DataError, match="account"):
        MT5DataAdapter(TerminalFixture()).connect(expected_login=999)


def test_same_login_on_different_server_invalidates_cached_instrument():
    terminal = TerminalFixture()
    adapter = connected(terminal)
    adapter.resolve_symbol()
    terminal.server = "fixture-b"
    with pytest.raises(DataError, match="account changed"):
        adapter.tick(as_of=START, max_age_seconds=2, max_spread=1)
    terminal.server = "fixture-a"
    with pytest.raises(DataError, match="connected"):
        adapter.tick(as_of=START, max_age_seconds=2, max_spread=1)


def test_configured_server_must_match():
    with pytest.raises(DataError, match="account mismatch"):
        MT5DataAdapter(TerminalFixture()).connect(expected_login=123, expected_server="wrong")


def test_history_error_does_not_become_empty_success():
    terminal = TerminalFixture()
    terminal.rates = None
    adapter = connected(terminal)
    adapter.resolve_symbol()
    with pytest.raises(DataError, match="history"):
        adapter.historical(START, START + timedelta(minutes=1), as_of=START + timedelta(minutes=1))


def test_current_open_bar_is_excluded_and_tick_is_validated():
    adapter = connected()
    adapter.resolve_symbol()
    assert adapter.historical(START, START + timedelta(minutes=1), as_of=START) == []
    assert adapter.tick(as_of=START, max_age_seconds=2, max_spread=1).bid == 2500
    with pytest.raises(DataError, match="stale"):
        adapter.tick(as_of=START + timedelta(seconds=5), max_age_seconds=2, max_spread=1)


@pytest.mark.parametrize("missing", ["first", "last"])
def test_history_cannot_silently_truncate_requested_closed_range(missing):
    terminal = TerminalFixture()
    if missing == "first":
        terminal.rates[0]["time"] += 60
    adapter = connected(terminal)
    adapter.resolve_symbol()
    with pytest.raises(DataError, match="incomplete"):
        adapter.historical(START, START + timedelta(minutes=2), as_of=START + timedelta(minutes=2))


def test_polling_feed_emits_closed_bars_once_in_timeframe_order():
    from xauusd_scalper.data.mt5_feed import MT5Feed

    terminal = TerminalFixture()
    row = terminal.rates[0]
    terminal.rates = [dict(row, time=row["time"] + i * 60) for i in range(5)]
    adapter = connected(terminal)
    adapter.resolve_symbol()
    feed = MT5Feed(adapter, start=START)
    assert [bar.timeframe for bar in feed.poll(START + timedelta(minutes=4, seconds=59))] == [1] * 4
    assert [bar.timeframe for bar in feed.poll(START + timedelta(minutes=5))] == [5, 1]
    assert feed.poll(START + timedelta(minutes=5, seconds=10)) == ()


def test_download_publishes_validated_versioned_segment(tmp_path):
    from xauusd_scalper.app.download import download_segment
    from xauusd_scalper.data.historical import read_candles

    path = tmp_path / "history.parquet"
    count = download_segment(
        connected(),
        start=START,
        end=START + timedelta(minutes=1),
        as_of=START + timedelta(minutes=1),
        output=path,
        dataset_version="fixture-v1",
        source="fixture",
        broker_symbol=None,
    )
    assert count == 1
    assert read_candles(path, dataset_version="fixture-v1", source="fixture")[0].close == 2501
