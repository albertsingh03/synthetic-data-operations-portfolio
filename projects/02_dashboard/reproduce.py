#!/usr/bin/env python3
"""Rebuild a descriptive, synthetic AUD retail dashboard from the preserved source."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import tempfile
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path


BASE = Path(__file__).resolve().parent
SOURCE = BASE / "original_sales_stock_demo.json"
CENT = Decimal("0.01")


def d(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT)


def money(value: Decimal) -> str:
    return f"{value:.2f}"


def json_write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def csv_write(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def compute(raw: dict) -> dict:
    sales = []
    for i, source in enumerate(raw["sales"], 1):
        qty = int(source["quantity"])
        gross, cogs = d(source["sales_aud"]), d(source["cogs_aud"])
        assert qty > 0
        assert gross / qty == (gross / qty).quantize(CENT)
        assert cogs / qty == (cogs / qty).quantize(CENT)
        sales.append({
            "sale_id": f"SALE-{i:04d}", "source_row": i, "week": int(source["week"]),
            "sku": source["sku"], "category": source["category"], "quantity": qty,
            "gross_sales_aud": money(gross), "gross_cogs_aud": money(cogs),
            "unit_price_aud": money(gross / qty), "unit_cost_aud": money(cogs / qty),
            "synthetic": "TRUE",
        })
    # Eight unique original sales. All returns occur in a later observed week.
    # The deterministic positions are selected before any totals are computed.
    selection = []
    for source_week, candidate_positions in [(1, [0,5,10]), (2, [2,7,12]), (3, [4,9])]:
        eligible = [s for s in sales if s["week"] == source_week and s["quantity"] >= 2]
        selection.extend(eligible[position] for position in candidate_positions)
    returns = []
    for i, source in enumerate(selection, 1):
        returns.append({
            "return_id": f"RET-{i:03d}", "sale_id": source["sale_id"],
            "source_row": source["source_row"], "source_week": source["week"],
            "return_week": source["week"] + 1, "sku": source["sku"],
            "category": source["category"], "quantity_returned": 1,
            "refund_aud": source["unit_price_aud"], "cost_reversal_aud": source["unit_cost_aud"],
            "resalable": "TRUE", "synthetic": "TRUE",
        })

    def summarize(key: str, values: list, return_key: str) -> list[dict]:
        rows = []
        for value in values:
            selected_sales = [s for s in sales if s[key] == value]
            selected_returns = [r for r in returns if r[return_key] == value]
            gross = sum((d(s["gross_sales_aud"]) for s in selected_sales), Decimal(0))
            cogs = sum((d(s["gross_cogs_aud"]) for s in selected_sales), Decimal(0))
            refunds = sum((d(r["refund_aud"]) for r in selected_returns), Decimal(0))
            reversals = sum((d(r["cost_reversal_aud"]) for r in selected_returns), Decimal(0))
            units = sum(s["quantity"] for s in selected_sales)
            returned = sum(r["quantity_returned"] for r in selected_returns)
            net_revenue, net_cogs = gross-refunds, cogs-reversals
            gp = net_revenue-net_cogs
            rows.append({
                key: value, "sale_transactions": len(selected_sales), "gross_units": units,
                "returned_units": returned, "net_units_sold": units-returned,
                "gross_sales_aud": money(gross), "refunds_aud": money(refunds),
                "net_revenue_aud": money(net_revenue), "gross_cogs_aud": money(cogs),
                "cost_reversal_aud": money(reversals), "net_cogs_aud": money(net_cogs),
                "gross_profit_aud": money(gp),
                "gross_margin_fraction": float(gp/net_revenue) if net_revenue else None,
                "synthetic": "TRUE",
            })
        return rows

    weekly = summarize("week", sorted({s["week"] for s in sales}), "return_week")
    categories = summarize("category", sorted({s["category"] for s in sales}), "category")
    inventory = []
    stock = []
    returned_by_sku = Counter()
    for row in returns:
        returned_by_sku[row["sku"]] += row["quantity_returned"]
    category_by_sku = {s["sku"]: s["category"] for s in sales}
    for source in raw["inventory"]:
        inventory.append({
            "sku": source["sku"], "opening_units": int(source["opening"]),
            "received_units": int(source["received"]), "gross_sold_units": int(source["sold"]),
            "source_closing_units_before_returns": int(source["closing"]),
            "snapshot_week": 4, "synthetic": "TRUE",
        })
        returned = returned_by_sku[source["sku"]]
        closing = source["opening"]+source["received"]-source["sold"]+returned
        stock.append({
            "sku": source["sku"], "category": category_by_sku[source["sku"]],
            "opening_units": int(source["opening"]), "received_units": int(source["received"]),
            "gross_sold_units": int(source["sold"]), "resalable_return_units": returned,
            "net_units_sold": int(source["sold"])-returned, "closing_units": int(closing),
            "snapshot_week": 4, "synthetic": "TRUE",
        })
    gross_sales = sum((d(s["gross_sales_aud"]) for s in sales), Decimal(0))
    gross_cogs = sum((d(s["gross_cogs_aud"]) for s in sales), Decimal(0))
    refunds = sum((d(r["refund_aud"]) for r in returns), Decimal(0))
    cost_reversal = sum((d(r["cost_reversal_aud"]) for r in returns), Decimal(0))
    net_revenue, net_cogs = gross_sales-refunds, gross_cogs-cost_reversal
    gp = net_revenue-net_cogs
    metrics = {
        "synthetic": True, "currency": "AUD", "gst_included": False,
        "operating_expenses_included": False, "historical_weeks": 4,
        "sale_transactions": len(sales), "return_transactions": len(returns),
        "sku_count": len(stock), "gross_units_sold": sum(s["quantity"] for s in sales),
        "returned_units": sum(r["quantity_returned"] for r in returns),
        "net_units_sold": sum(s["quantity"] for s in sales)-sum(r["quantity_returned"] for r in returns),
        "gross_sales_aud": money(gross_sales), "refunds_aud": money(refunds),
        "net_revenue_aud": money(net_revenue), "gross_cogs_aud": money(gross_cogs),
        "cost_reversal_aud": money(cost_reversal), "net_cogs_aud": money(net_cogs),
        "gross_profit_aud": money(gp), "gross_margin_fraction": float(gp/net_revenue),
        "opening_stock_units": sum(s["opening_units"] for s in stock),
        "received_stock_units": sum(s["received_units"] for s in stock),
        "source_closing_stock_before_returns": sum(s["source_closing_units_before_returns"] for s in inventory),
        "closing_stock_units": sum(s["closing_units"] for s in stock),
        "stock_as_of": "end of synthetic week 4",
        "all_returned_units_assumed_resalable": True,
        "forecasting_performed": False,
        "replenishment_recommendations_performed": False,
    }
    return {"sales": sales, "returns": returns, "inventory": inventory,
            "weekly": weekly, "category": categories, "stock": stock, "metrics": metrics}


def verify(raw: dict, bundle: dict) -> dict:
    checks = []
    def check(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "passed": bool(passed), "detail": detail})
        assert passed, name + ": " + detail
    sales, returns, inventory, stock, metrics = (bundle[k] for k in ["sales","returns","inventory","stock","metrics"])
    sale_lookup = {s["sale_id"]: s for s in sales}
    check("preserved_source_sales_count", len(sales) == len(raw["sales"]) == 200, "200 existing synthetic sales reused; no sales regenerated")
    check("stable_sale_ids", len(sale_lookup) == 200 and [s["source_row"] for s in sales] == list(range(1,201)), "200 distinct assigned sale IDs retain original row provenance")
    check("unique_skus", len({s["sku"] for s in inventory}) == len(stock) == 20, "20 unique source inventory SKUs")
    check("gross_sales_control", sum((Decimal(str(s["sales_aud"])) for s in raw["sales"]), Decimal(0)) == d(metrics["gross_sales_aud"]) == Decimal("9825.00"), "Source detail independently sums to AUD9,825.00")
    check("gross_cogs_control", sum((Decimal(str(s["cogs_aud"])) for s in raw["sales"]), Decimal(0)) == d(metrics["gross_cogs_aud"]) == Decimal("5895.00"), "Source detail independently sums to AUD5,895.00")
    check("source_units_control", sum(s["quantity"] for s in raw["sales"]) == metrics["gross_units_sold"] == 500, "500 source units sold")
    check("eight_unique_returns", len(returns) == len({r["return_id"] for r in returns}) == len({r["sale_id"] for r in returns}) == 8, "Eight one-unit returns link to eight distinct original transactions")
    check("return_source_quantity", all(r["quantity_returned"] == 1 and sale_lookup[r["sale_id"]]["quantity"] >= 2 for r in returns), "Each original transaction had at least two units")
    returned_by_sale = Counter()
    for row in returns:
        returned_by_sale[row["sale_id"]] += row["quantity_returned"]
    check("no_excess_returns", all(qty <= sale_lookup[sale_id]["quantity"] for sale_id, qty in returned_by_sale.items()), "Aggregate returned units do not exceed linked source quantity")
    check("return_timing", all(sale_lookup[r["sale_id"]]["week"] < r["return_week"] <= 4 for r in returns), "Returns occur after sale week and within the four observed weeks")
    check("refunds_exact_source_price", all(d(r["refund_aud"]) == Decimal(str(raw["sales"][r["source_row"]-1]["sales_aud"])) / raw["sales"][r["source_row"]-1]["quantity"] for r in returns), "Each refund uses exact linked source unit selling price")
    check("cost_reversals_exact_source_cost", all(d(r["cost_reversal_aud"]) == Decimal(str(raw["sales"][r["source_row"]-1]["cogs_aud"])) / raw["sales"][r["source_row"]-1]["quantity"] for r in returns), "Each cost reversal uses exact linked source unit COGS")
    check("net_revenue_bridge", d(metrics["gross_sales_aud"])-sum((d(r["refund_aud"]) for r in returns), Decimal(0)) == d(metrics["net_revenue_aud"]), "Gross sales less refunds equals net revenue to the cent")
    check("net_cogs_bridge", d(metrics["gross_cogs_aud"])-sum((d(r["cost_reversal_aud"]) for r in returns), Decimal(0)) == d(metrics["net_cogs_aud"]), "Gross COGS less cost reversals equals net COGS to the cent")
    check("gross_profit_bridge", d(metrics["net_revenue_aud"])-d(metrics["net_cogs_aud"]) == d(metrics["gross_profit_aud"]), "Net revenue less net COGS equals gross profit; operating expenses excluded")
    check("margin_denominator", float(d(metrics["gross_profit_aud"])/d(metrics["net_revenue_aud"])) == metrics["gross_margin_fraction"], "Gross margin uses matching net revenue denominator")
    source_sold = Counter()
    for sale in raw["sales"]:
        source_sold[sale["sku"]] += sale["quantity"]
    returned_by_sku = Counter()
    for row in returns:
        returned_by_sku[row["sku"]] += row["quantity_returned"]
    for source, output in zip(raw["inventory"], stock):
        check("stock_rollforward_"+source["sku"], source["sold"] == source_sold[source["sku"]] and source["opening"]+source["received"]-source["sold"] == source["closing"] and source["closing"]+returned_by_sku[source["sku"]] == output["closing_units"] >= 0, "Source sold quantity reconciles to transaction detail; opening + receipts - gross sales units + resalable returns = ending stock")
    check("stock_total_rollforward", metrics["opening_stock_units"]+metrics["received_stock_units"]-metrics["gross_units_sold"]+metrics["returned_units"] == metrics["closing_stock_units"], "Aggregate stock bridge reconciles independently")
    check("one_stock_snapshot", {s["snapshot_week"] for s in stock} == {4} and len(stock) == 20, "Only week-4 closing stock is summarized; snapshots across dates are never added")
    for section in ["weekly", "category"]:
        check(section+"_financial_totals", all(sum((d(row[key]) for row in bundle[section]), Decimal(0)) == d(metrics[key]) for key in ["gross_sales_aud","refunds_aud","net_revenue_aud","gross_cogs_aud","cost_reversal_aud","net_cogs_aud","gross_profit_aud"]), "Independent grouped financial amounts reconcile to matching source controls")
        check(section+"_unit_totals", sum(row["net_units_sold"] for row in bundle[section]) == metrics["net_units_sold"] == 492, "Grouped net unit counts reconcile to 500 sold less eight returned")
    check("descriptive_only", not metrics["forecasting_performed"] and not metrics["replenishment_recommendations_performed"] and all("action" not in s and "reorder_point" not in s for s in stock), "No forecast or replenishment recommendations included")
    return {"synthetic": True, "checks_passed": len(checks), "checks_total": len(checks), "all_passed": True, "checks": checks}


def workbook_data(bundle: dict, source_hash: str) -> dict:
    tables = {}
    for key, title in [("weekly","Weekly"),("category","Categories"),("stock","Closing stock"),("sales","Sales"),("returns","Returns"),("inventory","Inventory source")]:
        records = bundle[key]
        headers = list(records[0])
        rows = []
        for record in records:
            rows.append([float(record[column]) if column.endswith("_aud") else record[column] for column in headers])
        tables[title] = {"headers": headers, "rows": rows}
    return {"synthetic": True, "currency":"AUD", "source_sha256":source_hash, "metrics":bundle["metrics"], "tables":tables,
            "definitions": {
                "net_revenue":"Gross sales less refunds recorded during the four observed weeks.",
                "gross_profit":"Net revenue less net COGS; excludes GST and operating expenses. This is not net profit.",
                "closing_stock":"One closing snapshot at end of synthetic week 4. Opening + receipts - gross sold units + resalable returned units.",
                "periods":"Weeks 1-4 are source period labels; no real calendar dates were supplied.",
            }}


def write_data(out: Path, bundle: dict, source_hash: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for key, filename in [("sales","sales.csv"),("returns","returns.csv"),("inventory","inventory_source.csv"),("weekly","weekly_summary.csv"),("category","category_summary.csv"),("stock","stock_summary.csv")]:
        csv_write(out / filename, bundle[key])
    json_write(out / "metrics.json", bundle["metrics"])
    json_write(out / "summary.json", {key:bundle[key] for key in ["weekly","category","stock"]})
    json_write(out / "workbook_data.json", workbook_data(bundle,source_hash))


def previews(out: Path, bundle: dict) -> None:
    from PIL import Image, ImageDraw, ImageFont
    navy, teal, orange, paper = "#152B3C", "#087F8C", "#F49D37", "#F6F8FA"
    font_path = Path("fonts/Arial.ttf")
    bold_path = Path("fonts/Arial Bold.ttf")
    def f(size, bold=False):
        path=bold_path if bold and bold_path.exists() else font_path
        return ImageFont.truetype(str(path),size) if path.exists() else ImageFont.load_default(size=size)
    m=bundle["metrics"]
    im=Image.new("RGB",(1600,1150),paper); draw=ImageDraw.Draw(im)
    draw.rectangle((0,0,1600,185),fill=navy)
    draw.text((64,34),"02  UNDERSTAND PERFORMANCE",font=f(23,True),fill="#86D6DB")
    draw.text((64,78),"Retail sales and inventory",font=f(50,True),fill="white")
    draw.text((64,146),"SYNTHETIC DEMO  |  Four historical weeks  |  AUD, excludes GST and operating expenses",font=f(23),fill="white")
    cards=[("$"+format(d(m["net_revenue_aud"]),",.2f"),"Net revenue"),("$"+format(d(m["gross_profit_aud"]),",.2f"),"Gross profit after returns"),(str(m["net_units_sold"]),"Net units sold"),(str(m["closing_stock_units"]),"Closing stock units")]
    for i,(value,label) in enumerate(cards):
        x=64+380*i
        draw.rounded_rectangle((x,220,x+350,375),radius=16,fill="white")
        draw.text((x+25,244),value,font=f(49,True),fill=teal)
        draw.text((x+25,326),label,font=f(23),fill=navy)
    draw.rounded_rectangle((64,415,850,835),radius=16,fill="white")
    draw.text((92,440),"Net revenue by week",font=f(31,True),fill=navy)
    draw.text((92,486),"Refunds are recorded in the later return week.",font=f(22),fill=navy)
    chart_left, chart_top, chart_bottom = 120,555,755
    peak=max(d(w["net_revenue_aud"]) for w in bundle["weekly"])
    scale=Decimal(200)/peak
    for i,row in enumerate(bundle["weekly"]):
        x=chart_left+i*175; height=float(d(row["net_revenue_aud"])*scale)
        draw.rounded_rectangle((x,chart_bottom-height,x+105,chart_bottom),radius=6,fill=teal)
        draw.text((x-8,chart_bottom-height-34),"$"+format(d(row["net_revenue_aud"]),",.0f"),font=f(22,True),fill=navy)
        draw.text((x+5,775),"Week "+str(row["week"]),font=f(23),fill=navy)
    draw.line((105,756,810,756),fill="#CDD9DF",width=2)
    draw.rounded_rectangle((885,415,1536,835),radius=16,fill="white")
    draw.text((915,440),"Net revenue by category",font=f(30,True),fill=navy)
    draw.text((915,486),"Gross margin: "+format(m["gross_margin_fraction"],".1%"),font=f(24),fill=teal)
    max_cat=max(d(c["net_revenue_aud"]) for c in bundle["category"])
    for i,row in enumerate(sorted(bundle["category"],key=lambda r:d(r["net_revenue_aud"]),reverse=True)):
        y=550+i*65
        draw.text((915,y),row["category"],font=f(23),fill=navy)
        bar=float(d(row["net_revenue_aud"])/max_cat)*230
        draw.rounded_rectangle((1070,y,1070+bar,y+27),radius=4,fill=teal)
        draw.text((1325,y-1),"$"+format(d(row["net_revenue_aud"]),",.0f"),font=f(23,True),fill=navy)
    draw.rounded_rectangle((64,875,1536,1065),radius=16,fill="white")
    draw.text((92,898),"Stock reconciliation at end of week 4",font=f(29,True),fill=navy)
    bridge=[("Opening",m["opening_stock_units"]),("+ Receipts",m["received_stock_units"]),("- Gross sold",m["gross_units_sold"]),("+ Resalable returns",m["returned_units"]),("= Closing",m["closing_stock_units"])]
    for i,(label,value) in enumerate(bridge):
        x=92+i*288
        draw.text((x,948),str(value),font=f(45,True),fill=orange if i==3 else teal)
        draw.text((x,1010),label,font=f(22),fill=navy)
    draw.text((64,1100),"20 SKU rollforwards reconciled. Closing inventory is one snapshot, not a sum of weekly balances.",font=f(22),fill=navy)
    im.save(out / "dashboard_preview.png")

    audit=Image.new("RGB",(1600,1100),paper); a=ImageDraw.Draw(audit)
    a.rectangle((0,0,1600,185),fill=navy)
    a.text((64,35),"02  TRACEABLE RETURNS",font=f(23,True),fill="#86D6DB")
    a.text((64,79),"From original sale to net result",font=f(47,True),fill="white")
    a.text((64,146),"SYNTHETIC DEMO  |  Eight linked, one-unit, resalable returns  |  Amounts in AUD",font=f(23),fill="white")
    a.rounded_rectangle((64,225,1536,425),radius=16,fill="white")
    a.text((92,250),"Gross sales",font=f(25),fill=navy);a.text((92,302),"$"+format(d(m["gross_sales_aud"]),",.2f"),font=f(45,True),fill=navy)
    a.text((470,250),"- Refunds",font=f(25),fill=navy);a.text((470,302),"$"+format(d(m["refunds_aud"]),",.2f"),font=f(45,True),fill=orange)
    a.text((920,250),"= Net revenue",font=f(25),fill=navy);a.text((920,302),"$"+format(d(m["net_revenue_aud"]),",.2f"),font=f(45,True),fill=teal)
    a.text((64,468),"Actual return ledger",font=f(31,True),fill=navy)
    a.rounded_rectangle((64,525,1536,925),radius=14,fill="white")
    a.rectangle((64,525,1536,575),fill=teal)
    xs=[84,260,470,650,890,1120,1320]
    heads=["Return ID","Source sale","Sale week","Return week","Units","Refund","Cost reversal"]
    for x,h in zip(xs,heads):a.text((x,538),h,font=f(22,True),fill="white")
    for i,row in enumerate(bundle["returns"]):
        y=594+i*39
        values=[row["return_id"],row["sale_id"],str(row["source_week"]),str(row["return_week"]),str(row["quantity_returned"]),row["refund_aud"],row["cost_reversal_aud"]]
        for x,v in zip(xs,values):a.text((x,y),v,font=f(22),fill=navy)
        a.line((84,y+29,1512,y+29),fill="#DFE7EB",width=1)
    a.text((64,970),"Gross COGS $"+format(d(m["gross_cogs_aud"]),",.2f")+" - source-cost reversals $"+format(d(m["cost_reversal_aud"]),",.2f")+" = net COGS $"+format(d(m["net_cogs_aud"]),",.2f"),font=f(24),fill=navy)
    a.text((64,1023),"Assumption: every returned unit is resalable. No GST, operating expenses, forecasts or purchasing actions.",font=f(23),fill=navy)
    audit.save(out / "reconciliation_preview.png")


def readme(out: Path, bundle: dict, report: dict, source_hash: str) -> None:
    m=bundle["metrics"]
    content=f"""02. RETAIL SALES AND INVENTORY - SYNTHETIC DEMONSTRATION
PRIMARY OUTCOME: Understand descriptive historical performance.

Problem
A fictional retailer needs a compact view of historical net sales, gross profit
and closing stock, with returns traceable to their original transactions.

Method
Reuse the existing 200-sale, 20-SKU, four-week synthetic dataset unchanged.
Assign stable sale IDs with original row provenance. Add eight one-unit synthetic
returns linked to eight distinct original sales with quantity >=2. Each return
occurs in a later observed week and reverses the exact original unit selling
price and unit COGS. All returned units are assumed resalable.
Use Python Decimal cents for monetary calculations, then produce editable CSV
detail, grouped summaries and a Pillow dashboard preview. Root integration may
add Excel presentation; this project does not claim to be Power BI.

Actual measured result (AUD)
Gross sales {m['gross_sales_aud']} - refunds {m['refunds_aud']} = net revenue {m['net_revenue_aud']}.
Gross COGS {m['gross_cogs_aud']} - cost reversals {m['cost_reversal_aud']} = net COGS {m['net_cogs_aud']}.
Net revenue - net COGS = gross profit {m['gross_profit_aud']}; gross margin {m['gross_margin_fraction']:.1%}.
500 gross sold units - eight returned units = 492 net units sold.
Stock: {m['opening_stock_units']} opening + {m['received_stock_units']} receipts - 500 sold + 8 resalable returns = {m['closing_stock_units']} closing units.
All 20 SKU rollforwards reconcile. {report['checks_passed']}/{report['checks_total']} executable checks pass.
These are measured results on synthetic data, not real client outcomes or savings.

Definitions and exclusions
Weeks 1-4 are source labels; no real calendar dates were supplied. Weekly refunds
belong to their return week, while category totals follow the linked sale SKU.
Gross profit is after returns but before operating expenses; it is not net profit.
All amounts are AUD and exclude GST. No damaged/write-off returns, freight,
discount changes, tax, labour or overhead are modelled. The original source's
reorder-point/action fields are retained only in its untouched JSON, not used
in this descriptive dashboard. No forecasts or replenishment recommendations.
Only one end-of-week-4 inventory snapshot is totalled. Stock balances across
dates are never summed; receipt dates within the period are not available.

Files
original_sales_stock_demo.json   Preserved existing source, byte-for-byte
sales.csv                       200 sales with source-row provenance
returns.csv                     Eight exact-source refund/cost reversals
inventory_source.csv            Original four-week stock control snapshot
weekly_summary.csv              Four historical weekly performance rows
category_summary.csv            Four historical category performance rows
stock_summary.csv               20 final SKU stock rollforwards
metrics.json / summary.json      Actual totals and grouped results
workbook_data.json              Named headers/rows tables for root's Excel build
verification.json              Detailed executable check results
dashboard_preview.png           Historical descriptive dashboard
reconciliation_preview.png      Real generated return ledger and financial bridge
reproduce.py                    Deterministic Python reproduction and tests

Reproduce
  python3 reproduce.py
Python 3.10+ and Pillow are required; calculations use only the standard library.
No internet, credentials, cloud service or client data is used. The script writes
only demo outputs. It checks independent totals, return links, all SKU balances,
delivered CSV reconciliation, preserved source bytes and deterministic reruns.
Source SHA-256: {source_hash}

Portfolio title
Historical retail sales and stock dashboard with traceable returns

Portfolio description (ready for human review; not published)
I reused a synthetic four-week retail dataset to build a descriptive sales and
stock dashboard. The demo retains 200 sales, adds eight traceable returns and
reconciles net revenue, gross profit and 20 SKU closing balances. Editable CSVs,
source data and a reproducible Python script accompany the visuals. Every total
is generated from the included synthetic records; the demo makes no forecasting,
Power BI, production-deployment or real-client performance claim.
"""
    (out / "README.txt").write_text(content,encoding="utf-8")


def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir",type=Path,default=BASE)
    args=parser.parse_args()
    source_bytes=SOURCE.read_bytes(); source_hash=hashlib.sha256(source_bytes).hexdigest()
    raw=json.loads(source_bytes); bundle=compute(raw); report=verify(raw,bundle)
    names=["sales.csv","returns.csv","inventory_source.csv","weekly_summary.csv","category_summary.csv","stock_summary.csv","metrics.json","summary.json","workbook_data.json"]
    with tempfile.TemporaryDirectory(prefix=".dashboard-test-",dir=BASE) as temporary:
        a,b=Path(temporary)/"first",Path(temporary)/"second"
        write_data(a,bundle,source_hash);write_data(b,compute(raw),source_hash)
        deterministic=all((a/name).read_bytes()==(b/name).read_bytes() for name in names)
        assert deterministic
        report["checks"].append({"check":"deterministic_rerun","passed":True,"detail":"Two independent rebuilds produce identical bytes for all nine data/summary/workbook-input files"})
        exported={}
        for filename in ["sales.csv","returns.csv","weekly_summary.csv","category_summary.csv","stock_summary.csv"]:
            with (a/filename).open(encoding="utf-8",newline="") as stream:exported[filename]=list(csv.DictReader(stream))
        assert len(exported["sales.csv"])==200 and len(exported["returns.csv"])==8 and len(exported["stock_summary.csv"])==20
        assert sum((d(r["net_revenue_aud"]) for r in exported["weekly_summary.csv"]),Decimal(0))==d(bundle["metrics"]["net_revenue_aud"])
        assert sum(int(r["closing_units"]) for r in exported["stock_summary.csv"])==bundle["metrics"]["closing_stock_units"]
        report["checks"].append({"check":"delivered_csv_reconciliation","passed":True,"detail":"Delivered CSVs retain 200 sales, eight returns and 20 stock rows; weekly revenue and final stock reconcile"})
    assert SOURCE.read_bytes()==source_bytes
    report["checks"].append({"check":"preserved_original_bytes","passed":True,"detail":"Original synthetic source SHA-256 unchanged before and after computation"})
    report["checks_passed"]=report["checks_total"]=len(report["checks"])
    write_data(args.output_dir,bundle,source_hash)
    json_write(args.output_dir/"verification.json",report)
    previews(args.output_dir,bundle)
    readme(args.output_dir,bundle,report,source_hash)
    print(json.dumps({"metrics":bundle["metrics"],"checks_passed":report["checks_passed"],"checks_total":report["checks_total"],"source_sha256":source_hash},indent=2))


if __name__=="__main__":
    main()
