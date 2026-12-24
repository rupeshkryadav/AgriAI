"""Train and evaluate the local Random Forest leaf classifier.

Usage:
    python ml/train_disease.py --archive C:/path/to/PlantVillage.zip

The archive is read directly; only the canonical ``PlantVillage/<class>/<image>``
tree is used, so a nested duplicate copy in the same archive is not double-counted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import zipfile
from collections import Counter
from pathlib import Path

import joblib
import numpy as np
from PIL import Image, UnidentifiedImageError
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.disease_features import FEATURE_VERSION, image_features

ARTIFACTS = ROOT / "ml" / "artifacts"
MODEL_PATH = ARTIFACTS / "disease_rf_model.joblib"
METRICS_PATH = ARTIFACTS / "disease_metrics.json"
MAPPING_PATH = ARTIFACTS / "disease_class_mapping.json"
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_IMAGE_BYTES = 20 * 1024 * 1024


def canonical_members(archive: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    """Select one directory tree and ignore nested duplicate/archive metadata."""
    members = []
    for item in archive.infolist():
        parts = item.filename.replace("\\", "/").split("/")
        if len(parts) != 3 or parts[0] != "PlantVillage" or item.is_dir():
            continue
        if Path(parts[2]).suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        if item.file_size <= 0 or item.file_size > MAX_IMAGE_BYTES:
            continue
        members.append(item)
    return members


def load_archive_dataset(path: Path) -> tuple[np.ndarray, np.ndarray, dict]:
    features: list[np.ndarray] = []
    labels: list[str] = []
    counts: Counter[str] = Counter()
    rejected = 0
    with zipfile.ZipFile(path) as archive:
        members = canonical_members(archive)
        if not members:
            raise SystemExit("No valid images found under PlantVillage/<class>/<image> in the archive.")
        for index, item in enumerate(members, start=1):
            label = item.filename.replace("\\", "/").split("/")[1]
            try:
                with archive.open(item) as stream, Image.open(stream) as image:
                    image.verify()
                with archive.open(item) as stream, Image.open(stream) as image:
                    features.append(image_features(image))
                    labels.append(label)
                    counts[label] += 1
            except (UnidentifiedImageError, OSError, ValueError, zipfile.BadZipFile):
                rejected += 1
            if index % 2000 == 0:
                print(f"Validated {index}/{len(members)} archive images; usable={len(labels)}")

    if len(counts) < 2 or min(counts.values(), default=0) < 2:
        raise SystemExit("Every class must contain at least two valid images for a held-out evaluation.")
    x = np.stack(features)
    y = np.asarray(labels, dtype=str)
    return x, y, {"archive_images_considered": len(members), "usable_images": len(y), "rejected_images": rejected, "class_counts": dict(sorted(counts.items()))}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def train(archive_path: Path) -> dict:
    started = time.time()
    if not archive_path.is_file():
        raise SystemExit(f"Dataset archive not found: {archive_path}")
    x, y, dataset = load_archive_dataset(archive_path)
    train_x, test_x, train_y, test_y = train_test_split(
        x, y, test_size=0.2, random_state=42, stratify=y
    )
    model = RandomForestClassifier(
        n_estimators=120,
        max_depth=32,
        min_samples_leaf=2,
        max_features="sqrt",
        class_weight="balanced_subsample",
        n_jobs=-1,
        random_state=42,
    )
    model.fit(train_x, train_y)
    predicted = model.predict(test_x)
    classes = sorted(str(name) for name in model.classes_)
    report = classification_report(test_y, predicted, labels=classes, output_dict=True, zero_division=0)
    matrix = confusion_matrix(test_y, predicted, labels=classes).tolist()
    metrics = {
        "model": "RandomForestClassifier",
        "feature_version": FEATURE_VERSION,
        "dataset_file": archive_path.name,
        "dataset_sha256": sha256_file(archive_path),
        **dataset,
        "train_images": int(len(train_y)),
        "validation_images": int(len(test_y)),
        "classes": classes,
        "accuracy": float(accuracy_score(test_y, predicted)),
        "macro_precision": float(report["macro avg"]["precision"]),
        "macro_recall": float(report["macro avg"]["recall"]),
        "macro_f1": float(report["macro avg"]["f1-score"]),
        "class_report": report,
        "confusion_matrix_labels": classes,
        "confusion_matrix": matrix,
        "split": "stratified held-out 80/20 image split; random_state=42",
        "training_seconds": round(time.time() - started, 2),
        "limitations": "PlantVillage held-out results do not establish performance on field photos or other datasets.",
    }

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    temporary_model = MODEL_PATH.with_suffix(".joblib.tmp")
    joblib.dump(model, temporary_model, compress=3)
    temporary_model.replace(MODEL_PATH)
    MAPPING_PATH.write_text(json.dumps({name: index for index, name in enumerate(classes)}, indent=2), encoding="utf-8")
    METRICS_PATH.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(json.dumps({key: metrics[key] for key in ("model", "usable_images", "train_images", "validation_images", "classes", "accuracy", "macro_precision", "macro_recall", "macro_f1", "training_seconds")}, indent=2))
    print(f"Saved classifier: {MODEL_PATH}")
    return metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True, help="Path to the user-provided PlantVillage zip archive")
    args = parser.parse_args()
    train(args.archive)
