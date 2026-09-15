# XAUUSD scalper: initial design

## 1. Repository assessment

On 2026-09-15 the repository contained only `.git`, with no commits, source,
configuration, tests, or repository-specific AGENTS.md. No existing behavior needs
migration. The user specification is the authority; development proceeds in its
Phase 0–19 order. This document is a design, not evidence of trading performance.

## 2. Final directory structure

```text
config/                       validated YAML settings
src/xauusd_scalper/
  domain/                     immutable events, enums, value objects
  data/                       validation, aggregation, Parquet, feeds
  structure/                  confirmed pivots, hierarchy, BOS/MSS
  liquidity/                  pools, equal levels, sessions, sweeps
  smc/                        displacement, FVG, OB, ranges, POIs
  strategy/                   bias, M5/M1 state machines, candidates
  features/                   immutable entry-time snapshots
  ml/                         training, calibration, inference, registry
  risk/                       sizing, limits, expectancy, kill switch
  execution/                  broker port, MT5, reconciliation, management
  backtesting/                replay, simulated broker, metrics
  news/                       provider port and safety gate
  journal/                    transactional persistence and lineage
  monitoring/                 structured logs and health
  app/                        mode-specific composition and CLI
migrations/versions/          explicit Alembic revisions
tests/{unit,integration,replay,leakage,execution}/
datasets/ models/ reports/     ignored generated artifacts
docs/ scripts/ .github/workflows/
```

Only implemented packages are created. Empty future modules are not functionality.

## 3. Dependencies and alternatives

Use Python 3.11+; Pydantic 2 and PyYAML for strict validated configuration;
SQLAlchemy 2, psycopg 3 and Alembic for PostgreSQL; PyArrow for explicit Parquet
schemas; pytest, Ruff and mypy for verification. Standard logging emits JSON.
Research extras will add scikit-learn and XGBoost. MT5 is a Windows-only optional
adapter dependency. Exact resolved packages belong in the environment lock.

Recommended: synchronous modular monolith with explicit event ordering. An async
monolith adds concurrency races without a demonstrated throughput need. Services
add deployment and distributed consistency overhead; defer until measured need.

## 4. Domain model and time

All domain facts carry IDs, symbol, timeframe, event time, and availability time.
UTC-aware times are required. A bar timestamp denotes its opening; availability
begins at close. Pivots carry separate pivot time and confirmation time. Historical
features consume availability time, never merely a historical-looking timestamp.

SwingPoint → LiquidityPool → LiquiditySweep → Displacement → StructureBreak →
FVG/OrderBlock → M5Setup → M1Confirmation → Candidate → FeatureSnapshot →
Prediction → RiskDecision → Order → Position → Trade. Bias snapshots and selected
targets are frozen and referenced by ID. Mutation of lifecycle state creates a
new event rather than rewriting historical observations.

## 5. Component interfaces

Ports use domain objects, never MT5 dictionaries or ORM rows:

* MarketFeed.events(start, end): ordered closed bars/ticks.
* Strategy.on_event(event): zero or more setup/candidate events.
* FeatureBuilder.freeze(candidate, context): immutable schema-versioned snapshot.
* Predictor.score(complete_candidate, snapshot): versioned calibrated estimate.
* Risk.evaluate(candidate, prediction, account, market): approval or reason codes.
* Broker.validate/submit/modify/close/reconcile: typed execution results.
* Journal.append(event): idempotent durable event; conflicting IDs are errors.
* NewsProvider.context(at): point-in-time calendar availability and freshness.

The application wires these ports. Replay and live ingestion call the same
strategy. Risk cannot be bypassed by confidence or broker retries. Missing model,
stale market data, unreconciled execution, or unavailable required safety data
blocks entry and emits a classified error.

## 6. Database schema

Phase 0 creates schema_versions through Alembic, runs, and journal_events.
Runs contain UUID, mode, UTC creation time, configuration hash and provenance
(Git, source, dataset, model, feature version, seed, interval, execution costs).
Journal events contain UUID, run FK, per-run sequence (unique), kind, occurred_at,
available_at, entity_id, causation_id and canonical JSON payload text with a generated
JSONB query projection. Canonical text preserves exact serialized facts despite
JSONB numeric normalization. Events are append-only through the repository API.

Later migrations add liquidity_pools, sweeps, displacements, structure_breaks,
zones, bias_snapshots, setups, state_transitions, candidates, feature_snapshots,
model_versions, predictions, risk_decisions, orders, positions and trades.
Each child has an explicit parent FK corresponding to the lineage above; orders
have a unique client_order_id. Rejections persist alongside approvals. Monetary
and quantity columns use numeric precision, timestamps use timestamptz. No
runtime create_all. Recovery reconciles broker state before accepting new orders.

## 7. Configuration schema

Base: schema version, XAUUSD-only symbol, mode (RESEARCH default), log level,
dataset root. Database URL and credentials are environment-only, excluded from
configuration hashes/logging. Reject unknown keys. LIVE needs an explicit enable
flag and eventually a deployed promotion manifest; a flag alone is not approval.

Later phase-owned models add validated trading, risk, sessions, news and ML files.
Sessions use IANA zones with DST conversion in one service. Risk limits are
bounded, positive, and independent of strategy. Model threshold belongs to the
versioned artifact, not an adjustable runtime confidence dial.

## 8. Event model

Envelope: schema_version, event_id, run_id, sequence, kind, occurred_at,
available_at, entity_id, causation_id, immutable serialized payload. Reject naive
times, availability before occurrence, negative sequence and non-finite JSON.
Replay order is availability time, timeframe priority H1/M15/M5/M1, source
sequence. Only fully closed higher-timeframe bars enter the engine. Same event
reprocessing must not duplicate a transition or an order.

## 9. State machines and mathematical definitions

M5 BUILDING tracks ordered substages BIAS → SWEEP → DISPLACEMENT → MSS → POI.
It then moves WAITING_RETRACE → M1_ARMED → CONFIRMED. INVALIDATED and EXPIRED
are terminal, with explicit reason codes. A zone cannot precede its sweep and
must reference the same causal sequence. Retracement occurs after zone creation.

M1 can start only after M5 touch; local liquidity must be known before its sweep.
Then SWEEP → DISPLACEMENT → CLOSE_CONFIRMED_MSS → ENTRY_FVG → RETRACEMENT →
COMPLETE. Bar and elapsed-time limits both apply; either expiry terminates it.
Each event must match direction, parent ID and monotone availability time.

Proposed definitions to implement and sensitivity-test in owning phases:

* Pivot: strict high/low against L left and R right closed bars; ties do not
  create duplicate pivots; available only at rightmost bar close.
* Equal levels: confirmed same-side pivots within configured past-volatility
  tolerance; pool availability is the later confirmation.
* Sweep: penetration beyond a pre-existing pool by a normalized minimum,
  followed by a close reclaim within N bars; repeated accepted closes beyond
  the pool fail it. Exact touch is not penetration.
* Displacement: directional body/range, close location, path efficiency,
  structural progress and sweep distance all measured from available bars;
  weighted bounded score, optional FVG bonus. Baselines exclude evaluated bars.
* BOS: close beyond a confirmed continuation swing plus normalized buffer.
  MSS additionally requires same-direction preceding sweep and displacement
  against a meaningful opposing swing. Wick-only breaks fail.
* Bull FVG: third low > first high; bear: third high < first low. Available at
  third close. Touch/mitigation begins on subsequent observations. Directional
  fill depth is recorded continuously; distal close invalidates.
* OB: last eligible opposing base at the origin of the causally linked
  displacement that produced MSS; reject bases unrelated to that move.
* Dealing range: confirmed meaningful opposing structural extrema; normalized
  position (price-low)/(high-low), undefined when range is invalid.
* Bias: weighted signed H1/M15 structural evidence; contradictory or weak
  evidence yields NEUTRAL, with explicit contributing reasons.

These are implementation contracts, not empirically validated entry thresholds.

## 10. Testing and research policy

Unit tests cover both directions and all terminal transitions. Prefix invariance
tests compare processing a history prefix with the same prefix of a longer run.
Test pivot delay, HTF close availability, session-level availability, zone
mitigation timing, feature immutability and replay/live event-stream equivalence.
Database tests run against actual PostgreSQL with migration up/down/upgrade.
Parquet tests reject mismatched schemas and preserve UTC timestamps and metadata.

Backtest orders fill no earlier than the next tradable event; bid/ask and costs
apply. If OHLC hits both stop and target, assume stop first. Features freeze
before labeling. Chronological partitions purge samples whose outcome interval
overlaps the next partition. Fit preprocessing only on training; separate model
fit, calibration, threshold validation and untouched test windows. Retain rejected
candidates and report negative results. No live deployment from unit-test success.

## 11. Implementation and acceptance sequence

0. Foundation: packaging, strict config, JSON logging, event envelope, migrated
   run/event journal, schema-checked Parquet, CI; verify unit + real DB tests.
1. Data: read-only MT5, symbol resolution, M1 validation, UTC aggregation;
   prove malformed/missing bars cannot make partial HTF bars look complete.
2–5. Structure, liquidity, SMC and bias: define each algorithm, test point-in-time
   invariance and mirror behavior before integration.
6–8. M5/M1 machines and risk: causal sequence tests, expiry and independent gates.
9. Shared replay and conservative broker: deterministic baseline and lifecycle tests.
10–14. Frozen datasets, baseline, XGBoost, calibration, threshold and ML comparison:
   chronological purged evaluation; locked artifacts and reproducible reports.
15–16. News and execution: historical availability, stale-calendar rejection,
   idempotent intents and broker reconciliation under disconnects.
17–18. Demo and shadow: actual forward evidence, spread/slippage/restart measurement.
19. Deployment: separate explicit human approval and predefined promotion criteria.

Each phase writes tests, implements, verifies, documents and commits before the
next phase. External services/data/account access are recorded as blockers when
unavailable; mocks never substitute for claimed forward-trading evidence.
