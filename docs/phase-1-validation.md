# Phase 1 broker validation gate

The market-data core can be verified using deterministic fixtures. Phase 1's
broker-facing acceptance requires actual source data and remains pending.

## Required input

Use a logged-in MT5 terminal and exact broker XAUUSD symbol, or supply real broker
M1 data plus M5/M15/H1 reference candles with source/timezone metadata. Never send
passwords through chat or commit them. A terminal installation alone is insufficient.

## Acceptance procedure

1. Choose a contiguous liquid-market interval with at least two complete hours,
   away from market opens/closes. Record broker, symbol, price basis and point size.
2. Download closed M1 bars; preserve the immutable Parquet artifact and metadata.
3. Replay each minute through `Aggregator`, passing its exact close time as `as_of`.
4. Compare emitted OHLC and tick volume to the broker's closed M5/M15/H1 candles.
   Price comparisons allow only documented broker price-grid precision. Spread
   aggregation uses the maximum constituent spread and is not expected to equal
   every broker's native aggregate spread convention.
5. Verify timezone alignment, bar counts, first/last coverage and explicit gap errors.
6. Poll the same terminal without placing orders; verify no duplicate closed bars,
   no partial higher-timeframe candles and correct disconnect/account-change failures.
7. Record results and source provenance before promoting to Phase 2 acceptance.

Fixture success does not complete steps 1–6. Neither strategy execution nor live
trading is enabled by this procedure.
