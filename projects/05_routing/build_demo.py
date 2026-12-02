#!/usr/bin/env python3
"""Generate deterministic fictional inputs, run the MOCK workflow, and verify it."""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
import tempfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from route_requests import RoutingError, SimulatedInterruption, classify, process, read_json, read_requests, write_csv, write_json_atomic


BASE = Path(__file__).resolve().parent


def generate() -> None:
    bands = [
        {"band_id": "LEAD", "role": "team_lead", "maximum_cents_inclusive": 50000},
        {"band_id": "MANAGER", "role": "manager", "maximum_cents_inclusive": 200000},
        {"band_id": "DIRECTOR", "role": "director", "maximum_cents_inclusive": None},
    ]
    owners = {}
    for department, short in [("IT", "IT"), ("Operations", "OPS"), ("Facilities", "FAC")]:
        owners[department] = {role: f"MOCK-{short}-{role.upper()}" for role in ["team_lead", "manager", "director"]}
    owners["Research"] = {role: None for role in ["team_lead", "manager", "director"]}
    rules = {
        "simulation_only": True,
        "policy_version": "mock-policy-v1",
        "currency": "USD",
        "description": "Fictional demonstration rules. These tasks request MOCK review; they never approve or purchase anything.",
        "bands": bands,
        "owners_by_department": owners,
        "missing_owner_action": "EXCEPTION_QUEUE",
    }
    write_json_atomic(BASE / "routing_rules.json", rules)
    rules_rows = []
    for department, roles in owners.items():
        for band in bands:
            rules_rows.append({"department": department, "band_id": band["band_id"], "role": band["role"], "maximum_usd_inclusive": "UNBOUNDED" if band["maximum_cents_inclusive"] is None else f"{Decimal(band['maximum_cents_inclusive']) / 100:.2f}", "owner_mock": roles[band["role"]] or "MISSING", "synthetic": "TRUE"})
    write_csv(BASE / "routing_rules.csv", rules_rows, ["department", "band_id", "role", "maximum_usd_inclusive", "owner_mock", "synthetic"])
    amounts = ["120.00", "499.99", "500.00", "500.01", "1250.00", "1999.99", "2000.00", "2000.01", "4500.00", "760.00"]
    descriptions = {"IT": "MOCK peripheral bundle", "Operations": "MOCK warehouse supplies", "Facilities": "MOCK maintenance materials", "Research": "MOCK pilot supplies"}
    rows = []
    for i in range(1, 51):
        department = "Research" if i % 10 == 0 else ["IT", "Operations", "Facilities"][(i - 1) % 3]
        rows.append({"request_id": f"REQ-{i:03d}", "requested_on": str(date(2026, 1, 5) + timedelta(days=(i-1)//5)), "department": department, "requester_mock": f"MOCK-REQUESTER-{(i-1)%8+1:02d}", "description": descriptions[department], "amount_usd": amounts[(i-1)%10], "synthetic": "TRUE"})
    write_csv(BASE / "requests.csv", rows, list(rows[0]))


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify() -> dict:
    checks = []
    def require(name: str, condition: bool, detail: str) -> None:
        checks.append({"check": name, "passed": bool(condition), "detail": detail})
        assert condition, f"{name}: {detail}"
    rules = read_json(BASE / "routing_rules.json")
    rows = read_requests(BASE / "requests.csv")
    with tempfile.TemporaryDirectory(prefix=".routing-verification-", dir=BASE) as temporary:
        root = Path(temporary)
        clean = root / "clean"
        state = clean / "routing_state.json"
        first = process(BASE / "requests.csv", BASE / "routing_rules.json", state, clean)
        names = ["routing_state.json", "mock_tasks.csv", "exceptions.csv", "event_log.csv", "metrics.json"]
        before = {name: file_digest(clean / name) for name in names}
        second = process(BASE / "requests.csv", BASE / "routing_rules.json", state, clean)
        after = {name: file_digest(clean / name) for name in names}
        require("idempotent_rerun", second["new_outcomes"] == 0 and second["already_processed"] == 50 and before == after, "Second run: 0 new outcomes, 50 skipped; state, task, exception, event and metric bytes unchanged")
        reversed_input = root / "reversed.csv"
        write_csv(reversed_input, list(reversed(rows)), list(rows[0]))
        reversed_out = root / "reversed"
        process(reversed_input, BASE / "routing_rules.json", reversed_out / "routing_state.json", reversed_out)
        reversed_before = {name: file_digest(reversed_out / name) for name in names}
        process(reversed_input, BASE / "routing_rules.json", reversed_out / "routing_state.json", reversed_out)
        require("unsorted_input_idempotency", reversed_before == {name: file_digest(reversed_out / name) for name in names}, "Reversed input also keeps byte-identical state/CSV/metric files on rerun; result exports use stable source-ID ordering")
        saved = read_json(state)
        results = [v["result"] for v in saved["processed"].values()]
        require("all_source_ids_preserved_once", {r["request_id"] for r in results} == {r["request_id"] for r in rows} and len(results) == 50, "50 source IDs each appear in one task or exception")
        require("event_reconciliation", len(saved["events"]) == 50 and len({e["request_id"] for e in saved["events"]}) == 50 and [e["sequence"] for e in saved["events"]] == list(range(1,51)), "50 unique request events and sequences 1..50")
        require("outcome_counts", first["mock_tasks_created"] == 45 and first["exceptions_queued"] == 5, "45 mock tasks plus 5 missing-owner exceptions equals 50 requests")
        require("no_real_actions", all(r["status"].startswith("MOCK_") for r in results) and first["actual_approvals"] == first["real_messages_sent"] == first["purchases_made"] == 0, "Outputs are review requests only; no network integration exists")
        total = sum((Decimal(r["amount_usd"]) for r in rows), Decimal(0))
        require("amount_reconciliation", Decimal(first["task_request_amount_usd"]) + Decimal(first["exception_request_amount_usd"]) == total == Decimal("70650.00"), "US$66,850 routed + US$3,800 queued = US$70,650 source request value; no spending occurred")
        exported = {}
        for name in ["mock_tasks.csv", "exceptions.csv", "event_log.csv"]:
            with (clean / name).open(encoding="utf-8", newline="") as stream:
                exported[name] = list(csv.DictReader(stream))
        exported_results = exported["mock_tasks.csv"] + exported["exceptions.csv"]
        require("exported_csv_reconciliation", len(exported["mock_tasks.csv"]) == 45 and len(exported["exceptions.csv"]) == 5 and len(exported["event_log.csv"]) == 50 and {r["request_id"] for r in exported_results} == {r["request_id"] for r in rows} and sum((Decimal(r["amount_usd"]) for r in exported_results), Decimal(0)) == total, "Actual delivered CSVs retain all 50 IDs, 45 tasks, 5 exceptions, 50 events and US$70,650 total request value")
        expected = {"0.01": "LEAD", "499.99": "LEAD", "500.00": "LEAD", "500.01": "MANAGER", "1999.99": "MANAGER", "2000.00": "MANAGER", "2000.01": "DIRECTOR"}
        for amount, band in expected.items():
            test_row = {**rows[0], "amount_usd": amount}
            require("boundary_" + amount, classify(test_row, rules)["band_id"] == band, f"US${amount} routes to {band}")
        require("missing_owner_queues", classify({**rows[0], "department": "Research"}, rules)["reason"] == "MISSING_OWNER", "Missing configured owner never falls through to another owner")
        interrupted = root / "interrupted"
        try:
            process(BASE / "requests.csv", BASE / "routing_rules.json", interrupted / "routing_state.json", interrupted, stop_after=17)
        except SimulatedInterruption:
            pass
        partial = read_json(interrupted / "routing_state.json")
        require("interruption_checkpoint", len(partial["processed"]) == len(partial["events"]) == 17 and not (interrupted / "mock_tasks.csv").exists(), "Stopped after 17 atomic task/event commits, before CSV export")
        resumed = process(BASE / "requests.csv", BASE / "routing_rules.json", interrupted / "routing_state.json", interrupted)
        require("retry_matches_clean_run", resumed["new_outcomes"] == 33 and resumed["already_processed"] == 17 and all(file_digest(clean / name) == file_digest(interrupted / name) for name in names), "Resume adds remaining 33; all final output bytes match uninterrupted run")
        state_before_conflict = file_digest(state)
        altered = [dict(row) for row in rows]
        altered[0]["amount_usd"] = "121.00"
        conflict_path = root / "changed.csv"
        write_csv(conflict_path, altered, list(altered[0]))
        conflict_rejected = False
        try:
            process(conflict_path, BASE / "routing_rules.json", state, clean)
        except RoutingError:
            conflict_rejected = True
        require("changed_request_fails_closed", conflict_rejected and file_digest(state) == state_before_conflict, "Changed fingerprint for an existing ID is rejected before writes")
        changed_rules = read_json(BASE / "routing_rules.json")
        changed_rules["bands"][0]["maximum_cents_inclusive"] = 60000
        rules_path = root / "changed_rules.json"
        write_json_atomic(rules_path, changed_rules)
        policy_rejected = False
        try:
            process(BASE / "requests.csv", rules_path, state, clean)
        except RoutingError:
            policy_rejected = True
        require("changed_policy_fails_closed", policy_rejected and file_digest(state) == state_before_conflict, "Policy changes require a separate isolated state; no implicit migration")
        for invalid in ["0", "-1", "500.001", "NaN", "abc"]:
            rejected = False
            try:
                classify({**rows[0], "amount_usd": invalid}, rules)
            except RoutingError:
                rejected = True
            require("reject_invalid_amount_" + invalid, rejected, "Invalid amount produces an explicit error")
        # Install the verified output, not temporary test mutations.
        target = BASE / "output"
        target.mkdir(exist_ok=True)
        for name in names:
            shutil.copy2(clean / name, target / name)
    report = {"synthetic": True, "checks_passed": sum(c["passed"] for c in checks), "checks_total": len(checks), "all_passed": all(c["passed"] for c in checks), "checks": checks}
    write_json_atomic(BASE / "verification.json", report)
    write_json_atomic(BASE / "metrics.json", read_json(BASE / "output" / "metrics.json"))
    return report


def visual() -> None:
    from PIL import Image, ImageDraw, ImageFont
    m = read_json(BASE / "metrics.json")
    navy, teal, orange, paper = "#152B3C", "#087F8C", "#F49D37", "#F6F8FA"
    image = Image.new("RGB", (1600, 1050), paper)
    draw = ImageDraw.Draw(image)
    font_path = Path("fonts/Arial.ttf")
    bold_path = Path("fonts/Arial Bold.ttf")
    def font(size, bold=False):
        p = bold_path if bold and bold_path.exists() else font_path
        return ImageFont.truetype(str(p), size) if p.exists() else ImageFont.load_default(size=size)
    draw.rectangle((0,0,1600,210),fill=navy)
    draw.text((64,40),"05  ROUTE WORK",font=font(23,True),fill="#86D6DB")
    draw.text((64,87),"Purchase-request routing",font=font(51,True),fill="white")
    draw.text((64,159),"SYNTHETIC DEMO  |  MOCK tasks only  |  No purchases or approvals",font=font(23),fill="white")
    cards=[("50","structured requests"),(str(m["mock_tasks_created"]),"mock review tasks"),(str(m["exceptions_queued"]),"owner exceptions"),("0","duplicates on rerun")]
    for i,(value,label) in enumerate(cards):
        x=64+i*380
        draw.rounded_rectangle((x,245,x+350,410),radius=18,fill="white")
        draw.text((x+28,264),value,font=font(66,True),fill=orange if i==2 else teal)
        draw.text((x+28,354),label,font=font(24),fill=navy)
    draw.rounded_rectangle((64,450,1536,640),radius=18,fill="white")
    stages=[("01","Structured request"),("02","Fictional rule"),("03","Atomic checkpoint"),("04","Mock task / exception")]
    for i,(n,label) in enumerate(stages):
        x=90+i*370
        draw.text((x,478),n,font=font(30,True),fill=teal)
        draw.text((x,536),label,font=font(23,True),fill=navy)
        if i<3:
            draw.line((x+265,550,x+325,550),fill=orange,width=5)
            draw.polygon([(x+325,550),(x+311,540),(x+311,560)],fill=orange)
    draw.rounded_rectangle((64,680,800,970),radius=18,fill="white")
    draw.text((90,705),"Fictional routing bands",font=font(29,True),fill=navy)
    for i,(label,key) in enumerate([("Team lead: <= $500","LEAD"),("Manager: > $500 to $2,000","MANAGER"),("Director: > $2,000","DIRECTOR")]):
        y=763+i*63
        draw.text((90,y),label,font=font(23),fill=navy)
        count=m["tasks_by_band"][key]
        draw.rounded_rectangle((455,y,455+count*12,y+27),radius=5,fill=teal)
        draw.text((710,y-1),str(count),font=font(24,True),fill=navy)
    draw.rounded_rectangle((830,680,1536,970),radius=18,fill="white")
    draw.text((860,705),"Recovery proven locally",font=font(29,True),fill=navy)
    draw.text((860,766),"17 committed before interruption",font=font(26),fill=navy)
    draw.text((860,812),"33 added on resume",font=font(26),fill=navy)
    draw.text((860,858),"Final output matches clean run byte-for-byte",font=font(24),fill=teal)
    draw.text((64,1004),"One local process. Editable rules. Missing owners require human review. No cloud integration.",font=font(22),fill=navy)
    image.save(BASE / "routing_preview.png")
    # A second view shows real output rows, rather than a fabricated application UI.
    with (BASE / "output" / "mock_tasks.csv").open(encoding="utf-8", newline="") as stream:
        tasks = list(csv.DictReader(stream))
    with (BASE / "output" / "exceptions.csv").open(encoding="utf-8", newline="") as stream:
        exceptions = list(csv.DictReader(stream))
    queue = Image.new("RGB", (1600, 1050), paper)
    q = ImageDraw.Draw(queue)
    q.rectangle((0,0,1600,175),fill=navy)
    q.text((64,38),"05  GENERATED OUTPUT",font=font(23,True),fill="#86D6DB")
    q.text((64,86),"Mock task queue and exceptions",font=font(47,True),fill="white")
    q.text((64,212),"Task queue excerpt",font=font(32,True),fill=navy)
    q.text((64,259),"Actual generated CSV rows. Every task still requires MOCK human review.",font=font(24),fill=navy)
    xs=[84,264,484,684,884]
    headers=["Source ID","Department","Amount (USD)","Band","MOCK owner"]
    q.rounded_rectangle((64,310,1536,666),radius=14,fill="white")
    q.rectangle((64,310,1536,362),fill=teal)
    for x, header in zip(xs,headers):
        q.text((x,322),header,font=font(23,True),fill="white")
    for i,row in enumerate(tasks[:6]):
        y=379+i*45
        values=[row["request_id"],row["department"],row["amount_usd"],row["band_id"],row["owner_mock"]]
        for x,value in zip(xs,values):
            q.text((x,y),value,font=font(21),fill=navy)
        q.line((84,y+34,1512,y+34),fill="#DFE7EB",width=1)
    q.text((64,710),"Exception queue",font=font(32,True),fill=navy)
    q.rounded_rectangle((64,763,1536,947),radius=14,fill="white")
    q.rectangle((64,763,1536,812),fill=orange)
    q.text((84,774),"5 Research requests have no configured owner",font=font(25,True),fill=navy)
    q.text((84,839),"Source IDs: " + ", ".join(row["request_id"] for row in exceptions),font=font(24),fill=navy)
    q.text((84,884),"MISSING_OWNER: queued for review; no fallback owner or approval was invented.",font=font(24),fill=navy)
    q.text((64,1003),"SYNTHETIC DEMO. These are CSV excerpts, not a live purchasing or approval system.",font=font(22),fill=navy)
    queue.save(BASE / "queue_preview.png")


def readme(report: dict) -> None:
    m = read_json(BASE / "metrics.json")
    content = f"""05. PURCHASE-REQUEST ROUTING - SYNTHETIC DEMONSTRATION
PRIMARY OUTCOME: Route already structured work into a mock review queue.

Problem
A fictional operations team receives structured purchase requests. Each request
needs the correct review role based on value and department, while missing
owners must go to an exception queue. This demo never approves spending.

Method
An editable fictional policy uses three amount bands: <= US$500 to a team
lead; > US$500 and <= US$2,000 to a manager; > US$2,000 to a director.
An owner mapping supplies MOCK labels, never real people or email addresses.
Each request result and audit event are committed together to one atomic JSON
checkpoint. Stable source IDs and input/policy fingerprints prevent duplicates
and silently changed reruns. CSV exports are rebuildable from that checkpoint.

Actual measured result
{m['requests_processed']} synthetic requests -> {m['mock_tasks_created']} MOCK review tasks + {m['exceptions_queued']} missing-owner exceptions.
{m['events_recorded']} audit events. Second identical run: zero new tasks or events; output bytes unchanged.
Interrupted after 17 commits; retry adds 33 and matches the clean run byte-for-byte.
Request values reconcile: US${m['task_request_amount_usd']} routed + US${m['exception_request_amount_usd']} exceptions = US${m['total_request_amount_usd']} source value.
This is request value only: US$0 was spent and no approvals were issued.
{report['checks_passed']}/{report['checks_total']} executable checks passed; see verification.json for each result.

Files
requests.csv                 50 deterministic, explicitly synthetic requests
routing_rules.json / .csv     Editable fictional bands and MOCK owner mapping
output/mock_tasks.csv         Primary output: MOCK review task queue
output/exceptions.csv         Missing-owner queue requiring human review
output/event_log.csv          One local event per unique request
output/routing_state.json     Atomic checkpoint for safe reruns
metrics.json                  Actual generated output counts and reconciliations
verification.json             Boundary, idempotency, conflict and recovery checks
routing_preview.png           Visual summary using actual generated metrics
queue_preview.png             Readable excerpts of the actual task/exception CSVs
route_requests.py             Standalone local routing CLI (Python standard library)
build_demo.py                 Input generation, verification and preview builder

Reproduce from this directory (Python 3.10+)
  python3 route_requests.py
  python3 route_requests.py
The supplied checkpoint already has all 50 requests. Each repeat should print
new_outcomes=0 and already_processed=50. For a fresh isolated run:
  python3 route_requests.py --state scratch/state.json --output-dir scratch
For the interruption simulation on a fresh state:
  python3 route_requests.py --state retry/state.json --output-dir retry --stop-after 17
  python3 route_requests.py --state retry/state.json --output-dir retry
The first intentionally exits 75; the second resumes. Use a new state path,
rather than deleting an established state, to experiment with edited rules.
To rebuild all demo data and tests: python3 build_demo.py
Pillow is required only for preview generation; the routing CLI uses stdlib only.

Scope and limitations
Local MOCK task generation only. No real messages, approval decisions, purchases,
credentials, integrations or cloud writes. Source data is already structured;
this project does not extract documents, clean catalogues, report sales or forecast.
Single-process file workflow only: no multi-user/concurrent-write guarantees,
production authorization, state tamper protection, or automated rule migration.
Changed data for a processed request and changed policies fail closed. A real
deployment would need access control, durable storage, concurrency handling,
integration-specific retry semantics and owner approval of its actual rules.
Synthetic results do not establish production performance or financial savings.

Portfolio title
Mock purchase-request routing with safe retries and an exception queue

Portfolio description (ready for human review; not published)
I built a local Python demonstration that routes 50 synthetic purchase requests
using editable fictional thresholds and owner mappings. It produces 45 MOCK
review tasks, five missing-owner exceptions and a traceable event log. Repeating
the input creates no duplicates; a simulated interruption after 17 commits resumes
to the same final output as a clean run. No approvals, messages or purchases occur.
"""
    (BASE / "README.txt").write_text(content, encoding="utf-8")


if __name__ == "__main__":
    generate()
    report = verify()
    visual()
    readme(report)
    print(json.dumps({"metrics": read_json(BASE / "metrics.json"), "checks_passed": report["checks_passed"], "checks_total": report["checks_total"]}, indent=2))
