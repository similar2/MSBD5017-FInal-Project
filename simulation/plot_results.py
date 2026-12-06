"""Create the four report figures from the same tables exported by the runner."""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


STYLE = {"rtgs": ("RTGS", "#1d598e"), "cbdc_24_7": ("24/7 wCBDC", "#bf5518")}
PANELS = {
    "baseline": "Normal activity",
    "major_bank_shortfall": "Major-bank shortfall",
    "baseline_shares": "Baseline balances",
    "major_bank_shares": "Major-bank shortfall",
}


def save(fig, output, name):
    path = Path(output) / "figures"
    path.mkdir(exist_ok=True)
    fig.savefig(path / f"{name}.png", dpi=180, bbox_inches="tight")
    fig.savefig(path / f"{name}.svg", bbox_inches="tight")
    plt.close(fig)


def mark_cutoff(ax):
    ax.axvline(48, color="#666666", alpha=0.7, linewidth=1, linestyle=":")


def make_figures(profile, grid, regular, output):
    plt.rcParams.update({
        "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
        "axes.axisbelow": True, "grid.color": "#e6e9ee", "grid.linewidth": 0.7,
        "font.size": 10, "svg.fonttype": "none",
    })
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.7), sharey=True, layout="constrained")
    for ax, label in zip(axes, ("baseline", "major_bank_shortfall")):
        part = profile.loc[profile.scenario == label]
        arrival = part.loc[part["mode"] == "rtgs"]
        ax.plot(arrival.hour, arrival.submitted_pct, color="#68717b", linestyle="--",
                label="Submitted")
        for mode, (name, color) in STYLE.items():
            series = part.loc[part["mode"] == mode]
            ax.plot(series.hour, series.settled_pct, color=color, linewidth=2, label=name)
        ax.set(title=PANELS[label], xlabel="Simulation hour", xlim=(0, 72), ylim=(0, 103))
        ax.set_xticks(range(0, 73, 12))
        mark_cutoff(ax)
    axes[0].set_ylabel("Share of all scheduled payments (%)")
    axes[0].legend(loc="upper left", frameon=False)
    save(fig, output, "01_cumulative_settlement")

    fig, axes = plt.subplots(2, 2, figsize=(10, 5.8), sharex=True, sharey="row", layout="constrained")
    for column, label in enumerate(("baseline", "major_bank_shortfall")):
        part = profile.loc[profile.scenario == label]
        axes[0, column].set_title(PANELS[label])
        for ax, metric in zip(axes[:, column], ("backlog", "settled_in_hour")):
            for mode, (name, color) in STYLE.items():
                series = part.loc[part["mode"] == mode]
                ax.step(series.hour, series[metric], where="post", color=color, label=name)
            mark_cutoff(ax)
            ax.set(xlim=(0, 72), ylim=(0, None))
            ax.set_xticks(range(0, 73, 12))
        axes[1, column].set_xlabel("Simulation hour")
    axes[0, 0].set_ylabel("Outstanding payments")
    axes[1, 0].set_ylabel("Settled payments per hour")
    axes[0, 0].legend(frameon=False)
    save(fig, output, "02_backlog_and_throughput")

    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), sharey=True, layout="constrained")
    for ax, label in zip(axes, ("baseline_shares", "major_bank_shares")):
        part = grid.loc[grid.scenario == label]
        for mode, (name, color) in STYLE.items():
            series = part.loc[part["mode"] == mode]
            ax.plot(series.initial_liquidity, 100 * series.share_of_seeds_meeting_target,
                    color=color, label=name, marker=".", linewidth=1.5)
        ax.set(title=PANELS[label], xlabel="Total initial liquidity (synthetic units)", ylim=(-3, 104))
        ax.set_xticks(range(160, 2401, 320))
    axes[0].set_ylabel("Seeds reaching 99% settlement by h72 (%)")
    axes[0].legend(frameon=False, loc="lower right")
    save(fig, output, "03_liquidity_and_service_level")

    order = {
        "baseline": "Normal activity",
        "major_bank_shortfall": "Major-bank shortfall",
        "major_bank_high_volume": "Major-bank shortfall + double volume",
        "off_hours_surge": "More off-hours payments",
        "volume_0.5x": "Half volume",
        "volume_2x": "Double volume",
        "amount_0.75x": "Smaller amounts",
        "amount_1.5x": "Larger amounts",
        "system_liquidity_shortfall": "Half total liquidity",
        "liquidity_1.5x": "50% more total liquidity",
        "high_volume_low_liquidity": "Double volume + half liquidity",
    }
    grouped = regular.groupby(["scenario", "mode"])[["rate_72_pct", "p95_delay_hours"]].mean()
    fig, axes = plt.subplots(1, 2, figsize=(11, 5.6), sharey=True, layout="constrained")
    y = np.arange(len(order))
    for ax, (metric, title) in zip(
        axes, (("rate_72_pct", "Settled by hour 72 (%)"), ("p95_delay_hours", "P95 delay (hours)"))
    ):
        for (mode, (name, color)), offset in zip(STYLE.items(), (-0.14, 0.14)):
            values = grouped.xs(mode, level="mode").loc[list(order), metric]
            ax.scatter(values, y + offset, color=color, label=name, s=27, zorder=3)
        ax.set_xlabel(title)
    axes[0].set_yticks(y, list(order.values()))
    axes[0].invert_yaxis()
    axes[1].legend(frameon=False, loc="lower right")
    save(fig, output, "04_parameter_sensitivity")
