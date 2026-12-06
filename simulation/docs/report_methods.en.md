# Model and methods (member 1 draft)

## Objective

We use a deterministic discrete-event simulation to compare two settlement arrangements: (i) RTGS with a fixed operating window and (ii) a 24/7 wholesale CBDC rail. The unit of analysis is a synthetic interbank payment. No real funds, customer identities, or confidential data are used.

## State and accounting

Each bank has an initial and current liquidity balance. A settled payment debits the sender and credits the receiver atomically. The engine records each bank's minimum liquidity, sent and received payments, queued payments, unsettled payments, peak repo draw, and repo funding cost. The aggregate peak liquidity requirement is the reduction from initial liquidity to the observed minimum across banks.

## Event rules

Payments arrive at their configured timestamps. In RTGS, a payment arriving outside `[opening_hour, closing_hour)` is queued. During operating hours, a payment settles immediately when the sender has enough liquidity; otherwise it enters a FIFO-like priority queue and is retried at a configurable interval. An opening event drains overnight queues. The 24/7 CBDC mode applies the same liquidity constraint continuously, so it removes the time-based closure but does not assume unlimited liquidity.

## Funding assumptions

The baseline has no repo funding. The optional private-repo facility has a lender-pool capacity, a per-bank limit and a cost in basis points. Funding is only available when the configured access rule allows it. `overnight_access=false` means that a bank cannot cover an overnight shortfall; this is the baseline funding assumption requested in the feedback. `hoarding_banks` model a liquidity-crunch case in which named banks stop supplying the repo pool. Unless `initial_available_repo_pool` is explicitly supplied, the available pool is reduced in proportion to the initial liquidity of non-hoarding lender banks. `lender_banks` can restrict that proportional calculation to a named lender set. Funding cost is calculated as `draw * cost_bps / 10,000` for transparent comparison with settlement delay.

## Stress and spillover

The stress scenario concentrates payments around a liquidity-hoarding group and adds a payment surge outside RTGS hours. A payment remains unsettled when liquidity cannot be obtained by the end of the horizon. When a bank queues an outgoing payment while an incoming payment is still pending, the model labels it `waiting_for_incoming_liquidity` and increments `contagion_events`. This captures the first-order knock-on channel: one participant's shortage delays an incoming payment and can prevent the receiving participant from funding its own outgoing payment.

## Outputs and trade-off measures

The model exports payment-level delay and status rows plus bank-level accounting. The key comparison is the liquidity-cost/delay frontier: settlement rate, p95 delay, maximum queue length, unsettled value, peak liquidity requirement, repo draw, and repo cost. The experiment notebook can load the JSON outputs and vary payment volume, amounts, liquidity distribution, hoarding intensity, repo limits and repo cost without changing the engine.

## Reproducibility

All inputs are plain JSON and all event ordering uses `(timestamp, priority, insertion order)`. Re-running a scenario gives identical output. The [engine command examples](../run_simulation/README.en.md) produce separate RTGS and CBDC output files for baseline and stress cases.
