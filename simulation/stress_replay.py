"""Run paired settlement stress tests with the original synthetic workload."""

from argparse import ArgumentParser
import csv
import gzip
import json
from bisect import bisect_right
from collections import defaultdict, deque
from math import ceil, inf, isclose
from pathlib import Path
from statistics import mean

from experiment_design import (
    BANKS, BASELINE, BASE_SHARES, CLOSING, DEFAULT_SEEDS, HORIZON, OPENING,
    synthetic_payments,
)


HERE = Path(__file__).resolve().parent
MODES = ("rtgs", "cbdc_24_7")
OUTAGES = {"outage_at_close": (14, 17), "outage_midday": (10, 13)}
NEXT_OPEN = 24 + OPENING
SURGE_COUNT = 24


def involves_a(payment):
    return "A" in (payment["sender"], payment["receiver"])


def replay(payments, mode, outage=None):
    """Retry payable transfers in order until incoming cash stops clearing the queue."""
    arrivals = defaultdict(list)
    for payment in sorted(payments, key=lambda p: (p["timestamp"], p["payment_id"])):
        arrivals[payment["timestamp"]].append(payment)
    openings = {day + OPENING for day in range(0, HORIZON, 24)}
    events = sorted(set(arrivals) | openings | set(outage or ()))
    balances = dict(zip(BANKS, (round(BASELINE.initial_total * share) for share in BASE_SHARES)))
    queues = {bank: deque() for bank in BANKS}
    settled = {}
    for time in events:
        opened = mode != "rtgs" or OPENING <= time % 24 < CLOSING
        a_offline = outage is not None and outage[0] <= time < outage[1]

        def try_settle(payment):
            sender, receiver, amount = (payment[key] for key in ("sender", "receiver", "amount"))
            if (a_offline and involves_a(payment)) or balances[sender] < amount:
                return False
            balances[sender] -= amount
            balances[receiver] += amount
            settled[payment["payment_id"]] = time
            return True

        def drain_queues():
            changed = True
            while changed:
                changed = False
                for queue in queues.values():
                    while queue and try_settle(queue[0]):
                        queue.popleft()
                        changed = True

        if opened and (time in openings or time in (outage or ())):
            drain_queues()
        for payment in arrivals.get(time, ()):
            if opened and try_settle(payment):
                drain_queues()
            else:
                queues[payment["sender"]].append(payment)
    assert sum(balances.values()) == BASELINE.initial_total
    assert all(balance >= 0 for balance in balances.values())
    return settled


def verify_baseline(replays):
    """Compare transaction timestamps with the saved original network engine runs."""
    checked = set()
    with gzip.open(HERE / "results/simulation_results.jsonl.gz", "rt") as file:
        for line in file:
            saved = json.loads(line)
            if not saved["case_id"].startswith("core/baseline/"):
                continue
            seed = int(saved["case_id"].split("/")[2])
            key = seed, saved["mode"]
            if key not in replays:
                continue
            actual = replays[key]
            for payment in saved["payments"]:
                expected = payment["settled_at"]
                observed = actual.get(payment["payment_id"])
                assert expected == observed or (
                    expected is not None and observed is not None
                    and isclose(expected, observed, abs_tol=1e-6)
                ), (key, payment["payment_id"], expected, observed)
            checked.add(key)
            if checked == replays.keys():
                break
    assert checked == replays.keys()


def surge(payments):
    """Move the 24 largest day-one transfers into the hour after closing."""
    largest = sorted((p for p in payments if p["timestamp"] < 24),
                     key=lambda p: (-p["amount"], p["payment_id"]))[:SURGE_COUNT]
    times = {
        payment["payment_id"]: round(CLOSING + (index + 0.5) / SURGE_COUNT, 6)
        for index, payment in enumerate(sorted(largest, key=lambda p: p["timestamp"]))
    }
    moved = [dict(p, timestamp=times.get(p["payment_id"], p["timestamp"])) for p in payments]
    return moved, [p for p in moved if p["payment_id"] in times]


def pending_before(cohort, settled, checkpoint):
    return sum(settled.get(p["payment_id"], inf) >= checkpoint for p in cohort)


def summarize_run(scenario, mode, seed, payments, cohort, settled, baseline):
    delays = sorted(settled[p["payment_id"]] - p["timestamp"]
                    for p in cohort if p["payment_id"] in settled)
    row = {
        "scenario": scenario,
        "mode": mode,
        "seed": seed,
        "cohort_count": len(cohort),
        "cohort_value": sum(p["amount"] for p in cohort),
        "cohort_p95_hours": delays[ceil(0.95 * len(delays)) - 1] if delays else None,
        "cohort_pending_before_0900_count": pending_before(cohort, settled, NEXT_OPEN),
        "cohort_pending_before_0900_pct": (
            100 * pending_before(cohort, settled, NEXT_OPEN) / len(cohort) if cohort else None
        ),
        "cohort_pending_h72": len(cohort) - len(delays),
        "all_pending_h72": len(payments) - len(settled),
        "cohort_settled_within_hour_of_return_pct": None,
        "non_a_payments_delayed_vs_baseline": None,
    }
    if scenario in OUTAGES:
        start, end = OUTAGES[scenario]
        if cohort:
            row["cohort_settled_within_hour_of_return_pct"] = (
                100 * sum(settled.get(p["payment_id"], inf) <= end + 1 for p in cohort) / len(cohort)
            )
        row["non_a_payments_delayed_vs_baseline"] = sum(
            settled.get(p["payment_id"], inf) > baseline.get(p["payment_id"], inf)
            for p in payments if not involves_a(p) and start <= p["timestamp"] < end
        )
    return row


def profile(payments, settled):
    arrivals = sorted(p["timestamp"] for p in payments)
    completions = sorted(settled.values())
    return [bisect_right(arrivals, quarter / 4) - bisect_right(completions, quarter / 4)
            for quarter in range(40, 149)]


def average(values):
    present = [value for value in values if value is not None]
    return round(mean(present), 6) if present else None


def run_sweep():
    baseline_replays = {}
    runs = []
    profiles = defaultdict(list)
    for seed in range(501701, 501701 + DEFAULT_SEEDS):
        payments = synthetic_payments(seed, BASELINE)
        shifted, batch = surge(payments)
        original_batch = {p["payment_id"] for p in batch}
        for mode in MODES:
            baseline = replay(payments, mode)
            baseline_replays[seed, mode] = baseline
            cohorts = [
                ("outage_at_close", payments, [p for p in payments if 14 <= p["timestamp"] < 17 and involves_a(p)]),
                ("outage_midday", payments, [p for p in payments if 10 <= p["timestamp"] < 13 and involves_a(p)]),
                ("overnight_surge", shifted, batch),
                ("surge_no_shift_control", payments, [p for p in payments if p["payment_id"] in original_batch]),
            ]
            for scenario, workload, cohort in cohorts:
                outage = OUTAGES.get(scenario)
                settled = baseline if scenario == "surge_no_shift_control" else replay(workload, mode, outage)
                runs.append(summarize_run(scenario, mode, seed, workload, cohort, settled, baseline))
                profiles[scenario, mode].append(profile(workload, settled))
    verify_baseline(baseline_replays)
    summaries = []
    for scenario, mode in profiles:
        group = [r for r in runs if (r["scenario"], r["mode"]) == (scenario, mode)]
        summaries.append({
            "scenario": scenario, "mode": mode, "runs": len(group),
            **{key: average([r[key] for r in group])
               for key in group[0] if key not in ("scenario", "mode", "seed")},
        })
    timeline = [
        {"scenario": scenario, "mode": mode, "simulation_hour": quarter / 4, "mean_queued": average(counts)}
        for (scenario, mode), trace in profiles.items()
        for quarter, counts in enumerate(zip(*trace), start=40)
    ]
    return runs, summaries, timeline


def save_csv(path, rows):
    with path.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def plot(output, summaries, timeline):
    import matplotlib.pyplot as plt

    navy, teal, paper = "#183447", "#087F83", "#F5F4EF"
    fig, (outage, surge_axis) = plt.subplots(1, 2, figsize=(12, 5.5), facecolor=paper)
    fig.subplots_adjust(left=.09, right=.96, bottom=.18, top=.76, wspace=.33)
    fig.text(.09, .94, "How RTGS and 24/7 CBDC respond to stress", fontsize=23, weight="bold", color=navy)
    fig.text(.09, .875, "30 paired runs per scenario  ·  Same payments and starting cash in both modes",
             fontsize=11, color=navy)
    markers = []
    for mode, color, name in zip(MODES, (navy, teal), ("RTGS", "24/7 wholesale CBDC")):
        curve = [r for r in timeline if (r["scenario"], r["mode"]) == ("outage_at_close", mode)]
        line, = outage.step([r["simulation_hour"] for r in curve], [r["mean_queued"] for r in curve],
                            where="post", color=color, linewidth=2.3, label=name)
        markers.append(line)
    outage.axvspan(14, 17, color="#D8C8AD", alpha=.5)
    outage.axvline(33, color="#87999B", linestyle="--", linewidth=1)
    outage.set_title("Bank A offline from 14:00 to 17:00", loc="left", fontsize=13, weight="bold")
    outage.set_xlim(12, 36)
    outage.set_xticks([14, 17, 24, 33], ["14:00", "17:00", "Midnight", "09:00"])
    outage.set_ylabel("Mean queue across all banks")

    lookup = {(r["scenario"], r["mode"]): r for r in summaries}
    for index, (mode, color) in enumerate(zip(MODES, (navy, teal))):
        values = [lookup[scenario, mode]["cohort_pending_before_0900_pct"]
                  for scenario in ("surge_no_shift_control", "overnight_surge")]
        bars = surge_axis.bar([x + (index - .5) * .32 for x in (0, 1)], values, .32, color=color)
        surge_axis.bar_label(bars, fmt="%.0f%%", padding=3, fontsize=10, color=navy)
    surge_axis.set_title("24 large payments moved to 17:00–18:00", loc="left", fontsize=13, weight="bold")
    surge_axis.set_xticks([0, 1], ["Original times", "After-close surge"])
    surge_axis.set_ylim(0, 112)
    surge_axis.set_ylabel("Batch pending just before 09:00 (%)")
    fig.legend(handles=markers, loc="upper left", bbox_to_anchor=(.08, .853), ncol=2, frameon=False)
    for axis in (outage, surge_axis):
        axis.set_facecolor(paper)
        axis.grid(axis="y", color="#D6DFDF")
        axis.set_axisbelow(True)
        axis.spines[["left", "right", "top"]].set_visible(False)
        axis.tick_params(axis="both", length=0)
    fig.text(.09, .055, "Shaded area marks Bank A's outage. The dashed line marks the next RTGS opening.",
             fontsize=10, color=navy)
    fig.savefig(output, dpi=180, facecolor=paper)
    plt.close(fig)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=HERE / "generated" / "supplementary",
    )
    output = parser.parse_args().output
    runs, summaries, timeline = run_sweep()
    output.mkdir(parents=True, exist_ok=True)
    save_csv(output / "Settlement_Stress_Summary.csv", summaries)
    save_csv(output / "Settlement_Stress_Queue_Profile.csv", timeline)
    save_csv(output / "Settlement_Stress_Runs.csv", runs)
    plot(output / "Settlement_Stress_Comparison.png", summaries, timeline)


if __name__ == "__main__":
    main()
