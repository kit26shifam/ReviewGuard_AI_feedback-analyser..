"""CSV and pasted review parsing with strict column and row validation."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .models import (
    OPTIONAL_IMPORT_COLUMNS,
    RawReviewInput,
    REQUIRED_IMPORT_COLUMNS,
)

COLUMN_ALIASES: dict[str, str] = {
    "review_text": "review_text",
    "review": "review_text",
    "text": "review_text",
    "comment": "review_text",
    "feedback": "review_text",
    "body": "review_text",
    "content": "review_text",
    "rating": "rating",
    "stars": "rating",
    "star_rating": "rating",
    "score": "rating",
    "date": "date",
    "review_date": "date",
    "created_at": "date",
    "posted_at": "date",
    "timestamp": "date",
    "source": "source",
    "platform": "source",
    "channel": "source",
    "site": "source",
    "product_brand": "product_brand",
    "brand": "product_brand",
    "product": "product_brand",
    "company": "product_brand",
    "competitor": "product_brand",
    "reviewer_id": "reviewer_id",
    "reviewer_name": "reviewer_id",
    "reviewer": "reviewer_id",
    "author": "reviewer_id",
    "user_id": "reviewer_id",
    "username": "reviewer_id",
}

DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%m/%d/%Y",
    "%d/%m/%Y",
    "%m-%d-%Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%d %H:%M:%S",
)


@dataclass
class ImportValidationResult:
    valid_reviews: list[RawReviewInput] = field(default_factory=list)
    detected_columns: list[str] = field(default_factory=list)
    mapped_columns: dict[str, str] = field(default_factory=dict)
    missing_columns: list[str] = field(default_factory=list)
    unsupported_columns: list[str] = field(default_factory=list)
    row_errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    total_rows: int = 0

    @property
    def is_valid(self) -> bool:
        return len(self.missing_columns) == 0 and len(self.valid_reviews) > 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "is_valid": self.is_valid,
            "total_rows": self.total_rows,
            "valid_count": len(self.valid_reviews),
            "skipped_count": max(0, self.total_rows - len(self.valid_reviews)),
            "detected_columns": self.detected_columns,
            "mapped_columns": self.mapped_columns,
            "missing_columns": self.missing_columns,
            "unsupported_columns": self.unsupported_columns,
            "row_errors": self.row_errors[:25],
            "warnings": self.warnings,
            "required_columns": list(REQUIRED_IMPORT_COLUMNS),
            "optional_columns": list(OPTIONAL_IMPORT_COLUMNS),
        }


def parse_date_string(value: str) -> str | None:
    raw = (value or "").strip()
    if not raw:
        return None
    if len(raw) >= 10 and raw[4] == "-" and raw[7] == "-":
        try:
            dt = datetime.strptime(raw[:10], "%Y-%m-%d")
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            pass
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def parse_rating(value: Any) -> float | None:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    raw = raw.split("/")[0].replace("stars", "").replace("star", "").strip()
    try:
        num = float(raw)
    except ValueError:
        return None
    if num < 1.0 or num > 5.0:
        return None
    return round(num, 2)


def _normalize_header(header: str) -> str:
    return header.strip().lower().replace(" ", "_").replace("-", "_")


def parse_reviews_payload(
    content: str,
    *,
    default_brand: str,
    default_source: str = "Direct Import",
) -> ImportValidationResult:
    """Parse CSV, TSV, JSON array, or pipe-separated review text with detailed validation."""
    result = ImportValidationResult()
    text = (content or "").lstrip("\ufeff").strip()
    if not text:
        result.missing_columns = list(REQUIRED_IMPORT_COLUMNS)
        result.row_errors.append("Input is empty. Provide CSV rows with review_text, rating, and date.")
        return result

    # JSON array fallback if pasted as JSON
    if text.startswith("["):
        try:
            payload = json.loads(text)
            if isinstance(payload, list):
                return _parse_dict_rows(
                    payload,
                    default_brand=default_brand,
                    default_source=default_source,
                )
        except json.JSONDecodeError as exc:
            result.row_errors.append(f"Detected JSON-like input that failed to parse: {exc}")
            return result

    # Detect delimiter (CSV vs TSV)
    sample_lines = "\n".join(text.splitlines()[:5])
    delimiter = ","
    if "\t" in sample_lines and sample_lines.count("\t") >= sample_lines.count(","):
        delimiter = "\t"
    elif "|" in sample_lines and "," not in sample_lines:
        delimiter = "|"

    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    if not rows:
        result.missing_columns = list(REQUIRED_IMPORT_COLUMNS)
        result.row_errors.append("No non-empty rows found.")
        return result

    header_row = rows[0]
    normalized_headers = [_normalize_header(h) for h in header_row]
    has_recognized_header = any(h in COLUMN_ALIASES for h in normalized_headers)

    if not has_recognized_header:
        result.detected_columns = header_row
        result.missing_columns = list(REQUIRED_IMPORT_COLUMNS)
        result.warnings.append(
            "No recognized header row found. Expected columns: review_text, rating, date "
            "(optional: source, product_brand, reviewer_id)."
        )
        return result

    result.detected_columns = [h.strip() for h in header_row]
    canonical_by_idx: dict[int, str] = {}
    for idx, raw_col in enumerate(header_row):
        norm = _normalize_header(raw_col)
        canonical = COLUMN_ALIASES.get(norm)
        if canonical:
            if canonical not in canonical_by_idx.values():
                canonical_by_idx[idx] = canonical
                result.mapped_columns[raw_col.strip()] = canonical
            else:
                result.warnings.append(
                    f"Duplicate column '{raw_col.strip()}' mapped to '{canonical}' was ignored."
                )
        else:
            if raw_col.strip():
                result.unsupported_columns.append(raw_col.strip())

    found_canonical = set(canonical_by_idx.values())
    result.missing_columns = [
        col for col in REQUIRED_IMPORT_COLUMNS if col not in found_canonical
    ]

    if result.unsupported_columns:
        result.warnings.append(
            "Unsupported columns are not imported: "
            + ", ".join(result.unsupported_columns)
        )

    if result.missing_columns:
        result.warnings.append(
            "Missing required columns: " + ", ".join(result.missing_columns)
        )
        result.total_rows = max(0, len(rows) - 1)
        return result

    data_rows = rows[1:]
    result.total_rows = len(data_rows)

    for row_num, raw_row in enumerate(data_rows, start=2):
        row_map: dict[str, str] = {}
        for idx, canonical in canonical_by_idx.items():
            row_map[canonical] = raw_row[idx].strip() if idx < len(raw_row) else ""

        review_text = row_map.get("review_text", "").strip()
        rating_val = parse_rating(row_map.get("rating", ""))
        date_val = parse_date_string(row_map.get("date", ""))

        errors_for_row: list[str] = []
        if not review_text:
            errors_for_row.append("empty review_text")
        if rating_val is None:
            errors_for_row.append(
                f"invalid rating '{row_map.get('rating', '')}' (expected 1-5)"
            )
        if date_val is None:
            errors_for_row.append(
                f"invalid date '{row_map.get('date', '')}' (expected YYYY-MM-DD or MM/DD/YYYY)"
            )

        if errors_for_row:
            result.row_errors.append(f"Row {row_num}: {', '.join(errors_for_row)}")
            continue

        result.valid_reviews.append(
            RawReviewInput(
                review_text=review_text,
                rating=rating_val,  # type: ignore[arg-type]
                review_date=date_val,  # type: ignore[arg-type]
                source=row_map.get("source") or default_source,
                product_brand=row_map.get("product_brand") or default_brand,
                reviewer_id=row_map.get("reviewer_id") or None,
            )
        )

    if not result.valid_reviews and not result.row_errors:
        result.row_errors.append("Header found, but there are no review data rows.")

    return result


def _parse_dict_rows(
    rows: list[Any],
    *,
    default_brand: str,
    default_source: str,
) -> ImportValidationResult:
    result = ImportValidationResult()
    if not rows:
        result.missing_columns = list(REQUIRED_IMPORT_COLUMNS)
        result.row_errors.append("JSON array is empty.")
        return result

    all_keys: list[str] = []
    for item in rows:
        if isinstance(item, dict):
            for key in item.keys():
                if str(key) not in all_keys:
                    all_keys.append(str(key))

    result.detected_columns = all_keys
    mapped_keys: dict[str, str] = {}
    for key in all_keys:
        canonical = COLUMN_ALIASES.get(_normalize_header(key))
        if canonical:
            mapped_keys[key] = canonical
            result.mapped_columns[key] = canonical
        else:
            result.unsupported_columns.append(key)

    found = set(mapped_keys.values())
    result.missing_columns = [c for c in REQUIRED_IMPORT_COLUMNS if c not in found]
    if result.unsupported_columns:
        result.warnings.append(
            "Unsupported fields ignored: " + ", ".join(result.unsupported_columns)
        )
    if result.missing_columns:
        result.total_rows = len(rows)
        return result

    result.total_rows = len(rows)
    for idx, item in enumerate(rows, start=1):
        if not isinstance(item, dict):
            result.row_errors.append(f"Item {idx}: expected JSON object")
            continue
        mapped: dict[str, Any] = {}
        for k, canonical in mapped_keys.items():
            if k in item:
                mapped[canonical] = item[k]

        review_text = str(mapped.get("review_text", "")).strip()
        rating_val = parse_rating(mapped.get("rating"))
        date_val = parse_date_string(str(mapped.get("date", "")))
        errs = []
        if not review_text:
            errs.append("empty review_text")
        if rating_val is None:
            errs.append("invalid rating (expected 1-5)")
        if date_val is None:
            errs.append("invalid date")
        if errs:
            result.row_errors.append(f"Item {idx}: {', '.join(errs)}")
            continue
        result.valid_reviews.append(
            RawReviewInput(
                review_text=review_text,
                rating=rating_val,  # type: ignore[arg-type]
                review_date=date_val,  # type: ignore[arg-type]
                source=str(mapped.get("source") or default_source).strip(),
                product_brand=str(mapped.get("product_brand") or default_brand).strip(),
                reviewer_id=str(mapped["reviewer_id"]).strip()
                if mapped.get("reviewer_id")
                else None,
            )
        )
    return result
