#!/usr/bin/env python3
"""Transform layer for YouTube comment extraction records."""

import argparse
import json
from dataclasses import asdict, dataclass, is_dataclass
from datetime import datetime
import re
from typing import Any, Dict, List, Optional, Set, Tuple


CANONICAL_COMMENT_FIELDS: List[str] = [
    "comment_id",
    "video_id",
    "author",
    "text",
    "like_count",
    "published_at",
    "source",
    "run_id",
    "extracted_at",
    "title",
]

ISO_8601_TIMESTAMP_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)


@dataclass(frozen=True)
class TransformResult:
    """Container for transformed comment records and diagnostics."""

    records: List[Dict[str, Any]]
    rejected_records: List[Dict[str, Any]]
    errors: List[str]
    metrics: Dict[str, Any]


def is_strict_iso8601_timestamp(value: Any) -> bool:
    """Return True when value is a strict ISO 8601 timestamp string."""

    if not isinstance(value, str):
        return False

    if not ISO_8601_TIMESTAMP_PATTERN.match(value):
        return False

    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False

    return True


def normalize_optional_non_negative_int(value: Any) -> Optional[int]:
    """Normalize optional numeric values to non-negative integers."""

    if value is None:
        return None

    if isinstance(value, bool):
        return None

    if isinstance(value, str):
        stripped = value.strip()
        if stripped == "":
            return None
        if not stripped.isdigit():
            return None
        return int(stripped)

    if isinstance(value, int):
        return value if value >= 0 else None

    return None


def map_extract_comment_to_canonical(
    extract_comment: Dict[str, Any], context: Dict[str, Any]
) -> Dict[str, Any]:
    """Map one extracted comment entry to canonical schema."""

    canonical_record: Dict[str, Any] = {
        "comment_id": extract_comment.get("comment_id"),
        "video_id": context.get("video_id"),
        "author": extract_comment.get("author"),
        "text": extract_comment.get("text"),
        "like_count": normalize_optional_non_negative_int(extract_comment.get("like_count")),
        "published_at": extract_comment.get("published_at"),
        "source": "youtube.commentThreads.list",
        "run_id": context.get("run_id"),
        "extracted_at": context.get("extracted_at"),
        "title": context.get("title"),
    }

    return canonical_record


def validate_canonical_comment_record(record: Dict[str, Any]) -> List[str]:
    """Validate required fields and type constraints for canonical comments."""

    errors: List[str] = []

    required_fields = ["comment_id", "video_id", "text", "published_at", "run_id", "extracted_at", "title"]
    for field_name in required_fields:
        if not record.get(field_name):
            errors.append(f"missing required field: {field_name}")

    if record.get("published_at") and not is_strict_iso8601_timestamp(record.get("published_at")):
        errors.append("invalid ISO 8601 timestamp: published_at")

    if record.get("extracted_at") and not is_strict_iso8601_timestamp(record.get("extracted_at")):
        errors.append("invalid ISO 8601 timestamp: extracted_at")

    like_count = record.get("like_count")
    if like_count is not None and (not isinstance(like_count, int) or like_count < 0):
        errors.append("invalid non-negative integer: like_count")

    return errors


def _is_nullish(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def build_null_diagnostics(records: List[Dict[str, Any]]) -> Tuple[Dict[str, int], Dict[str, float]]:
    """Build null counts/rates over canonical comment fields."""

    total = len(records)
    null_counts: Dict[str, int] = {}
    null_rates: Dict[str, float] = {}

    for field_name in CANONICAL_COMMENT_FIELDS:
        count = 0
        for record in records:
            if _is_nullish(record.get(field_name)):
                count += 1
        null_counts[field_name] = count
        null_rates[field_name] = (count / total) if total else 0.0

    return null_counts, null_rates


def _normalize_extract_batch(extract_batch: Any) -> Dict[str, Any]:
    """Normalize extractor batch payloads from dict/dataclass/object forms."""

    if isinstance(extract_batch, dict):
        return extract_batch

    if is_dataclass(extract_batch) and not isinstance(extract_batch, type):
        normalized = asdict(extract_batch)
        if isinstance(normalized, dict):
            return normalized

    record = getattr(extract_batch, "record", None)
    raw_payload = getattr(extract_batch, "raw_payload", None)
    metrics = getattr(extract_batch, "metrics", None)
    if isinstance(record, dict) or isinstance(raw_payload, dict) or isinstance(metrics, dict):
        return {
            "record": record if isinstance(record, dict) else {},
            "raw_payload": raw_payload if isinstance(raw_payload, dict) else {},
            "metrics": metrics if isinstance(metrics, dict) else {},
        }

    raise ValueError(f"invalid extract batch type: {type(extract_batch)}")


def transform_extract_comment_batch(extract_batch: Any) -> TransformResult:
    """Transform one comment extractor batch into canonical comment records.

    Expected input shape from comment extractor:
        {
            "record": {
                "video_id": str,
                "run_id": str,
                "extracted_at": str,
                "comments": [...]
            },
            "raw_payload": {...},
            "metrics": {...}
        }
    """

    normalized_batch = _normalize_extract_batch(extract_batch)

    record = normalized_batch.get("record", {})
    if not isinstance(record, dict):
        raise ValueError(f"invalid extract batch: record must be a dict, got: {type(record)}")

    context = {
        "video_id": record.get("video_id"),
        "run_id": record.get("run_id"),
        "extracted_at": record.get("extracted_at"),
        "title": record.get("title"),
    }

    comments = record.get("comments", [])
    if not isinstance(comments, list):
        raise ValueError(f"invalid extract batch: comments must be a list, got: {type(comments)}")

    transformed: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []
    errors: List[str] = []
    seen_comment_ids: Set[str] = set()
    duplicates_dropped = 0

    for idx, comment in enumerate(comments):
        if not isinstance(comment, dict):
            rejected.append({"comment": comment})
            errors.append(f"comment_index={idx}: invalid comment payload type: {type(comment)}")
            continue

        canonical_record = map_extract_comment_to_canonical(comment, context)
        record_errors = validate_canonical_comment_record(canonical_record)

        if record_errors:
            rejected.append(comment)
            for err in record_errors:
                errors.append(f"comment_index={idx}: {err}")
            continue

        comment_id = canonical_record.get("comment_id")
        if isinstance(comment_id, str) and comment_id in seen_comment_ids:
            rejected.append(comment)
            duplicates_dropped += 1
            errors.append(f"comment_index={idx}: duplicate comment_id: {comment_id}")
            continue

        if isinstance(comment_id, str):
            seen_comment_ids.add(comment_id)

        transformed.append(canonical_record)

    null_counts, null_rates = build_null_diagnostics(transformed)

    metrics: Dict[str, Any] = {
        "video_id": context.get("video_id"),
        "run_id": context.get("run_id"),
        "input_comments": len(comments),
        "output_comments": len(transformed),
        "rejected_comments": len(rejected),
        "error_count": len(errors),
        "duplicates_dropped": duplicates_dropped,
        "null_counts_by_field": null_counts,
        "null_rates_by_field": null_rates,
    }

    return TransformResult(
        records=transformed,
        rejected_records=rejected,
        errors=errors,
        metrics=metrics,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Transform YouTube comment extract batches")
    parser.add_argument(
        "--extract-output-json",
        required=True,
        help="Path to JSON containing extract output (single comment batch or orchestrator payload)",
    )
    args = parser.parse_args()

    with open(args.extract_output_json, "r", encoding="utf-8") as handle:
        payload = json.load(handle)

    result: TransformResult
    if isinstance(payload, dict) and "comment_batches" in payload:
        # Local import avoids circular import during module initialization.
        from pipeline.transform.orchestrator import run_transform_pipeline

        orchestrated = run_transform_pipeline(
            video_extract_batches=payload.get("video_batches", []),
            comment_extract_batches=payload.get("comment_batches", []),
            include_gold=False,
        )
        result = orchestrated["comment_silver_result"]
    else:
        if not isinstance(payload, dict):
            raise ValueError("extract output payload must be a dictionary")
        result = transform_extract_comment_batch(payload)

    print(
        "Comment transform summary: "
        f"input_comments={result.metrics.get('input_comments', 0)} "
        f"output_comments={result.metrics.get('output_comments', 0)} "
        f"rejected_comments={result.metrics.get('rejected_comments', 0)} "
        f"error_count={result.metrics.get('error_count', 0)}"
    )


if __name__ == "__main__":
    main()
