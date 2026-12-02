#!/usr/bin/env python3
"""Two-layout synthetic text-PDF extraction demonstration.

No OCR, accounts, network calls, or payment decisions. All output is local.
Run: python3 generate_and_extract.py
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import tempfile
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

import pdfplumber
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


ROOT = Path(__file__).resolve().parent
NAVY = colors.HexColor("#152B3C")
TEAL = colors.HexColor("#087F8C")
ORANGE = colors.HexColor("#F49D37")
PAPER = colors.HexColor("#F6F8FA")
INK = colors.HexColor("#22394A")
MUTED = colors.HexColor("#5F7180")
CENT = Decimal("0.01")
HEADER_FIELDS = ["layout", "invoice_id", "invoice_date", "supplier", "currency", "subtotal", "tax", "total"]
LINE_FIELDS = ["line_number", "item_code", "description", "quantity", "unit_price", "line_total"]
EXPECTED_EXCEPTIONS = {
    "SYN-INV-0007": "MISSING_SUPPLIER",
    "SYN-INV-0014": "TOTAL_MISMATCH",
    "SYN-INV-0021": "INVALID_DATE",
    "SYN-INV-0028": "INVALID_TAX",
}


def money(v: Decimal) -> str:
    return str(v.quantize(CENT, rounding=ROUND_HALF_UP))


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def ground_truth() -> list[dict]:
    invoices = []
    descriptions = ["Archive storage box", "Cable organiser pack", "Desk label set", "Notebook bundle", "Packing tape roll"]
    for i in range(1, 31):
        lines = []
        for j in range(1, 4):
            qty = 1 + (i * j) % 8
            unit = Decimal(450 + ((i * 137 + j * 83) % 3200)) / Decimal(100)
            lines.append({
                "line_number": str(j),
                "item_code": f"SYN-ITEM-{(i+j)%12+1:02d}",
                "description": descriptions[(i+j) % len(descriptions)],
                "quantity": str(qty),
                "unit_price": money(unit),
                "line_total": money(unit * qty),
            })
        subtotal = sum(Decimal(x["line_total"]) for x in lines)
        tax = (subtotal * Decimal("0.10")).quantize(CENT, rounding=ROUND_HALF_UP)
        header = {
            "layout": "A" if i % 2 else "B",
            "invoice_id": f"SYN-INV-{i:04d}",
            "invoice_date": (date(2026, 9, 1) + timedelta(days=i-1)).isoformat(),
            "supplier": f"Synthetic Supplier {(i-1)%6+1:02d}",
            "currency": "USD",
            "subtotal": money(subtotal),
            "tax": money(tax),
            "total": money(subtotal + tax),
        }
        if i == 7:
            header["supplier"] = ""
        elif i == 14:
            header["total"] = money(subtotal + tax + Decimal("5.00"))
        elif i == 21:
            header["invoice_date"] = "2026-13-45"
        elif i == 28:
            header["tax"] = "TBD"
        invoices.append({"header": header, "lines": lines})
    return invoices


def text(c, x, y, value, size=10, bold=False, colour=INK):
    c.setFillColor(colour)
    c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
    c.drawString(x, y, str(value))


def right(c, x, y, value, size=10, bold=False, colour=INK):
    c.setFillColor(colour)
    c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
    c.drawRightString(x, y, str(value))


def make_pdf(invoice: dict, path: Path) -> None:
    """Generate a genuinely text-based PDF, with deterministic PDF metadata."""
    path.parent.mkdir(parents=True, exist_ok=True)
    h, lines = invoice["header"], invoice["lines"]
    w, ht = A4
    c = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    c.setTitle(f"SYNTHETIC DEMO - {h['invoice_id']}")
    c.setAuthor("Synthetic portfolio demonstration")
    c.setSubject("Fictional invoice for text-based PDF extraction validation")
    c.setFillColor(PAPER)
    c.rect(0, 0, w, ht, fill=1, stroke=0)
    c.setFillColor(NAVY)
    c.rect(0, ht-120, w, 120, fill=1, stroke=0)
    text(c, 42, ht-39, "SYNTHETIC DEMO - NOT A REAL INVOICE", 11, True, colors.white)
    text(c, 42, ht-79, "INVOICE", 30, True, colors.white)
    right(c, w-42, ht-80, f"TEXT LAYOUT {h['layout']}", 11, True, colors.white)
    text(c, 42, 42, "Fictional parties and amounts. For extraction testing only. No payment is due.", 9, False, MUTED)
    text(c, 42, 25, "Two supported text layouts. Scans and handwriting are outside this demonstration.", 8, False, MUTED)

    if h["layout"] == "A":
        text(c, 42, 682, "FORMAT A", 10, True, TEAL)
        left_labels = [("Invoice ID", h["invoice_id"]), ("Invoice date", h["invoice_date"]), ("Supplier", h["supplier"]), ("Currency", h["currency"])]
        for k, (label, value) in enumerate(left_labels):
            text(c, 42, 656-k*24, f"{label}: {value}", 11)
        top = 526
        c.setFillColor(TEAL)
        c.rect(42, top-8, w-84, 27, fill=1, stroke=0)
        xs = [50, 78, 175, 390, 470, 545]
        for x, value in zip(xs[:3], ["No.", "Item code", "Description"]):
            text(c, x, top+1, value, 9, True, colors.white)
        for x, value in zip(xs[3:], ["Qty", "Unit USD", "Line USD"]):
            right(c, x, top+1, value, 9, True, colors.white)
        for row, line in enumerate(lines):
            y = top-32-row*40
            c.setFillColor(colors.white if row%2==0 else colors.HexColor("#E9F1F3"))
            c.rect(42, y-12, w-84, 37, fill=1, stroke=0)
            # A single row becomes a stable, visible text row in pdfplumber.
            text(c, xs[0], y, line["line_number"], 9)
            text(c, xs[1], y, line["item_code"], 9)
            text(c, xs[2], y, line["description"], 9)
            right(c, xs[3], y, line["quantity"], 9)
            right(c, xs[4], y, line["unit_price"], 9)
            right(c, xs[5], y, line["line_total"], 9)
        for label, value, yy in [("Subtotal", h["subtotal"], 325), ("Tax", h["tax"], 299), ("Total", h["total"], 260)]:
            text(c, 353, yy, f"{label}:", 11, label=="Total")
            right(c, 546, yy, value, 13 if label=="Total" else 11, label=="Total", TEAL if label=="Total" else INK)
    else:
        text(c, 42, 684, "FORMAT B", 10, True, TEAL)
        c.setFillColor(colors.white)
        c.roundRect(42, 556, w-84, 108, 8, fill=1, stroke=0)
        for yy, label, value in [
            (638, "Document", h["invoice_id"]),
            (613, "Issued", h["invoice_date"]),
            (588, "Vendor", h["supplier"]),
        ]:
            text(c, 58, yy, f"{label} = {value}", 11)
        right(c, w-58, 638, f"Denomination = {h['currency']}", 10)
        text(c, 42, 518, "ITEMISED CHARGES", 12, True, TEAL)
        for row, line in enumerate(lines):
            yy = 482-row*52
            text(c, 42, yy, f"Item {line['line_number']} | {line['item_code']} | {line['description']}", 10, True)
            text(c, 42, yy-18, f"Quantity {line['quantity']} | Unit {line['unit_price']} | Amount {line['line_total']}", 10)
            c.setStrokeColor(colors.HexColor("#CDD9DF"))
            c.line(42, yy-30, w-42, yy-30)
        c.setFillColor(NAVY)
        c.roundRect(300, 210, w-342, 112, 8, fill=1, stroke=0)
        text(c, 317, 294, f"Net = {h['subtotal']}", 11, False, colors.white)
        text(c, 317, 269, f"Tax = {h['tax']}", 11, False, colors.white)
        text(c, 317, 237, f"Grand total = {h['total']}", 13, True, colors.white)
    c.setFillColor(ORANGE)
    c.rect(42, 142, 4, 43, fill=1, stroke=0)
    text(c, 56, 170, "Demonstration boundary", 10, True)
    text(c, 56, 153, "Capture source values. Flag uncertainty. Do not authorise payment.", 9, False, MUTED)
    c.showPage()
    c.save()


def find(pattern, body, name):
    m = re.search(pattern, body, re.MULTILINE)
    if not m:
        raise ValueError(f"Unsupported or incomplete layout: {name}")
    return m.group(1).strip()


def extract_pdf(path: Path) -> tuple[dict, list[dict], str]:
    with pdfplumber.open(path) as doc:
        if len(doc.pages) != 1:
            raise ValueError("Only one-page invoices are supported")
        body = doc.pages[0].extract_text(x_tolerance=2, y_tolerance=3) or ""
    if "SYNTHETIC DEMO - NOT A REAL INVOICE" not in body:
        raise ValueError("Expected synthetic label not found")
    if "FORMAT A" in body:
        header = {
            "layout":"A",
            "invoice_id":find(r"^Invoice ID:\s*([^\n]+)$",body,"invoice id"),
            "invoice_date":find(r"^Invoice date:\s*([^\n]+)$",body,"date"),
            "supplier":find(r"^Supplier:[ \t]*([^\n]*)$",body,"supplier"),
            "currency":find(r"^Currency:\s*([^\n]+)$",body,"currency"),
            "subtotal":find(r"^Subtotal:\s*([^\n]+)$",body,"subtotal"),
            "tax":find(r"^Tax:\s*([^\n]+)$",body,"tax"),
            "total":find(r"^Total:\s*([^\n]+)$",body,"total"),
        }
        matches = re.findall(r"^(\d+) (SYN-ITEM-\d{2}) (.+?) (\d+) (\d+\.\d{2}) (\d+\.\d{2})$", body, re.MULTILINE)
    elif "FORMAT B" in body:
        header = {
            "layout":"B",
            "invoice_id":find(r"^Document = ([^\n]+?)\s+Denomination =",body,"document"),
            "invoice_date":find(r"^Issued = ([^\n]+)$",body,"issued"),
            "supplier":find(r"^Vendor =[ \t]*([^\n]*)$",body,"vendor"),
            "currency":find(r"Denomination = ([A-Z]{3})",body,"denomination"),
            "subtotal":find(r"^Net = ([^\n]+)$",body,"net"),
            "tax":find(r"^Tax = ([^\n]+)$",body,"tax"),
            "total":find(r"^Grand total = ([^\n]+)$",body,"grand total"),
        }
        matches = re.findall(r"^Item (\d+) \| (SYN-ITEM-\d{2}) \| (.+)\nQuantity (\d+) \| Unit (\d+\.\d{2}) \| Amount (\d+\.\d{2})$", body, re.MULTILINE)
    else:
        raise ValueError("Unsupported layout: expected FORMAT A or FORMAT B")
    if not matches:
        raise ValueError("No supported line-item rows found")
    return header, [dict(zip(LINE_FIELDS, row)) for row in matches], body


def decimal_or_none(raw):
    try:
        value = Decimal(raw)
        return value if value.is_finite() else None
    except InvalidOperation:
        return None


def validate(header, lines, filename):
    exceptions = []
    def issue(code, field, raw, detail):
        exceptions.append({"source_file":filename,"invoice_id":header["invoice_id"],"code":code,"field":field,"source_value":raw,"detail":detail,"action":"Human review required; source value preserved"})
    if not header["supplier"]:
        issue("MISSING_SUPPLIER","supplier","","Required supplier is blank")
    try:
        date.fromisoformat(header["invoice_date"])
    except ValueError:
        issue("INVALID_DATE","invoice_date",header["invoice_date"],"Expected a valid ISO calendar date")
    numeric = {k: decimal_or_none(header[k]) for k in ["subtotal","tax","total"]}
    for k, value in numeric.items():
        if value is None:
            issue(f"INVALID_{k.upper()}",k,header[k],"Expected a finite numeric amount with currency recorded separately")
    line_matches = 0
    for line in lines:
        qty, price, total = (Decimal(line[k]) for k in ["quantity","unit_price","line_total"])
        if money(qty*price) == money(total):
            line_matches += 1
        else:
            issue("LINE_MISMATCH","line_total",line["line_total"],f"Line {line['line_number']} differs from quantity x unit price")
    subtotal_matches = numeric["subtotal"] == sum(Decimal(x["line_total"]) for x in lines)
    if not subtotal_matches:
        issue("SUBTOTAL_MISMATCH","subtotal",header["subtotal"],"Subtotal differs from sum of extracted line items")
    eligible = all(v is not None for v in numeric.values())
    total_matches = eligible and numeric["subtotal"] + numeric["tax"] == numeric["total"]
    if eligible and not total_matches:
        issue("TOTAL_MISMATCH","total",header["total"],"Invoice total differs from subtotal + tax")
    return exceptions, {"line_matches":line_matches,"subtotal_matches":subtotal_matches,"total_eligible":eligible,"total_matches":total_matches}


def run_extraction(inputs: Path):
    headers, items, exceptions, controls, texts = [], [], [], [], {}
    for path in sorted(inputs.glob("*.pdf")):
        header, lines, body = extract_pdf(path)
        errs, control = validate(header, lines, path.name)
        headers.append({"demo":"SYNTHETIC","source_file":path.name,**header,"review_status":"REVIEW" if errs else "VALIDATED"})
        items.extend({"demo":"SYNTHETIC","source_file":path.name,"invoice_id":header["invoice_id"],**line} for line in lines)
        exceptions.extend({"demo":"SYNTHETIC",**err} for err in errs)
        controls.append({"invoice_id":header["invoice_id"],**control})
        texts[path.name] = body
    return headers, items, exceptions, controls, texts


def hash_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def render_previews(root):
    import pypdfium2 as pdfium
    out = root/"previews"
    out.mkdir(exist_ok=True)
    for filename, name in [("SYN-INV-0001.pdf","layout_a.png"),("SYN-INV-0002.pdf","layout_b.png")]:
        doc = pdfium.PdfDocument(str(root/"inputs"/filename))
        page = doc[0]
        image = page.render(scale=1.65).to_pil()
        image.save(out/name)
        page.close()
        doc.close()


def main(root=ROOT):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    inputs, outputs = root/"inputs", root/"outputs"
    inputs.mkdir(exist_ok=True)
    outputs.mkdir(exist_ok=True)
    truth = ground_truth()
    expected_files = {x["header"]["invoice_id"]+".pdf" for x in truth}
    for invoice in truth:
        make_pdf(invoice, inputs/(invoice["header"]["invoice_id"]+".pdf"))
    assert {p.name for p in inputs.glob("*.pdf")} == expected_files, "Unexpected/missing source PDFs"
    write_json(root/"ground_truth.json", {"demo":"SYNTHETIC","invoices":truth,"seeded_exceptions":EXPECTED_EXCEPTIONS})
    write_csv(root/"ground_truth_headers.csv", [{"demo":"SYNTHETIC",**x["header"]} for x in truth], ["demo",*HEADER_FIELDS])
    write_csv(root/"ground_truth_line_items.csv", [{"demo":"SYNTHETIC","invoice_id":x["header"]["invoice_id"],**line} for x in truth for line in x["lines"]], ["demo","invoice_id",*LINE_FIELDS])
    headers, items, exceptions, controls, texts = run_extraction(inputs)
    write_csv(outputs/"extracted_headers.csv", headers, ["demo","source_file",*HEADER_FIELDS,"review_status"])
    write_csv(outputs/"extracted_line_items.csv", items, ["demo","source_file","invoice_id",*LINE_FIELDS])
    write_csv(outputs/"exception_queue.csv", exceptions, ["demo","source_file","invoice_id","code","field","source_value","detail","action"])
    write_csv(outputs/"reconciliation.csv", [{"demo":"SYNTHETIC",**c} for c in controls], ["demo","invoice_id","line_matches","subtotal_matches","total_eligible","total_matches"])
    truth_by_id = {x["header"]["invoice_id"]:x for x in truth}
    header_total = len(headers)*len(HEADER_FIELDS)
    header_matches = sum(row[field] == truth_by_id[row["invoice_id"]]["header"][field] for row in headers for field in HEADER_FIELDS)
    line_total = len(items)*len(LINE_FIELDS)
    line_matches = sum(row[field] == truth_by_id[row["invoice_id"]]["lines"][int(row["line_number"])-1][field] for row in items for field in LINE_FIELDS)
    observed_exceptions = {row["invoice_id"]:row["code"] for row in exceptions}
    assert len(headers)==30 and len(items)==90
    assert len({row["invoice_id"] for row in headers})==30
    assert len({(row["invoice_id"],row["line_number"]) for row in items})==90
    assert {row["source_file"] for row in headers}==expected_files
    assert header_matches==header_total and line_matches==line_total
    assert len(exceptions)==4 and observed_exceptions==EXPECTED_EXCEPTIONS
    assert sum(c["line_matches"] for c in controls)==90
    assert sum(c["subtotal_matches"] for c in controls)==30
    assert sum(c["total_eligible"] for c in controls)==29
    assert sum(c["total_matches"] for c in controls)==28
    # Rerun extraction without generation and require byte-equivalent serialised results.
    second = run_extraction(inputs)
    assert (headers,items,exceptions,controls,texts)==second
    # Determinism of PDF generation includes fixed PDF timestamps and document IDs.
    with tempfile.TemporaryDirectory() as td:
        duplicate = Path(td)/"check.pdf"
        make_pdf(truth[0],duplicate)
        assert duplicate.read_bytes()==(inputs/"SYN-INV-0001.pdf").read_bytes()
    numeric_subtotal = sum(Decimal(h["subtotal"]) for h in headers)
    numeric_total = sum(Decimal(h["total"]) for h in headers)
    numeric_tax = sum(Decimal(h["tax"]) for h in headers if decimal_or_none(h["tax"]) is not None)
    accepted = [h for h in headers if h["review_status"]=="VALIDATED"]
    accepted_subtotal = sum(Decimal(h["subtotal"]) for h in accepted)
    accepted_tax = sum(Decimal(h["tax"]) for h in accepted)
    accepted_total = sum(Decimal(h["total"]) for h in accepted)
    assert accepted_subtotal + accepted_tax == accepted_total
    metrics = {
        "demo":"SYNTHETIC - two supported text layouts only",
        "source_pdf_count":30,"layouts":{"A":15,"B":15},"invoice_count":30,"line_item_count":90,
        "header_fields_per_invoice":8,"header_field_matches":header_matches,"header_field_comparisons":header_total,
        "header_field_match_rate":header_matches/header_total,
        "line_fields_per_item":6,"line_field_matches":line_matches,"line_field_comparisons":line_total,
        "line_field_match_rate":line_matches/line_total,
        "validated_invoices":len(accepted),"review_invoices":len(headers)-len(accepted),"exception_count":len(exceptions),
        "line_arithmetic_passes":90,"line_arithmetic_comparisons":90,
        "subtotal_reconciliation_passes":30,"subtotal_reconciliation_comparisons":30,
        "total_reconciliation_passes":28,"total_reconciliation_eligible":29,"total_reconciliation_unavailable":1,
        "all_source_subtotals_usd":money(numeric_subtotal),"all_declared_totals_usd":money(numeric_total),
        "numeric_tax_values_usd":money(numeric_tax),"numeric_tax_value_count":29,
        "validated_subtotal_usd":money(accepted_subtotal),"validated_tax_usd":money(accepted_tax),"validated_total_usd":money(accepted_total),
        "interpretation":"Exact field matches measure capture of generated source values, including deliberately invalid values. They do not imply those values are correct or prove general extraction accuracy.",
    }
    checks = [
        "30 expected source PDFs, no extra/missing filenames",
        "30 unique invoice IDs and 90 unique invoice/line keys",
        "240/240 exact raw header-field comparisons against known ground truth",
        "540/540 exact raw line-field comparisons against known ground truth",
        "4/4 seeded exception IDs and codes reproduced; no additional exceptions",
        "90/90 line quantity x unit price calculations reconcile using Decimal",
        "30/30 invoice subtotals reconcile to extracted line totals",
        "28/29 eligible invoice totals reconcile; one mismatch flagged, one nonnumeric tax unavailable",
        "26 validated invoices independently reconcile subtotal + tax to total",
        "Second extraction is identical without regeneration",
        "Independent regenerated sample PDF is byte-identical",
        "All source PDFs include an explicit synthetic label and extractable text",
    ]
    assert all("SYNTHETIC DEMO - NOT A REAL INVOICE" in body for body in texts.values())
    write_json(root/"metrics.json",metrics)
    write_json(root/"verification.json",{"demo":"SYNTHETIC","result":"PASS","checks_passed":len(checks),"checks":checks,"unsupported":"OCR, scanned images, handwriting, unseen layouts, accounting validation and payment decisions are not implemented"})
    render_previews(root)
    manifest={p.relative_to(root).as_posix():hash_file(p) for p in sorted(inputs.glob("*.pdf"))}
    manifest.update({p.relative_to(root).as_posix():hash_file(p) for p in sorted(outputs.glob("*.csv"))})
    write_json(root/"checksums.json",{"algorithm":"SHA-256","files":manifest})
    print(json.dumps(metrics,indent=2))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir",type=Path,default=ROOT,help="Local output directory; defaults to this script's directory")
    args=parser.parse_args()
    main(args.output_dir)
