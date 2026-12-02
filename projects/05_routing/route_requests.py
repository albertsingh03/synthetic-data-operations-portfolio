#!/usr/bin/env python3
"""Local-only MOCK routing. No network, messages, purchases or approvals."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import tempfile
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path


class RoutingError(ValueError):
    pass


class SimulatedInterruption(RuntimeError):
    pass


def canonical_hash(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json_atomic(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=".routing-", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def amount_cents(value: str) -> int:
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise RoutingError("amount_usd must be a decimal amount") from exc
    if not amount.is_finite() or amount <= 0 or amount != amount.quantize(Decimal("0.01")):
        raise RoutingError("amount_usd must be positive with at most two decimal places")
    return int(amount * 100)


def validate_rules(rules: dict) -> None:
    if rules.get("simulation_only") is not True or rules.get("currency") != "USD":
        raise RoutingError("Only the supplied USD simulation policy is supported")
    bands = rules.get("bands", [])
    limits = [band.get("maximum_cents_inclusive") for band in bands]
    if not bands or limits[-1] is not None or any(x is None for x in limits[:-1]):
        raise RoutingError("Policy requires ordered finite bands followed by an open final band")
    finite = limits[:-1]
    if finite != sorted(set(finite)) or any(not isinstance(x, int) or x <= 0 for x in finite):
        raise RoutingError("Policy thresholds must be positive, unique ascending cents")
    if len({b["band_id"] for b in bands}) != len(bands):
        raise RoutingError("Policy band IDs must be unique")


def read_requests(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    required = {"request_id", "requested_on", "department", "requester_mock", "description", "amount_usd", "synthetic"}
    if not rows or not required.issubset(rows[0]):
        raise RoutingError("Input is empty or lacks required structured columns")
    seen = set()
    for row in rows:
        if not row["request_id"] or row["request_id"] in seen:
            raise RoutingError("Input request IDs must be present and unique")
        seen.add(row["request_id"])
        if row["synthetic"] != "TRUE":
            raise RoutingError("This demonstration accepts only explicitly synthetic requests")
        amount_cents(row["amount_usd"])
    return rows


def classify(row: dict, rules: dict) -> dict:
    cents = amount_cents(row["amount_usd"])
    band = next(b for b in rules["bands"] if b["maximum_cents_inclusive"] is None or cents <= b["maximum_cents_inclusive"])
    owner = rules["owners_by_department"].get(row["department"], {}).get(band["role"])
    common = {
        "request_id": row["request_id"],
        "department": row["department"],
        "requester_mock": row["requester_mock"],
        "description": row["description"],
        "amount_usd": row["amount_usd"],
        "currency": "USD",
        "band_id": band["band_id"],
        "required_role": band["role"],
        "synthetic": "TRUE",
    }
    if not owner:
        return {**common, "outcome": "EXCEPTION", "exception_id": "MOCK-EXC-" + row["request_id"], "reason": "MISSING_OWNER", "status": "MOCK_HUMAN_REVIEW_REQUIRED"}
    return {**common, "outcome": "TASK", "task_id": "MOCK-TASK-" + row["request_id"], "owner_mock": owner, "status": "MOCK_REVIEW_REQUIRED"}


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def export_outputs(state: dict, output_dir: Path) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    records = [state["processed"][request_id]["result"] for request_id in sorted(state["processed"])]
    tasks = [r for r in records if r["outcome"] == "TASK"]
    exceptions = [r for r in records if r["outcome"] == "EXCEPTION"]
    common = ["request_id", "department", "requester_mock", "description", "amount_usd", "currency", "band_id", "required_role"]
    write_csv(output_dir / "mock_tasks.csv", tasks, ["task_id", *common, "owner_mock", "status", "synthetic"])
    write_csv(output_dir / "exceptions.csv", exceptions, ["exception_id", *common, "reason", "status", "synthetic"])
    write_csv(output_dir / "event_log.csv", state["events"], ["sequence", "event_type", "request_id", "output_id", "simulated_at", "input_sha256", "policy_sha256", "synthetic"])
    metrics = {
        "synthetic": True,
        "policy_version": state["policy_version"],
        "requests_processed": len(records),
        "mock_tasks_created": len(tasks),
        "exceptions_queued": len(exceptions),
        "events_recorded": len(state["events"]),
        "tasks_by_band": dict(sorted(Counter(r["band_id"] for r in tasks).items())),
        "tasks_by_department": dict(sorted(Counter(r["department"] for r in tasks).items())),
        "exception_reasons": dict(sorted(Counter(r["reason"] for r in exceptions).items())),
        "total_request_amount_usd": f"{sum((Decimal(r['amount_usd']) for r in records), Decimal('0')):.2f}",
        "task_request_amount_usd": f"{sum((Decimal(r['amount_usd']) for r in tasks), Decimal('0')):.2f}",
        "exception_request_amount_usd": f"{sum((Decimal(r['amount_usd']) for r in exceptions), Decimal('0')):.2f}",
        "actual_approvals": 0,
        "real_messages_sent": 0,
        "purchases_made": 0,
        "policy_sha256": state["policy_sha256"],
    }
    write_json_atomic(output_dir / "metrics.json", metrics)
    return metrics


def process(request_path: Path, rules_path: Path, state_path: Path, output_dir: Path, stop_after: int | None = None) -> dict:
    if stop_after is not None and stop_after <= 0:
        raise RoutingError("stop_after must be a positive count")
    rows = read_requests(request_path)
    rules = read_json(rules_path)
    validate_rules(rules)
    policy_hash = canonical_hash(rules)
    state = read_json(state_path) if state_path.exists() else {
        "schema_version": 1, "simulation_only": True, "policy_version": rules["policy_version"],
        "policy_sha256": policy_hash, "processed": {}, "events": [],
    }
    if state.get("policy_sha256") != policy_hash:
        raise RoutingError("Policy changed: use a new isolated simulation state; migration is not implemented")
    # Check every conflict before committing any new records in this invocation.
    for row in rows:
        previous = state["processed"].get(row["request_id"])
        if previous and previous["input_sha256"] != canonical_hash(row):
            raise RoutingError("Previously processed request changed; no automatic rerouting is permitted")
    created = 0
    skipped = 0
    for row in rows:
        request_id = row["request_id"]
        if request_id in state["processed"]:
            skipped += 1
            continue
        result = classify(row, rules)
        fingerprint = canonical_hash(row)
        state["processed"][request_id] = {"input_sha256": fingerprint, "result": result}
        state["events"].append({
            "sequence": len(state["events"]) + 1,
            "event_type": "MOCK_TASK_CREATED" if result["outcome"] == "TASK" else "EXCEPTION_QUEUED",
            "request_id": request_id,
            "output_id": result.get("task_id", result.get("exception_id")),
            "simulated_at": row["requested_on"] + "T09:00:00Z",
            "input_sha256": fingerprint,
            "policy_sha256": policy_hash,
            "synthetic": "TRUE",
        })
        # Task result and event commit together in a single atomic local state replacement.
        write_json_atomic(state_path, state)
        created += 1
        if stop_after is not None and created >= stop_after:
            raise SimulatedInterruption(f"Stopped after {created} atomic commits, before CSV export")
    metrics = export_outputs(state, output_dir)
    return {"new_outcomes": created, "already_processed": skipped, **metrics}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    base = Path(__file__).resolve().parent
    parser.add_argument("--requests", type=Path, default=base / "requests.csv")
    parser.add_argument("--rules", type=Path, default=base / "routing_rules.json")
    parser.add_argument("--state", type=Path, default=base / "output" / "routing_state.json")
    parser.add_argument("--output-dir", type=Path, default=base / "output")
    parser.add_argument("--stop-after", type=int, help="Simulate interruption after N new atomic commits; exits 75")
    args = parser.parse_args()
    try:
        print(json.dumps(process(args.requests, args.rules, args.state, args.output_dir, args.stop_after), indent=2, sort_keys=True))
    except SimulatedInterruption as exc:
        print(json.dumps({"simulation_interrupted": True, "message": str(exc)}))
        return 75
    except (RoutingError, OSError, ValueError, KeyError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
