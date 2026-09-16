"""Validated centralized structure parameters; defaults require research validation."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from xauusd_scalper.config import UniqueKeyLoader


class PivotParameters(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    left_bars: StrictInt = Field(default=2, ge=1, le=50)
    right_bars: StrictInt = Field(default=2, ge=1, le=50)


class StructureSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    m1: PivotParameters = Field(default_factory=PivotParameters)
    m5: PivotParameters = Field(default_factory=PivotParameters)
    m15: PivotParameters = Field(default_factory=lambda: PivotParameters(left_bars=3, right_bars=3))
    h1: PivotParameters = Field(default_factory=lambda: PivotParameters(left_bars=3, right_bars=3))
    volatility_window: StrictInt = Field(default=20, ge=2, le=1000)
    break_buffer: float = Field(default=0.1, gt=0, allow_inf_nan=False, strict=True)

    def pivot_parameters(self, timeframe: int) -> PivotParameters:
        """Map a supported timeframe to its own explicit confirmation window."""
        return {1: self.m1, 5: self.m5, 15: self.m15, 60: self.h1}[timeframe]


def load_structure_settings(path: Path) -> StructureSettings:
    """Load one duplicate-key-safe YAML mapping."""
    with path.open(encoding="utf-8") as stream:
        values = yaml.load(stream, Loader=UniqueKeyLoader)
    if not isinstance(values, dict):
        raise ValueError("structure configuration must be a mapping")
    return StructureSettings.model_validate(values)
