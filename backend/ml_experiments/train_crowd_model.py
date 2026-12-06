"""Isolated experimental ML crowd-level classifier trained on synthetic GTFS data.

IMPORTANT:
- Trained solely on data/processed/synthetic_crowd_dataset.csv.
- NOT validated against real BMTC passenger counts or APC/ticketing ground truth.
- Uses StratifiedGroupKFold grouped by trip_id to prevent trip-level data leakage.
"""

import json
from pathlib import Path
import sys
from typing import Any

import joblib
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DATASET_PATH = PROJECT_ROOT / "data" / "processed" / "synthetic_crowd_dataset.csv"
ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"
MODEL_PATH = ARTIFACTS_DIR / "synthetic_crowd_model.joblib"
METADATA_PATH = ARTIFACTS_DIR / "model_metadata.json"

NUMERIC_FEATURES = [
    "direction_id",
    "stop_sequence",
    "pattern_stop_count",
    "stop_progress_ratio",
    "is_weekend",
    "departure_seconds",
    "hour_of_day",
    "stop_connectivity_patterns",
    "route_pattern_count",
]
CATEGORICAL_FEATURES = ["day_of_week", "time_period"]
FEATURE_COLUMNS = NUMERIC_FEATURES + CATEGORICAL_FEATURES
TARGET_COLUMN = "synthetic_crowd_level"
CLASS_LABELS = ["LOW", "MEDIUM", "HIGH", "VERY_HIGH"]


def _build_preprocessor() -> ColumnTransformer:
    return ColumnTransformer(
        transformers=[
            ("num", "passthrough", NUMERIC_FEATURES),
            (
                "cat",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                CATEGORICAL_FEATURES,
            ),
        ]
    )


def _evaluate_model(
    name: str,
    pipeline: Pipeline,
    x_train: pd.DataFrame,
    y_train: pd.Series,
    x_test: pd.DataFrame,
    y_test: pd.Series,
) -> dict[str, Any]:
    pipeline.fit(x_train, y_train)
    y_pred = pipeline.predict(x_test)

    acc = float(accuracy_score(y_test, y_pred))
    macro_f1 = float(f1_score(y_test, y_pred, average="macro", labels=CLASS_LABELS))
    report = classification_report(
        y_test,
        y_pred,
        labels=CLASS_LABELS,
        output_dict=True,
        zero_division=0,
    )
    cm = confusion_matrix(y_test, y_pred, labels=CLASS_LABELS).tolist()

    return {
        "model_name": name,
        "pipeline": pipeline,
        "accuracy": round(acc, 4),
        "macro_f1": round(macro_f1, 4),
        "per_class_metrics": {
            lbl: {
                "precision": round(float(report[lbl]["precision"]), 4),
                "recall": round(float(report[lbl]["recall"]), 4),
                "f1_score": round(float(report[lbl]["f1-score"]), 4),
                "support": int(report[lbl]["support"]),
            }
            for lbl in CLASS_LABELS
        },
        "confusion_matrix_labels": CLASS_LABELS,
        "confusion_matrix": cm,
    }


def run_experiment() -> None:
    if not DATASET_PATH.is_file():
        raise FileNotFoundError(f"Synthetic dataset not found: {DATASET_PATH}")
    if MODEL_PATH.exists() or METADATA_PATH.exists():
        raise FileExistsError(
            f"Refusing to overwrite existing artifacts in {ARTIFACTS_DIR}"
        )

    df = pd.read_csv(DATASET_PATH)

    # Group-aware, stratified 80/20 split by trip_id to prevent same-trip leakage
    sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
    train_idx, test_idx = next(sgkf.split(df[FEATURE_COLUMNS], df[TARGET_COLUMN], groups=df["trip_id"]))

    train_df = df.iloc[train_idx]
    test_df = df.iloc[test_idx]

    train_trips = set(train_df["trip_id"])
    test_trips = set(test_df["trip_id"])
    assert train_trips.isdisjoint(test_trips), "Data leakage detected: overlapping trip_id!"

    x_train, y_train = train_df[FEATURE_COLUMNS], train_df[TARGET_COLUMN]
    x_test, y_test = test_df[FEATURE_COLUMNS], test_df[TARGET_COLUMN]

    candidates = [
        (
            "RandomForestClassifier",
            Pipeline(
                [
                    ("prep", _build_preprocessor()),
                    (
                        "clf",
                        RandomForestClassifier(
                            n_estimators=150,
                            max_depth=14,
                            random_state=42,
                            n_jobs=-1,
                        ),
                    ),
                ]
            ),
        ),
        (
            "HistGradientBoostingClassifier",
            Pipeline(
                [
                    ("prep", _build_preprocessor()),
                    (
                        "clf",
                        HistGradientBoostingClassifier(
                            max_iter=150,
                            max_depth=8,
                            learning_rate=0.08,
                            random_state=42,
                        ),
                    ),
                ]
            ),
        ),
    ]

    results = [
        _evaluate_model(name, pipe, x_train, y_train, x_test, y_test)
        for name, pipe in candidates
    ]

    for res in results:
        print("=" * 65)
        print(f"Model: {res['model_name']}")
        print(f"Accuracy: {res['accuracy']:.4f} | Macro F1: {res['macro_f1']:.4f}")
        print("Per-class metrics:")
        for lbl, m in res["per_class_metrics"].items():
            print(
                f"  {lbl:10s} | P={m['precision']:.4f} R={m['recall']:.4f} "
                f"F1={m['f1_score']:.4f} (n={m['support']})"
            )
        print(f"Confusion matrix ({CLASS_LABELS}):")
        for row in res["confusion_matrix"]:
            print(" ", row)

    best = max(results, key=lambda r: (r["macro_f1"], r["accuracy"]))
    print("\nSelected best model:", best["model_name"])

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(best["pipeline"], MODEL_PATH)

    metadata = {
        "experiment_type": "synthetic_ml_crowd_prototype",
        "is_synthetic_data": True,
        "validated_on_real_passenger_counts": False,
        "selected_model": best["model_name"],
        "dataset_path": str(DATASET_PATH.relative_to(PROJECT_ROOT)),
        "split_method": "StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42) grouped by trip_id",
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "train_trips": int(len(train_trips)),
        "test_trips": int(len(test_trips)),
        "trip_overlap_count": 0,
        "feature_columns": FEATURE_COLUMNS,
        "numeric_features": NUMERIC_FEATURES,
        "categorical_features": CATEGORICAL_FEATURES,
        "target_column": TARGET_COLUMN,
        "class_labels": CLASS_LABELS,
        "label_to_index": {lbl: idx for idx, lbl in enumerate(CLASS_LABELS)},
        "candidate_evaluations": [
            {k: v for k, v in r.items() if k != "pipeline"} for r in results
        ],
    }
    METADATA_PATH.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Saved model: {MODEL_PATH}")
    print(f"Saved metadata: {METADATA_PATH}")


if __name__ == "__main__":
    run_experiment()
