from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict

from settlement_sim.model import BankConfig, FundingConfig, SimulationConfig, payments_from_records, run_simulation


def load_config(path: Path, mode_override: str | None = None) -> SimulationConfig:
    return config_from_dict(json.loads(path.read_text(encoding="utf-8")), mode_override)


def config_from_dict(raw: Dict[str, Any], mode_override: str | None = None) -> SimulationConfig:
    funding_raw = raw.get("funding", {})
    funding = FundingConfig(
        enabled=bool(funding_raw.get("enabled", False)),
        limit_per_bank=float(funding_raw.get("limit_per_bank", 0)),
        lender_pool=float(funding_raw.get("lender_pool", 0)),
        cost_bps=float(funding_raw.get("cost_bps", 0)),
        business_hours_only=bool(funding_raw.get("business_hours_only", True)),
        overnight_access=bool(funding_raw.get("overnight_access", False)),
        hoarding_banks=tuple(funding_raw.get("hoarding_banks", [])),
        lender_banks=tuple(funding_raw.get("lender_banks", [])),
    )
    return SimulationConfig(
        mode=mode_override or raw["mode"],
        horizon_hours=float(raw["horizon_hours"]),
        banks=tuple(BankConfig(str(item["bank_id"]), float(item["initial_liquidity"])) for item in raw["banks"]),
        payments=payments_from_records(raw["payments"]),
        opening_hour=float(raw.get("opening_hour", 9)),
        closing_hour=float(raw.get("closing_hour", 17)),
        funding=funding,
        initial_available_repo_pool=raw.get("initial_available_repo_pool"),
        queue_retry_hours=float(raw.get("queue_retry_hours", 0.25)),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the RTGS / 24/7 wholesale CBDC simulation")
    parser.add_argument("config", type=Path, help="JSON scenario file")
    parser.add_argument("--mode", choices=["rtgs", "cbdc_24_7"], help="override the mode in the scenario")
    parser.add_argument("--output", type=Path, help="write full result JSON")
    args = parser.parse_args()
    result = run_simulation(load_config(args.config, args.mode))
    payload = json.dumps(result.to_dict(), indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
    print(json.dumps({"mode": result.mode, **result.metrics}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
