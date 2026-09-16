# XAUUSD SMC/ICT research system

A phased Python modular monolith for deterministic XAUUSD setup detection,
point-in-time research, realistic replay and independently gated execution.
SMC validates setups; ML scores completed candidates; risk permits execution.

**Current implementation: Phase 0 foundation and Phase 1 market-data core.**
Broker-data validation for Phase 1 remains pending. There is no strategy, model,
backtester or broker order runner yet. No profitability or deployment claim is made.

## Design and development

Read [the initial architecture](docs/architecture.md) for the repository assessment,
final layout, dependencies, domain model, interfaces, database/configuration schemas,
events, state machines, testing strategy and full phase sequence. The
[Phase 0 plan](docs/superpowers/plans/2026-09-15-phase-0.md) tracks foundation work.

## Install

Install Python 3.11–3.14 and uv. In the repository:

```powershell
uv sync --locked
uv run xauusd validate-config
uv run pytest tests/unit -q
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```

`uv.lock` pins dependencies; `pyproject.toml` declares compatibility bounds. On a
sandboxed Windows machine, set `UV_CACHE_DIR` to an ignored workspace directory
if the global uv cache is inaccessible. Python 3.14 has been used locally;
the CI matrix also targets 3.11. MT5 wheel compatibility is a separate Phase 1 check.

## Configuration and secrets

`config/base.yaml` is the validated entry point. Unknown keys, duplicate YAML keys,
invalid modes and non-XAUUSD symbols are rejected. Default mode is RESEARCH.
LIVE requires an explicit flag, but no execution runner exists in this phase,
even when that flag is set. Actual deployment additionally requires explicit human
approval and promotion evidence.

`.env.example` lists environment variable names. Supply secrets through your
environment or secret manager. The CLI does not automatically load `.env`.
Never put credentials in YAML, event payloads, provenance, free-text logs or Git.
Structured log context redacts sensitive field names recursively; it cannot make
arbitrary prose safe. Configuration hashes exclude environment secrets.

## PostgreSQL and migrations

With Docker available, set `POSTGRES_PASSWORD` and run:

```powershell
docker compose up -d postgres
# Set DATABASE_URL securely to a postgresql+psycopg URL for the intended database.
uv run alembic upgrade head
uv run alembic current
```

The Compose service binds localhost and stores data in a named volume. An existing
PostgreSQL 18 installation also works. Application startup never creates schema.
Migrations create `runs` and `journal_events`; future phase migrations add domain
tables. `Journal` atomically inserts facts, accepts identical retries and rejects
conflicting event IDs or producer sequence numbers. Database exceptions propagate
to the caller; later runners must halt entry processing on journal failure.

For integration tests, set `TEST_DATABASE_URL` to a **disposable database**:

```powershell
uv run pytest -q
```

These tests apply, downgrade and reapply migrations, dropping the test tables.
Never point them at an operational database. Without that variable, PostgreSQL
tests explicitly skip; skipped tests are not database verification. CI provisions
a disposable PostgreSQL service and runs them.

## Parquet research infrastructure

`ParquetStore` requires an explicit Arrow schema with `schema_version` metadata.
It rejects mismatched fields/types/metadata and nulls in non-nullable fields.
It writes a complete temporary file then publishes it without overwriting an
existing artifact. This local-file implementation requires hard-link support
(NTFS or a compatible local POSIX filesystem); object stores need another adapter.
Callers supply dataset provenance and feature-specific schemas in later phases.

## Events and observability

Events distinguish occurrence from availability, normalize aware times to UTC,
reject availability before occurrence and serialize detached payloads. Decoding
returns a copy. Producers assign sequence numbers and causal IDs. PostgreSQL
preserves the envelope and canonical payload text, with a generated JSONB query
projection; JSON logging exposes operational context.
Model outputs and trade results will enter this same lineage in later phases.

## Phase 1 market data

`Candle` validates positive finite OHLC, UTC minute/timeframe alignment, canonical
symbol, non-negative tick volume and spread. Its availability is `closed_at`.
`Tick` validates bid/ask and caller-configured age/spread limits. `Aggregator`
requires contiguous closed M1 inputs and emits H1/M15/M5 only when every
constituent minute is present. An initial partial bucket never becomes a full bar.
`MT5Feed.poll(as_of)` orders simultaneous closes H1 → M15 → M5 → M1 and advances
its in-memory cursor only after a valid batch. Repeated polls do not repeat bars.
Restart persistence and broker reconciliation are later-phase responsibilities.

The MT5 adapter verifies XAU/USD currency metadata and bid-chart mode. Multiple
broker aliases require an explicit symbol. It rejects disconnection, account
changes, empty history, internal gaps and truncated closed ranges. It never
submits, modifies or closes orders. The current account must already be logged in.
`MT5_LOGIN` and `MT5_SERVER` optionally pin the expected account identity;
`MT5_TERMINAL_PATH` selects the
installed terminal. Python initialization may start that terminal when the command
is explicitly run. Password-based login or account switching is not implemented in this phase.

On Windows, install the locked optional SDK:

```powershell
uv sync --locked --extra mt5
uv run --extra mt5 xauusd-download --help
```

Example for a **contiguous interval within your broker's market hours**, after
setting the environment and selecting the exact broker symbol:

```powershell
uv run --extra mt5 xauusd-download --start 2026-09-14T08:00:00Z --end 2026-09-14T09:00:00Z --output datasets/xauusd-m1.parquet --dataset-version broker-sample-v1 --source your-broker --broker-symbol XAUUSD
```

The source label is user-supplied provenance; use the real broker identifier.
Do not include credentials. Every file carries the dataset version, source,
schema version, bid-price basis and spread units. Existing files are never replaced.
Market closures and data gaps must be imported as explicitly separate contiguous
segments. No weekend/session gap is silently filled or accepted. This first
download command loads one interval in memory; large histories require separate
bounded intervals. Historical broker spread is preserved, not assumed to supply
the complete historical ask path needed for execution simulation.

Official references: [MT5 history/time semantics](https://www.mql5.com/en/docs/python_metatrader5/mt5copyratesrange_py),
[symbol discovery](https://www.mql5.com/en/docs/python_metatrader5/mt5symbolsget_py),
[tick retrieval](https://www.mql5.com/en/docs/python_metatrader5/mt5symbolinfotick_py).

## Modes and phase status

| Capability | Planned phase | Status |
|---|---:|---|
| Config validation, journal, Parquet infrastructure | 0 | Implemented; see verification report |
| MT5 configuration, historical import, tick/candle data | 1 | Core implemented; real broker validation pending |
| SMC algorithms, HTF bias and setup state machines | 2–7 | Not implemented |
| Independent risk and structural geometry | 8 | Not implemented |
| Research replay and backtesting | 9 | Not implemented |
| Datasets, ML training and evaluation | 10–14 | Not implemented |
| News gate and MT5 execution/recovery | 15–16 | Not implemented |
| Demo forward test and shadow runner | 17–18 | Not implemented |
| Controlled live deployment | 19 | Separate approval and evidence required |

Research, backtest, train, demo and shadow commands will be documented
when their implementations exist. MT5 reads go through one adapter;
raw MT5 calls do not enter strategy code. Future SHADOW processes live data and
journals hypothetical orders without submitting them.

## Tests and limitations

Foundation tests cover unsafe configuration, immutable payloads, event timing,
secret redaction, Parquet round trips and schema enforcement, real PostgreSQL
migration lifecycle and journal retries. Phase 1 adds malformed-data, closed-bar,
gap, prefix replay, polling deduplication, broker-boundary and historical export tests.
Trading-specific leakage tests, execution
stress tests, model tests and replay equivalence belong to their respective phases.
Passing foundation tests does not establish strategy correctness or trading edge.

Dependency references: [Pydantic models](https://docs.pydantic.dev/latest/concepts/models/),
[SQLAlchemy](https://www.sqlalchemy.org/),
[Apache Arrow Parquet](https://arrow.apache.org/docs/python/parquet.html).
