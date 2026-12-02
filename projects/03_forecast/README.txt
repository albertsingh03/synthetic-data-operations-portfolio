SERVICE-DESK DEMAND FORECASTING
SYNTHETIC DEMONSTRATION - no client data, client results or testimonials.

PRIMARY OUTCOME
Forecast the next four weeks of ticket demand. This project is separate from
historical retail reporting, catalogue cleanup, extraction and workflow routing.

PROBLEM
Test whether a small forecasting model adds value over simple repeat rules.

METHOD
- Deterministic seed: 20261025. Generated 104 weekly integer counts, from
  2024-10-28 to 2026-10-19.
- The controlled generator combines a rising level, annual patterns, bounded
  random noise and three incident spikes. Its structure is not evidence that
  a real service desk follows the same process; see metrics.json and the script.
- Weeks 1-100 form the development set. Five expanding-window validation
  folds train on 80, 84, 88, 92 and 96 weeks and predict the following four.
- Choose the lowest pooled validation WAPE; exact ties prefer last-value
  naive, then 52-week seasonal naive, then the regression.
- Weeks 101-104 are a final held-out comparison. Validation selection cannot
  inspect their errors. No model form, features or parameters are tuned using
  these errors. The candidate is refit on all 104 weeks only for future output.
- After this comparison, retain a simpler baseline when it matches or beats
  the validation-selected candidate. This decision uses the holdout results;
  those scores are not a fresh unbiased evaluation of the final policy.
- The regression uses an intercept, linear week trend and annual sine/cosine.
  Predictions are rounded to whole nonnegative ticket counts.

ACTUAL MEASURED RESULTS ON THIS GENERATED DATA
Selected on validation: Trend + annual regression
Validation WAPE: 4.5546%; MAE 12.40 tickets.
Selected-method holdout: WAPE 7.1815%; MAE 23.25 tickets.
Last-value-naive holdout: WAPE 4.2471%; MAE 13.75 tickets.
The simple last-value baseline won the final comparison and is retained as the
PRIMARY future method. No candidate tuning is performed. Primary next-four-week
counts: 322, 322, 322, 322 tickets; total 1,288.
Optional validation-selected candidate comparison: 319, 325, 330, 336;
total 1,310. The regression comparison is refit on all 104 weeks.
Future accuracy is unknown for both. The holdout informed the final retention
decision; its scores are comparison evidence, not unbiased final-policy accuracy.

DEFINITIONS
MAE = sum of absolute forecast errors / number of evaluated weeks.
WAPE = sum of absolute forecast errors / sum of actual tickets.
Lower is better. WAPE is not calculated when the actual total is zero.

FILES
weekly_demand.csv           Generated observations and development/holdout flag.
validation_predictions.csv Every validation target, model and training boundary.
holdout_predictions.csv    Four untouched targets and all model predictions.
next_four_weeks.csv        Primary baseline and optional candidate comparison.
metrics.json              Exact scores, selection rule, assumptions and limits.
verification.json         Meaningful domain/reproduction checks and SHA-256 hashes.
forecast_overview.png      Recent demand, baseline comparison and primary forecast.
evaluation.png             Validation and holdout comparisons, shown separately.
case_study.json             Concise case study and draft portfolio copy.
reproduce.py               Complete local generator, model, charts and checks.

REPRODUCE
Requirements: Python 3, NumPy and Pillow. No paid APIs, downloads or credentials.
Use the approved Python environment with these dependencies available.
From this folder:
  python3 reproduce.py
Read-only verification of the saved outputs:
  python3 reproduce.py --verify
The script writes only to its own folder by default. --output can choose a
different explicitly local destination. The user controls that path.

CHECKS
The script verifies the 104 Monday dates, count-valued observations/predictions,
chronological validation boundaries, holdout independence for selection and
fitted predictions, independent metric recomputation from exported CSVs for all
models, baseline fallback/tie rules, four future dates, and byte-identical reruns.

LIMITATIONS AND EXCLUSIONS
All data are generated. Two synthetic years and a four-week holdout cannot
establish client accuracy. No holiday model, calibrated prediction intervals,
causal conclusions, staffing recommendation or production deployment is included.
No future target values exist in the input or the reported evaluation.
The illustrated failure of a candidate on holdout shows why a real project
needs longer evaluation, domain context and human review before use.
