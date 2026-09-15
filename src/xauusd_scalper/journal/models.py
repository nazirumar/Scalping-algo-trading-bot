"""SQLAlchemy schema metadata. Schema changes happen only through migrations."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

metadata = sa.MetaData()
runs = sa.Table(
    "runs",
    metadata,
    sa.Column("run_id", UUID(as_uuid=True), primary_key=True),
    sa.Column("mode", sa.String(16), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("config_hash", sa.String(64), nullable=False),
    sa.Column("provenance", JSONB, nullable=False),
    sa.CheckConstraint(
        "mode IN ('RESEARCH','BACKTEST','TRAIN','DEMO','SHADOW','LIVE')", name="ck_run_mode"
    ),
)
events = sa.Table(
    "journal_events",
    metadata,
    sa.Column("event_id", UUID(as_uuid=True), primary_key=True),
    sa.Column("run_id", UUID(as_uuid=True), sa.ForeignKey("runs.run_id"), nullable=False),
    sa.Column("sequence", sa.BigInteger, nullable=False),
    sa.Column("kind", sa.String(80), nullable=False),
    sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("entity_id", sa.String(128), nullable=False),
    sa.Column("causation_id", UUID(as_uuid=True), sa.ForeignKey("journal_events.event_id")),
    sa.Column("schema_version", sa.Integer, nullable=False),
    sa.Column("payload_json", sa.Text, nullable=False),
    sa.Column("payload", JSONB, sa.Computed("payload_json::jsonb", persisted=True)),
    sa.UniqueConstraint("run_id", "sequence", name="uq_event_run_sequence"),
    sa.CheckConstraint("sequence >= 0", name="ck_event_sequence"),
    sa.CheckConstraint("available_at >= occurred_at", name="ck_event_availability"),
    sa.CheckConstraint("schema_version = 1", name="ck_event_schema"),
)
