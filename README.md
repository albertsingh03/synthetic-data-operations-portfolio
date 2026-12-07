# Synthetic Data and Operations Portfolio

Five small, reproducible projects that show how I turn messy operational data into decisions. Every input is generated. There are no client engagements, real invoices or personal records anywhere in this repository.

## The business problems

Operations and finance teams lose time on the same five things: dirty product data, unreconciled sales and stock, guesswork forecasts, invoices keyed in by hand, and requests that get lost between people. Each project takes one of these, states the problem, makes the rules explicit and measures the result.

| # | Problem | Approach | Result (on synthetic data) |
|---|---------|----------|----------------------------|
| 01 | Product catalogue full of inconsistent records | Schema rules, unit and price normalisation, exact-duplicate removal, a change log for every edit | 1,000 source rows become 963 import-ready records, 25 held for human review, 12 confirmed duplicates removed |
| 02 | Sales, returns and stock that do not agree | Reconcile each return to its sale and recompute closing stock from source rows | AUD 9,664 net revenue and 438 closing units tie back to 200 sales and 8 returns |
| 03 | Staffing the service desk without a forecast | Chronological validation with held-out weeks; compare a regression to a simple baseline | The simple last-value baseline beat the regression on the holdout, so it was kept: 1,288 tickets forecast for the next four weeks |
| 04 | Invoices re-typed from PDFs | Layout-aware extraction into headers and line items, with validation rules | 30 fictional PDFs give 30 headers and 90 line items; 26 validate, 4 go to review |
| 05 | Work requests lost or duplicated in handoff | Rule-based routing by value band, atomic checkpoints, exceptions instead of guesses | 50 requests give 45 tasks, 5 exceptions and 50 events; an interrupted run resumes with no duplicates |

Two choices recur across the work: keep a person in the loop for anything uncertain (review queues, exceptions), and report honestly when the simpler method wins.

## What is in the repository

```
deliverables/     Summary PDF and five editable Excel workbooks
projects/         One folder per project: inputs, scripts, outputs, checks
showcase_app/     Local web viewer for the outputs, plus a live routing sandbox
previews/         Images used in the summary
reproduce_all.py  Rebuilds all five projects and runs their checks
```

Start with `deliverables/Synthetic_Data_Operations_Showcase.pdf`, then open any `projects/*/README.txt` for details.

## Run it

The local app uses only the Python standard library (Python 3.12+).

```
python3 showcase_app/app.py --port 8765      # open http://127.0.0.1:8765/
python3 -m unittest discover -s showcase_app/tests -v
```

To regenerate the five pipelines, install the pinned packages and run `python3 reproduce_all.py`. Versions are in `requirements.txt`. No account, credential or paid service is needed.

## Limits

- All data is synthetic. Results show method, not performance on real data.
- The workbooks are review outputs, not live pipelines. The Python scripts reproduce the transformations.
- The app runs locally only and is not hosted.
- The routing demo performs no real actions.
