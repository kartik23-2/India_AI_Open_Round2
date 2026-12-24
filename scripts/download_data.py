"""Download and verify the Zippto Night Owl v1.1 dataset."""

from __future__ import annotations

import hashlib
import shutil
import urllib.request
import zipfile
from pathlib import Path

DATASET_URL = (
    "https://d2ufls9ug2ki79.cloudfront.net/uploaded/"
    "1797833337810-zippto_night_owl_v1.1.zip"
)
REPO_ROOT = Path(__file__).resolve().parent.parent
LOCAL_DEFAULT_DIR = REPO_ROOT / "1797833337810-zippto_night_owl_v1.1"
RAW_DIR = REPO_ROOT / "data" / "raw"
REQUIRED_FILES = [
    "orders.csv",
    "customers.csv",
    "stores.csv",
    "riders.csv",
    "experiment_assignment.csv",
    "cost_sheet.json",
    "cost_rider_by_hour.csv",
]


def resolve_data_dir() -> Path:
    """Return whichever raw data folder already contains the required files."""
    for candidate in (LOCAL_DEFAULT_DIR, RAW_DIR):
        if candidate.exists() and all((candidate / f).exists() for f in REQUIRED_FILES):
            return candidate
    raise FileNotFoundError(
        "Dataset not found locally. Run `python scripts/download_data.py` first."
    )


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download_dataset(target_dir: Path = RAW_DIR) -> Path:
    try:
        existing = resolve_data_dir()
        print(f"Dataset already present at: {existing}")
        return existing
    except FileNotFoundError:
        pass

    target_dir.mkdir(parents=True, exist_ok=True)
    zip_path = target_dir / "zippto_night_owl_v1.1.zip"
    print(f"Downloading {DATASET_URL} ...")
    urllib.request.urlretrieve(DATASET_URL, zip_path)
    print(f"Downloaded ({zip_path.stat().st_size:,} bytes), SHA-256: {sha256_file(zip_path)}")

    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(target_dir)

    # Flatten if zip contained a nested top-level folder
    nested = [p for p in target_dir.iterdir() if p.is_dir() and (p / "orders.csv").exists()]
    if nested:
        for item in nested[0].iterdir():
            dest = target_dir / item.name
            if not dest.exists():
                shutil.move(str(item), str(dest))
        shutil.rmtree(nested[0], ignore_errors=True)

    zip_path.unlink(missing_ok=True)
    resolved = resolve_data_dir()
    print(f"Extracted and verified dataset at: {resolved}")
    return resolved


if __name__ == "__main__":
    download_dataset()
