# Experimental Design and Results

## Experimental design

We compare two operating schedules with a common discrete-event gross settlement engine. RTGS settles between 09:00 inclusive and 17:00 exclusive on each simulated day. The alternative settles 24/7 in wholesale central bank digital currency (wCBDC). Both modes use the same initial balances, payment amounts, bank pairs and timestamps for each seed. The core experiments disable repo to identify the effect of the settlement schedule. The engine revisits queued payments at each open event time until no further settlements occur. This lets an incoming transfer release a downstream payment at the same simulated time.

The normal scenario generates 120 payments per day for two days, with each payment having a 20% probability of arriving outside RTGS hours. Six weighted bilateral routes generate payments between four synthetic banks. The busiest bank, A, participates in 66% of routes by probability, and either direction is equally likely along each route. This gives balanced expected bilateral flows while retaining random imbalances over time. Payment amounts follow rounded, bounded lognormal draws with underlying log mean 2.65 and standard deviation 0.75. The base draw is bounded between 4 and 90 synthetic monetary units. We use 30 fixed seeds and compare modes within seed. There are no new arrivals from hour 48 through hour 72, giving RTGS another opening window after payments stop arriving.

Initial balances are 280, 200, 160 and 160 units for banks A–D. In the main stress scenario, A's balance falls by 75%, to 70 units, while the other three banks receive the released 210 units in proportion to their baseline balances. The total remains 800. Additional experiments vary payment volume, transaction amounts, total initial liquidity and the off-hours arrival share, with combined cases for double volume under low cash and for double volume under the major-bank shock. A business-hours-only control puts all arrivals inside the RTGS window.

### Measures

- **Settlement performance.** Count and value are reconciled at hours 48 and 72. Hourly throughput counts completed payments. Peak system backlog is measured after each distinct event timestamp. The auxiliary single-bank queue peak comes from the engine.
- **Delay.** The mean, median and P95 use payments settled by hour 72. Within each run, percentiles use the nearest rank. Tables average run-level estimates across seeds with equal weights. We report outstanding volume and value alongside delay to account for the exclusion of payments still waiting.
- **Liquidity.** The sum of the banks' initial-to-minimum balance declines describes cash use across the simulation. The minima can occur at different times. To estimate the initial budget needed for a common service level, we test totals from 160 to 2,400 units in 80-unit steps under the normal and stressed balance shares. For each seed and mode we retain the lowest tested total settling at least 99% of payment count by hour 72. We also report the share of simulations reaching the target and the value settled at the tested minimum.
- **Funding and spillover.** The controlled examples use a common daytime repo window. We vary facility capacity through lender hoarding and apply a fee equal to the amount drawn multiplied by the rate in basis points divided by 10,000. Transaction traces show how delayed incoming liquidity can affect an outgoing payment. A separate closed-cycle example checks the case in which all participant banks are unable to initiate their payment.

## Results

The analysis validated 4,214 mode-specific runs, including the core scenarios, parameter sweeps, budget grids and controlled mechanism examples. Validation reconciled settlement and final bank balances in every run.

### Normal activity and major-bank stress

| Scenario | Mode | Settled at h48 (%) | Settled at h72 (%) | P95 delay (h) | Peak system backlog (count) | Outstanding at h72 (count) | Outstanding value at h72 |
|---|---|---:|---:|---:|---:|---:|---:|
| Normal activity | RTGS | 92.68 | 96.65 | 13.66 | 29.37 | 8.03 | 207.20 |
| Normal activity | 24/7 wCBDC | 97.10 | 97.10 | 2.98 | 10.20 | 6.97 | 203.07 |
| Major-bank shortfall | RTGS | 92.11 | 95.92 | 13.52 | 28.63 | 9.80 | 222.77 |
| Major-bank shortfall | 24/7 wCBDC | 96.29 | 96.29 | 3.01 | 11.83 | 8.90 | 220.80 |

Each row is the mean across 30 seeds. Amounts are in synthetic monetary units.

During the two arrival days, wCBDC increased the baseline settlement rate by **4.42 percentage points** and average throughput from **4.63 to 4.85 payments per hour**. The P95 delay fell by **10.68 hours**, with a 5th–95th percentile range of **−13.56 to −3.71 hours** for paired differences. The extra RTGS opening reduced the rate gap to **0.44 percentage points** at hour 72. Figure 2 shows how RTGS accumulated payments during its closure and cleared much of that backlog at reopening.

Under the major-bank shortfall, the P95 delay advantage was **10.51 hours**, and the rate advantage fell from **4.18 percentage points** at hour 48 to **0.38** at hour 72. The average outstanding value at hour 72 remained near 222 units in both modes. Bringing bank A's initial cash down to 70 units raised the terminal number of unpaid payments in both modes compared with normal activity. The business-hours-only control produced identical results for all 30 seeds, supporting the interpretation that the operating schedule drives the baseline differences in this model.

### Liquidity and the 99% settlement target

Under baseline balance shares, all 30 seeds reached the count target somewhere on the grid in both modes. The median lowest tested budget was **1,080 units for RTGS** and **960 for 24/7 wCBDC**. Comparing like-for-like seeds, the median paired budget difference was **−40 units** and the sample mean was **−90.67 units**. At each seed's first passing budget, the mean share settled by value was **99.16% for RTGS** and **98.57% for 24/7 wCBDC**.

With the stressed balance shares, only **22 of 30 seeds** reached the target within the tested range in either mode. The 22 paired minima gave a median difference of **−80 units**. The eight scenarios outside the tested range limit what can be inferred about the relative funding requirement under stress. Even at the highest grid point, only 73.3% of stressed seeds achieved the count target in either mode. Holding enough cash at the bank that needs it matters alongside the total available cash.

### Sensitivity and controlled mechanisms

Raising the probability of off-hours arrivals from 20% to 55% increased the wCBDC advantage at hour 48 to **11.61 percentage points**. When the arrival rate doubled and total initial liquidity halved, the hour-72 settlement rates were **91.67% for RTGS** and **92.94% for wCBDC**. Larger payments also reduced completion in both modes. These runs show why the service metric should be measured beyond the start of the next RTGS window, particularly when comparing timing and liquidity effects.

In the repo example, a 35-unit draw at the next opening raised end-of-run completion from one of three payments to three of three in both modes. At 100 basis points the draw cost **0.35 units**, and at 500 basis points it cost **1.75 units**. In the hoarding variant the pool shrank to 15 units and only one of three payments settled, even after the 15-unit draw. The lower fee in this variant accompanies a lower volume of financing and worse settlement performance.

In the 24/7 spillover example, moving the initial 50 units from A to C made A's transfer wait **0.2 hours** for C's incoming funds. This delayed B's own outgoing transfer by **0.1 hours**, and the payment was flagged as waiting for incoming liquidity. In the closed-cycle example each participant had 10 units and owed 50, with no outside source of funds. All three payments remained outstanding in both modes, for a total of **150 units**.

### Limitations

The experiments use a synthetic four-bank network, exogenous submissions, stylised queue rules, constant operating windows and a simple repo pool with no repayment or price-responsive borrowing. There are no separate network latency or processing capacity constraints. The results identify schedule effects within this model. The budget comparison depends on the balance shares, the seed mix, the tested grid, the time cutoff and the 99% count target. Empirical seed percentiles describe simulation variability. Actual payment data and institution-specific funding arrangements would be needed to estimate operational liquidity needs for Hong Kong.

### Figure captions

1. **Cumulative settlement.** Percentages use all scheduled payments as the denominator. The vertical line marks the end of submissions at hour 48. [Figure 1](../results/figures/01_cumulative_settlement.png)
2. **System backlog and hourly throughput.** Curves show hourly means across seeds. The third-day RTGS opening appears after hour 48. [Figure 2](../results/figures/02_backlog_and_throughput.png)
3. **Initial liquidity and settlement target attainment.** Each point gives the share of seeds reaching 99% count settlement by hour 72 with the indicated budget and liquidity distribution. [Figure 3](../results/figures/03_liquidity_and_service_level.png)
4. **Parameter sensitivity.** Points show the mean hour-72 settlement rate and the mean run-level P95 delay by scenario and mode. The settlement-rate axis is zoomed to show differences in the observed range. [Figure 4](../results/figures/04_parameter_sensitivity.png)
