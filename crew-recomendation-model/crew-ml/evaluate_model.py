import json
import os
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
REPORT_DIR = PROJECT_DIR / "reports"
REPORT_DIR.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("MPLCONFIGDIR", str(REPORT_DIR / ".matplotlib"))

import joblib
import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import GroupShuffleSplit


DATA_PATH = PROJECT_DIR / "data" / "crew_assignments.csv"
MODEL_PATH = PROJECT_DIR / "models" / "crew_recommender.pkl"
THRESHOLD = 0.5

CATEGORICAL = [
    "qualification",
    "crew_type",
    "flight_type",
    "required_qualification",
]
NUMERIC = [
    "experience_years",
    "flight_hours",
    "duty_hours",
    "rest_hours",
    "availability",
]
FEATURES = CATEGORICAL + NUMERIC


def main() -> None:
    if not DATA_PATH.is_file():
        raise FileNotFoundError(f"Evaluation dataset not found: {DATA_PATH}")
    if not MODEL_PATH.is_file():
        raise FileNotFoundError(f"Trained model not found: {MODEL_PATH}")

    data = pd.read_csv(DATA_PATH)
    required = set(FEATURES + ["eligible", "assigned", "flight_id", "slots"])
    missing = required - set(data.columns)
    if missing:
        raise ValueError(f"Dataset is missing required columns: {sorted(missing)}")

    eligible = data[data["eligible"] == 1].reset_index(drop=True)
    if eligible.empty or eligible["assigned"].nunique() < 2:
        raise ValueError("Eligible evaluation data must contain both assigned and unassigned rows.")

    splitter = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
    _, test_indices = next(splitter.split(eligible, groups=eligible["flight_id"]))
    test = eligible.iloc[test_indices]
    if test["assigned"].nunique() < 2:
        raise ValueError("The held-out flight split must contain both target classes.")

    model = joblib.load(MODEL_PATH)
   
    if hasattr(model, "set_params"):
        model.set_params(model__n_jobs=1)

    probabilities = model.predict_proba(test[FEATURES])[:, 1]
    predictions = (probabilities >= THRESHOLD).astype(int)
    actual = test["assigned"].astype(int)
    matrix = confusion_matrix(actual, predictions, labels=[0, 1])

    test_with_scores = test.assign(prediction=probabilities)
    top_k_precision = []
    top_k_baseline = []
    rankable_flight_rows = []
    for _, flight in test_with_scores.groupby("flight_id"):
        slots = int(flight["slots"].iloc[0])
        if slots < 1 or len(flight) <= slots:
            continue
        selected = flight.nlargest(slots, "prediction")
        agreement = float(selected["assigned"].mean())
        random_picking = slots / len(flight)
        top_k_precision.append(agreement)
        top_k_baseline.append(random_picking)
        rankable_flight_rows.append({
            "required_qualification": str(flight["required_qualification"].iloc[0]),
            "flight_type": str(flight["flight_type"].iloc[0]),
            "top_k_agreement": agreement,
            "random_picking": random_picking,
        })

    rankable_flights = pd.DataFrame(rankable_flight_rows)
    top_k_by_subgroup = []
    subgroup_specs = [
        ("required_qualification", "Cabin Crew"),
        ("required_qualification", "Captain"),
        ("required_qualification", "First Officer"),
        ("flight_type", "Domestic"),
        ("flight_type", "International"),
    ]
    for column, subgroup in subgroup_specs:
        rows = rankable_flights[rankable_flights[column] == subgroup]
        if rows.empty:
            continue
        top_k_by_subgroup.append({
            "subgroup": subgroup,
            "rankable_flights": int(len(rows)),
            "top_k_agreement": float(rows["top_k_agreement"].mean()),
            "random_picking": float(rows["random_picking"].mean()),
        })

    top_k_metrics = {
        "selection_rule": "Top k is the number of required crew slots for each flight.",
        "metric": "Macro-average of assigned crew within each flight's top-k recommendations.",
        "flights_evaluated": len(top_k_precision),
        "mean_precision_at_slots": float(np.mean(top_k_precision)) if top_k_precision else 0.0,
        "random_slot_ratio_baseline": float(np.mean(top_k_baseline)) if top_k_baseline else 0.0,
    }

    if not hasattr(model, "named_steps") or "prep" not in model.named_steps or "model" not in model.named_steps:
        raise ValueError("Saved model must be the trained preprocessing and classifier pipeline.")
    feature_names = model.named_steps["prep"].get_feature_names_out()
    feature_values = model.named_steps["model"].feature_importances_
    importance_order = np.argsort(feature_values)[::-1]
    feature_importances = [
        {"feature": str(feature_names[index]), "importance": float(feature_values[index])}
        for index in importance_order
    ]
    top_feature_importances = feature_importances[:12]

    metrics = {
        "accuracy": float(accuracy_score(actual, predictions)),
        "precision": float(precision_score(actual, predictions, zero_division=0)),
        "recall": float(recall_score(actual, predictions, zero_division=0)),
        "f1_score": float(f1_score(actual, predictions, zero_division=0)),
        "roc_auc": float(roc_auc_score(actual, probabilities)),
        "decision_threshold": THRESHOLD,
        "test_rows": int(len(test)),
        "test_flights": int(test["flight_id"].nunique()),
        "positive_rows": int(actual.sum()),
        "negative_rows": int(len(actual) - actual.sum()),
        "confusion_matrix": {
            "labels": ["Not assigned", "Assigned"],
            "rows_actual_columns_predicted": matrix.tolist(),
            "true_negative": int(matrix[0, 0]),
            "false_positive": int(matrix[0, 1]),
            "false_negative": int(matrix[1, 0]),
            "true_positive": int(matrix[1, 1]),
        },
        "top_k": top_k_metrics,
        "top_k_by_subgroup": top_k_by_subgroup,
        "feature_importances": feature_importances,
        "dataset": str(DATA_PATH.relative_to(PROJECT_DIR)),
        "model": str(MODEL_PATH.relative_to(PROJECT_DIR)),
        "evaluation_note": "Metrics use the synthetic labelled dataset and a held-out flight-group split; they are not operational validation.",
    }

    def value_counts(series: pd.Series) -> dict[str, int]:
        return {str(key): int(value) for key, value in series.value_counts(dropna=False).items()}

    numeric_features = ["experience_years", "flight_hours", "duty_hours", "rest_hours"]
    dataset_distribution = {
        "total_rows": int(len(data)),
        "total_flights": int(data["flight_id"].nunique()),
        "eligibility": value_counts(data["eligible"].map({0: "Ineligible", 1: "Eligible"}).fillna("Unknown")),
        "assignment_label_among_eligible": value_counts(
            eligible["assigned"].map({0: "Not assigned", 1: "Assigned"}).fillna("Unknown")
        ),
        "flight_type_among_eligible": value_counts(eligible["flight_type"]),
        "crew_qualification_among_eligible": value_counts(eligible["qualification"]),
        "required_qualification_among_eligible": value_counts(eligible["required_qualification"]),
        "eligible_feature_summary": {
            feature: {
                "mean": float(eligible[feature].mean()),
                "median": float(eligible[feature].median()),
                "min": float(eligible[feature].min()),
                "max": float(eligible[feature].max()),
            }
            for feature in numeric_features
        },
        "note": "This is the project's synthetic dataset. Eligibility counts include all rows; other distributions and numeric summaries use eligible rows.",
    }

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    metrics_path = REPORT_DIR / "model_metrics.json"
    chart_path = REPORT_DIR / "model_metrics.png"
    confusion_path = REPORT_DIR / "confusion_matrix.png"
    top_k_path = REPORT_DIR / "top_k_metrics.png"
    feature_importance_path = REPORT_DIR / "feature_importance.png"
    distribution_path = REPORT_DIR / "dataset_distribution.png"
    distribution_json_path = REPORT_DIR / "dataset_distribution.json"
    metrics["dataset_distribution"] = dataset_distribution
    metrics_path.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    distribution_json_path.write_text(
        json.dumps(dataset_distribution, indent=2) + "\n", encoding="utf-8"
    )

    names = ["Accuracy", "Precision", "Recall", "F1 score"]
    values = [metrics["accuracy"], metrics["precision"], metrics["recall"], metrics["f1_score"]]
    colors = ["#006B54", "#0B8068", "#30A48A", "#72C4AC"]

    figure, axis = plt.subplots(figsize=(8.5, 5.2))
    bars = axis.bar(names, values, color=colors, width=0.62)
    axis.set_ylim(0, 1.08)
    axis.set_ylabel("Score")
    axis.set_title("Crew Recommendation Model — Held-out Metrics")
    axis.set_axisbelow(True)
    axis.grid(axis="y", linestyle="--", alpha=0.3)
    axis.spines["top"].set_visible(False)
    axis.spines["right"].set_visible(False)
    for bar, value in zip(bars, values):
        axis.text(bar.get_x() + bar.get_width() / 2, value + 0.025, f"{value:.1%}", ha="center", va="bottom")
    figure.text(
        0.5,
        0.015,
        f"Threshold {THRESHOLD:.2f} · {metrics['test_rows']:,} eligible rows across {metrics['test_flights']:,} held-out flights · synthetic data",
        ha="center",
        fontsize=8,
        color="#555555",
    )
    figure.tight_layout(rect=(0, 0.06, 1, 1))
    figure.savefig(chart_path, dpi=180, bbox_inches="tight")
    plt.close(figure)

    figure, axis = plt.subplots(figsize=(6.2, 5.4))
    image = axis.imshow(matrix, cmap="Greens")
    axis.set_xticks([0, 1], labels=["Not assigned", "Assigned"])
    axis.set_yticks([0, 1], labels=["Not assigned", "Assigned"])
    axis.set_xlabel("Predicted label")
    axis.set_ylabel("Actual label")
    axis.set_title("Crew Recommendation Model — Confusion Matrix")
    threshold_for_text = matrix.max() / 2 if matrix.max() else 0
    for row in range(2):
        for column in range(2):
            axis.text(
                column,
                row,
                f"{matrix[row, column]:,}",
                ha="center",
                va="center",
                color="white" if matrix[row, column] > threshold_for_text else "#16352D",
                fontsize=15,
                fontweight="bold",
            )
    figure.colorbar(image, ax=axis, label="Crew records")
    figure.text(
        0.5,
        0.015,
        f"Held-out set · {metrics['test_rows']:,} eligible rows across {metrics['test_flights']:,} flights · synthetic data",
        ha="center",
        fontsize=8,
        color="#555555",
    )
    figure.tight_layout(rect=(0, 0.06, 1, 1))
    figure.savefig(confusion_path, dpi=180, bbox_inches="tight")
    plt.close(figure)

    figure, axis = plt.subplots(figsize=(7.5, 5.0))
    top_k_names = ["Precision@slots", "Random slot-ratio baseline"]
    top_k_values = [
        top_k_metrics["mean_precision_at_slots"],
        top_k_metrics["random_slot_ratio_baseline"],
    ]
    bars = axis.bar(top_k_names, top_k_values, color=["#006B54", "#9CCFC1"], width=0.58)
    axis.set_ylim(0, 1.0)
    axis.set_ylabel("Mean share assigned")
    axis.set_title("Held-out Top-k Crew Allocation")
    axis.set_axisbelow(True)
    axis.grid(axis="y", linestyle="--", alpha=0.3)
    axis.spines["top"].set_visible(False)
    axis.spines["right"].set_visible(False)
    axis.tick_params(axis="x", rotation=10)
    for bar, value in zip(bars, top_k_values):
        axis.text(bar.get_x() + bar.get_width() / 2, value + 0.02, f"{value:.1%}", ha="center", va="bottom")
    figure.text(
        0.5,
        0.015,
        f"{top_k_metrics['flights_evaluated']} held-out flights · k equals required slots · synthetic data",
        ha="center",
        fontsize=8,
        color="#555555",
    )
    figure.tight_layout(rect=(0, 0.06, 1, 1))
    figure.savefig(top_k_path, dpi=180, bbox_inches="tight")
    plt.close(figure)

    importance_frame = pd.DataFrame(top_feature_importances).sort_values("importance")
    display_names = importance_frame["feature"].str.replace(r"^(cat|num)__", "", regex=True)
    figure, axis = plt.subplots(figsize=(9.0, 6.0))
    bars = axis.barh(display_names, importance_frame["importance"], color="#16856E")
    axis.set_xlabel("Random Forest feature importance")
    axis.set_title("Top Model Feature Importances")
    axis.grid(axis="x", linestyle="--", alpha=0.3)
    axis.set_axisbelow(True)
    axis.spines["top"].set_visible(False)
    axis.spines["right"].set_visible(False)
    axis.bar_label(bars, fmt="%.3f", padding=3, fontsize=8)
    figure.text(
        0.5,
        0.015,
        "Relative contribution to tree splits; not causal or a measure of regulatory importance · synthetic data",
        ha="center",
        fontsize=8,
        color="#555555",
    )
    figure.tight_layout(rect=(0, 0.06, 1, 1))
    figure.savefig(feature_importance_path, dpi=180, bbox_inches="tight")
    plt.close(figure)

    figure, axes = plt.subplots(4, 2, figsize=(12, 15))
    categorical_plots = [
        (axes[0, 0], data["eligible"].map({0: "Ineligible", 1: "Eligible"}).fillna("Unknown"), "Eligibility — all rows"),
        (axes[0, 1], eligible["assigned"].map({0: "Not assigned", 1: "Assigned"}).fillna("Unknown"), "Assignment label — eligible rows"),
        (axes[1, 0], eligible["flight_type"], "Flight type — eligible rows"),
        (axes[1, 1], eligible["qualification"], "Crew qualification — eligible rows"),
        (axes[2, 0], eligible["required_qualification"], "Required qualification — eligible rows"),
    ]
    for axis, series, title in categorical_plots:
        counts = series.value_counts().sort_index()
        bars = axis.bar(counts.index.astype(str), counts.values, color="#16856E")
        axis.set_title(title)
        axis.set_ylabel("Rows")
        axis.tick_params(axis="x", rotation=20)
        axis.grid(axis="y", linestyle="--", alpha=0.25)
        axis.bar_label(bars, fmt="%d", padding=3, fontsize=8)

    numeric_plots = [
        (axes[2, 1], "experience_years", "Experience years — eligible rows", "Experience (years)"),
        (axes[3, 0], "duty_hours", "Duty hours — eligible rows", "Duty hours"),
        (axes[3, 1], "rest_hours", "Rest hours — eligible rows", "Rest hours"),
    ]
    for axis, column, title, label in numeric_plots:
        axis.hist(eligible[column], bins=20, color="#16856E", edgecolor="white")
        axis.set_title(title)
        axis.set_xlabel(label)
        axis.set_ylabel("Rows")
        axis.grid(axis="y", linestyle="--", alpha=0.25)

    figure.suptitle("Crew Allocation Dataset Distribution", fontsize=16, y=0.995)
    figure.text(
        0.5,
        0.006,
        f"{len(data):,} total rows across {data['flight_id'].nunique():,} flights · feature distributions use eligible rows · synthetic data",
        ha="center",
        fontsize=9,
        color="#555555",
    )
    figure.tight_layout(rect=(0, 0.02, 1, 0.98), h_pad=2.0, w_pad=1.5)
    figure.savefig(distribution_path, dpi=180, bbox_inches="tight")
    plt.close(figure)

    print("Held-out model metrics (positive class: assigned crew)")
    for name in ("accuracy", "precision", "recall", "f1_score", "roc_auc"):
        print(f"{name.replace('_', ' ').title():<10}: {metrics[name]:.4f}")
    print(f"Test rows: {metrics['test_rows']:,} across {metrics['test_flights']:,} flights")
    print(
        f"Precision@slots: {top_k_metrics['mean_precision_at_slots']:.1%} "
        f"(random slot-ratio baseline: {top_k_metrics['random_slot_ratio_baseline']:.1%}; "
        f"{top_k_metrics['flights_evaluated']} flights)"
    )
    print("Top-k agreement on held-out flights by subgroup")
    print(f"{'Subgroup':<18} {'Rankable flights':>16} {'Top-k agreement':>17} {'Random picking':>16}")
    for row in top_k_by_subgroup:
        print(
            f"{row['subgroup']:<18} {row['rankable_flights']:>16} "
            f"{row['top_k_agreement']:>16.1%} {row['random_picking']:>15.1%}"
        )
    print("Top feature importances:")
    for item in top_feature_importances:
        print(f"  {item['feature']}: {item['importance']:.4f}")
    print(f"Chart: {chart_path}")
    print(f"Confusion matrix: {confusion_path}")
    print(f"Top-k metrics: {top_k_path}")
    print(f"Feature importance: {feature_importance_path}")
    print(f"Dataset distribution: {distribution_path}")
    print(f"Distribution data: {distribution_json_path}")
    print(f"Metrics: {metrics_path}")
    print("Note: these results evaluate synthetic data, not real airline operations.")


if __name__ == "__main__":
    main()
