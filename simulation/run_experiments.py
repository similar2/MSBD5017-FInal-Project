"""Run and export the paired settlement liquidity experiments."""

from argparse import ArgumentParser
from bisect import bisect_right
from collections import Counter
from dataclasses import asdict
import gzip
from importlib.metadata import version
import json
from math import ceil
from pathlib import Path
from statistics import mean
import sys

import numpy as np
import pandas as pd

from experiment_design import ARRIVAL_END, BASE_SHARES, BUDGETS, CORE, DEFAULT_SEEDS
from experiment_design import HORIZON, SENSITIVITY, STRESS_SHARES, TARGET, study_cases
from validation import validate_engine, validate_run

HERE = Path(__file__).resolve().parent
ENGINE = HERE / "run_simulation"
DEFAULT_OUTPUT = HERE / "generated" / "full"

MODES = ("rtgs", "cbdc_24_7")
MAIN_LABELS = ("baseline", "major_bank_shortfall")
SUMMARY_METRICS = [
    "initial_liquidity", "payment_count", "payment_value",
    "rate_48_pct", "unsettled_count_48", "unsettled_value_48", "unsettled_value_48_pct",
    "rate_72_pct", "value_rate_72_pct", "unsettled_count_72", "unsettled_value_72",
    "mean_delay_hours", "p50_delay_hours", "p95_delay_hours", "system_peak_backlog",
    "single_bank_peak_queue", "throughput_48_per_hour", "throughput_72_per_hour",
    "bank_drawdown_sum", "repo_draw", "repo_cost", "spillover_flags",
]
PAIRED_METRICS = [
    "rate_48_pct", "rate_72_pct", "value_rate_72_pct", "unsettled_count_72", "unsettled_value_72",
    "p95_delay_hours", "system_peak_backlog", "bank_drawdown_sum", "throughput_48_per_hour",
]


def describe_run(config, result):
    payments = result.payments
    settlements = [row for row in payments if row["status"] == "settled"]
    settled_by_48 = [row for row in settlements if row["settled_at"] <= ARRIVAL_END]
    delays = sorted(row["delay_hours"] for row in settlements)
    total_value = sum(row["amount"] for row in payments)
    value_by_48 = sum(row["amount"] for row in settled_by_48)
    value_by_72 = sum(row["amount"] for row in settlements)
    arrivals = Counter(row["timestamp"] for row in payments)
    departures = Counter(row["settled_at"] for row in settlements)
    backlog = peak = 0
    for timestamp in sorted(arrivals.keys() | departures.keys()):
        backlog += arrivals[timestamp] - departures[timestamp]
        peak = max(peak, backlog)
    assert backlog == len(payments) - len(settlements)
    assert all(row["timestamp"] < ARRIVAL_END for row in payments)
    count = len(payments)
    return {
        "mode": result.mode,
        "initial_liquidity": sum(bank.initial_liquidity for bank in config.banks),
        "payment_count": count,
        "payment_value": total_value,
        "rate_48_pct": 100 * len(settled_by_48) / count,
        "unsettled_count_48": count - len(settled_by_48),
        "unsettled_value_48": total_value - value_by_48,
        "unsettled_value_48_pct": 100 * (1 - value_by_48 / total_value),
        "rate_72_pct": 100 * len(settlements) / count,
        "value_rate_72_pct": 100 * value_by_72 / total_value,
        "unsettled_count_72": count - len(settlements),
        "unsettled_value_72": total_value - value_by_72,
        "mean_delay_hours": mean(delays) if delays else None,
        "p50_delay_hours": delays[ceil(0.50 * len(delays)) - 1] if delays else None,
        "p95_delay_hours": delays[ceil(0.95 * len(delays)) - 1] if delays else None,
        "system_peak_backlog": peak,
        "single_bank_peak_queue": result.metrics["max_queue_length"],
        "throughput_48_per_hour": len(settled_by_48) / ARRIVAL_END,
        "throughput_72_per_hour": len(settlements) / HORIZON,
        "bank_drawdown_sum": result.metrics["peak_liquidity_required"],
        "repo_draw": sum(bank["peak_funding_draw"] for bank in result.bank_metrics),
        "repo_cost": result.metrics["funding_cost"],
        "spillover_flags": result.metrics["contagion_events"],
    }


def hourly_profile(result, case):
    arrivals = sorted(row["timestamp"] for row in result.payments)
    settled = sorted(row["settled_at"] for row in result.payments if row["settled_at"] is not None)
    previous_count = bisect_right(settled, 0)
    for hour in range(HORIZON + 1):
        count = bisect_right(settled, hour)
        yield {
            **case, "mode": result.mode, "hour": hour,
            "submitted_pct": 100 * bisect_right(arrivals, hour) / len(arrivals),
            "settled_pct": 100 * count / len(arrivals),
            "backlog": bisect_right(arrivals, hour) - count,
            "settled_in_hour": count - previous_count if hour else None,
        }
        previous_count = 0 if hour == 0 else count


def save_csv(table, directory, name):
    table.to_csv(directory / f"{name}.csv", index=False, float_format="%.8f")


def summarize(runs, hourly, directory):
    regular = runs.loc[runs.group.isin(["core", "sensitivity"])]
    keys = ["group", "scenario", "mode"]
    summary = regular.groupby(keys, sort=False)[SUMMARY_METRICS].mean().reset_index()
    save_csv(summary, directory, "scenario_summary")

    pivot = regular.pivot(index=["group", "scenario", "seed"], columns="mode", values=PAIRED_METRICS)
    paired = pivot.xs("cbdc_24_7", level="mode", axis=1) - pivot.xs("rtgs", level="mode", axis=1)
    save_csv(paired.reset_index(), directory, "paired_deltas")
    intervals = []
    for (group, scenario), differences in paired.groupby(level=[0, 1], sort=False):
        for metric in PAIRED_METRICS:
            valid = differences[metric].dropna()
            intervals.append({
                "group": group, "scenario": scenario, "metric": metric, "n_pairs": len(valid),
                "mean_delta": valid.mean(), "p05_delta": valid.quantile(0.05),
                "p95_delta": valid.quantile(0.95),
            })
    save_csv(pd.DataFrame(intervals), directory, "paired_summary")

    grid = runs.loc[runs.group == "funding_grid"].copy()
    grid["meets_target"] = grid.rate_72_pct >= 100 * TARGET
    grid_summary = grid.groupby(["scenario", "mode", "initial_liquidity"]).agg(
        mean_settlement_pct=("rate_72_pct", "mean"),
        mean_value_settled_pct=("value_rate_72_pct", "mean"),
        share_of_seeds_meeting_target=("meets_target", "mean"),
    ).reset_index()
    save_csv(grid_summary, directory, "funding_grid")
    grid_keys = ["scenario", "seed", "mode"]
    minimum = (grid.loc[grid.meets_target]
               .sort_values("initial_liquidity").drop_duplicates(grid_keys))
    threshold = grid[grid_keys].drop_duplicates().merge(
        minimum[grid_keys + ["initial_liquidity", "rate_72_pct", "value_rate_72_pct"]],
        on=grid_keys, how="left", validate="one_to_one",
    )
    save_csv(threshold, directory, "funding_threshold_by_seed")
    threshold_summary = threshold.groupby(["scenario", "mode"]).agg(
        seeds=("seed", "count"),
        seeds_reaching_target=("initial_liquidity", "count"),
        median_tested_minimum=("initial_liquidity", "median"),
        mean_value_pct_at_tested_minimum=("value_rate_72_pct", "mean"),
    ).reset_index()
    save_csv(threshold_summary, directory, "funding_threshold_summary")

    save_csv(runs.loc[runs.group == "mechanism"], directory, "mechanism_summary")
    profile = hourly.groupby(["scenario", "mode", "hour"], sort=False)[
        ["submitted_pct", "settled_pct", "backlog", "settled_in_hour"]
    ].mean().reset_index()
    save_csv(profile, directory, "hourly_profile")
    return profile, grid_summary, regular


def execute(output, seed_count=DEFAULT_SEEDS):
    """Run the study and write scenario inputs, full results, tables and figures."""
    if not (ENGINE / "run_simulation.py").is_file():
        raise FileNotFoundError(
            "Full experiments require the original run_simulation/run_simulation.py "
            "and its settlement_sim package. See the top-level README.md for the repository layout "
            "and the commands that work with the archived results."
        )
    if str(ENGINE) not in sys.path:
        sys.path.insert(0, str(ENGINE))
    from run_simulation import config_from_dict, run_simulation
    from plot_results import make_figures

    output = Path(output)
    checks = validate_engine(config_from_dict, run_simulation)
    output.mkdir(parents=True, exist_ok=True)
    print("Engine regression cases passed. Running paired experiments.", flush=True)
    rows, hourly = [], []
    with (
        gzip.open(output / "scenario_inputs.jsonl.gz", "wt", encoding="utf-8") as inputs,
        gzip.open(output / "simulation_results.jsonl.gz", "wt", encoding="utf-8") as outcomes,
    ):
        for group, label, seed, raw in study_cases(seed_count):
            initial = sum(bank["initial_liquidity"] for bank in raw["banks"])
            case = {"case_id": f"{group}/{label}/{seed}/{initial:g}", "group": group,
                    "scenario": label, "seed": seed}
            inputs.write(json.dumps({**case, "config": raw}) + "\n")
            for mode in MODES:
                config = config_from_dict(raw, mode)
                result = run_simulation(config)
                try:
                    validate_run(config, result)
                except AssertionError as error:
                    raise AssertionError(f"Run audit failed: {case['case_id']} ({mode})") from error
                rows.append({**case, **describe_run(config, result)})
                outcomes.write(json.dumps({"case_id": case["case_id"], **result.to_dict()}) + "\n")
                if label in MAIN_LABELS:
                    hourly.extend(hourly_profile(result, case))
    print(f"Validated {len(rows):,} simulation runs. Exporting tables and figures.", flush=True)
    runs = pd.DataFrame(rows)
    assert runs.groupby("case_id")["mode"].nunique().eq(2).all()
    save_csv(runs, output, "run_metrics")
    profile, grid, regular = summarize(runs, pd.DataFrame(hourly), output)
    make_figures(profile, grid, regular, output)
    manifest = {
        "python": sys.version.split()[0],
        "packages": {"numpy": np.__version__, "pandas": pd.__version__, "matplotlib": version("matplotlib")},
        "seed_count": seed_count,
        "seeds": list(range(501701, 501701 + seed_count)),
        "simulation_runs": len(runs),
        "arrival_end_hour": ARRIVAL_END,
        "last_observation_hour": HORIZON,
        "service_target_pct": 100 * TARGET,
        "baseline_liquidity_shares": BASE_SHARES,
        "stress_liquidity_shares": STRESS_SHARES,
        "initial_liquidity_grid": BUDGETS,
        "settings": [asdict(setting) for setting in (*CORE, *SENSITIVITY)],
        "validation": checks + [
            "Input/output reconciliation, chronological settlement, operating hours, and balances "
            "checked for every simulation run.",
        ],
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--seeds", type=int, default=DEFAULT_SEEDS)
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("--seeds must be a positive integer")
    try:
        execute(args.output, args.seeds)
    except FileNotFoundError as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
