"""Read-only MT5 boundary. No raw native objects escape into domain logic."""

import importlib
from datetime import UTC, datetime
from typing import Any

from xauusd_scalper.data.validation import validate_segment
from xauusd_scalper.domain.market import Candle, DataError, SymbolMetadata, Tick, utc


class MT5DataAdapter:
    """Dependency-injected native SDK adapter, intentionally without order methods."""

    def __init__(self, client: Any) -> None:
        self._client = client
        self._login: int | None = None
        self._server: str | None = None
        self._symbol: SymbolMetadata | None = None

    @classmethod
    def installed(cls) -> "MT5DataAdapter":
        """Load the optional Windows SDK only when explicitly requested."""
        try:
            return cls(importlib.import_module("MetaTrader5"))
        except ImportError as error:
            raise DataError("MT5 SDK unavailable; install the mt5 extra on Windows") from error

    def connect(
        self,
        *,
        path: str | None = None,
        expected_login: int | None = None,
        expected_server: str | None = None,
    ) -> None:
        """Connect to the configured terminal account; do not change its login."""
        self._login = None
        self._server = None
        self._symbol = None
        ok = self._client.initialize(path) if path else self._client.initialize()
        if not ok:
            raise DataError("MT5 connection failed")
        account = self._client.account_info()
        terminal = self._client.terminal_info()
        if account is None or terminal is None or not terminal.connected:
            self.disconnect()
            raise DataError("MT5 is not connected")
        if (
            not account.server
            or (expected_login is not None and account.login != expected_login)
            or (expected_server is not None and account.server != expected_server)
        ):
            self.disconnect()
            raise DataError("MT5 account mismatch")
        self._login = int(account.login)
        self._server = str(account.server)

    def disconnect(self) -> None:
        """Release SDK connection and invalidate all cached instrument state."""
        self._client.shutdown()
        self._login = None
        self._server = None
        self._symbol = None

    def _require_connected(self) -> None:
        terminal = self._client.terminal_info()
        account = self._client.account_info()
        if self._login is None or terminal is None or not terminal.connected:
            self._login = None
            self._server = None
            self._symbol = None
            raise DataError("MT5 is not connected")
        if account is None or (account.login, account.server) != (self._login, self._server):
            self._login = None
            self._server = None
            self._symbol = None
            raise DataError("MT5 account changed; reconnect and revalidate")

    def resolve_symbol(self, configured: str | None = None) -> SymbolMetadata:
        """Select only metadata-verified XAU/USD; ambiguous aliases require configuration."""
        self._require_connected()
        self._symbol = None
        symbols = self._client.symbols_get()
        if symbols is None:
            raise DataError("MT5 symbol discovery failed")
        candidates = [
            item
            for item in symbols
            if item.currency_base == "XAU"
            and item.currency_profit == "USD"
            and (configured is None or item.name == configured)
        ]
        if not candidates:
            raise DataError("no metadata-verified XAUUSD symbol")
        if len(candidates) != 1:
            raise DataError("ambiguous XAUUSD symbols; configure exact broker symbol")
        item = candidates[0]
        if item.chart_mode != 0:
            raise DataError("only bid-based charts are supported")
        metadata = SymbolMetadata(str(item.name), float(item.point), int(item.digits))
        if not self._client.symbol_select(item.name, True):
            raise DataError("MT5 symbol selection failed")
        self._symbol = metadata
        return metadata

    def _instrument(self) -> SymbolMetadata:
        self._require_connected()
        if self._symbol is None:
            raise DataError("resolve XAUUSD symbol before reading market data")
        return self._symbol

    def historical(self, start: datetime, end: datetime, *, as_of: datetime) -> list[Candle]:
        """Read a contiguous [start,end) M1 segment, excluding every unclosed bar."""
        instrument = self._instrument()
        start, end, as_of = utc(start), utc(end), utc(as_of)
        if start >= end:
            raise DataError("history start must precede end")
        if any(value.second or value.microsecond for value in (start, end)):
            raise DataError("history boundaries must align to minutes")
        covered_end = min(end, as_of.replace(second=0, microsecond=0))
        if covered_end <= start:
            return []
        rates = self._client.copy_rates_range(
            instrument.broker_symbol,
            self._client.TIMEFRAME_M1,
            start,
            end,
        )
        if rates is None or len(rates) == 0:
            raise DataError("MT5 history unavailable or empty")
        bars = []
        for row in rates:
            at = datetime.fromtimestamp(int(row["time"]), UTC)
            if not start <= at < end:
                continue
            bar = Candle(
                at,
                1,
                float(row["open"]),
                float(row["high"]),
                float(row["low"]),
                float(row["close"]),
                int(row["tick_volume"]),
                float(row["spread"]) * instrument.point,
            )
            if bar.closed_at <= as_of:
                bars.append(bar)
        if bars:
            validate_segment(bars, as_of=as_of)
        if not bars or bars[0].opened_at != start or bars[-1].closed_at != covered_end:
            raise DataError("incomplete MT5 history for requested closed range")
        return bars

    def tick(self, *, as_of: datetime, max_age_seconds: float, max_spread: float) -> Tick:
        """Read a bid/ask quote and enforce caller-supplied execution-data limits."""
        instrument = self._instrument()
        raw = self._client.symbol_info_tick(instrument.broker_symbol)
        if raw is None:
            raise DataError("MT5 tick unavailable")
        quote = Tick(
            datetime.fromtimestamp(raw.time_msc / 1000, UTC), float(raw.bid), float(raw.ask)
        )
        quote.validate_at(as_of, max_age_seconds=max_age_seconds, max_spread=max_spread)
        return quote
