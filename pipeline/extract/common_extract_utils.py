#!/usr/bin/env python3
"""Shared helpers for extract orchestration."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List


def collect_unique_video_ids(video_extract_batches: Iterable[Any]) -> List[str]:
    """Collect unique video IDs from one or more video extract batches."""

    seen: set[str] = set()
    video_ids: List[str] = []

    for batch in video_extract_batches:
        records = getattr(batch, "records", None)
        if records is None and isinstance(batch, dict):
            records = batch.get("records", [])
        if not isinstance(records, list):
            continue

        for record in records:
            if not isinstance(record, dict):
                continue
            video_id = record.get("video_id")
            if isinstance(video_id, str) and video_id and video_id not in seen:
                seen.add(video_id)
                video_ids.append(video_id)

    return video_ids


def build_comment_extract_config_from_video_config(
    video_config: Any,
    youtube_api_key: str,
    comment_extract_config_type: Any,
) -> Any:
    """Create comment extractor config aligned to video extraction run metadata."""

    run_id = getattr(video_config, "run_id", "")
    extracted_at = getattr(video_config, "extracted_at", "")

    return comment_extract_config_type(
        youtube_api_key=youtube_api_key,
        run_id=run_id,
        extracted_at=extracted_at,
    )


def summarize_extract_batches(video_batches: List[Any], comment_batches: List[Any]) -> Dict[str, Any]:
    """Build high-level extraction summary metrics."""

    total_video_records = 0
    for batch in video_batches:
        records = getattr(batch, "records", None)
        if records is None and isinstance(batch, dict):
            records = batch.get("records", [])
        if isinstance(records, list):
            total_video_records += len(records)

    total_comment_records = 0
    for batch in comment_batches:
        record = getattr(batch, "record", None)
        if record is None and isinstance(batch, dict):
            record = batch.get("record", {})
        if isinstance(record, dict):
            comments = record.get("comments", [])
            if isinstance(comments, list):
                total_comment_records += len(comments)

    return {
        "video_batches": len(video_batches),
        "comment_batches": len(comment_batches),
        "video_records": total_video_records,
        "comment_records": total_comment_records,
    }
