"""Export helpers for scraped Google Maps businesses (CSV + JSON)."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Iterable, Mapping, Sequence

COLUMNS = [
    "name",
    "rating",
    "review_count",
    "category",
    "address",
    "phone",
    "website",
    "hours",
    "maps_url",
]


def _normalize_rows(rows: Iterable[Mapping[str, str]]) -> list[dict[str, str]]:
    return [{col: (row.get(col) or "") for col in COLUMNS} for row in rows]


def write_csv(path: str | Path, rows: Iterable[Mapping[str, str]]) -> Path:
    """Write rows to CSV with a stable header and UTF-8 BOM for Excel."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    normalized = _normalize_rows(rows)
    with out.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(normalized)
    return out


def write_json(path: str | Path, rows: Iterable[Mapping[str, str]]) -> Path:
    """Write rows to a JSON array of objects (same keys as CSV columns)."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        json.dump(_normalize_rows(rows), fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    return out


def json_path_for(csv_path: str | Path) -> Path:
    """Derive sibling .json path from the chosen CSV path."""
    path = Path(csv_path)
    return path.with_suffix(".json")


def write_exports(
    csv_path: str | Path, rows: Sequence[Mapping[str, str]]
) -> tuple[Path, Path]:
    """Always write both CSV and JSON; return (csv_path, json_path)."""
    csv_out = write_csv(csv_path, rows)
    json_out = write_json(json_path_for(csv_path), rows)
    return csv_out, json_out
