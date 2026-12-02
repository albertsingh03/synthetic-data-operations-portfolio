# Synthetic data and operations portfolio

Five reproducible demonstration projects built with generated inputs: structured catalogue cleaning, retail reconciliation/dashboard, service-desk demand forecasting, fictional text-PDF invoice extraction, and mock work-request routing. These are portfolio demonstrations, not claims of client engagements, testimonials or production deployment.

Start with [the detailed package guide](README.txt) and `deliverables/Synthetic_Data_Operations_Showcase.pdf`. Source, sample inputs, outputs, exact assumptions and checks are kept together in `projects/`. Five editable XLSX review workbooks are included. The local `showcase_app/` provides four output inspection views and one interactive disposable routing sandbox.

Use Python 3.12 or later for the standard-library-only local app. Run `python3 -m unittest discover -s showcase_app/tests -v` for its tests, and `python3 showcase_app/app.py --port 8765` for a loopback-only preview. Numerical/PDF pipeline reproduction additionally requires the pinned versions in `requirements.txt`; see README.txt and each project guide. No external account, real invoice, client dataset, credentials or paid API is needed. Example routing requests and the invoice PDFs are explicitly fictional.

The code and retained outputs are archived without changes; historical reports record earlier validation. Current checkpoint verification is recorded in the external migration receipt and must be distinguished from those earlier records. No new live browser/device verification, client results or model-certification claims follow from archival.

Source restoration is a fresh clone of this private repository with the bundled synthetic sample assets. OS metadata and Python bytecode caches are omitted. This covers only the intentionally generic `public_demo` package; it does not cover the wider original portfolio’s private launch notes, proposals or account materials, which stay on the Mac.

Current archival validation: all 42 standard-library app tests passed using Python 3.14.0, including temporary loopback HTTP test boundaries. All five workbook XML packages and all 31 PDFs (37 pages) were inspected for private content; invoice inputs contain their fictional SYN-INV identifiers, with no embedded attachments or extracted credential/private-text findings. The 120 pipeline checks are historical retained evidence, not freshly rerun here; the pinned Python 3.12 numerical/PDF environment was not restored during this checkpoint.
