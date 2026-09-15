"""Strict configuration with no implicit activation of trading."""

import hashlib
import json
from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, StrictBool, model_validator

Mode = Literal["RESEARCH", "BACKTEST", "TRAIN", "DEMO", "SHADOW", "LIVE"]


class Settings(BaseModel):
    """Phase 0 settings; strategy parameters arrive with their owning phases."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1] = 1
    symbol: Literal["XAUUSD"] = "XAUUSD"
    mode: Mode = "RESEARCH"
    live_enabled: StrictBool = False
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    dataset_root: str = "datasets"

    @model_validator(mode="after")
    def validate_live(self) -> Self:
        if self.mode == "LIVE" and not self.live_enabled:
            raise ValueError("LIVE requires explicit live_enabled; deployment approval is separate")
        if not self.dataset_root.strip():
            raise ValueError("dataset_root cannot be empty")
        return self


class UniqueKeyLoader(yaml.SafeLoader):
    """Reject YAML shadowed keys instead of silently taking the last value."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        keys = [self.construct_object(key, deep=deep) for key, _ in node.value]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate YAML key")
        return super().construct_mapping(node, deep=deep)


def load_settings(path: Path) -> Settings:
    """Load one explicit YAML mapping; reject malformed or ambiguous input."""
    with path.open(encoding="utf-8") as stream:
        values = yaml.load(stream, Loader=UniqueKeyLoader)
    if not isinstance(values, dict):
        raise ValueError("configuration must be a YAML mapping")
    return Settings.model_validate(values)


def config_hash(settings: Settings) -> str:
    """Hash canonical non-secret settings for reproducibility."""
    encoded = json.dumps(settings.model_dump(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()
