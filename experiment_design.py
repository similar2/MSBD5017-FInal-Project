"""Generate the common inputs for the RTGS and wCBDC runs."""

from dataclasses import dataclass, replace
from random import Random


BANKS = ("A", "B", "C", "D")
CORRIDORS = (("A", "B"), ("A", "C"), ("A", "D"), ("B", "C"), ("B", "D"), ("C", "D"))
CORRIDOR_WEIGHTS = (0.26, 0.21, 0.19, 0.14, 0.11, 0.09)
BASE_SHARES = (0.35, 0.25, 0.20, 0.20)
STRESS_SHARES = (0.0875, 0.35, 0.28125, 0.28125)
ARRIVAL_END = 48
HORIZON = 72
TARGET = 0.99
OPENING, CLOSING = 9, 17
BUDGETS = tuple(range(160, 2401, 80))
DEFAULT_SEEDS = 30


@dataclass(frozen=True)
class Setting:
    group: str
    label: str
    daily_payments: int = 120
    amount_scale: float = 1.0
    off_hours_share: float = 0.20
    initial_total: int = 800
    stress_distribution: bool = False


BASELINE = Setting("core", "baseline")
MAJOR_BANK = replace(BASELINE, label="major_bank_shortfall", stress_distribution=True)
CORE = (
    BASELINE,
    MAJOR_BANK,
    replace(BASELINE, label="business_hours_only", off_hours_share=0.0),
    replace(BASELINE, label="system_liquidity_shortfall", initial_total=400),
    replace(BASELINE, label="off_hours_surge", off_hours_share=0.55),
)
SENSITIVITY = (
    replace(BASELINE, group="sensitivity", label="volume_0.5x", daily_payments=60),
    replace(BASELINE, group="sensitivity", label="volume_2x", daily_payments=240),
    replace(BASELINE, group="sensitivity", label="amount_0.75x", amount_scale=0.75),
    replace(BASELINE, group="sensitivity", label="amount_1.5x", amount_scale=1.5),
    replace(BASELINE, group="sensitivity", label="liquidity_1.5x", initial_total=1200),
    replace(BASELINE, group="sensitivity", label="high_volume_low_liquidity",
            daily_payments=240, initial_total=400),
    replace(MAJOR_BANK, group="sensitivity", label="major_bank_high_volume", daily_payments=240),
)


def synthetic_payments(seed, setting):
    payments = []
    for day in range(ARRIVAL_END // 24):
        rng = Random(seed * 10 + day)
        for index in range(setting.daily_payments):
            sender, receiver = rng.choices(CORRIDORS, weights=CORRIDOR_WEIGHTS, k=1)[0]
            if rng.random() < 0.5:
                sender, receiver = receiver, sender
            outside = rng.random() < setting.off_hours_share
            clock_draw = rng.random()
            if outside:
                minute = int(clock_draw * (24 - CLOSING + OPENING) * 60)
                if minute >= OPENING * 60:
                    minute += (CLOSING - OPENING) * 60
            else:
                minute = OPENING * 60 + int(clock_draw * (CLOSING - OPENING) * 60)
            base_amount = min(90, max(4, round(rng.lognormvariate(2.65, 0.75))))
            payments.append({
                "payment_id": f"d{day + 1}-{index + 1:03}",
                "timestamp": round(day * 24 + minute / 60, 6),
                "sender": sender,
                "receiver": receiver,
                "amount": max(1, round(base_amount * setting.amount_scale)),
                "priority": 0,
            })
    return sorted(payments, key=lambda payment: (payment["timestamp"], payment["payment_id"]))


def bank_rows(bank_ids, balances):
    return [
        {"bank_id": bank, "initial_liquidity": balance}
        for bank, balance in zip(bank_ids, balances)
    ]


def payment_row(identifier, timestamp, sender, receiver, amount):
    return dict(payment_id=identifier, timestamp=timestamp, sender=sender, receiver=receiver, amount=amount)


def scenario(banks, payments, funding=None):
    return {
        "mode": "rtgs",
        "horizon_hours": HORIZON,
        "opening_hour": OPENING,
        "closing_hour": CLOSING,
        "queue_retry_hours": 0.25,
        "banks": banks,
        "payments": payments,
        "funding": funding or {"enabled": False, "overnight_access": False},
    }


def supplementary():
    # A must bridge a shortfall of 35 at the next opening. With C hoarding,
    # the 45-unit pool shrinks to 15 because C holds two-thirds of lender cash.
    repo_payments = [
        payment_row("r01", 22, "A", "B", 45),
        payment_row("r02", 33.2, "B", "C", 45),
        payment_row("r03", 33.4, "C", "A", 10),
    ]
    repo_banks = bank_rows(("A", "B", "C"), (10, 10, 40))
    funding = dict(enabled=True, limit_per_bank=40, lender_pool=45, cost_bps=100,
                   business_hours_only=True, overnight_access=False)
    yield "repo_disabled", scenario(repo_banks, repo_payments)
    yield "repo_100bps", scenario(repo_banks, repo_payments, funding)
    yield "repo_500bps", scenario(repo_banks, repo_payments, {**funding, "cost_bps": 500})
    yield "repo_hoarding", scenario(repo_banks, repo_payments, {**funding, "hoarding_banks": ["C"]})

    chain = [
        payment_row("c01", 22, "A", "B", 50),
        payment_row("c02", 22.1, "B", "C", 50),
        payment_row("c03", 22.2, "C", "A", 50),
    ]
    yield "spillover_control", scenario(bank_rows(("A", "B", "C"), (50, 0, 0)), chain)
    yield "spillover_shock", scenario(bank_rows(("A", "B", "C"), (0, 0, 50)), chain)
    yield "gridlock_example", scenario(bank_rows(("A", "B", "C"), (10, 10, 10)), chain)


def study_cases(seed_count):
    for seed in range(501701, 501701 + seed_count):
        for setting in (*CORE, *SENSITIVITY):
            shares = STRESS_SHARES if setting.stress_distribution else BASE_SHARES
            balances = [setting.initial_total * share for share in shares]
            raw = scenario(bank_rows(BANKS, balances), synthetic_payments(seed, setting))
            yield setting.group, setting.label, seed, raw

        payments = synthetic_payments(seed, BASELINE)
        for label, shares in (("baseline_shares", BASE_SHARES), ("major_bank_shares", STRESS_SHARES)):
            for budget in BUDGETS:
                raw = scenario(bank_rows(BANKS, [budget * share for share in shares]), payments)
                yield "funding_grid", label, seed, raw

    for label, raw in supplementary():
        yield "mechanism", label, 0, raw
