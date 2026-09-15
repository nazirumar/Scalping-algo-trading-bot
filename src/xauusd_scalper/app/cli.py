"""Phase 0 validation entry point. No mode has an execution runner yet."""

import argparse
import json
from pathlib import Path

from xauusd_scalper.config import config_hash, load_settings


def main() -> None:
    """Validate configuration without connecting to a broker or database."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["validate-config"])
    parser.add_argument("--config", type=Path, default=Path("config/base.yaml"))
    args = parser.parse_args()
    settings = load_settings(args.config)
    print(
        json.dumps(
            {
                "status": "valid",
                "mode": settings.mode,
                "symbol": settings.symbol,
                "config_hash": config_hash(settings),
                "execution_available": False,
            }
        )
    )


if __name__ == "__main__":
    main()
