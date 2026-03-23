#!/usr/bin/env python3
"""Transform layer skeleton for YouTube video records.

"""

from dataclasses import dataclass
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


def map_extract_record_to_canonical(extract_record: Dict[str, Any]) -> Dict[str, Any]:
    """Map one extract-layer record into the canonical video schema.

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

    TODO:
    - Pull nested values from payload.snippet/contentDetails/statistics.
    - Parse ISO 8601 duration into integer seconds.
    - Normalize missing numeric fields to None or 0 (policy decision).
    - Keep this function pure (no I/O, no logging side effects).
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

    # Placeholder mapping. Replace with concrete field extraction rules.
    canonical_record: Dict[str, Any] = {
        "video_id": extract_record.get("video_id") or payload.get("id"),
        "channel_id": snippet.get("channelId"),
        "channel_title": snippet.get("channelTitle"),
        "title": snippet.get("title"),
        "description": snippet.get("description"),
        "published_at": snippet.get("publishedAt"),
        "duration_iso8601": content_details.get("duration"),
        "duration_seconds": None,  # TODO: derive from duration_iso8601.
        "view_count": statistics.get("viewCount"),
        "like_count": statistics.get("likeCount"),
        "comment_count": statistics.get("commentCount"),
        "hashtag": extract_record.get("hashtag"),
        "duration_bucket": extract_record.get("duration_bucket"),
        "source": extract_record.get("source"),
        "run_id": extract_record.get("run_id"),
        "extracted_at": extract_record.get("extracted_at"),
    }

    return canonical_record


def validate_canonical_video_record(record: Dict[str, Any]) -> List[str]:
    """Validate required canonical fields and simple type expectations.

    Returns:
        List of validation error messages. Empty list means valid.

    TODO:
    - Add strict timestamp validation (ISO 8601).
    - Add numeric type coercion and range checks.
    - Add domain constraints (allowed duration buckets, etc.).
    """

    errors: List[str] = []

    # Required field checks for minimum data integrity in Silver layer.
    required_fields = ["video_id", "published_at", "run_id", "extracted_at"]
    for field_name in required_fields:
        if not record.get(field_name):
            errors.append(f"missing required field: {field_name}")

    return errors


def transform_extract_records(extract_records: List[Dict[str, Any]]) -> TransformResult:
    """Transform a list of extract records into canonical video records.

    This function is the main entrypoint for transform stage orchestration.

    TODO:
    - Add deterministic deduping by video_id.
    - Add optional schema version stamping.
    - Add richer metrics (per-hashtag counts, null-rate diagnostics).
    """

    transformed: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []
    errors: List[str] = []

    for idx, extract_record in enumerate(extract_records):
        canonical_record = map_extract_record_to_canonical(extract_record)
        record_errors = validate_canonical_video_record(canonical_record)

        if record_errors:
            rejected.append(extract_record)
            for err in record_errors:
                errors.append(f"record_index={idx}: {err}")
            continue

        transformed.append(canonical_record)

    metrics: Dict[str, Any] = {
        "input_records": len(extract_records),
        "output_records": len(transformed),
        "rejected_records": len(rejected),
        "error_count": len(errors),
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
            "records": [...],
            "raw_payloads": [...],
            "metrics": {...}
        }

    This wrapper keeps orchestration code simple by accepting a batch-like dict.
    """

    extract_records: List[Dict[str, Any]] = extract_batch.get("records", [])
    return transform_extract_records(extract_records)
