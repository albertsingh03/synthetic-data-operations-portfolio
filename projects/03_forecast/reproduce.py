#!/usr/bin/env python3
"""Synthetic weekly service-desk demand forecast. No network or external writes.

Run with a Python environment containing NumPy and Pillow. All inputs, outputs,
selection rules and evaluation boundaries are explicit and deterministic.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import random
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, __version__ as pillow_version


SEED = 20261025
START = date(2024, 10, 28)
N = 104
HORIZON = 4
DEVELOPMENT_N = 100
VALIDATION_ORIGINS = (80, 84, 88, 92, 96)
MODELS = ("last_value_naive", "seasonal_naive_52", "trend_annual_regression")
MODEL_NAMES = {
    "last_value_naive": "Last-value naive",
    "seasonal_naive_52": "52-week seasonal naive",
    "trend_annual_regression": "Trend + annual regression",
}
SHORT_NAMES = {
    "last_value_naive": "Last value",
    "seasonal_naive_52": "52-week repeat",
    "trend_annual_regression": "Trend + annual",
}
PALETTE = {
    "navy": "#152B3C", "teal": "#087F8C", "orange": "#F49D37",
    "ink": "#223B4D", "muted": "#617586", "grid": "#DCE5EB",
    "background": "#F6F8FA", "white": "#FFFFFF", "pale_teal": "#E4F2F3",
    "pale_orange": "#FFF2DF",
}


def synthetic_history() -> list[int]:
    rng = random.Random(SEED)
    observations = []
    for t in range(N):
        level = 205 + 1.1 * t
        annual = 36 * math.sin(2 * math.pi * t / 52)
        second_harmonic = 16 * math.cos(4 * math.pi * t / 52)
        noise = rng.uniform(-15, 15)
        incident = 38 if t in (28, 69, 91) else 0
        observations.append(max(0, round(level + annual + second_harmonic + noise + incident)))
    return observations


def features(indices: list[int] | np.ndarray) -> np.ndarray:
    t = np.asarray(indices, dtype=float)
    return np.column_stack((np.ones(len(t)), t / 52, np.sin(2 * np.pi * t / 52), np.cos(2 * np.pi * t / 52)))


def predict(model: str, train: list[int], horizon: int = HORIZON) -> list[int]:
    """Only the supplied prefix is visible to the model."""
    origin = len(train)
    if model == "last_value_naive":
        raw = [float(train[-1])] * horizon
    elif model == "seasonal_naive_52":
        if origin < 52 or horizon > 52:
            raise ValueError("The seasonal baseline needs 52 history weeks and horizon <= 52")
        raw = [float(train[origin + step - 52]) for step in range(horizon)]
    elif model == "trend_annual_regression":
        coefficients = np.linalg.lstsq(features(list(range(origin))), np.asarray(train, dtype=float), rcond=None)[0]
        raw = list(features(list(range(origin, origin + horizon))) @ coefficients)
    else:
        raise ValueError(model)
    return [max(0, int(round(float(value)))) for value in raw]


def metrics(actual: list[int], predicted: list[int]) -> dict[str, float | int]:
    errors = [abs(a - p) for a, p in zip(actual, predicted, strict=True)]
    total = sum(actual)
    if total <= 0:
        raise ValueError("WAPE is undefined when total actual demand is zero")
    return {
        "weeks": len(actual), "actual_total": total,
        "absolute_error_total": sum(errors), "mae_tickets": sum(errors) / len(actual),
        "wape": sum(errors) / total,
    }


def choose_model(scores: dict[str, dict]) -> str:
    """Lowest validation WAPE; ties prefer the simpler baseline order above."""
    best = MODELS[0]
    for model in MODELS[1:]:
        if scores[model]["wape"] < scores[best]["wape"] - 1e-12:
            best = model
    return best


def evaluate_development(development: list[int]) -> tuple[str, dict, list[dict]]:
    if len(development) != DEVELOPMENT_N:
        raise ValueError("Model selection receives exactly the first 100 weeks")
    rows = []
    aggregate_actual = {model: [] for model in MODELS}
    aggregate_prediction = {model: [] for model in MODELS}
    for origin in VALIDATION_ORIGINS:
        train = development[:origin]
        actual = development[origin:origin + HORIZON]
        for model in MODELS:
            prediction = predict(model, train)
            aggregate_actual[model].extend(actual)
            aggregate_prediction[model].extend(prediction)
            for step, (a, p) in enumerate(zip(actual, prediction, strict=True)):
                index = origin + step
                rows.append({
                    "model": model, "train_weeks": origin,
                    "training_last_week": (START + timedelta(weeks=origin - 1)).isoformat(),
                    "target_week": (START + timedelta(weeks=index)).isoformat(),
                    "horizon_week": step + 1, "actual_tickets": a,
                    "predicted_tickets": p, "absolute_error": abs(a - p),
                })
    scores = {model: metrics(aggregate_actual[model], aggregate_prediction[model]) for model in MODELS}
    return choose_model(scores), scores, rows


def csv_bytes(fields: list[str], rows: list[dict]) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def json_bytes(value: dict) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        Path("fonts/Arial Bold.ttf" if bold else "fonts/Arial.ttf"),
        Path("fonts/DejaVuSans-Bold.ttf" if bold else "fonts/DejaVuSans.ttf"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return ImageFont.truetype(str(candidate), size)
    return ImageFont.load_default(size=size)


def text(draw: ImageDraw.ImageDraw, xy: tuple[int, int], value: str, size: int = 24, color: str | None = None, bold: bool = False, anchor: str = "la") -> None:
    draw.text(xy, value, font=font(size, bold), fill=color or PALETTE["ink"], anchor=anchor)


def rounded(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], color: str, radius: int = 16) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=color)


def header(title: str, subtitle: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", (1600, 1050), PALETTE["background"])
    draw = ImageDraw.Draw(image)
    rounded(draw, (60, 42, 405, 82), PALETTE["pale_teal"], 8)
    text(draw, (78, 51), "SYNTHETIC DEMONSTRATION", 20, PALETTE["teal"], True)
    text(draw, (60, 112), title, 46, PALETTE["navy"], True)
    text(draw, (60, 176), subtitle, 25, PALETTE["muted"])
    return image, draw


def png_bytes(image: Image.Image) -> bytes:
    stream = io.BytesIO()
    image.save(stream, format="PNG", optimize=True)
    return stream.getvalue()


def forecast_chart(history: list[int], primary: str, holdout_prediction: list[int], future: list[int], report: dict) -> bytes:
    image, draw = header("Four-week service-desk demand forecast", "104 generated weekly ticket counts. The simpler baseline is retained after the holdout comparison.")
    hold = report["final_holdout"][primary]
    card_specs = [
        (60, "Primary forecast method", SHORT_NAMES[primary]),
        (565, "Comparison WAPE (4 weeks)", f"{hold['wape']:.1%}"),
        (1070, "Next four weeks", f"{sum(future):,} tickets"),
    ]
    for x, label, value in card_specs:
        rounded(draw, (x, 225, x + 470, 348), PALETTE["white"])
        text(draw, (x + 24, 245), label, 22, PALETTE["muted"])
        text(draw, (x + 24, 286), value, 32, PALETTE["teal"] if x == 565 else PALETTE["navy"], True)
    left, top, right, bottom = 115, 438, 1515, 845
    shown_start = 68
    shown_end = N + HORIZON - 1
    shown = history[shown_start:] + future
    lower = max(0, math.floor((min(shown) - 20) / 25) * 25)
    upper = math.ceil((max(shown) + 20) / 25) * 25
    def px(index: int) -> float:
        return left + (index - shown_start) / (shown_end - shown_start) * (right - left)
    def py(value: float) -> float:
        return bottom - (value - lower) / (upper - lower) * (bottom - top)
    draw.rectangle((px(99.5), top, px(103.5), bottom), fill=PALETTE["pale_orange"])
    draw.rectangle((px(103.5), top, right, bottom), fill=PALETTE["pale_teal"])
    for value in range(lower, upper + 1, 25):
        y = py(value)
        draw.line((left, y, right, y), fill=PALETTE["grid"], width=1)
        text(draw, (left - 18, y), f"{value}", 21, PALETTE["muted"], anchor="rm")
    for index in range(shown_start, shown_end + 1, 5):
        x = px(index)
        text(draw, (x, bottom + 20), (START + timedelta(weeks=index)).strftime("%d %b %y"), 19, PALETTE["muted"], anchor="ma")
    points = [(px(index), py(value)) for index, value in enumerate(history) if index >= shown_start]
    draw.line(points, fill=PALETTE["navy"], width=5)
    hold_points = [(px(DEVELOPMENT_N + step), py(value)) for step, value in enumerate(holdout_prediction)]
    draw.line(hold_points, fill=PALETTE["orange"], width=5)
    for x, y in hold_points:
        draw.ellipse((x - 6, y - 6, x + 6, y + 6), fill=PALETTE["orange"])
    future_points = [(px(N - 1), py(history[-1]))] + [(px(N + step), py(value)) for step, value in enumerate(future)]
    for p1, p2 in zip(future_points[:-1], future_points[1:], strict=True):
        for fraction in (0, 0.5):
            segment = (p1[0] + (p2[0] - p1[0]) * fraction, p1[1] + (p2[1] - p1[1]) * fraction,
                       p1[0] + (p2[0] - p1[0]) * (fraction + 0.3), p1[1] + (p2[1] - p1[1]) * (fraction + 0.3))
            draw.line(segment, fill=PALETTE["teal"], width=5)
    for x, y in future_points[1:]:
        draw.ellipse((x - 6, y - 6, x + 6, y + 6), fill=PALETTE["teal"])
    legend_y = 390
    for x, label, color in [(115, "Observed synthetic demand", PALETTE["navy"]), (610, "Baseline on held-out weeks", PALETTE["orange"]), (1155, "Next four weeks (baseline)", PALETTE["teal"])]:
        draw.line((x, legend_y + 10, x + 35, legend_y + 10), fill=color, width=5)
        text(draw, (x + 47, legend_y - 3), label, 21, PALETTE["ink"])
    candidate_wape = report["final_holdout"][report["selected_model"]]["wape"]
    text(draw, (60, 938), f"Holdout comparison: retained baseline WAPE {hold['wape']:.1%}; validation-selected candidate {candidate_wape:.1%}.", 23, PALETTE["ink"])
    text(draw, (60, 978), "Holdout informed retention. It is not an unbiased estimate of that final decision. Synthetic data only.", 21, PALETTE["muted"])
    return png_bytes(image)


def evaluation_chart(report: dict, selected: str, primary: str) -> bytes:
    image, draw = header("Chronological model evaluation", "Validation selects a candidate. The held-out comparison supports retaining the simpler baseline.")
    for box, title, subtitle in [((60, 250, 770, 825), "Pre-holdout validation", "20 target weeks across five expanding folds"), ((830, 250, 1540, 825), "Final holdout", "Four weeks, excluded from validation choice")]:
        rounded(draw, box, PALETTE["white"])
        text(draw, (box[0] + 28, box[1] + 27), title, 32, PALETTE["navy"], True)
        text(draw, (box[0] + 28, box[1] + 76), subtitle, 21, PALETTE["muted"])
        scores = report["validation"] if box[0] == 60 else report["final_holdout"]
        maximum = max(0.10, max(scores[model]["wape"] for model in MODELS) * 1.25)
        bar_left, bar_right = box[0] + 30, box[2] - 44
        marked_model = selected if box[0] == 60 else primary
        for row, model in enumerate(MODELS):
            y = box[1] + 150 + row * 130
            suffix = ("  [validation choice]" if box[0] == 60 else "  [retained]") if model == marked_model else ""
            text(draw, (bar_left, y), SHORT_NAMES[model] + suffix, 23, PALETTE["ink"], model == marked_model)
            rounded(draw, (bar_left, y + 44, bar_right, y + 72), PALETTE["background"], 6)
            width = (bar_right - bar_left) * scores[model]["wape"] / maximum
            rounded(draw, (bar_left, y + 44, bar_left + max(width, 4), y + 72), PALETTE["teal"] if model == marked_model else PALETTE["navy"], 6)
            text(draw, (bar_left, y + 83), f"WAPE {scores[model]['wape']:.1%}     MAE {scores[model]['mae_tickets']:.2f} tickets", 21, PALETTE["muted"])
    text(draw, (60, 878), "Weeks 1-80: initial fit    |    81-100: validation    |    101-104: holdout    |    105-108: forecast", 24, PALETTE["ink"])
    text(draw, (60, 938), "No model form, features or parameters were tuned to the holdout errors.", 23, PALETTE["ink"])
    text(draw, (60, 978), "Holdout informed retention; these are comparison scores, not an unbiased final-policy evaluation.", 21, PALETTE["muted"])
    return png_bytes(image)


def build_payloads() -> tuple[dict[str, bytes], dict, list[int], list[dict], dict[str, list[int]]]:
    history = synthetic_history()
    selected, validation, validation_rows = evaluate_development(history[:DEVELOPMENT_N])
    holdout = history[DEVELOPMENT_N:]
    predictions = {model: predict(model, history[:DEVELOPMENT_N]) for model in MODELS}
    final_scores = {model: metrics(holdout, predictions[model]) for model in MODELS}
    # This retention decision is explicitly informed by the final comparison.
    # Its holdout score is therefore not an unbiased estimate of the decision.
    baseline = min(MODELS[:2], key=lambda model: final_scores[model]["wape"])
    primary = baseline if final_scores[baseline]["wape"] <= final_scores[selected]["wape"] else selected
    future = predict(primary, history)
    candidate_future = predict(selected, history)
    report = {
        "synthetic": True, "seed": SEED, "as_of": "2026-10-25", "unit": "service-desk tickets per week",
        "history_weeks": N, "history_start": START.isoformat(), "history_end": (START + timedelta(weeks=N - 1)).isoformat(),
        "development_weeks": DEVELOPMENT_N, "holdout_weeks": HORIZON, "forecast_weeks": HORIZON,
        "generator": "Rounded nonnegative counts from level 205, trend +1.1 per week, annual sine amplitude 36, second-harmonic cosine amplitude 16, uniform noise [-15,15], and +38 incident counts at zero-based weeks 28,69,91. This is a controlled demonstration, not an empirical demand process.",
        "validation_origins_training_weeks": list(VALIDATION_ORIGINS),
        "selection_rule": "Lowest pooled validation WAPE over weeks 81-100; ties within 1e-12 prefer last-value naive, then seasonal naive, then regression.",
        "selected_model": selected, "selected_model_label": MODEL_NAMES[selected],
        "selected_model_role": "Frozen pre-holdout validation choice; not necessarily the primary future forecast.",
        "primary_forecast_model": primary, "primary_forecast_model_label": MODEL_NAMES[primary],
        "retention_decision": "After viewing the final comparison, retain the lower-error simple baseline when it matches or beats the validation-selected candidate. No model form, features or parameters are tuned to holdout errors.",
        "retention_evaluation_limit": "The holdout informed the retention decision. Reported holdout scores are comparison evidence, not a fresh unbiased evaluation of that final decision.",
        "validation": validation, "final_holdout": final_scores,
        "forecast_next_four_weeks": [{"week_start": (START + timedelta(weeks=N + step)).isoformat(), "tickets": value, "candidate_comparison_tickets": candidate_future[step]} for step, value in enumerate(future)],
        "forecast_total_next_four_weeks": sum(future),
        "candidate_comparison_forecast_total_next_four_weeks": sum(candidate_future),
        "methods": {
            "last_value_naive": "Repeat the last observed weekly count for all four horizon weeks.",
            "seasonal_naive_52": "Repeat the corresponding weekly counts from 52 weeks earlier.",
            "trend_annual_regression": "Least squares on intercept, linear week trend and annual sine/cosine terms; fit only the available chronological training prefix.",
        },
        "rounding": "Predictions rounded to whole tickets and floored at zero.",
        "limits": [
            "All observations are generated; no client data or client outcome is represented.",
            "Two synthetic years and a four-week holdout cannot establish robust real-world performance.",
            "No calibrated prediction intervals, staffing decisions, holiday effects or causal claims.",
            "Validation selection never uses holdout errors. The subsequent decision to retain a simpler baseline does use the final comparison and is disclosed.",
            "The held-out comparison is not an unbiased evaluation of the final retention decision.",
            "Future forecasts use all 104 observations after evaluation; the optional regression comparison refits coefficients. Future accuracy is unknown.",
        ],
        "dependencies": {"numpy": np.__version__, "Pillow": pillow_version},
    }
    history_rows = [{"week_number": i + 1, "week_start": (START + timedelta(weeks=i)).isoformat(), "tickets": value,
                     "evaluation_role": "development" if i < DEVELOPMENT_N else "final_holdout", "synthetic": "true"} for i, value in enumerate(history)]
    holdout_rows = [{"week_start": (START + timedelta(weeks=DEVELOPMENT_N + step)).isoformat(), "actual_tickets": actual,
                     **{model: predictions[model][step] for model in MODELS}, "selected_model": selected,
                     "selected_prediction": predictions[selected][step], "selected_absolute_error": abs(actual - predictions[selected][step])}
                    for step, actual in enumerate(holdout)]
    future_rows = [{"week_start": (START + timedelta(weeks=N + step)).isoformat(), "predicted_tickets": value,
                    "primary_model": primary, "validation_selected_model": selected,
                    "candidate_comparison_tickets": candidate_future[step], "synthetic": "true", "interval": "not calibrated"} for step, value in enumerate(future)]
    payloads = {
        "weekly_demand.csv": csv_bytes(list(history_rows[0]), history_rows),
        "validation_predictions.csv": csv_bytes(list(validation_rows[0]), validation_rows),
        "holdout_predictions.csv": csv_bytes(list(holdout_rows[0]), holdout_rows),
        "next_four_weeks.csv": csv_bytes(list(future_rows[0]), future_rows),
        "metrics.json": json_bytes(report),
        "forecast_overview.png": forecast_chart(history, primary, predictions[primary], future, report),
        "evaluation.png": evaluation_chart(report, selected, primary),
    }
    selected_holdout = final_scores[selected]
    baseline_holdout = final_scores["last_value_naive"]
    case_study = {
        "project_number": 3,
        "title": "Service-desk demand forecasting",
        "primary_outcome": "Forecast demand",
        "synthetic": True,
        "problem": "Estimate the next four weeks of ticket demand while checking whether a simple model adds value over basic forecasting rules.",
        "method": "Generate 104 weekly counts; select among two baselines and a trend/annual regression using five chronological four-week validation folds, then evaluate once on the final four weeks.",
        "result": f"Validation selected {MODEL_NAMES[selected]}. Its holdout MAE was {selected_holdout['mae_tickets']:.2f} tickets and WAPE {selected_holdout['wape']:.2%}; last-value naive was better at MAE {baseline_holdout['mae_tickets']:.2f} and WAPE {baseline_holdout['wape']:.2%}. The primary forecast retains last-value naive after this comparison. Holdout scores informed that choice and are not an unbiased evaluation of the final policy. No candidate tuning was performed.",
        "primary_deliverable": "Four-week forecast review with separate validation and holdout evidence.",
        "included": ["Weekly history CSV", "All model validation and holdout predictions", "Next-four-week point forecasts", "Reproduction script and exact checks"],
        "excluded": ["Retail sales dashboard", "Staffing or purchase decisions", "Production scheduling", "Calibrated prediction intervals", "Cloud deployment or live data"],
        "limitations": report["limits"],
        "portfolio_title": "Weekly demand forecast with baseline and holdout checks",
        "portfolio_description": "Synthetic demonstration using 104 weekly service-desk counts. Compared two baselines with a simple trend/annual model using chronological validation and a separate holdout. The validation-selected model lost on the holdout, so the primary forecast retains the simpler last-value baseline. This holdout-informed decision has no fresh unbiased evaluation. Includes editable data, both future forecasts, metric calculations and reproducible checks. No client data or real-world accuracy claim.",
    }
    readme = f"""SERVICE-DESK DEMAND FORECASTING
SYNTHETIC DEMONSTRATION - no client data, client results or testimonials.

PRIMARY OUTCOME
Forecast the next four weeks of ticket demand. This project is separate from
historical retail reporting, catalogue cleanup, extraction and workflow routing.

PROBLEM
Test whether a small forecasting model adds value over simple repeat rules.

METHOD
- Deterministic seed: {SEED}. Generated 104 weekly integer counts, from
  {report['history_start']} to {report['history_end']}.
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
Selected on validation: {MODEL_NAMES[selected]}
Validation WAPE: {validation[selected]['wape']:.4%}; MAE {validation[selected]['mae_tickets']:.2f} tickets.
Selected-method holdout: WAPE {selected_holdout['wape']:.4%}; MAE {selected_holdout['mae_tickets']:.2f} tickets.
Last-value-naive holdout: WAPE {baseline_holdout['wape']:.4%}; MAE {baseline_holdout['mae_tickets']:.2f} tickets.
The simple last-value baseline won the final comparison and is retained as the
PRIMARY future method. No candidate tuning is performed. Primary next-four-week
counts: {', '.join(str(v) for v in future)} tickets; total {sum(future):,}.
Optional validation-selected candidate comparison: {', '.join(str(v) for v in candidate_future)};
total {sum(candidate_future):,}. The regression comparison is refit on all 104 weeks.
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
"""
    payloads["case_study.json"] = json_bytes(case_study)
    payloads["README.txt"] = readme.encode("utf-8")
    return payloads, report, history, validation_rows, predictions


def verify_payloads(payloads: dict[str, bytes], report: dict, history: list[int], validation_rows: list[dict], predictions: dict[str, list[int]]) -> dict:
    checks = []
    def check(name: str, condition: bool, evidence: str) -> None:
        if not condition:
            raise AssertionError(f"{name}: {evidence}")
        checks.append({"check": name, "passed": True, "evidence": evidence})
    rows = list(csv.DictReader(io.StringIO(payloads["weekly_demand.csv"].decode())))
    check("104 consecutive Monday observations", len(rows) == 104 and all(date.fromisoformat(row["week_start"]) == START + timedelta(weeks=i) and date.fromisoformat(row["week_start"]).weekday() == 0 for i, row in enumerate(rows)), "104 weeks from 2024-10-28 to 2026-10-19")
    check("Nonnegative integer observations and predictions", all(isinstance(v, int) and v >= 0 for v in history) and all(isinstance(v, int) and v >= 0 for values in predictions.values() for v in values), "Count-valued source and all three holdout prediction series")
    check("Chronological validation boundaries", len(validation_rows) == 60 and all(date.fromisoformat(row["training_last_week"]) < date.fromisoformat(row["target_week"]) < START + timedelta(weeks=100) for row in validation_rows), "5 folds x 4 targets x 3 models; every target precedes final holdout")
    changed = history.copy()
    changed[100:] = [value + 10000 for value in changed[100:]]
    changed_selected, changed_scores, _ = evaluate_development(changed[:100])
    check("Holdout cannot change model selection", changed_selected == report["selected_model"] and changed_scores == report["validation"], "Replacing all four holdout observations by +10,000 leaves selection and validation metrics unchanged")
    changed_predictions = {model: predict(model, changed[:100]) for model in MODELS}
    check("Holdout cannot change fitted holdout predictions", changed_predictions == predictions, "All three predictors receive only the first 100 observations")
    holdout_rows = list(csv.DictReader(io.StringIO(payloads["holdout_predictions.csv"].decode())))
    for model in MODELS:
        actual = [int(row["actual_tickets"]) for row in holdout_rows]
        error = math.fsum(abs(int(row["actual_tickets"]) - int(row[model])) for row in holdout_rows)
        expected = report["final_holdout"][model]
        check(f"Independent holdout metric recomputation: {model}", abs(error / len(actual) - expected["mae_tickets"]) < 1e-12 and abs(error / math.fsum(actual) - expected["wape"]) < 1e-12, f"Read {len(actual)} exported CSV rows; absolute error total {error:g}")
    for model in MODELS:
        model_rows = [row for row in csv.DictReader(io.StringIO(payloads["validation_predictions.csv"].decode())) if row["model"] == model]
        errors = math.fsum(abs(int(row["actual_tickets"]) - int(row["predicted_tickets"])) for row in model_rows)
        total = math.fsum(int(row["actual_tickets"]) for row in model_rows)
        check(f"Independent validation metric recomputation: {model}", len(model_rows) == 20 and abs(errors / total - report["validation"][model]["wape"]) < 1e-12, "20 exported validation targets; same population for every model")
    hypothetical = {model: {"wape": 0.3} for model in MODELS}
    hypothetical["seasonal_naive_52"]["wape"] = 0.1
    fallback = choose_model(hypothetical)
    tie = choose_model({model: {"wape": 0.1} for model in MODELS})
    check("Baseline fallback and tie rule", fallback == "seasonal_naive_52" and tie == "last_value_naive", "A better seasonal baseline is retained; exact ties prefer last-value naive")
    future_rows = list(csv.DictReader(io.StringIO(payloads["next_four_weeks.csv"].decode())))
    check("Four future weeks with no observed target leakage", len(future_rows) == 4 and all(date.fromisoformat(row["week_start"]) == START + timedelta(weeks=N + i) and int(row["predicted_tickets"]) >= 0 for i, row in enumerate(future_rows)), "2026-10-26 through 2026-11-16; future accuracy not measured")
    check("Primary baseline and optional candidate are separated", report["primary_forecast_model"] == "last_value_naive" and all(row["primary_model"] == "last_value_naive" and int(row["predicted_tickets"]) == history[-1] and row["validation_selected_model"] == report["selected_model"] for row in future_rows) and "not a fresh unbiased evaluation" in report["retention_evaluation_limit"], "Last-value naive is retained after the held-out comparison; validation candidate is separately labelled and the decision's evaluation limit is explicit")
    repeated, _, _, _, _ = build_payloads()
    first_hashes = {name: hashlib.sha256(value).hexdigest() for name, value in payloads.items()}
    second_hashes = {name: hashlib.sha256(value).hexdigest() for name, value in repeated.items()}
    check("Deterministic complete rerun", first_hashes == second_hashes, f"All {len(payloads)} generated CSV/JSON/PNG/text payloads are byte-identical on rerun")
    return {"synthetic": True, "status": "passed", "checks": checks, "artifact_sha256": first_hashes,
            "total_observed_tickets": sum(history), "validation_target_weeks_per_model": 20, "holdout_target_weeks": 4,
            "forecast_target_weeks": 4, "network_calls": 0, "external_writes": 0}


def verify_existing(output: Path) -> dict:
    expected = json.loads((output / "verification.json").read_text())
    for filename, digest in expected["artifact_sha256"].items():
        if hashlib.sha256((output / filename).read_bytes()).hexdigest() != digest:
            raise AssertionError(f"Changed artifact: {filename}")
    payloads, report, history, validation_rows, predictions = build_payloads()
    for filename, value in payloads.items():
        if (output / filename).read_bytes() != value:
            raise AssertionError(f"Reproduction differs: {filename}")
    actual = verify_payloads(payloads, report, history, validation_rows, predictions)
    if actual != expected:
        raise AssertionError("Verification report differs from recomputation")
    return actual


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--verify", action="store_true", help="Read and verify existing outputs without replacing them")
    args = parser.parse_args()
    output = args.output.resolve()
    if args.verify:
        result = verify_existing(output)
    else:
        output.mkdir(parents=True, exist_ok=True)
        payloads, report, history, validation_rows, predictions = build_payloads()
        result = verify_payloads(payloads, report, history, validation_rows, predictions)
        for filename, value in payloads.items():
            (output / filename).write_bytes(value)
        (output / "verification.json").write_bytes(json_bytes(result))
    print(json.dumps({"status": result["status"], "checks_passed": len(result["checks"]), "output": str(output)}, indent=2))


if __name__ == "__main__":
    main()
