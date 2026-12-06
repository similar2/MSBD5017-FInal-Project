"""Replay one CBDC night for Bank A with three funding policies.

Incoming payments are exogenous. This experiment isolates Bank A's queue
and uses the original payment generator without requiring the network engine.
Run with Python and matplotlib.
"""

from argparse import ArgumentParser
import csv
from collections import deque
from math import ceil
from pathlib import Path
from statistics import mean

from experiment_design import BASELINE, CLOSING, DEFAULT_SEEDS, OPENING, synthetic_payments


OPEN_NEXT_DAY = 24 + OPENING
STARTING_CASH = 280
BUFFER = 100
CREDIT_LIMIT = 100
MORNING_RESERVE = 800
ANNUAL_CARRY_RATE = 0.05
LOAN_FEE_RATE = 0.01
HIGH_LOAN_FEE_RATE = 0.05
BUDGETS = range(100, 801, 25)
STRATEGIES = ("wait", "prefund", "private_loan")


def overnight_events(seed):
    return [
        payment for payment in synthetic_payments(seed, BASELINE)
        if CLOSING <= payment["timestamp"] < OPEN_NEXT_DAY
        and "A" in (payment["sender"], payment["receiver"])
    ]


def scale_outgoing(events, total):
    """Keep payment times fixed and allocate exactly total cents across debits."""
    original = sum(p["amount"] for p in events if p["sender"] == "A")
    assert original > 0
    running_weight = previous = 0
    for payment in events:
        amount = payment["amount"]
        outgoing = payment["sender"] == "A"
        if outgoing:
            running_weight += amount
            cumulative = running_weight * total * 100 // original
            cents = cumulative - previous
            previous = cumulative
            assert cents > 0
        else:
            cents = amount * 100
        yield payment["timestamp"], outgoing, cents
    assert previous == total * 100


def replay(events, strategy):
    """Settle a FIFO queue whenever an arrival or new funds allow it."""
    prefund = BUFFER if strategy == "prefund" else 0
    cash = (STARTING_CASH + prefund) * 100
    credit = CREDIT_LIMIT * 100 if strategy == "private_loan" else 0
    drawn = 0
    queue = deque()
    delays = []

    def settle_queue(time, allow_credit):
        nonlocal cash, drawn
        while queue:
            arrival, amount = queue[0]
            shortfall = max(0, amount - cash)
            if shortfall and (not allow_credit or shortfall > credit - drawn):
                break
            drawn += shortfall
            cash += shortfall - amount
            queue.popleft()
            delays.append(time - arrival)

    for time, outgoing, cents in events:
        if outgoing:
            queue.append((time, cents))
        else:
            cash += cents
        settle_queue(time, allow_credit=True)

    pending = len(queue)
    cash += (MORNING_RESERVE - prefund) * 100 - drawn
    settle_queue(OPEN_NEXT_DAY, allow_credit=False)
    assert not queue and cash >= 0 and 0 <= drawn <= credit
    assert len(delays) == sum(outgoing for _, outgoing, _ in events)
    assert cash == (STARTING_CASH + MORNING_RESERVE) * 100 + sum(
        -amount if outgoing else amount for _, outgoing, amount in events
    )
    carry_cost = prefund * ANNUAL_CARRY_RATE * (OPEN_NEXT_DAY - CLOSING) / (365 * 24)
    return delays, pending, drawn / 100, carry_cost


def sweep():
    nights = [overnight_events(seed) for seed in range(501701, 501701 + DEFAULT_SEEDS)]
    for total in BUDGETS:
        schedules = [list(scale_outgoing(night, total)) for night in nights]
        for strategy in STRATEGIES:
            runs = [replay(schedule, strategy) for schedule in schedules]
            delays = sorted(delay for run in runs for delay in run[0])
            mean_draw = mean(run[2] for run in runs)
            carry_cost = mean(run[3] for run in runs)
            yield {
                "overnight_outgoing_units": total,
                "strategy": strategy,
                "paired_nights": len(runs),
                "payment_count": len(delays),
                "p95_delay_hours": round(delays[ceil(0.95 * len(delays)) - 1], 6),
                "pending_before_0900_pct": round(100 * sum(run[1] for run in runs) / len(delays), 6),
                "mean_loan_draw_units": round(mean_draw, 6),
                "mean_extra_cost_units": round(carry_cost + mean_draw * LOAN_FEE_RATE, 6),
                "mean_extra_cost_at_5pct_loan_fee_units": round(
                    carry_cost + mean_draw * HIGH_LOAN_FEE_RATE, 6
                ),
            }


def plot(rows, path):
    import matplotlib.pyplot as plt

    paper, navy, teal, rust, muted = "#F5F4EF", "#142D40", "#087F83", "#A55428", "#566A75"
    styles = {
        "wait": ("Wait until 09:00", rust, "o", "-"),
        "prefund": ("Pre-fund 100 units", teal, "^", "--"),
        "private_loan": ("Private loan up to 100 units", navy, "s", "-"),
    }
    fig, (delay, cost) = plt.subplots(2, 1, sharex=True, figsize=(11, 6.4), facecolor=paper)
    fig.subplots_adjust(left=.11, right=.96, top=.77, bottom=.15, hspace=.28)
    fig.text(.11, .93, "Overnight CBDC funding: payment delay and cost",
             color=navy, fontsize=21, weight="bold")
    fig.text(.11, .88, "Bank A starts with 280 units  ·  30 matched synthetic nights per demand level",
             color=muted, fontsize=11)
    handles = []
    for strategy, (label, color, marker, style) in styles.items():
        selected = [row for row in rows if row["strategy"] == strategy]
        values = [row["overnight_outgoing_units"] for row in selected]
        for axis, key in ((delay, "p95_delay_hours"), (cost, "mean_extra_cost_units")):
            line, = axis.plot(values, [row[key] for row in selected], label=label,
                              color=color, marker=marker, linestyle=style, lw=2.3, ms=4,
                              zorder=4 if strategy == "prefund" else 3)
            if axis is delay:
                handles.append(line)

    for axis in (delay, cost):
        axis.set_facecolor(paper)
        axis.set_axisbelow(True)
        axis.grid(axis="y", color="#D3DEDF")
        axis.spines[["left", "right", "top"]].set_visible(False)
        axis.spines["bottom"].set_color("#A1B3B5")
        axis.tick_params(length=0, pad=6, colors=navy)
    delay.set_ylabel("P95 payment delay (hours)", color=navy)
    delay.text(.02, .82, "Pre-funding and private borrowing overlap on delay",
               transform=delay.transAxes, color=muted, fontsize=10)
    cost.set_ylabel("Mean extra cost (units)", color=navy)
    cost.set_xlabel("Total overnight outgoing payments submitted by Bank A (units)", color=navy)
    cost.set_xticks(range(100, 801, 100))
    fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(.102, .86), ncol=3, frameon=False)
    fig.text(.11, .044, "Modeled costs: 5% annual cash carry, 1% one-time loan fee. Morning cash clears the queue at 09:00.",
             color=muted, fontsize=10)
    fig.savefig(path, dpi=180, facecolor=paper)
    plt.close(fig)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path,
        default=Path(__file__).resolve().parent / "generated" / "supplementary",
    )
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=True)
    rows = list(sweep())
    with (output / "Overnight_CBDC_Funding_Sweep.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    plot(rows, output / "Overnight_CBDC_Funding_Sweep.png")


if __name__ == "__main__":
    main()
