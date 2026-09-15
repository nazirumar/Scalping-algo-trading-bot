"""Run only against a disposable PostgreSQL database: migrations drop these tables."""

import os
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from xauusd_scalper.domain.events import Event
from xauusd_scalper.journal.repository import Journal


@pytest.fixture
def engine(monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL must name a disposable PostgreSQL database")
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    engine = create_engine(url)
    yield engine
    engine.dispose()
    command.downgrade(config, "base")


@pytest.mark.integration
@pytest.mark.parametrize("payload", [{"reason": "test"}, {"value": 1e20}])
def test_migration_journal_idempotency_and_conflict(engine, payload):
    assert {"runs", "journal_events"}.issubset(inspect(engine).get_table_names())
    journal = Journal(engine)
    run_id = uuid4()
    journal.start_run(run_id, "RESEARCH", "a" * 64, {"dataset_version": "fixture-v1"})
    now = datetime(2026, 9, 15, tzinfo=UTC)
    event = Event.create(
        run_id=run_id,
        sequence=0,
        kind="SYSTEM_STARTED",
        occurred_at=now,
        available_at=now,
        entity_id="system",
        payload=payload,
    )
    assert journal.append(event) is True
    assert journal.append(event) is False
    restored = journal.events(run_id)
    assert len(restored) == 1
    assert restored[0] == event
    altered = Event.create(
        run_id=run_id,
        sequence=0,
        kind="SYSTEM_STARTED",
        occurred_at=now,
        available_at=now,
        entity_id="system",
        payload={"reason": "conflicting data"},
    )
    with pytest.raises(ValueError, match="conflict"):
        journal.append(altered)
    assert len(journal.events(run_id)) == 1


@pytest.mark.integration
def test_retry_distinguishes_nested_json_boolean_from_number(engine):
    journal = Journal(engine)
    run_id = uuid4()
    journal.start_run(run_id, "RESEARCH", "a" * 64, {})
    now = datetime(2026, 9, 15, tzinfo=UTC)
    event = Event.create(
        run_id=run_id,
        sequence=0,
        kind="DECISION",
        occurred_at=now,
        available_at=now,
        entity_id="candidate",
        payload={"decision": {"approved": True}},
    )
    journal.append(event)
    changed = replace(event, payload_json='{"decision":{"approved":1}}')
    with pytest.raises(ValueError, match="conflict"):
        journal.append(changed)


@pytest.mark.integration
def test_migration_can_upgrade_after_downgrade(engine):
    config = Config("alembic.ini")
    command.downgrade(config, "base")
    assert "journal_events" not in inspect(engine).get_table_names()
    command.upgrade(config, "head")
    assert "journal_events" in inspect(engine).get_table_names()
