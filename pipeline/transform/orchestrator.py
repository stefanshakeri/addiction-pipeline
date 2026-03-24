#!/usr/bin/env python3
"""Orchestrates silver and optional gold transforms."""

from __future__ import annotations

from typing import Any, Dict, List

from pipeline.transform.common_transform_utils import (
    flatten_video_extract_batches,
    merge_comment_transform_results,
    summarize_comment_transform_results,
)
from pipeline.transform.youtube_comment_gold_transform import transform_silver_to_gold
from pipeline.transform.youtube_comment_transform import (
    TransformResult as CommentTransformResult,
    transform_extract_comment_batch,
)
from pipeline.transform.youtube_video_transform import transform_extract_records


def run_transform_pipeline(
    video_extract_batches: List[Any],
    comment_extract_batches: List[Any],
    include_gold: bool = False,
) -> Dict[str, Any]:
    """Run silver transforms and optional gold aggregation transform."""

    video_extract_records = flatten_video_extract_batches(video_extract_batches)
    video_silver_result = transform_extract_records(video_extract_records)

    comment_silver_results = [
        transform_extract_comment_batch(batch)
        for batch in comment_extract_batches
    ]

    merged_comment_results = merge_comment_transform_results(comment_silver_results)
    comment_records = merged_comment_results["records"]
    comment_rejected = merged_comment_results["rejected_records"]
    comment_errors = merged_comment_results["errors"]

    comment_metrics = summarize_comment_transform_results(comment_silver_results)
    comment_silver_result = CommentTransformResult(
        records=comment_records,
        rejected_records=comment_rejected,
        errors=comment_errors,
        metrics=comment_metrics,
    )

    comment_gold_users = transform_silver_to_gold(comment_records) if include_gold else []

    return {
        "video_silver_result": video_silver_result,
        "comment_silver_result": comment_silver_result,
        "comment_gold_users": comment_gold_users,
    }
