#!/usr/bin/env python3
"""Transform layer skeleton for YouTube video records.

"""

import argparse
import json
from dataclasses import dataclass
from datetime import datetime
import re
from typing import Any, Dict, List, Optional, Tuple


# Canonical schema field order for downstream consistency (Silver layer).
CANONICAL_VIDEO_FIELDS: List[str] = [
    "video_id",
    "channel_id",
    "channel_title",
    "title",
    "description",
    "published_at",
    "duration_iso8601",
    "duration_seconds",
    "view_count",
    "like_count",
    "comment_count",
    "hashtag",
    "duration_bucket",
    "source",
    "run_id",
    "extracted_at",
]


@dataclass(frozen=True)
class TransformResult:
    """Container for transformed records plus validation outcomes.

    Attributes:
        records: Canonical records that passed transformation and validation.
        rejected_records: Raw input records that failed mapping or validation.
        errors: Human-readable error details for debugging and run reporting.
        metrics: Summary counts for orchestration and run metadata.
    """

    records: List[Dict[str, Any]]
    rejected_records: List[Dict[str, Any]]
    errors: List[str]
    metrics: Dict[str, Any]


ISO_8601_DURATION_PATTERN = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?$"
)

ISO_8601_TIMESTAMP_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)

# This pipeline targets YouTube Shorts; enforce domain-specific constraints.
ALLOWED_DURATION_BUCKETS = {"short"}
SHORTS_MAX_DURATION_SECONDS = 60


def parse_iso8601_duration_to_seconds(duration_iso8601: Optional[str]) -> Optional[int]:
    """
    Parse an ISO 8601 duration string into total seconds.

    Returns None when input is missing, not a string, or does not match
    the supported ISO 8601 subset used by YouTube API durations.

    :param duration_iso8601: A string like "PT3M10S" representing a duration.
    :return: Total duration in seconds, or None if input is invalid.
    """

    if duration_iso8601 is None:
        return None
    if not isinstance(duration_iso8601, str):
        return None

    match = ISO_8601_DURATION_PATTERN.match(duration_iso8601)
    if not match:
        return None

    days = int(match.group("days") or 0)
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    seconds = int(match.group("seconds") or 0)

    # Reject empty durations like "P" or "PT" where no unit is present.
    if days == 0 and hours == 0 and minutes == 0 and seconds == 0:
        return None

    return (days * 24 * 60 * 60) + (hours * 60 * 60) + (minutes * 60) + seconds


def normalize_optional_non_negative_int(value: Any) -> Optional[int]:
    """Normalize optional numeric values from API payloads.

    Policy:
    - Missing or empty values become None.
    - Valid non-negative integers become int.
    - Invalid or negative values become None.

    :param value: The input value to normalize, often from API payloads.
    :return: An int if valid non-negative integer, or None otherwise.
    """

    if value is None:
        return None

    if isinstance(value, bool):
        return None

    if isinstance(value, str):
        value = value.strip()
        if value == "":
            return None
        if not value.isdigit():
            return None
        return int(value)

    if isinstance(value, int):
        return value if value >= 0 else None

    return None


def coerce_optional_non_negative_int_for_validation(value: Any) -> Tuple[Optional[int], bool]:
    """Coerce optional numeric value and report whether coercion is valid.

    Returns a tuple of (coerced_value, is_valid). Missing values are treated
    as valid and coerced to None.
    """

    if value is None:
        return None, True
    if isinstance(value, bool):
        return None, False

    if isinstance(value, str):
        stripped = value.strip()
        if stripped == "":
            return None, True
        if not stripped.isdigit():
            return None, False
        return int(stripped), True

    if isinstance(value, int):
        return (value, True) if value >= 0 else (None, False)

    return None, False


def is_strict_iso8601_timestamp(value: Any) -> bool:
    """Return True when value is a strict ISO 8601 timestamp string.

    Accepted examples:
    - 2026-03-22T12:34:56Z
    - 2026-03-22T12:34:56.123456+00:00

    :param value: The value to check.
    :return: True if value is a strict ISO 8601 timestamp string, False otherwise.
    """

    if not isinstance(value, str):
        return False

    if not ISO_8601_TIMESTAMP_PATTERN.match(value):
        return False

    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False

    return True


def map_extract_record_to_canonical(extract_record: Dict[str, Any]) -> Dict[str, Any]:
    """
    Map one extract-layer record into the canonical video schema.

    Expected extract input shape (from extractor):
        {
            "run_id": str,
            "extracted_at": str,
            "source": str,
            "hashtag": str,
            "duration_bucket": str,
            "video_id": str,
            "payload": {... YouTube videos.list item ...}
        }

    :param extract_record: A single record from the extractor output.
    :return: A dictionary conforming to the canonical video schema.
    """

    # Validate top-level fields expected from the extractor before mapping.
    payload_value = extract_record.get("payload")
    if not isinstance(payload_value, dict):
        raise ValueError(f"invalid extract record: missing or non-dict payload: {payload_value}")
    payload: Dict[str, Any] = extract_record.get("payload", {})

    snippet_value = payload.get("snippet")
    if not isinstance(snippet_value, dict):
        raise ValueError(f"invalid payload: missing or non-dict snippet: {snippet_value}")
    snippet: Dict[str, Any] = payload.get("snippet", {})
    
    content_details_value = payload.get("contentDetails")
    if content_details_value is not None and not isinstance(content_details_value, dict):
        raise ValueError(f"invalid payload: contentDetails is non-dict: {content_details_value}")
    content_details: Dict[str, Any] = payload.get("contentDetails", {})

    statistics_value = payload.get("statistics")
    if statistics_value is not None and not isinstance(statistics_value, dict):
        raise ValueError(f"invalid payload: statistics is non-dict: {statistics_value}")
    statistics: Dict[str, Any] = payload.get("statistics", {})

    duration_iso8601 = content_details.get("duration")

    canonical_record: Dict[str, Any] = {
        "video_id": extract_record.get("video_id") or payload.get("id"),
        "channel_id": snippet.get("channelId"),
        "channel_title": snippet.get("channelTitle"),
        "title": snippet.get("title"),
        "description": snippet.get("description"),
        "published_at": snippet.get("publishedAt"),
        "duration_iso8601": duration_iso8601,
        "duration_seconds": parse_iso8601_duration_to_seconds(duration_iso8601),
        "view_count": normalize_optional_non_negative_int(statistics.get("viewCount")),
        "like_count": normalize_optional_non_negative_int(statistics.get("likeCount")),
        "comment_count": normalize_optional_non_negative_int(statistics.get("commentCount")),
        "hashtag": extract_record.get("hashtag"),
        "duration_bucket": extract_record.get("duration_bucket"),
        "source": extract_record.get("source"),
        "run_id": extract_record.get("run_id"),
        "extracted_at": extract_record.get("extracted_at"),
    }

    return canonical_record


def validate_canonical_video_record(record: Dict[str, Any]) -> List[str]:
    """Validate required canonical fields and simple type expectations.

    :param record: A canonical video record to validate.
    :return: A list of error messages; empty if record is valid.
    """

    errors: List[str] = []

    # Required field checks for minimum data integrity in Silver layer.
    required_fields = ["video_id", "published_at", "run_id", "extracted_at"]
    for field_name in required_fields:
        if not record.get(field_name):
            errors.append(f"missing required field: {field_name}")

    # Enforce strict ISO 8601 datetime format for timestamp fields.
    timestamp_fields = ["published_at", "extracted_at"]
    for field_name in timestamp_fields:
        value = record.get(field_name)
        if value and not is_strict_iso8601_timestamp(value):
            errors.append(f"invalid ISO 8601 timestamp: {field_name}")

    # Coerce numeric fields and validate non-negative range constraints.
    numeric_fields = ["duration_seconds", "view_count", "like_count", "comment_count"]
    for field_name in numeric_fields:
        coerced_value, is_valid = coerce_optional_non_negative_int_for_validation(
            record.get(field_name)
        )
        if not is_valid:
            errors.append(f"invalid non-negative integer: {field_name}")
            continue
        record[field_name] = coerced_value

    # Domain constraints for shorts-only ingestion.
    duration_bucket = record.get("duration_bucket")
    if duration_bucket not in ALLOWED_DURATION_BUCKETS:
        errors.append("invalid duration_bucket: expected one of ['short']")

    duration_seconds = record.get("duration_seconds")
    if isinstance(duration_seconds, int) and duration_seconds > SHORTS_MAX_DURATION_SECONDS:
        errors.append(
            f"invalid shorts duration: duration_seconds must be <= {SHORTS_MAX_DURATION_SECONDS}"
        )

    return errors


def _is_nullish(value: Any) -> bool:
    """Return True for values considered null in diagnostics."""

    return value is None or (isinstance(value, str) and value.strip() == "")


def build_per_hashtag_counts(records: List[Dict[str, Any]]) -> Dict[str, int]:
    """Build output record counts grouped by hashtag."""

    counts: Dict[str, int] = {}
    for record in records:
        hashtag = record.get("hashtag")
        key = hashtag if isinstance(hashtag, str) and hashtag.strip() else "__missing__"
        counts[key] = counts.get(key, 0) + 1
    return counts


def build_null_diagnostics(records: List[Dict[str, Any]]) -> Tuple[Dict[str, int], Dict[str, float]]:
    """Build null count/rate diagnostics over canonical fields for output records."""

    total = len(records)
    null_counts: Dict[str, int] = {}
    null_rates: Dict[str, float] = {}

    for field_name in CANONICAL_VIDEO_FIELDS:
        count = 0
        for record in records:
            if _is_nullish(record.get(field_name)):
                count += 1
        null_counts[field_name] = count
        null_rates[field_name] = (count / total) if total else 0.0

    return null_counts, null_rates


def transform_extract_records(
    extract_records: List[Dict[str, Any]], schema_version: Optional[str] = None
) -> TransformResult:
    """Transform a list of extract records into canonical video records.

    This function is the main entrypoint for transform stage orchestration.

    """

    transformed: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []
    errors: List[str] = []
    seen_video_ids: set[str] = set()
    duplicates_dropped = 0

    for idx, extract_record in enumerate(extract_records):
        try:
            canonical_record = map_extract_record_to_canonical(extract_record)
            record_errors = validate_canonical_video_record(canonical_record)
        except ValueError as exc:
            rejected.append(extract_record)
            errors.append(f"record_index={idx}: {exc}")
            continue

        if record_errors:
            rejected.append(extract_record)
            for err in record_errors:
                errors.append(f"record_index={idx}: {err}")
            continue

        video_id = canonical_record.get("video_id")
        if isinstance(video_id, str) and video_id in seen_video_ids:
            rejected.append(extract_record)
            duplicates_dropped += 1
            errors.append(f"record_index={idx}: duplicate video_id: {video_id}")
            continue

        if isinstance(video_id, str):
            seen_video_ids.add(video_id)

        if schema_version:
            canonical_record["schema_version"] = schema_version

        transformed.append(canonical_record)

    per_hashtag_output_counts = build_per_hashtag_counts(transformed)
    null_counts_by_field, null_rates_by_field = build_null_diagnostics(transformed)

    metrics: Dict[str, Any] = {
        "input_records": len(extract_records),
        "output_records": len(transformed),
        "rejected_records": len(rejected),
        "error_count": len(errors),
        "duplicates_dropped": duplicates_dropped,
        "schema_version": schema_version,
        "per_hashtag_output_counts": per_hashtag_output_counts,
        "null_counts_by_field": null_counts_by_field,
        "null_rates_by_field": null_rates_by_field,
    }

    return TransformResult(
        records=transformed,
        rejected_records=rejected,
        errors=errors,
        metrics=metrics,
    )


def transform_extract_batch(extract_batch: Dict[str, Any]) -> TransformResult:
    """Transform helper for extractor batch objects serialized as dictionaries.

    Expected input shape:
        {
            "schema_version": str,  # optional
            "records": [...],
            "raw_payloads": [...],
            "metrics": {...}
        }

    This wrapper keeps orchestration code simple by accepting a batch-like dict.
    """

    extract_records: List[Dict[str, Any]] = extract_batch.get("records", [])
    schema_version: Optional[str] = extract_batch.get("schema_version")
    return transform_extract_records(extract_records, schema_version=schema_version)


def main() -> None:
    parser = argparse.ArgumentParser(description="Transform YouTube video extract batches")
    parser.add_argument(
        "--extract-output-json",
        required=True,
        help="Path to JSON containing extract output (batch or orchestrator payload)",
    )
    parser.add_argument(
        "--schema-version",
        default=None,
        help="Optional schema version stamp for direct batch transform mode",
    )
    args = parser.parse_args()

    with open(args.extract_output_json, "r", encoding="utf-8") as handle:
        payload = json.load(handle)

    result: TransformResult
    if isinstance(payload, dict) and "video_batches" in payload:
        # Local import avoids circular import during module initialization.
        from pipeline.transform.orchestrator import run_transform_pipeline

        orchestrated = run_transform_pipeline(
            video_extract_batches=payload.get("video_batches", []),
            comment_extract_batches=payload.get("comment_batches", []),
            include_gold=False,
        )
        result = orchestrated["video_silver_result"]
    else:
        if not isinstance(payload, dict):
            raise ValueError("extract output payload must be a dictionary")
        if args.schema_version:
            payload["schema_version"] = args.schema_version
        result = transform_extract_batch(payload)

    print(
        "Video transform summary: "
        f"input_records={result.metrics.get('input_records', 0)} "
        f"output_records={result.metrics.get('output_records', 0)} "
        f"rejected_records={result.metrics.get('rejected_records', 0)} "
        f"error_count={result.metrics.get('error_count', 0)}"
    )


if __name__ == "__main__":
    main()
