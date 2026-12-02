02. RETAIL SALES AND INVENTORY - SYNTHETIC DEMONSTRATION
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
Gross sales 9825.00 - refunds 161.00 = net revenue 9664.00.
Gross COGS 5895.00 - cost reversals 96.60 = net COGS 5798.40.
Net revenue - net COGS = gross profit 3865.60; gross margin 40.0%.
500 gross sold units - eight returned units = 492 net units sold.
Stock: 790 opening + 140 receipts - 500 sold + 8 resalable returns = 438 closing units.
All 20 SKU rollforwards reconcile. 46/46 executable checks pass.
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
Source SHA-256: adbd9ce356c8a0dfcb291763bb9b605eb7aa563a28cbd5a6558478f724e5e25a

Portfolio title
Historical retail sales and stock dashboard with traceable returns

Portfolio description (ready for human review; not published)
I reused a synthetic four-week retail dataset to build a descriptive sales and
stock dashboard. The demo retains 200 sales, adds eight traceable returns and
reconciles net revenue, gross profit and 20 SKU closing balances. Editable CSVs,
source data and a reproducible Python script accompany the visuals. Every total
is generated from the included synthetic records; the demo makes no forecasting,
Power BI, production-deployment or real-client performance claim.
