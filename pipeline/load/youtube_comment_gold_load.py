#!/usr/bin/env python3
"""Gold loader for high-quality user aggregates from comment gold transform."""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from typing import Any, Dict, Iterable, List

from pipeline.load.common_load_utils import (
    LoadConfig,
    build_dataset_partition_path,
    derive_run_date,
    is_already_loaded,
    prepare_partition_dir,
    write_json_sidecar,
    write_records_parquet,
)


def _normalize_user_aggregate_row(user_aggregate: Any) -> Dict[str, Any]:
    if isinstance(user_aggregate, dict):
        return user_aggregate
    if is_dataclass(user_aggregate) and not isinstance(user_aggregate, type):
        return asdict(user_aggregate)
    raise TypeError(f"expected dict or dataclass-like user aggregate, got {type(user_aggregate)}")


def _flatten_user_aggregates(user_aggregates: Iterable[Any]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []

    for aggregate in user_aggregates:
        row = _normalize_user_aggregate_row(aggregate)
        author = row.get("author")
        total_likes = row.get("total_likes", 0)
        comments = row.get("comments", []) if isinstance(row.get("comments"), list) else []

        if not comments:
            rows.append(
                {
                    "author": author,
                    "total_likes": total_likes,
                    "video_id": None,
                    "title": None,
                    "comment_text": None,
                    "comment_count": 0,
                }
            )
            continue

        for comment in comments:
            if not isinstance(comment, dict):
                continue
            for key, text in comment.items():
                video_id = None
                title = None
                if isinstance(key, tuple) and len(key) == 2:
                    video_id, title = key
                elif isinstance(key, str):
                    video_id = key

                rows.append(
                    {
                        "author": author,
                        "total_likes": total_likes,
                        "video_id": video_id,
                        "title": title,
                        "comment_text": text,
                        "comment_count": len(comments),
                    }
                )

    return rows


def load_comment_gold_users(
    user_aggregates: List[Any],
    run_id: str,
    extracted_at: str,
    config: LoadConfig = LoadConfig(),
) -> Dict[str, Any]:
    """Persist user-level gold comments as flattened rows for analytics use."""

    run_date = derive_run_date(extracted_at)
    output_dir = build_dataset_partition_path(
        config, "gold", "youtube_comment_user_aggregates", run_date, run_id
    )

    if is_already_loaded(output_dir) and not config.overwrite:
        return {
            "status": "skipped",
            "reason": "comment gold users already loaded for run_id",
            "run_id": run_id,
            "extracted_at": extracted_at,
            "run_date": run_date,
        }

    prepare_partition_dir(output_dir, overwrite=config.overwrite)
    rows = _flatten_user_aggregates(user_aggregates)

    write_summary = write_records_parquet(
        records=rows,
        partition_dir=output_dir,
        file_stem="user_comments",
        compression=config.compression,
        columns=["author", "total_likes", "comment_count", "video_id", "title", "comment_text"],
    )

    diagnostics_path = write_json_sidecar(
        payload={
            "run_id": run_id,
            "extracted_at": extracted_at,
            "run_date": run_date,
            "input_user_aggregates": len(user_aggregates),
            "output_rows": write_summary["rows"],
        },
        partition_dir=output_dir,
        file_name="diagnostics.json",
    )

    return {
        "status": "loaded",
        "run_id": run_id,
        "extracted_at": extracted_at,
        "run_date": run_date,
        "dataset": write_summary,
        "diagnostics_path": diagnostics_path,
    }
