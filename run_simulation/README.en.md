# Settlement liquidity simulation

This repository contains the member-1 simulation component for the group project. It compares an RTGS-style settlement rail with continuous 24/7 wholesale CBDC settlement using synthetic banks and payments only.

## Run

The model uses Python 3.10+ and the standard library only:

```powershell
python run_simulation.py scenarios/baseline.json --output output/baseline_rtgs.json
python run_simulation.py scenarios/baseline.json --mode cbdc_24_7 --output output/baseline_cbdc.json
python run_simulation.py scenarios/stress_liquidity_hoarding.json --output output/stress_rtgs.json
python run_simulation.py scenarios/stress_liquidity_hoarding.json --mode cbdc_24_7 --output output/stress_cbdc.json
python run_simulation.py scenarios/repo_funding.json --output output/repo_100bps.json
python run_simulation.py scenarios/repo_funding.json --output output/repo_500bps.json
python run_simulation.py scenarios/contagion.json --output output/contagion.json
```

To compare repo pricing, change `cost_bps` in a copy of `scenarios/repo_funding.json` (for example, 100 versus 500) and rerun. Funding draw and cost appear in the output metrics.

The console output is a compact metric summary. `--output` writes payment-level audit rows and bank-level metrics for the experiment member's notebook.

## Configuration

`banks` sets initial liquidity. `payments` uses hours from the start of the simulation. `opening_hour` and `closing_hour` apply to RTGS; CBDC ignores them. The `funding` block controls private repo access, per-bank limits, lender-pool capacity, cost in basis points, and banks that hoard liquidity. Setting `enabled=false` gives the baseline assumption of no liquidity access outside the system's operating window.

The payment schedule is deterministic, so changing one parameter or running the same file again produces the same result. New scenarios can be added by copying a JSON file.

## Metrics supplied to experiments

The result includes settlement rate, unsettled value, average and p95 delay, maximum queue length, throughput, peak liquidity requirement, repo draw, repo cost, funding events, and `contagion_events`. A contagion event is recorded when a bank queues an outgoing payment while it has an incoming payment still pending, which makes delayed settlement spillover observable without inventing a default. In a hoarding scenario, `hoarding_banks` withdraw from the repo lender pool; `lender_banks` optionally defines the lender set.

## Limitations

This is a stylised settlement model: it abstracts collateral eligibility, central-bank daylight credit, payment messaging, legal finality, and endogenous payment generation. It is intended for comparative experiments, not for operational risk or policy calibration.
