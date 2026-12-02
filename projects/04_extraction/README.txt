INVOICE EXTRACTION
SYNTHETIC PORTFOLIO DEMONSTRATION - NO REAL CLIENT OR PAYMENT DATA

Primary outcome
Turn 30 fictional, text-based PDF invoices into reviewable header and line-item
tables. Two explicitly supported layouts are included. The output is data capture
and a review queue, not payment authorisation or accounting advice.

Problem
A small operations team receives two recurring supplier invoice formats. It needs
the values in a consistent table while keeping doubtful documents out of the
validated set.

Method
The generator creates 15 invoices in each layout, with three items per invoice.
pdfplumber extracts the actual PDF text. Separate parsers recognise each layout.
Source values are preserved. Decimal arithmetic checks line values, subtotals
and total = subtotal + tax. Required supplier and valid calendar-date checks
route problems to an explicit exception queue.

Four seeded exceptions
SYN-INV-0007: missing supplier.
SYN-INV-0014: declared invoice total differs by USD5.00.
SYN-INV-0021: invalid calendar date, preserved as 2026-13-45.
SYN-INV-0028: nonnumeric tax, preserved as TBD; total check is unavailable.

Results
The current run captures 30 invoices and 90 item rows: 240/240 raw header-field
comparisons and 540/540 raw line-field comparisons match known source values.
26 invoices validate and four enter the review queue. All 90 item calculations
and all 30 subtotals reconcile. Invoice totals reconcile for 28 of 29 eligible
documents; one mismatch is flagged and one tax value makes that check unavailable.
The 26 validated invoices total USD6,526.98 = USD5,933.61 subtotal + USD593.37 tax.

Exact field-match rates include the deliberately invalid source values. Capture
accuracy and validation acceptance are different: a captured invalid value must
still be reviewed. See metrics.json for all measured values. Every extracted row
remains traceable to its PDF and known ground truth.

Files
inputs/: 30 one-page PDFs, conspicuously marked synthetic.
ground_truth.json, ground_truth_headers.csv, ground_truth_line_items.csv:
  editable known source values, with the deliberate exceptions disclosed.
outputs/extracted_headers.csv: captured headers and review status.
outputs/extracted_line_items.csv: 90 source-linked item rows.
outputs/exception_queue.csv: exact field, raw value, reason and human-review action.
outputs/reconciliation.csv: invoice-level arithmetic controls.
metrics.json, verification.json, checksums.json: measured results and evidence.
previews/layout_a.png, previews/layout_b.png: rendered examples of each layout.

Reproduce
Requires Python3, reportlab, pdfplumber and pypdfium2. All are supplied by the
Python environment with the recorded package versions. No network access is used.
environment.json records the tested versions; requirements.txt pins those three
libraries for a separately managed environment. No installation is performed here.
From this directory run:
  python3 generate_and_extract.py
Or send all generated files to a clean local directory:
  python3 generate_and_extract.py --output-dir /absolute/local/demo-output
Generation is deterministic. The script runs the checks and exits on a failed
assertion; a successful run writes verification.json with result PASS.

Limitations and exclusions
This is a deliberately small, controlled demonstration using the same two
layouts for generation and extraction. It is not an independent general-purpose
benchmark. It has no OCR, scanned-image or handwriting support. New layouts,
multi-page invoices, multiple currencies and locale-specific numbers require
additional parsing and testing. No supplier lookup, identity verification,
tax-compliance check, real invoice enrichment, payment decision or external
system import is performed. Nothing is transmitted or approved.

Prepared portfolio title
Text-based invoice PDFs to structured tables with an exception queue

Prepared portfolio description
Synthetic demonstration of extracting two supported invoice layouts into
source-linked header and line-item CSVs. The workflow preserves raw values,
reconciles arithmetic and separates four deliberately problematic invoices for
human review. Includes reproducible Python, 30 fictional PDFs, known ground
truth and exact field-comparison results. Text-based PDFs only; no OCR claims.
