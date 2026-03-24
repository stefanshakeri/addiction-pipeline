#!/usr/bin/env python3
"""Shared helpers for extract orchestration."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Dict, Iterable, List


def normalize_hashtags(hashtags: Iterable[str]) -> List[str]:
    """Normalize hashtags by stripping whitespace/# and deduplicating order-preserving."""

    seen: set[str] = set()
    normalized: List[str] = []

    for raw_value in hashtags:
        if not isinstance(raw_value, str):
            continue
        candidate = raw_value.strip()
        if not candidate:
            continue
        if candidate.startswith("#"):
            candidate = candidate[1:].strip()
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        normalized.append(candidate)

    return normalized


def load_hashtags_from_csv(csv_path: str) -> List[str]:
    """Load hashtags from a single-column CSV (header optional)."""

    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"hashtags csv path does not exist: {csv_path}")

    raw_hashtags: List[str] = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        for row in reader:
            if not row:
                continue
            first_cell = row[0].strip()
            if not first_cell:
                continue
            raw_hashtags.append(first_cell)

    hashtags = normalize_hashtags(raw_hashtags)
    if hashtags and hashtags[0].lower() in {"hashtag", "hashtags"}:
        hashtags = normalize_hashtags(hashtags[1:])

    return hashtags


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
