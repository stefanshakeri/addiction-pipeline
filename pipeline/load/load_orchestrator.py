#!/usr/bin/env python3
"""Orchestration helpers for bronze, silver, and gold loads."""

from __future__ import annotations

from typing import Any, Dict, List

from pipeline.load.common_load_utils import LoadConfig
from pipeline.load.youtube_comment_bronze_load import load_comment_bronze_batch
from pipeline.load.youtube_comment_gold_load import load_comment_gold_users
from pipeline.load.youtube_comment_silver_load import load_comment_silver_result
from pipeline.load.youtube_video_bronze_load import load_video_bronze_batch
from pipeline.load.youtube_video_comment_gold_load import load_video_comment_gold_features
from pipeline.load.youtube_video_silver_load import load_video_silver_result


def load_bronze(
    video_extract_batch: Any,
    comment_extract_batch: Any,
    config: LoadConfig = LoadConfig(),
) -> Dict[str, Any]:
    """Load bronze datasets for videos and comments."""

    return {
        "video": load_video_bronze_batch(video_extract_batch, config=config),
        "comment": load_comment_bronze_batch(comment_extract_batch, config=config),
    }


def load_silver(
    video_transform_result: Any,
    comment_transform_result: Any,
    config: LoadConfig = LoadConfig(),
) -> Dict[str, Any]:
    """Load silver canonical datasets for videos and comments."""

    return {
        "video": load_video_silver_result(video_transform_result, config=config),
        "comment": load_comment_silver_result(comment_transform_result, config=config),
    }


def load_gold(
    user_aggregates: List[Any],
    video_silver_records: List[Dict[str, Any]],
    comment_silver_records: List[Dict[str, Any]],
    run_id: str,
    extracted_at: str,
    config: LoadConfig = LoadConfig(),
) -> Dict[str, Any]:
    """Load gold user aggregates and gold joined video-comment features."""

    return {
        "comment_users": load_comment_gold_users(
            user_aggregates=user_aggregates,
            run_id=run_id,
            extracted_at=extracted_at,
            config=config,
        ),
        "video_comment_features": load_video_comment_gold_features(
            video_records=video_silver_records,
            comment_records=comment_silver_records,
            run_id=run_id,
            extracted_at=extracted_at,
            config=config,
        ),
    }
