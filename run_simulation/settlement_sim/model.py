from __future__ import annotations

from dataclasses import dataclass, field
from heapq import heappop, heappush
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class BankConfig:
    bank_id: str
    initial_liquidity: float


@dataclass(frozen=True)
class Payment:
    payment_id: str
    timestamp: float
    sender: str
    receiver: str
    amount: float
    priority: int = 0


@dataclass(frozen=True)
class FundingConfig:
    """Private repo assumptions. Amounts are in the simulation currency."""

    enabled: bool = False
    limit_per_bank: float = 0.0
    lender_pool: float = 0.0
    cost_bps: float = 0.0
    business_hours_only: bool = True
    overnight_access: bool = False
    # Banks in this set stop supplying liquidity to the repo pool.
    hoarding_banks: Tuple[str, ...] = ()
    lender_banks: Tuple[str, ...] = ()


@dataclass(frozen=True)
class SimulationConfig:
    mode: str
    horizon_hours: float
    banks: Tuple[BankConfig, ...]
    payments: Tuple[Payment, ...]
    opening_hour: float = 9.0
    closing_hour: float = 17.0
    funding: FundingConfig = field(default_factory=FundingConfig)
    initial_available_repo_pool: Optional[float] = None
    queue_retry_hours: float = 0.25

    def __post_init__(self) -> None:
        if self.mode not in {"rtgs", "cbdc_24_7"}:
            raise ValueError("mode must be 'rtgs' or 'cbdc_24_7'")
        if self.horizon_hours <= 0:
            raise ValueError("horizon_hours must be positive")
        if not self.banks:
            raise ValueError("at least one bank is required")
        bank_ids = {bank.bank_id for bank in self.banks}
        if len(bank_ids) != len(self.banks):
            raise ValueError("bank IDs must be unique")
        for payment in self.payments:
            if payment.sender not in bank_ids or payment.receiver not in bank_ids:
                raise ValueError(f"unknown bank in payment {payment.payment_id}")
            if payment.sender == payment.receiver:
                raise ValueError(f"self-payment is not supported: {payment.payment_id}")
            if payment.amount <= 0:
                raise ValueError(f"payment amount must be positive: {payment.payment_id}")
            if not 0 <= payment.timestamp <= self.horizon_hours:
                raise ValueError(f"payment outside horizon: {payment.payment_id}")
        if not 0 <= self.opening_hour < self.closing_hour <= 24:
            raise ValueError("opening_hour and closing_hour must be within 0..24")
        if self.queue_retry_hours <= 0:
            raise ValueError("queue_retry_hours must be positive")


@dataclass
class _BankState:
    bank_id: str
    initial_liquidity: float
    liquidity: float
    min_liquidity: float
    peak_funding_draw: float = 0.0
    funding_draw: float = 0.0
    funding_cost: float = 0.0
    sent_count: int = 0
    received_count: int = 0
    queued_count: int = 0
    unsettled_count: int = 0


@dataclass
class _QueuedPayment:
    payment: Payment
    enqueued_at: float
    attempts: int = 0
    reason: str = "insufficient_liquidity"


@dataclass
class SimulationResult:
    mode: str
    metrics: Dict[str, Any]
    payments: List[Dict[str, Any]]
    bank_metrics: List[Dict[str, Any]]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "metrics": self.metrics,
            "payments": self.payments,
            "bank_metrics": self.bank_metrics,
        }


def _is_open(config: SimulationConfig, timestamp: float) -> bool:
    if config.mode == "cbdc_24_7":
        return True
    hour = timestamp % 24
    return config.opening_hour <= hour < config.closing_hour


def _repo_available(config: SimulationConfig, state: _BankState, timestamp: float) -> bool:
    funding = config.funding
    if not funding.enabled:
        return False
    if funding.business_hours_only or not funding.overnight_access:
        return config.opening_hour <= timestamp % 24 < config.closing_hour
    return True


def run_simulation(config: SimulationConfig) -> SimulationResult:
    """Run a deterministic event simulation and return audit-friendly outputs."""
    states = {
        bank.bank_id: _BankState(
            bank.bank_id,
            bank.initial_liquidity,
            bank.initial_liquidity,
            bank.initial_liquidity,
        )
        for bank in config.banks
    }
    queues: Dict[str, List[_QueuedPayment]] = {bank_id: [] for bank_id in states}
    payment_rows: Dict[str, Dict[str, Any]] = {
        payment.payment_id: {
            "payment_id": payment.payment_id,
            "timestamp": payment.timestamp,
            "sender": payment.sender,
            "receiver": payment.receiver,
            "amount": payment.amount,
            "status": "pending",
            "settled_at": None,
            "delay_hours": None,
            "queue_reason": None,
            "attempts": 0,
        }
        for payment in config.payments
    }
    pending_incoming = {bank_id: 0 for bank_id in states}
    events: List[Tuple[float, int, int, str, Any]] = []
    sequence = 0
    for payment in sorted(config.payments, key=lambda item: (item.timestamp, item.priority, item.payment_id)):
        heappush(events, (payment.timestamp, 2, sequence, "payment", payment))
        sequence += 1

    # Schedule reopening for settlement or restricted funding.
    funding_reopens = config.funding.enabled and (
        config.funding.business_hours_only or not config.funding.overnight_access
    )
    if config.mode == "rtgs" or funding_reopens:
        day = 0
        while day * 24 + config.opening_hour <= config.horizon_hours:
            opening = day * 24 + config.opening_hour
            heappush(events, (opening, 0, sequence, "opening", None))
            sequence += 1
            day += 1

    if config.initial_available_repo_pool is not None:
        repo_pool = float(config.initial_available_repo_pool)
    else:
        repo_pool = config.funding.lender_pool
        lender_ids = set(config.funding.lender_banks) or set(states)
        eligible_ids = lender_ids - set(config.funding.hoarding_banks)
        total_lender_liquidity = sum(states[bank_id].initial_liquidity for bank_id in lender_ids)
        eligible_lender_liquidity = sum(states[bank_id].initial_liquidity for bank_id in eligible_ids)
        if total_lender_liquidity > 0:
            repo_pool *= eligible_lender_liquidity / total_lender_liquidity
    settled_order: List[str] = []
    contagion_events = 0
    funding_events = 0
    max_queue_length = 0

    def try_fund(state: _BankState, amount: float, timestamp: float) -> float:
        nonlocal repo_pool, funding_events
        if not _repo_available(config, state, timestamp):
            return 0.0
        remaining_limit = max(0.0, config.funding.limit_per_bank - state.funding_draw)
        draw = min(amount, remaining_limit, max(0.0, repo_pool))
        if draw <= 0:
            return 0.0
        state.funding_draw += draw
        state.peak_funding_draw = max(state.peak_funding_draw, state.funding_draw)
        state.funding_cost += draw * config.funding.cost_bps / 10000.0
        state.liquidity += draw
        repo_pool -= draw
        funding_events += 1
        return draw

    def settle(queued: _QueuedPayment, timestamp: float) -> bool:
        payment = queued.payment
        sender = states[payment.sender]
        receiver = states[payment.receiver]
        shortfall = payment.amount - sender.liquidity
        if shortfall > 0:
            try_fund(sender, shortfall, timestamp)
        if sender.liquidity + 1e-9 < payment.amount:
            return False
        sender.liquidity -= payment.amount
        receiver.liquidity += payment.amount
        sender.min_liquidity = min(sender.min_liquidity, sender.liquidity)
        receiver.min_liquidity = min(receiver.min_liquidity, receiver.liquidity)
        sender.sent_count += 1
        receiver.received_count += 1
        row = payment_rows[payment.payment_id]
        row["status"] = "settled"
        row["settled_at"] = timestamp
        row["delay_hours"] = round(timestamp - payment.timestamp, 9)
        row["attempts"] = queued.attempts + 1
        settled_order.append(payment.payment_id)
        pending_incoming[payment.receiver] = max(0, pending_incoming[payment.receiver] - 1)
        return True

    def drain(bank_id: str, timestamp: float) -> bool:
        changed = False
        if not _is_open(config, timestamp):
            return changed
        queue = queues[bank_id]
        while queue:
            # Priority then arrival order gives predictable queue behavior.
            queue.sort(key=lambda item: (item.payment.priority, item.enqueued_at, item.payment.payment_id))
            head = queue[0]
            head.attempts += 1
            if not settle(head, timestamp):
                break
            queue.pop(0)
            changed = True
        return changed

    def process_payment(payment: Payment, timestamp: float) -> None:
        nonlocal max_queue_length
        state = states[payment.sender]
        # Only an incoming payment that has already arrived can release liquidity.
        pending_incoming[payment.receiver] += 1
        item = _QueuedPayment(payment, timestamp)
        if _is_open(config, timestamp) and settle(item, timestamp):
            return
        item.reason = "outside_operating_hours" if not _is_open(config, timestamp) else "insufficient_liquidity"
        if pending_incoming[payment.sender] > 0 and item.reason == "insufficient_liquidity":
            item.reason = "waiting_for_incoming_liquidity"
        queues[payment.sender].append(item)
        max_queue_length = max(max_queue_length, len(queues[payment.sender]))
        state.queued_count += 1
        payment_rows[payment.payment_id]["queue_reason"] = item.reason
        payment_rows[payment.payment_id]["attempts"] = 1
        if item.reason == "waiting_for_incoming_liquidity":
            nonlocal_contagion[0] += 1
        retry = timestamp + config.queue_retry_hours
        if retry <= config.horizon_hours:
            heappush(events, (retry, 3, next_sequence[0], "retry", payment.sender))
            next_sequence[0] += 1

    def drain_queues(timestamp: float) -> None:
        while True:
            changed = False
            for bank_id in sorted(states):
                changed = drain(bank_id, timestamp) or changed
            if not changed:
                break

    # Mutable cells allow nested event handlers to update counters without globals.
    nonlocal_contagion = [0]
    next_sequence = [sequence]
    while events:
        timestamp, _, _, event_type, payload = heappop(events)
        if timestamp > config.horizon_hours + 1e-9:
            break
        if event_type == "payment":
            process_payment(payload, timestamp)
        elif event_type == "retry":
            drain(payload, timestamp)
        # Keep clearing queues while settlements release liquidity.
        drain_queues(timestamp)

    for bank_id, queue in queues.items():
        for item in queue:
            row = payment_rows[item.payment.payment_id]
            row["status"] = "unsettled"
            row["attempts"] = item.attempts
            states[bank_id].unsettled_count += 1

    rows = [payment_rows[payment.payment_id] for payment in config.payments]
    settled = [row for row in rows if row["status"] == "settled"]
    delays = [row["delay_hours"] for row in settled]
    total_value = sum(payment.amount for payment in config.payments)
    settled_value = sum(row["amount"] for row in settled)
    metrics = {
        "total_payments": len(rows),
        "settled_payments": len(settled),
        "unsettled_payments": len(rows) - len(settled),
        "settlement_rate": round(len(settled) / len(rows), 6) if rows else 1.0,
        "total_value": round(total_value, 6),
        "settled_value": round(settled_value, 6),
        "peak_liquidity_required": round(
            sum(bank.initial_liquidity - states[bank.bank_id].min_liquidity for bank in config.banks), 6
        ),
        "max_bank_funding_draw": round(max((state.peak_funding_draw for state in states.values()), default=0.0), 6),
        "funding_cost": round(sum(state.funding_cost for state in states.values()), 6),
        "avg_settlement_delay_hours": round(sum(delays) / len(delays), 6) if delays else None,
        "p95_settlement_delay_hours": round(sorted(delays)[max(0, int(len(delays) * 0.95) - 1)], 6) if delays else None,
        "max_queue_length": max_queue_length,
        "queued_payments": sum(state.queued_count for state in states.values()),
        "contagion_events": nonlocal_contagion[0],
        "funding_events": funding_events,
        "throughput_per_hour": round(len(settled) / config.horizon_hours, 6),
        "repo_pool_remaining": round(repo_pool, 6),
        "settlement_order": settled_order,
    }
    bank_metrics = []
    for state in states.values():
        bank_metrics.append(
            {
                "bank_id": state.bank_id,
                "initial_liquidity": state.initial_liquidity,
                "minimum_liquidity": round(state.min_liquidity, 6),
                "final_liquidity": round(state.liquidity, 6),
                "peak_funding_draw": round(state.peak_funding_draw, 6),
                "funding_cost": round(state.funding_cost, 6),
                "sent_payments": state.sent_count,
                "received_payments": state.received_count,
                "queued_payments": state.queued_count,
                "unsettled_payments": state.unsettled_count,
            }
        )
    return SimulationResult(config.mode, metrics, rows, bank_metrics)


def payments_from_records(records: Iterable[Dict[str, Any]]) -> Tuple[Payment, ...]:
    return tuple(
        Payment(
            str(record["payment_id"]),
            float(record["timestamp"]),
            str(record["sender"]),
            str(record["receiver"]),
            float(record["amount"]),
            int(record.get("priority", 0)),
        )
        for record in records
    )
