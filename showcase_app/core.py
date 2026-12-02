"""Data adapters and isolated MOCK routing for the local synthetic showcase.

No function in this module writes source files, sends messages, approves a
purchase, accepts client files or makes an outbound network request.
"""
from __future__ import annotations

import copy
import csv
import importlib.util
import io
import json
import re
import threading
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path, PurePosixPath
from typing import Any


class APIError(ValueError):
    def __init__(self, status: int, message: str, details: Any = None):
        super().__init__(message)
        self.status, self.message, self.details = status, message, details

    def payload(self) -> dict:
        result = {"error": self.message}
        if self.details is not None:
            result["details"] = self.details
        return result


@dataclass(frozen=True)
class Download:
    data: bytes
    filename: str
    content_type: str
    inline: bool = False


PROJECTS = {
    "01": {"folder": "01_catalogue", "title": "Product catalogue cleanup", "outcome": "Clean structured records", "description": "Trace source records into schema-valid candidates and a visible exception queue.", "code": "generate_and_clean.py", "workbook": "01_Catalogue_Review.xlsx", "limits": ["Synthetic source and explicit demo CSV schema only; not a tested production or SAP import.", "Unknown values, currencies, units and conflicting keys remain for human review."]},
    "02": {"folder": "02_dashboard", "title": "Retail sales and stock dashboard", "outcome": "Understand historical performance", "description": "Explore four weeks of sales, traceable returns and one ending-stock snapshot.", "code": "reproduce.py", "workbook": "02_Retail_Dashboard.xlsx", "limits": ["Descriptive synthetic data, AUD excluding GST and operating expenses.", "Closing stock is only the end-of-week-4 snapshot; earlier weekly balances are unknown.", "No demand forecast or replenishment recommendation."]},
    "03": {"folder": "03_forecast", "title": "Service-desk demand forecast", "outcome": "Forecast demand", "description": "Compare chronological validation, a four-week holdout and simple forecast baselines.", "code": "reproduce.py", "workbook": "03_Demand_Forecast.xlsx", "limits": ["Two synthetic years and four held-out weeks do not establish real-world accuracy.", "The final baseline-retention decision used the holdout comparison and has no fresh unbiased evaluation.", "No calibrated prediction intervals or staffing decision."]},
    "04": {"folder": "04_extraction", "title": "Text-invoice extraction", "outcome": "Digitise documents", "description": "Inspect captured fields, line items and reconciliation exceptions against generated sources.", "code": "generate_and_extract.py", "workbook": "04_Invoice_Extraction.xlsx", "limits": ["Thirty generated text PDFs in two known layouts only; no OCR or handwriting support.", "Exact capture of invalid source values does not make them valid or prove general extraction accuracy.", "No payment or accounting decisions."]},
    "05": {"folder": "05_routing", "title": "Purchase-request routing", "outcome": "Route structured work", "description": "Run isolated MOCK task routing with interruption, resume and idempotent rerun evidence.", "code": "route_requests.py", "workbook": "05_Request_Routing.xlsx", "limits": ["Fictional rules and synthetic fixtures only; outputs request MOCK review, never approval.", "In-memory, single-process local demonstration; session state disappears on server restart.", "No real messages, purchases, external writes or production reliability claim."]},
}

MONEY_KEYS = {"cost_aud", "weight_kg", "gross_sales_aud", "gross_cogs_aud", "unit_price_aud", "unit_cost_aud", "refund_aud", "refunds_aud", "cost_reversal_aud", "net_revenue_aud", "net_cogs_aud", "gross_profit_aud", "gross_margin_fraction", "subtotal", "tax", "total", "unit_price", "line_total", "amount_usd"}
COUNT_KEYS = {"week", "source_row", "source_week", "return_week", "quantity", "quantity_returned", "sale_transactions", "gross_units", "gross_units_sold", "returned_units", "net_units_sold", "opening_units", "received_units", "gross_sold_units", "source_closing_units_before_returns", "snapshot_week", "resalable_return_units", "closing_units", "week_number", "tickets", "actual_tickets", "last_value_naive", "seasonal_naive_52", "trend_annual_regression", "selected_prediction", "selected_absolute_error", "predicted_tickets", "candidate_comparison_tickets", "train_weeks", "horizon_week", "absolute_error", "line_number", "sequence"}


def decimal(value: Any) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise APIError(500, "A synthetic fixture contains an invalid numeric value") from exc
    if not number.is_finite():
        raise APIError(500, "A synthetic fixture contains an invalid numeric value")
    return number


def numeric(value: Any, integer: bool = False) -> Any:
    """Type known numeric columns while preserving deliberately invalid text."""
    if value == "" or value is None:
        return None
    try:
        number = Decimal(str(value))
        if not number.is_finite():
            return value
        if integer:
            return int(number) if number == number.to_integral_value() else float(number)
        return float(number)
    except (InvalidOperation, TypeError, ValueError):
        return value


def typed_row(row: dict) -> dict:
    result = {}
    for key, value in row.items():
        if key in COUNT_KEYS:
            result[key] = numeric(value, True)
        elif key in MONEY_KEYS:
            result[key] = numeric(value)
        elif key in {"synthetic", "resalable"} and isinstance(value, str) and value.lower() in {"true", "false"}:
            result[key] = value.lower() == "true"
        else:
            result[key] = value
    return result


def typed_metrics(value: Any, key: str = "") -> Any:
    if isinstance(value, dict):
        return {k: typed_metrics(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [typed_metrics(v, key) for v in value]
    if isinstance(value, str) and (key in MONEY_KEYS or key.endswith(("_aud", "_usd", "_fraction"))):
        return numeric(value)
    return value


def safe_csv_cell(value: Any) -> Any:
    """Prevent formula execution when exported text is opened in a spreadsheet."""
    if value is None:
        return ""
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        return value
    text = str(value)
    if text.startswith(("\t", "\r", "\n")) or text.lstrip(" \t\r\n").startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def csv_download(rows: list[dict], columns: list[str], filename: str) -> Download:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows({key: safe_csv_cell(row.get(key)) for key in columns} for row in rows)
    return Download(buffer.getvalue().encode("utf-8"), filename, "text/csv; charset=utf-8")


class Repository:
    def __init__(self, portfolio_root: Path):
        self.root = portfolio_root.resolve()
        self.public_files = self._public_file_allowlist()

    def _public_file_allowlist(self) -> set[str]:
        files = {"deliverables/Synthetic_Data_Operations_Showcase.pdf", "showcase_app/API_CONTRACT.json", "showcase_app/app.py", "showcase_app/core.py", "showcase_app/tests/test_backend.py"}
        for item in PROJECTS.values():
            base = "projects/" + item["folder"] + "/"
            files.update({base + "README.txt", base + item["code"], base + "metrics.json", base + "verification.json", "deliverables/" + item["workbook"]})
        project_files = {
            "01_catalogue": ["schema_rules.json", "catalogue_preview.png", "inputs/raw_catalogue.csv", "outputs/prepared_catalogue.csv", "outputs/import_candidates.csv", "outputs/exceptions.csv", "outputs/change_log.csv", "outputs/removed_exact_duplicates.csv"],
            "02_dashboard": ["sales.csv", "returns.csv", "inventory_source.csv", "weekly_summary.csv", "category_summary.csv", "stock_summary.csv", "dashboard_preview.png", "reconciliation_preview.png"],
            "03_forecast": ["weekly_demand.csv", "holdout_predictions.csv", "validation_predictions.csv", "next_four_weeks.csv", "forecast_overview.png", "evaluation.png", "case_study.json"],
            "04_extraction": ["ground_truth_headers.csv", "ground_truth_line_items.csv", "outputs/extracted_headers.csv", "outputs/extracted_line_items.csv", "outputs/exception_queue.csv", "outputs/reconciliation.csv", "previews/layout_a.png", "previews/layout_b.png"],
            "05_routing": ["requests.csv", "routing_rules.json", "routing_rules.csv", "output/mock_tasks.csv", "output/exceptions.csv", "output/event_log.csv", "routing_preview.png", "queue_preview.png", "build_demo.py"],
        }
        for folder, names in project_files.items():
            files.update("projects/" + folder + "/" + name for name in names)
        files.update(f"projects/04_extraction/inputs/SYN-INV-{i:04d}.pdf" for i in range(1, 31))
        return files

    def _safe_path(self, relative: str, require_public: bool = False) -> Path:
        if not isinstance(relative, str) or not relative or "\\" in relative or "\x00" in relative or "%" in relative:
            raise APIError(404, "File not available")
        pure = PurePosixPath(relative)
        if pure.is_absolute() or any(part in {".", "..", ""} for part in relative.split("/")):
            raise APIError(404, "File not available")
        if require_public and relative not in self.public_files:
            raise APIError(404, "File not available")
        current = self.root
        for part in pure.parts:
            current = current / part
            if current.is_symlink():
                raise APIError(404, "File not available")
        resolved = current.resolve()
        if not resolved.is_relative_to(self.root) or not resolved.is_file():
            raise APIError(404, "File not available")
        return resolved

    def read_json(self, relative: str) -> Any:
        return json.loads(self._safe_path(relative).read_text(encoding="utf-8"))

    def read_csv(self, relative: str) -> list[dict]:
        with self._safe_path(relative).open(newline="", encoding="utf-8") as stream:
            return list(csv.DictReader(stream))

    def download(self, relative: str) -> Download:
        path = self._safe_path(relative, require_public=True)
        suffix = path.suffix.lower()
        content_type = {".csv": "text/csv; charset=utf-8", ".json": "application/json; charset=utf-8", ".py": "text/plain; charset=utf-8", ".txt": "text/plain; charset=utf-8", ".pdf": "application/pdf", ".png": "image/png", ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}.get(suffix, "application/octet-stream")
        return Download(path.read_bytes(), path.name, content_type, suffix in {".pdf", ".png"})

    def summary(self) -> dict:
        results = []
        extras = {
            "01": [("Candidate CSV", "outputs/import_candidates.csv"), ("Review queue", "outputs/exceptions.csv"), ("Change log", "outputs/change_log.csv")],
            "02": [("Sales source", "sales.csv"), ("Return ledger", "returns.csv"), ("Stock snapshot", "stock_summary.csv")],
            "03": [("Demand history", "weekly_demand.csv"), ("Holdout comparison", "holdout_predictions.csv"), ("Next four weeks", "next_four_weeks.csv")],
            "04": [("Captured headers", "outputs/extracted_headers.csv"), ("Line items", "outputs/extracted_line_items.csv"), ("Review queue", "outputs/exception_queue.csv")],
            "05": [("Synthetic requests", "requests.csv"), ("Fictional rules", "routing_rules.json")],
        }
        for project_id, item in PROJECTS.items():
            base = "projects/" + item["folder"] + "/"
            results.append({"id": project_id, **{key: item[key] for key in ["title", "outcome", "description", "limits"]}, "synthetic": True, "metrics": typed_metrics(self.read_json(base + "metrics.json")), "files": {"workbook": "/files/deliverables/" + item["workbook"], "readme": "/files/" + base + "README.txt", "code": "/api/code/" + project_id}, "downloads": [{"label": label, "url": "/files/" + base + path} for label, path in extras[project_id]]})
        return {"synthetic": True, "projects": results, "boundary": "Local demonstration only. No client files or external actions."}

    def catalogue(self, status: str = "all", q: str = "") -> dict:
        if status not in {"all", "CANDIDATE", "REVIEW"}:
            raise APIError(400, "Invalid catalogue status")
        if not isinstance(q, str) or len(q) > 120:
            raise APIError(400, "Search text must be at most 120 characters")
        rows = self.read_csv("projects/01_catalogue/outputs/prepared_catalogue.csv")
        query = q.casefold()
        matches = [row for row in rows if (status == "all" or row["status"] == status) and (not query or query in " ".join(str(row.get(key, "")) for key in ["raw_row_id", "source_id", "sku", "description", "category", "issues"]).casefold())]
        return {"total": len(rows), "filtered": len(matches), "displayed": min(100, len(matches)), "limit": 100, "rows": [typed_row(row) for row in matches[:100]], "metrics": typed_metrics(self.read_json("projects/01_catalogue/metrics.json"))}

    @staticmethod
    def _retail_totals(sales: list[dict], returns: list[dict]) -> dict:
        gross_sales = sum((decimal(row["gross_sales_aud"]) for row in sales), Decimal(0))
        gross_cogs = sum((decimal(row["gross_cogs_aud"]) for row in sales), Decimal(0))
        refunds = sum((decimal(row["refund_aud"]) for row in returns), Decimal(0))
        reversals = sum((decimal(row["cost_reversal_aud"]) for row in returns), Decimal(0))
        revenue, cogs = gross_sales - refunds, gross_cogs - reversals
        gross_units = sum(int(row["quantity"]) for row in sales)
        returned_units = sum(int(row["quantity_returned"]) for row in returns)
        return {"sale_transactions": len(sales), "return_transactions": len(returns), "gross_units_sold": gross_units, "gross_units": gross_units, "returned_units": returned_units, "net_units_sold": gross_units - returned_units, "gross_sales_aud": float(gross_sales), "refunds_aud": float(refunds), "gross_cogs_aud": float(gross_cogs), "cost_reversal_aud": float(reversals), "net_revenue_aud": float(revenue), "net_cogs_aud": float(cogs), "gross_profit_aud": float(revenue - cogs), "gross_margin_fraction": float((revenue - cogs) / revenue) if revenue else None}

    def retail(self, week: str = "all") -> dict:
        if week not in {"all", "1", "2", "3", "4"}:
            raise APIError(400, "Invalid retail week")
        base = "projects/02_dashboard/"
        sales, returns = self.read_csv(base + "sales.csv"), self.read_csv(base + "returns.csv")
        selected_sales = [r for r in sales if week == "all" or r["week"] == week]
        selected_returns = [r for r in returns if week == "all" or r["return_week"] == week]
        metrics = self._retail_totals(selected_sales, selected_returns)
        stock = self.read_csv(base + "stock_summary.csv") if week in {"all", "4"} else []
        inventory_source = self.read_csv(base + "inventory_source.csv")
        metrics.update({"week": week, "currency": "AUD", "synthetic": True, "closing_stock_units": sum(int(r["closing_units"]) for r in stock) if stock else None, "stock_as_of": "end of synthetic week 4" if stock else None, "opening_stock_units": sum(int(r['opening_units']) for r in inventory_source) if week == "all" else None, "received_stock_units": sum(int(r['received_units']) for r in inventory_source) if week == "all" else None})
        weekly = [{"week": number, **self._retail_totals([r for r in sales if int(r["week"]) == number], [r for r in returns if int(r["return_week"]) == number])} for number in range(1, 5) if week == "all" or number == int(week)]
        category = [{"category": label, **self._retail_totals([r for r in selected_sales if r["category"] == label], [r for r in selected_returns if r["category"] == label])} for label in sorted({r["category"] for r in sales})]
        return {"metrics": metrics, "weekly": weekly, "rows": [typed_row(r) for r in selected_sales], "returns": [typed_row(r) for r in selected_returns], "category": category, "stock": [typed_row(r) for r in stock], "definitions": {"refunds": "Refunds belong to return_week, not the original sale week.", "gross_profit": "Net revenue less net product cost; excludes GST and operating expenses.", "closing_stock": "Only the end-of-week-4 snapshot is known. Weeks 1-3 return null; stock balances are never summed across dates.", "returns": "All eight synthetic returned units are assumed resalable.", "periods": "Weeks 1-4 are source labels, not supplied calendar dates."}}

    def forecast(self) -> dict:
        base = "projects/03_forecast/"
        return {"metrics": typed_metrics(self.read_json(base + "metrics.json")), "history": [typed_row(r) for r in self.read_csv(base + "weekly_demand.csv")], "holdout": [typed_row(r) for r in self.read_csv(base + "holdout_predictions.csv")], "next_four_weeks": [typed_row(r) for r in self.read_csv(base + "next_four_weeks.csv")], "validation": [typed_row(r) for r in self.read_csv(base + "validation_predictions.csv")]}

    def invoices(self, status: str = "all") -> dict:
        if status not in {"all", "VALIDATED", "REVIEW"}:
            raise APIError(400, "Invalid invoice status")
        rows = self.read_csv("projects/04_extraction/outputs/extracted_headers.csv")
        selected = [r for r in rows if status == "all" or r["review_status"] == status]
        adapted = [{**typed_row(r), "status": r["review_status"], "pdf_url": "/files/projects/04_extraction/inputs/" + r["source_file"]} for r in selected]
        return {"total": len(rows), "filtered": len(selected), "rows": adapted, "metrics": typed_metrics(self.read_json("projects/04_extraction/metrics.json"))}

    def invoice(self, invoice_id: str) -> dict:
        if not re.fullmatch(r"SYN-INV-\d{4}", invoice_id):
            raise APIError(404, "Invoice not found")
        rows = self.invoices()["rows"]
        header = next((r for r in rows if r["invoice_id"] == invoice_id), None)
        if header is None:
            raise APIError(404, "Invoice not found")
        base = "projects/04_extraction/outputs/"
        return {"header": header, "lines": [typed_row(r) for r in self.read_csv(base + "extracted_line_items.csv") if r["invoice_id"] == invoice_id], "exceptions": [r for r in self.read_csv(base + "exception_queue.csv") if r["invoice_id"] == invoice_id], "pdf_url": header["pdf_url"]}

    def code(self, project_id: str) -> dict:
        if project_id not in PROJECTS:
            raise APIError(404, "Code sample not found")
        item = PROJECTS[project_id]
        relative = "projects/" + item["folder"] + "/" + item["code"]
        source = self._safe_path(relative, require_public=True).read_text(encoding="utf-8")
        return {"filename": item["code"], "language": "python", "source": source}


@dataclass
class Session:
    session_id: str
    lock: threading.RLock = field(default_factory=threading.RLock)
    scenario: str | None = None
    fingerprint: str | None = None
    policy_hash: str | None = None
    total_requests: int = 0
    processed: dict = field(default_factory=dict)
    events: list = field(default_factory=list)


class RoutingSessions:
    SCENARIOS = {"standard", "boundaries", "duplicate", "malformed"}
    COMMON_COLUMNS = ["request_id", "department", "requester_mock", "description", "amount_usd", "currency", "band_id", "required_role"]
    EXPORT_COLUMNS = {"tasks": ["task_id", *COMMON_COLUMNS, "owner_mock", "status", "synthetic"], "exceptions": ["exception_id", *COMMON_COLUMNS, "reason", "status", "synthetic"], "events": ["sequence", "event_type", "request_id", "output_id", "simulated_at", "input_sha256", "policy_sha256", "synthetic"]}

    def __init__(self, repository: Repository):
        self.repository = repository
        self.sessions: dict[str, Session] = {}
        self.lock = threading.RLock()
        path = repository._safe_path("projects/05_routing/route_requests.py")
        spec = importlib.util.spec_from_file_location("showcase_audited_routing", path)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        self.classify, self.validate_rules, self.canonical_hash, self.amount_cents = module.classify, module.validate_rules, module.canonical_hash, module.amount_cents

    def create(self) -> dict:
        with self.lock:
            if len(self.sessions) >= 128:
                raise APIError(503, "Local demo session limit reached; restart the server to clear disposable sessions")
            session_id = str(uuid.uuid4())
            self.sessions[session_id] = Session(session_id)
        return {"session_id": session_id}

    def get(self, session_id: Any) -> Session:
        if not isinstance(session_id, str) or not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", session_id):
            raise APIError(400, "Invalid session ID")
        with self.lock:
            if session_id not in self.sessions:
                raise APIError(404, "Demo session not found")
            return self.sessions[session_id]

    def fixture(self, scenario: str) -> tuple[list[dict], dict]:
        rows = self.repository.read_csv("projects/05_routing/requests.csv")
        rules = self.repository.read_json("projects/05_routing/routing_rules.json")
        if scenario == "boundaries":
            rows = [{"request_id": f"BOUND-{i:03d}", "requested_on": "2026-01-05", "department": "IT", "requester_mock": "MOCK-BOUNDARY-REQUESTER", "description": "MOCK threshold boundary fixture", "amount_usd": amount, "synthetic": "TRUE"} for i, amount in enumerate(["499.99", "500.00", "500.01", "1999.99", "2000.00", "2000.01"], 1)]
        elif scenario == "duplicate":
            rows.append(copy.deepcopy(rows[0]))
        elif scenario == "malformed":
            rows[-1]["amount_usd"] = "not-a-number"
        return rows, rules

    def validate_fixture(self, rows: list[dict], rules: dict) -> None:
        details = []
        seen = set()
        required = {"request_id", "requested_on", "department", "requester_mock", "description", "amount_usd", "synthetic"}
        try:
            self.validate_rules(rules)
        except (KeyError, TypeError, ValueError):
            details.append("Fictional routing rules are invalid")
        if not rows:
            details.append("Synthetic fixture is empty")
        for index, row in enumerate(rows, 1):
            if not isinstance(row, dict) or set(row) != required or any(not isinstance(row.get(key), str) for key in required):
                details.append(f"Row {index}: invalid structured fixture fields")
                continue
            request_id = row["request_id"]
            if not re.fullmatch(r"[A-Z][A-Z0-9-]{0,39}", request_id) or request_id in seen:
                details.append(f"Row {index}: request ID missing, invalid or duplicated")
            seen.add(request_id)
            if row["synthetic"] != "TRUE":
                details.append(f"Row {index}: only explicitly synthetic fixtures are supported")
            try:
                date.fromisoformat(row["requested_on"])
                self.amount_cents(row["amount_usd"])
            except (TypeError, ValueError):
                details.append(f"Row {index}: invalid date or positive two-decimal amount")
        if details:
            raise APIError(422, "Synthetic fixture rejected before any commit", details[:20])

    def _snapshot(self, session: Session, new_outcomes: int = 0, already_processed: int = 0, interrupted: bool = False) -> dict:
        results = [record["result"] for _, record in sorted(session.processed.items())]
        tasks = [typed_row(r) for r in results if r["outcome"] == "TASK"]
        exceptions = [typed_row(r) for r in results if r["outcome"] == "EXCEPTION"]
        return {"session_id": session.session_id, "scenario": session.scenario, "synthetic": True, "new_outcomes": new_outcomes, "already_processed": already_processed, "total_processed": len(results), "total_requests": session.total_requests, "tasks": copy.deepcopy(tasks), "exceptions": copy.deepcopy(exceptions), "events": copy.deepcopy(session.events), "interrupted": interrupted, "can_resume": bool(session.fingerprint and len(results) < session.total_requests), "metrics": {"mock_tasks_created": len(tasks), "exceptions_queued": len(exceptions), "events_recorded": len(session.events), "task_request_amount_usd": float(sum((decimal(r['amount_usd']) for r in tasks), Decimal(0))), "exception_request_amount_usd": float(sum((decimal(r['amount_usd']) for r in exceptions), Decimal(0))), "actual_approvals": 0, "real_messages_sent": 0, "purchases_made": 0}}

    def run(self, session_id: str, scenario: str, stop_after: Any = None) -> dict:
        session = self.get(session_id)
        if not isinstance(scenario, str) or scenario not in self.SCENARIOS:
            raise APIError(400, "Invalid routing scenario")
        if stop_after is not None and (type(stop_after) is not int or stop_after != 17):
            raise APIError(400, "stop_after must be null or the integer 17")
        rows, rules = self.fixture(scenario)
        self.validate_fixture(rows, rules)
        policy_hash = self.canonical_hash(rules)
        fingerprint = self.canonical_hash({"rows": rows, "rules": rules})
        # Classify the entire valid batch before making the first commit.
        try:
            plan = [(row, self.canonical_hash(row), self.classify(row, rules)) for row in rows]
        except (KeyError, TypeError, ValueError):
            raise APIError(422, "Synthetic fixture cannot be classified; no commit made") from None
        with session.lock:
            if session.fingerprint is not None and (session.fingerprint != fingerprint or session.scenario != scenario or session.policy_hash != policy_hash):
                raise APIError(409, "Session input or policy changed; reset this disposable session or create a new one")
            # Check all previously committed inputs before adding any new result.
            for row, row_hash, _ in plan:
                previous = session.processed.get(row["request_id"])
                if previous and previous["input_sha256"] != row_hash:
                    raise APIError(409, "Previously processed input changed; no new commit made")
            session.fingerprint, session.scenario = fingerprint, scenario
            session.policy_hash, session.total_requests = policy_hash, len(rows)
            created = skipped = 0
            interrupted = False
            for row, row_hash, result in plan:
                request_id = row["request_id"]
                if request_id in session.processed:
                    skipped += 1
                    continue
                event = {"sequence": len(session.events) + 1, "event_type": "MOCK_TASK_CREATED" if result["outcome"] == "TASK" else "EXCEPTION_QUEUED", "request_id": request_id, "output_id": result.get("task_id", result.get("exception_id")), "simulated_at": row["requested_on"] + "T09:00:00Z", "input_sha256": row_hash, "policy_sha256": policy_hash, "synthetic": "TRUE"}
                # The result/event pair is visible only while holding this lock.
                session.processed[request_id] = {"input_sha256": row_hash, "result": result}
                session.events.append(event)
                created += 1
                if stop_after == created and len(session.processed) < len(rows):
                    interrupted = True
                    break
            return self._snapshot(session, created, skipped, interrupted)

    def reset(self, session_id: str) -> dict:
        session = self.get(session_id)
        with session.lock:
            session.scenario = session.fingerprint = session.policy_hash = None
            session.total_requests = 0
            session.processed.clear()
            session.events.clear()
        return {"session_id": session_id}

    def export(self, session_id: str, kind: str) -> Download:
        if kind not in self.EXPORT_COLUMNS:
            raise APIError(400, "Invalid routing export kind")
        session = self.get(session_id)
        with session.lock:
            snapshot = self._snapshot(session)
        return csv_download(snapshot[kind], self.EXPORT_COLUMNS[kind], f"SYNTHETIC_mock_{kind}.csv")


class ShowcaseService:
    def __init__(self, portfolio_root: Path):
        self.repository = Repository(portfolio_root)
        self.routing = RoutingSessions(self.repository)

    @staticmethod
    def _query(query: dict[str, str], allowed: set[str]) -> None:
        if set(query) - allowed:
            raise APIError(400, "Unknown query parameter")

    def get_json(self, path: str, query: dict[str, str]) -> dict:
        if path == "/api/summary":
            self._query(query, set())
            return self.repository.summary()
        if path == "/api/catalogue":
            self._query(query, {"status", "q"})
            return self.repository.catalogue(query.get("status", "all"), query.get("q", ""))
        if path == "/api/retail":
            self._query(query, {"week"})
            return self.repository.retail(query.get("week", "all"))
        if path == "/api/forecast":
            self._query(query, set())
            return self.repository.forecast()
        if path == "/api/invoices":
            self._query(query, {"status"})
            return self.repository.invoices(query.get("status", "all"))
        if path.startswith("/api/invoices/"):
            self._query(query, set())
            return self.repository.invoice(path.removeprefix("/api/invoices/"))
        if path.startswith("/api/code/"):
            self._query(query, set())
            return self.repository.code(path.removeprefix("/api/code/"))
        raise APIError(404, "Endpoint not found")

    def get_export(self, query: dict[str, str]) -> Download:
        self._query(query, {"session_id", "kind"})
        if set(query) != {"session_id", "kind"}:
            raise APIError(400, "session_id and kind are required")
        return self.routing.export(query["session_id"], query["kind"])

    def post_json(self, path: str, payload: Any) -> dict:
        if not isinstance(payload, dict):
            raise APIError(400, "Request body must be a JSON object")
        allowed = {"/api/routing/session": set(), "/api/routing/reset": {"session_id"}, "/api/routing/run": {"session_id", "scenario", "stop_after"}}
        if path not in allowed:
            raise APIError(404, "Endpoint not found")
        if set(payload) - allowed[path]:
            raise APIError(400, "Unknown request field")
        if path == "/api/routing/session":
            return self.routing.create()
        if "session_id" not in payload:
            raise APIError(400, "session_id is required")
        if path == "/api/routing/reset":
            return self.routing.reset(payload["session_id"])
        if "scenario" not in payload:
            raise APIError(400, "scenario is required")
        return self.routing.run(payload["session_id"], payload["scenario"], payload.get("stop_after"))
