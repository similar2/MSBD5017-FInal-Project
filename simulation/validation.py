"""Hand-checkable regression cases and audit checks for every experiment run."""

from math import isclose

from experiment_design import BASELINE, bank_rows, payment_row, scenario, supplementary, synthetic_payments


def validate_engine(config_from_dict, run):
    def simulate(raw, mode):
        return run(config_from_dict(raw, mode))

    checks = []
    cases = dict(supplementary())
    chain = cases["spillover_shock"]
    for raw in (chain, {**chain, "banks": chain["banks"][::-1]}):
        result = simulate(raw, "rtgs")
        assert {row["settled_at"] for row in result.payments} == {33}
        assert result.metrics["settlement_order"] == ["c03", "c01", "c02"]
    checks.append("RTGS reopening clears the funded three-bank chain in either bank-list order.")

    access = cases["repo_100bps"]
    for mode in ("rtgs", "cbdc_24_7"):
        result = simulate(access, mode)
        assert result.payments[0]["settled_at"] == 33
        assert isclose(result.metrics["funding_cost"], 0.35)
    overnight = {**access, "funding": {
        **access["funding"], "overnight_access": True, "business_hours_only": False,
    }}
    assert simulate(overnight, "cbdc_24_7").payments[0]["settled_at"] == 22
    checks.append("Restricted repo opens at 09:00 in both modes, and explicit overnight access works.")

    boundary = scenario(bank_rows(("A", "B"), (100, 100)), [
        payment_row("open", 9, "A", "B", 10),
        payment_row("close", 17, "B", "A", 10),
    ])
    assert [row["settled_at"] for row in simulate(boundary, "rtgs").payments] == [9, 33]
    assert [row["settled_at"] for row in simulate(boundary, "cbdc_24_7").payments] == [9, 17]
    checks.append("The opening boundary is inclusive and the closing boundary is exclusive.")

    gridlock = cases["gridlock_example"]
    for mode in ("rtgs", "cbdc_24_7"):
        assert simulate(gridlock, mode).metrics["unsettled_payments"] == 3
    checks.append("A closed three-bank funding cycle stays blocked with insufficient seed cash.")

    payments = synthetic_payments(501701, BASELINE)
    assert payments == synthetic_payments(501701, BASELINE)
    repeat = scenario(bank_rows(("A", "B", "C", "D"), (140, 100, 80, 80)), payments)
    assert simulate(repeat, "rtgs").to_dict() == simulate(repeat, "rtgs").to_dict()
    checks.append("Repeating a seeded input reproduces the full payment and bank output.")
    return checks


def validate_run(config, result):
    by_id = {row["payment_id"]: row for row in result.payments}
    assert len(by_id) == len(config.payments)
    for payment in config.payments:
        row = by_id[payment.payment_id]
        assert (row["amount"], row["timestamp"], row["sender"], row["receiver"]) == (
            payment.amount, payment.timestamp, payment.sender, payment.receiver,
        )

    bank_rows = {bank["bank_id"]: bank for bank in result.bank_metrics}
    balances = {bank.bank_id: bank.initial_liquidity for bank in config.banks}
    for bank_id, bank in bank_rows.items():
        balances[bank_id] += bank["peak_funding_draw"]

    order = result.metrics["settlement_order"]
    settled_ids = {row["payment_id"] for row in result.payments if row["status"] == "settled"}
    assert len(order) == len(settled_ids) and set(order) == settled_ids
    assert all(row["status"] in ("settled", "unsettled") for row in result.payments)
    assert all(row["settled_at"] is None for row in result.payments if row["status"] == "unsettled")
    last_settlement = -1
    for payment_id in order:
        row = by_id[payment_id]
        settled_at = row["settled_at"]
        assert max(last_settlement, row["timestamp"]) <= settled_at <= config.horizon_hours
        last_settlement = settled_at
        if config.mode == "rtgs":
            assert config.opening_hour <= settled_at % 24 < config.closing_hour
        balances[row["sender"]] -= row["amount"]
        balances[row["receiver"]] += row["amount"]
        if not config.funding.enabled:
            assert balances[row["sender"]] >= -1e-8
    for bank_id, balance in balances.items():
        assert isclose(bank_rows[bank_id]["final_liquidity"], balance, abs_tol=2e-6)
    assert isclose(
        result.metrics["settled_value"],
        sum(by_id[payment_id]["amount"] for payment_id in order),
        abs_tol=2e-6,
    )
