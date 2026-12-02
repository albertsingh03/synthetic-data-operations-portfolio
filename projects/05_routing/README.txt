05. PURCHASE-REQUEST ROUTING - SYNTHETIC DEMONSTRATION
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
50 synthetic requests -> 45 MOCK review tasks + 5 missing-owner exceptions.
50 audit events. Second identical run: zero new tasks or events; output bytes unchanged.
Interrupted after 17 commits; retry adds 33 and matches the clean run byte-for-byte.
Request values reconcile: US$66850.00 routed + US$3800.00 exceptions = US$70650.00 source value.
This is request value only: US$0 was spent and no approvals were issued.
25/25 executable checks passed; see verification.json for each result.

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
