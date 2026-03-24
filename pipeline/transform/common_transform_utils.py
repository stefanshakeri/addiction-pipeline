#!/usr/bin/env python3
"""Shared helpers for transform orchestration."""

from __future__ import annotations

from typing import Any, Dict, List


def flatten_video_extract_batches(video_batches: List[Any]) -> List[Dict[str, Any]]:
    """Flatten extract video batches into one list of extract records."""

    flattened: List[Dict[str, Any]] = []
    for batch in video_batches:
        records = getattr(batch, "records", None)
        if records is None and isinstance(batch, dict):
            records = batch.get("records", [])
        if not isinstance(records, list):
            continue
        for record in records:
            if isinstance(record, dict):
                flattened.append(record)

    return flattened


def summarize_comment_transform_results(comment_results: List[Any]) -> Dict[str, Any]:
    """Aggregate basic metrics across per-video comment transform results."""

    input_comments = 0
    output_comments = 0
    rejected_comments = 0
    error_count = 0
    duplicates_dropped = 0

    for result in comment_results:
        metrics = getattr(result, "metrics", None)
        if metrics is None and isinstance(result, dict):
            metrics = result.get("metrics", {})
        if not isinstance(metrics, dict):
            continue

        input_comments += int(metrics.get("input_comments", 0))
        output_comments += int(metrics.get("output_comments", 0))
        rejected_comments += int(metrics.get("rejected_comments", 0))
        error_count += int(metrics.get("error_count", 0))
        duplicates_dropped += int(metrics.get("duplicates_dropped", 0))

    return {
        "input_comments": input_comments,
        "output_comments": output_comments,
        "rejected_comments": rejected_comments,
        "error_count": error_count,
        "duplicates_dropped": duplicates_dropped,
    }


def merge_comment_transform_results(comment_results: List[Any]) -> Dict[str, Any]:
    """Merge comment transform outputs into flattened records/rejections/errors."""

    records: List[Dict[str, Any]] = []
    rejected_records: List[Dict[str, Any]] = []
    errors: List[str] = []

    for result in comment_results:
        result_records = getattr(result, "records", None)
        result_rejected = getattr(result, "rejected_records", None)
        result_errors = getattr(result, "errors", None)

        if isinstance(result, dict):
            if result_records is None:
                result_records = result.get("records", [])
            if result_rejected is None:
                result_rejected = result.get("rejected_records", [])
            if result_errors is None:
                result_errors = result.get("errors", [])

        if isinstance(result_records, list):
            records.extend([row for row in result_records if isinstance(row, dict)])
        if isinstance(result_rejected, list):
            rejected_records.extend([row for row in result_rejected if isinstance(row, dict)])
        if isinstance(result_errors, list):
            errors.extend([error for error in result_errors if isinstance(error, str)])

    return {
        "records": records,
        "rejected_records": rejected_records,
        "errors": errors,
    }
