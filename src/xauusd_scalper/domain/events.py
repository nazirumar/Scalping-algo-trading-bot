"""Immutable, point-in-time event envelopes; no database dependencies."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4


@dataclass(frozen=True, slots=True)
class Event:
    """A fact becomes consumable at available_at, never before."""

    event_id: UUID
    run_id: UUID
    sequence: int
    kind: str
    occurred_at: datetime
    available_at: datetime
    entity_id: str
    payload_json: str
    causation_id: UUID | None = None
    schema_version: int = 1

    def __post_init__(self) -> None:
        for name in ("occurred_at", "available_at"):
            value = getattr(self, name)
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError("event timestamps must be timezone-aware")
            object.__setattr__(self, name, value.astimezone(UTC))
        if self.available_at < self.occurred_at:
            raise ValueError("availability cannot precede occurrence")
        if type(self.sequence) is not int or not 0 <= self.sequence < 2**63:
            raise ValueError("sequence must be a non-negative signed 64-bit integer")
        if not self.kind.strip() or not self.entity_id.strip() or self.schema_version != 1:
            raise ValueError("invalid event identity or schema")
        payload = json.loads(self.payload_json)
        if not isinstance(payload, dict):
            raise ValueError("event payload must be a JSON object")
        object.__setattr__(
            self,
            "payload_json",
            json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False),
        )

    @classmethod
    def create(
        cls,
        *,
        run_id: UUID,
        sequence: int,
        kind: str,
        occurred_at: datetime,
        available_at: datetime,
        entity_id: str,
        payload: dict[str, Any],
        causation_id: UUID | None = None,
    ) -> "Event":
        """Detach nested input and serialize once at the decision boundary."""
        return cls(
            uuid4(),
            run_id,
            sequence,
            kind,
            occurred_at,
            available_at,
            entity_id,
            json.dumps(payload, allow_nan=False),
            causation_id,
        )

    @property
    def payload(self) -> dict[str, Any]:
        """Return a detached copy; callers cannot mutate the frozen event."""
        result: dict[str, Any] = json.loads(self.payload_json)
        return result
