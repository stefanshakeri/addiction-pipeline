#!/usr/bin/env python3
"""Gold analytical loader linking video and comment datasets by video_id."""

from __future__ import annotations

from typing import Any, Dict, List

import pandas as pd

from pipeline.load.common_load_utils import (
    LoadConfig,
    build_dataset_partition_path,
    derive_run_date,
    is_already_loaded,
    materialize_records,
    prepare_partition_dir,
    write_json_sidecar,
)


def load_video_comment_gold_features(
    video_records: List[Dict[str, Any]],
    comment_records: List[Dict[str, Any]],
    run_id: str,
    extracted_at: str,
    config: LoadConfig = LoadConfig(),
) -> Dict[str, Any]:
    """Join video and comment records by video_id and persist feature-ready gold dataset."""

    run_date = derive_run_date(extracted_at)
    output_dir = build_dataset_partition_path(
        config, "gold", "youtube_video_comment_features", run_date, run_id
    )

    if is_already_loaded(output_dir) and not config.overwrite:
        return {
            "status": "skipped",
            "reason": "video-comment gold features already loaded for run_id",
            "run_id": run_id,
            "extracted_at": extracted_at,
            "run_date": run_date,
        }

    prepare_partition_dir(output_dir, overwrite=config.overwrite)

    video_rows = materialize_records(video_records)
    comment_rows = materialize_records(comment_records)

    video_df = pd.DataFrame(video_rows)
    comment_df = pd.DataFrame(comment_rows)

    if video_df.empty:
        raise ValueError("video_records must contain at least one row")

    if comment_df.empty:
        # Persist an empty feature table with expected columns for predictable downstream reads.
        empty_df = pd.DataFrame(
            columns=[
                "video_id",
                "title",
                "channel_title",
                "published_at",
                "view_count",
                "like_count_video",
                "comment_count_video",
                "comment_id",
                "author",
                "text",
                "like_count_comment",
                "comment_published_at",
                "hashtag",
                "comments_by_author_on_video",
                "video_comments_loaded",
                "video_comment_likes_loaded",
            ]
        )
        empty_path = output_dir / "video_comment_features.parquet"
        empty_df.to_parquet(empty_path, index=False, compression=config.compression)
        diagnostics = write_json_sidecar(
            payload={
                "run_id": run_id,
                "extracted_at": extracted_at,
                "run_date": run_date,
                "video_rows": int(len(video_df.index)),
                "comment_rows": 0,
                "joined_rows": 0,
                "unmatched_comment_rows": 0,
            },
            partition_dir=output_dir,
            file_name="diagnostics.json",
        )
        return {
            "status": "loaded",
            "run_id": run_id,
            "extracted_at": extracted_at,
            "run_date": run_date,
            "dataset": {"path": str(empty_path), "rows": 0, "columns": list(empty_df.columns)},
            "diagnostics_path": diagnostics,
        }

    joined_df = comment_df.merge(
        video_df,
        on="video_id",
        how="left",
        suffixes=("_comment", "_video"),
    )

    unmatched_comment_rows = int(joined_df["title"].isna().sum()) if "title" in joined_df else 0
    feature_df = joined_df[joined_df["title"].notna()].copy() if "title" in joined_df else joined_df.copy()

    if not feature_df.empty:
        feature_df["comments_by_author_on_video"] = (
            feature_df.groupby(["video_id", "author"]) ["comment_id"].transform("count")
        )
        feature_df["video_comments_loaded"] = feature_df.groupby("video_id")["comment_id"].transform("count")
        feature_df["video_comment_likes_loaded"] = (
            feature_df.groupby("video_id")["like_count_comment"].transform("sum")
            if "like_count_comment" in feature_df
            else 0
        )

    selected_columns = [
        "video_id",
        "title",
        "channel_title",
        "published_at_video",
        "view_count",
        "like_count_video",
        "comment_count_video",
        "comment_id",
        "author",
        "text",
        "like_count_comment",
        "published_at_comment",
        "hashtag",
        "comments_by_author_on_video",
        "video_comments_loaded",
        "video_comment_likes_loaded",
    ]

    renamed_columns = {
        "published_at_video": "published_at",
        "published_at_comment": "comment_published_at",
    }

    existing_columns = [column for column in selected_columns if column in feature_df.columns]
    feature_df = feature_df[existing_columns].rename(columns=renamed_columns)

    output_path = output_dir / "video_comment_features.parquet"
    feature_df.to_parquet(output_path, index=False, compression=config.compression)

    diagnostics = write_json_sidecar(
        payload={
            "run_id": run_id,
            "extracted_at": extracted_at,
            "run_date": run_date,
            "video_rows": int(len(video_df.index)),
            "comment_rows": int(len(comment_df.index)),
            "joined_rows": int(len(feature_df.index)),
            "unmatched_comment_rows": unmatched_comment_rows,
        },
        partition_dir=output_dir,
        file_name="diagnostics.json",
    )

    return {
        "status": "loaded",
        "run_id": run_id,
        "extracted_at": extracted_at,
        "run_date": run_date,
        "dataset": {
            "path": str(output_path),
            "rows": int(len(feature_df.index)),
            "columns": list(feature_df.columns),
        },
        "diagnostics_path": diagnostics,
    }
