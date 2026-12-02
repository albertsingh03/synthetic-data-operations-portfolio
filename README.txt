SYNTHETIC DATA AND OPERATIONS DEMOS
Five distinct outcomes; generated data only; no client engagements or testimonials.

START HERE
deliverables/Synthetic_Data_Operations_Showcase.pdf contains five concise case
studies and their measured results. Five editable XLSX workbooks are alongside it.
projects/ contains the fictional inputs, actual outputs, scripts, previews and
reproducible checks. showcase_app/ contains a working local interface and tests.

THE FIVE OUTCOMES
01 Clean structured catalogue records: 1,000 source rows; 963 schema candidates,
   25 review records and 12 confirmed exact repeats removed.
02 Understand historical retail performance: AUD9,664 net revenue and 438 closing
   stock units reconciled from 200 sales and eight source-linked returns.
03 Forecast service-desk demand: 104 synthetic weeks; chronological validation
   and four held-out weeks; the last-value baseline beat the regression candidate
   on that holdout and was retained for the 1,288-ticket next-four-week example.
04 Digitise documents: 30 fictional text PDFs across two known layouts produce
   30 headers and 90 items; 26 invoices validate and four remain in review.
05 Route structured work: 50 requests produce 45 MOCK tasks, five exceptions and
   50 events; interruption/resume and repeat runs avoid duplicate outcomes.

RUN THE LOCAL APP
Use Python 3.12 or later. The app and its tests use the standard library only.
From this extracted folder:
  python3 showcase_app/app.py --port 8765
Open http://127.0.0.1:8765/ in your browser. Stop with Ctrl+C.
Use another free --port value if needed. The server binds only to your machine.
It is not publicly hosted. Opening static/index.html directly will not run the API.

RUN TESTS
  python3 -m unittest discover -s showcase_app/tests -v
The 42 tests cover data parity, validation, isolated state, threshold boundaries,
interruption/resume, concurrent idempotency, actual-state exports and local HTTP
failure boundaries. Tests briefly bind temporary loopback sockets, then close them.

TRY ROUTING
Select Route work; create a sandbox; interrupt the standard fixture after 17;
inspect 16 MOCK tasks and one exception; resume the remaining 33; rerun unchanged
for zero new outcomes. Export the current task/exception/event CSVs. Reset the
disposable session and try the duplicate or malformed fixture: each must fail
before committing outcomes. Return to standard to recover. No real action occurs.

REPRODUCE THE FIVE DATA PIPELINES
Use the versions in requirements.txt with Python 3.12; those numerical/PDF/image
packages are separate from the standard-library-only app. From this folder:
  python3 reproduce_all.py
This regenerates synthetic project outputs and runs their 120 checks. Each
project README gives an individual command. No account, credential, paid API,
external data transmission or live client file is required. Optional plot fonts
may vary by machine; numeric inputs, rules and checks are explicit.

EDITABLE FILES AND LIMITS
Workbooks are editable review outputs, not hidden live Python pipelines. The
retail summary has formula-linked source totals; other captured transformations
and models are reproduced by the Python scripts. Workbook presentation builders
are not included. Existing XLSX files do not require the authoring runtime.
The first four app views inspect captured pipeline outputs; only the routing
view processes a runtime workflow. Sessions are disposable memory and expire
when the local process stops. The separate routing CLI demonstrates a local
checkpoint; the app does not change that checkpoint or project source files.

Catalogue candidates satisfy only the supplied demo schema, not an ERP import
contract. Retail excludes GST/operating expenses and assumes returned units are
resalable; closing stock is one end-of-week snapshot. Forecast baseline retention
used the holdout and has no fresh unbiased final-policy estimate. Extraction is
limited to two generated text layouts, not scans, handwriting or general OCR.
Routing creates no real messages, approvals, purchases or external writes.
This is not a production deployment, security or accessibility certification.
The included mobile screenshot contains only synthetic interface content; it is
a preview, not the interactive application. No new browser check is implied.

PACKAGE CONTENTS
Only synthetic project assets, source/tests, workbooks, generic case studies,
instructions and clean visuals are supplied. No real account/profile details,
private launch notes, prospect lists, bids, credentials or account metadata are
included. No service was published and no account operation is needed to inspect
these demos. A real project requires a separately agreed scope and data rights.
