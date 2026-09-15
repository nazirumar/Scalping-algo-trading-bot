"""Transactional PostgreSQL event journal with conflicting-retry detection."""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, or_, select
from sqlalchemy.dialects.postgresql import insert

from xauusd_scalper.config import Mode
from xauusd_scalper.domain.events import Event
from xauusd_scalper.journal.models import events, runs


class Journal:
    """Persistence adapter. It never creates schema or submits broker orders."""

    def __init__(self, engine: Engine) -> None:
        if engine.dialect.name != "postgresql":
            raise ValueError("Journal requires PostgreSQL")
        self.engine = engine

    def start_run(
        self, run_id: UUID, mode: Mode, config_hash: str, provenance: dict[str, Any]
    ) -> None:
        """Record non-secret run provenance before appending events."""
        if len(config_hash) != 64 or any(c not in "0123456789abcdef" for c in config_hash):
            raise ValueError("config_hash must be SHA-256 hex")
        json.dumps(provenance, allow_nan=False)
        with self.engine.begin() as connection:
            connection.execute(
                runs.insert().values(
                    run_id=run_id,
                    mode=mode,
                    config_hash=config_hash,
                    provenance=provenance,
                    created_at=datetime.now(UTC),
                )
            )

    def append(self, event: Event) -> bool:
        """True for new facts, False for identical retries; conflicting retries fail."""
        values = {
            "event_id": event.event_id,
            "run_id": event.run_id,
            "sequence": event.sequence,
            "kind": event.kind,
            "occurred_at": event.occurred_at,
            "available_at": event.available_at,
            "entity_id": event.entity_id,
            "causation_id": event.causation_id,
            "schema_version": event.schema_version,
            "payload_json": event.payload_json,
        }
        with self.engine.begin() as connection:
            inserted = connection.execute(
                insert(events)
                .values(**values)
                .on_conflict_do_nothing()
                .returning(events.c.event_id)
            ).scalar_one_or_none()
            if inserted is not None:
                return True
            existing = (
                connection.execute(
                    select(events).where(
                        or_(
                            events.c.event_id == event.event_id,
                            (events.c.run_id == event.run_id)
                            & (events.c.sequence == event.sequence),
                        )
                    )
                )
                .mappings()
                .all()
            )
            if len(existing) != 1:
                raise ValueError("journal event identity conflict")
            stored = dict(existing[0])
            stored.pop("payload")  # Generated JSONB projection is not the canonical source.
            if stored != values:
                raise ValueError("journal event identity conflict")
            return False

    def events(self, run_id: UUID) -> list[Event]:
        """Restore frozen events in producer sequence order."""
        with self.engine.connect() as connection:
            rows = (
                connection.execute(
                    select(events).where(events.c.run_id == run_id).order_by(events.c.sequence)
                )
                .mappings()
                .all()
            )
        return [
            Event(
                event_id=row["event_id"],
                run_id=row["run_id"],
                sequence=row["sequence"],
                kind=row["kind"],
                occurred_at=row["occurred_at"],
                available_at=row["available_at"],
                entity_id=row["entity_id"],
                payload_json=row["payload_json"],
                causation_id=row["causation_id"],
                schema_version=row["schema_version"],
            )
            for row in rows
        ]
