# Settlement Liquidity in RTGS and Wholesale CBDC

MSBD 5017, Group 8. This repository contains the Python experiment drivers, notebook, and archived results for a paired comparison of scheduled real-time gross settlement (RTGS) and continuous wholesale CBDC settlement. Both modes receive the same synthetic payment schedules and starting balances.

Read the [final technical report](Final%20Technical%20Report.pdf).

## What's included

| Path within `simulation/` | Contents |
|---|---|
| `Settlement_Liquidity_Analysis.ipynb` | Walkthrough of the archived comparisons, figures, and validation record |
| `run_simulation/` | Discrete-event settlement engine, single-scenario CLI, and sample JSON scenarios |
| `run_experiments.py`, `experiment_design.py`, `validation.py` | Main study runner, seeded scenario generator, and regression and reconciliation checks |
| `stress_replay.py`, `overnight_funding_sweep.py` | Standalone outage, payment-surge, and overnight funding experiments |
| `plot_results.py` | Plotting functions used by the main runner |
| [docs/](simulation/docs/) | Analysis notes, model methods, and Chinese instructions |
| `results/` | Main study manifest, summaries, compressed case inputs and transaction results, and PNG charts |
| `supplementary_results/` | Archived tables and figures for the standalone experiments |
| [English experiment report](simulation/docs/report_experiments.en.md) | Methods, results, and limitations |

## Setup

Use Python 3.13, as recorded in [the experiment manifest](simulation/results/manifest.json). Start at the repository root and enter `simulation/` using the setup commands below. The Python code runs locally without a separate build or deployment step.

**macOS or Linux**

```sh
cd simulation
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

**Windows PowerShell**

```powershell
cd simulation
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Review the archive and reproduce supplementary results

Open the notebook from `simulation/` with the environment above as the Python kernel. Run all cells with `REBUILD_RESULTS = False` to read the bundled results.

```sh
python -B stress_replay.py
python -B overnight_funding_sweep.py
```

The stress replay checks the payment settlement timestamps for all 60 archived baseline runs before writing its supplemental tables and figure. The single-bank overnight sweep replays 30 paired nights under each funding strategy. Both commands default to `generated/supplementary/` and accept `--output PATH`. Compare regenerated CSVs with `supplementary_results/`.

## Run and test the simulator

To run the bundled baseline scenario in both modes:

```sh
python -B run_simulation/run_simulation.py run_simulation/scenarios/baseline.json --output generated/baseline_rtgs.json
python -B run_simulation/run_simulation.py run_simulation/scenarios/baseline.json --mode cbdc_24_7 --output generated/baseline_cbdc.json
```

To run the regression and reconciliation checks and reproduce the main study:

```sh
python -B run_experiments.py --seeds 2 --output generated/smoke
python -B run_experiments.py --seeds 30 --output generated/full
```

The runner checks settlement at reopening, opening and closing boundaries, repo access, gridlock, and deterministic replay before running the paired scenarios. It audits each run for payment reconciliation, settlement sequence, operating windows, and closing balances. The full run should record 30 seeds and 4,214 mode-specific simulations in `generated/full/manifest.json`. Compare its `scenario_summary.csv` and `funding_threshold_summary.csv` against `results/`. For tracing a payment or bank outcome, join the compressed input and output files by `case_id` and use the mode field to select RTGS or continuous wCBDC.

Setting `REBUILD_RESULTS = True` in the notebook uses `generated/full/` for the rebuild. The archived results stay available under `results/`.

## Contributions

- **Shi Mile** prepared the slides, delivered the presentation, and wrote the individual report.
- **Li Shiming** led development of the Python settlement simulator.
- **Kong Qidi** set up the experiments and analyzed the results.
