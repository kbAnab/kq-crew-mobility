from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GridSearchCV, GroupKFold, GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_PATH = PROJECT_DIR / "data" / "crew_assignments.csv"
MODEL_PATH = PROJECT_DIR / "models" / "crew_recommender.pkl"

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
        raise FileNotFoundError(f"Training dataset not found: {DATA_PATH}")

    data = pd.read_csv(DATA_PATH)
    required = set(FEATURES + ["eligible", "assigned", "flight_id", "slots"])
    missing = required - set(data.columns)
    if missing:
        raise ValueError(f"Dataset is missing required columns: {sorted(missing)}")

   
    data = data[data["eligible"] == 1].reset_index(drop=True)
    if data.empty or data["assigned"].nunique() < 2:
        raise ValueError("Eligible training data must contain both target classes.")

   
    holdout = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
    train_idx, test_idx = next(holdout.split(data, groups=data["flight_id"]))
    train = data.iloc[train_idx].copy()
    test = data.iloc[test_idx].copy()
    if train["assigned"].nunique() < 2 or test["assigned"].nunique() < 2:
        raise ValueError("Training and held-out flight groups must each contain both classes.")

    pipeline = Pipeline([
        ("prep", ColumnTransformer([
            ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
            ("num", StandardScaler(), NUMERIC),
        ])),
        ("model", RandomForestClassifier(
            n_estimators=200,
            random_state=42,
            n_jobs=1,
        )),
    ])


    parameter_grid = {
        "model__max_depth": [4, 6],
        "model__min_samples_leaf": [10, 20],
        "model__max_features": ["sqrt", 0.7],
    }
    search = GridSearchCV(
        estimator=pipeline,
        param_grid=parameter_grid,
        scoring="roc_auc",
        cv=GroupKFold(n_splits=4),
        n_jobs=1,
        return_train_score=True,
        refit=True,
    )
    search.fit(train[FEATURES], train["assigned"], groups=train["flight_id"])
    fitted_model = search.best_estimator_

    train_probabilities = fitted_model.predict_proba(train[FEATURES])[:, 1]
    test_probabilities = fitted_model.predict_proba(test[FEATURES])[:, 1]
    train_auc = roc_auc_score(train["assigned"], train_probabilities)
    test_auc = roc_auc_score(test["assigned"], test_probabilities)
    best_cv_index = search.best_index_
    cv_train_auc = search.cv_results_["mean_train_score"][best_cv_index]
    cv_validation_auc = search.best_score_

    print(f"Selected parameters: {search.best_params_}")
    print(f"Grouped CV ROC-AUC: {cv_validation_auc:.3f}")
    print(f"Grouped CV train/validation gap: {cv_train_auc - cv_validation_auc:.3f}")
    print(f"Final training ROC-AUC: {train_auc:.3f}")
    print(f"Untouched held-out flight ROC-AUC: {test_auc:.3f}")
    print(f"Train/held-out gap: {train_auc - test_auc:.3f}")

    test = test.assign(prediction=test_probabilities)
    hits, random_baseline = [], []
    for _, flight in test.groupby("flight_id"):
        slots = int(flight["slots"].iloc[0])
        if len(flight) <= slots:
            continue
        hits.append(flight.nlargest(slots, "prediction")["assigned"].mean())
        random_baseline.append(slots / len(flight))
    if hits:
        print(
            "Held-out top-k agreement with dispatcher: "
            f"{np.mean(hits):.1%} (random selection: {np.mean(random_baseline):.1%})"
        )

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(fitted_model, MODEL_PATH)
    print(f"Model saved to {MODEL_PATH}")
    print("Evaluation uses synthetic labels; it is not operational validation.")


if __name__ == "__main__":
    main()
