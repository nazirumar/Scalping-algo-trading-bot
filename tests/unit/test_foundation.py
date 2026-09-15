import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from xauusd_scalper.config import Settings, config_hash, load_settings
from xauusd_scalper.domain.events import Event
from xauusd_scalper.monitoring.logging import JsonFormatter


def test_default_cannot_enable_trading():
    settings = Settings()
    assert settings.mode == "RESEARCH"
    assert not settings.live_enabled


@pytest.mark.parametrize(
    "values",
    [
        {"symbol": "EURUSD"},
        {"mode": "LVE"},
        {"mode": "LIVE"},
        {"unknown_risk_override": True},
        {"live_enabled": "false"},
    ],
)
def test_invalid_or_implicit_trading_configuration_rejected(values):
    with pytest.raises(ValueError):
        Settings.model_validate(values)


def test_yaml_loader_and_hash_are_reproducible(tmp_path: Path):
    path = tmp_path / "config.yaml"
    path.write_text("mode: SHADOW\nsymbol: XAUUSD\n", encoding="utf-8")
    settings = load_settings(path)
    assert settings.mode == "SHADOW"
    assert config_hash(settings) == config_hash(Settings(mode="SHADOW"))
    assert config_hash(settings) != config_hash(Settings())


def test_yaml_rejects_duplicate_keys(tmp_path: Path):
    path = tmp_path / "config.yaml"
    path.write_text("mode: RESEARCH\nmode: LIVE\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        load_settings(path)


def event_values():
    now = datetime(2026, 9, 15, tzinfo=UTC)
    return dict(
        run_id=uuid4(),
        sequence=0,
        kind="SYSTEM_STARTED",
        occurred_at=now,
        available_at=now,
        entity_id="system",
    )


def test_payload_is_detached_and_immutable():
    payload = {"nested": {"value": 1}}
    event = Event.create(**event_values(), payload=payload)
    payload["nested"]["value"] = 9
    decoded = event.payload
    decoded["nested"]["value"] = 5
    assert event.payload == {"nested": {"value": 1}}


def test_event_rejects_nan_payload():
    with pytest.raises(ValueError):
        Event.create(**event_values(), payload={"price": float("nan")})


@pytest.mark.parametrize("sequence", [0.5, float("nan"), True, 2**63])
def test_event_sequence_must_fit_postgresql_bigint(sequence):
    values = event_values()
    values["sequence"] = sequence
    with pytest.raises(ValueError):
        Event.create(**values, payload={})


@pytest.mark.parametrize("mutation", ["naive", "future", "negative"])
def test_event_rejects_invalid_time_or_sequence(mutation):
    values = event_values()
    if mutation == "naive":
        values["occurred_at"] = datetime(2026, 9, 15)
    elif mutation == "future":
        values["available_at"] -= timedelta(seconds=1)
    else:
        values["sequence"] = -1
    with pytest.raises(ValueError):
        Event.create(**values, payload={})


def test_json_logs_include_context_without_secrets():
    record = logging.LogRecord("xauusd", logging.INFO, "", 0, "started", (), None)
    record.context = {
        "setup_id": "abc",
        "password": "do-not-print",
        "nested": {"api_key": "hidden"},
    }
    result = json.loads(JsonFormatter().format(record))
    assert result["message"] == "started"
    assert result["context"]["setup_id"] == "abc"
    assert "do-not-print" not in json.dumps(result)
    assert "hidden" not in json.dumps(result)
