#!/usr/bin/env python3
"""End-to-end ETL runner for extract, transform, and load stages."""

from __future__ import annotations

import argparse
from typing import Any, Dict, List

from pipeline.extract.orchestrator import run_extract_pipeline
from pipeline.load import (
    LoadConfig,
    load_comment_bronze_batch,
    load_comment_gold_users,
    load_comment_silver_result,
    load_video_bronze_batch,
    load_video_comment_gold_features,
    load_video_silver_result,
)
from pipeline.transform.orchestrator import run_transform_pipeline


def run_etl(
    hashtags: List[str],
    hashtags_csv: str | None,
    page_limit: int,
    include_comments: bool,
    max_comments_per_video: int,
    max_comments_total_per_video: int,
    include_gold_llm_filter: bool,
    data_root: str,
    overwrite: bool,
) -> Dict[str, Any]:
    """Run ETL end-to-end and return stage summaries."""

    extract_result = run_extract_pipeline(
        hashtags=hashtags,
        hashtags_csv=hashtags_csv,
        page_limit=page_limit,
        include_comments=include_comments,
        max_comments_per_video=max_comments_per_video,
        max_comments_total_per_video=max_comments_total_per_video,
    )

    transform_result = run_transform_pipeline(
        video_extract_batches=extract_result["video_batches"],
        comment_extract_batches=extract_result["comment_batches"],
        include_gold=include_gold_llm_filter,
    )

    load_config = LoadConfig(root_dir=data_root, overwrite=overwrite)

    bronze_video_results = [
        load_video_bronze_batch(batch, config=load_config)
        for batch in extract_result["video_batches"]
    ]
    bronze_comment_results = [
        load_comment_bronze_batch(batch, config=load_config)
        for batch in extract_result["comment_batches"]
    ]

    video_silver_result = transform_result["video_silver_result"]
    comment_silver_result = transform_result["comment_silver_result"]
    silver_video_load = load_video_silver_result(video_silver_result, config=load_config)
    silver_comment_load = load_comment_silver_result(comment_silver_result, config=load_config)

    run_id = extract_result["run_id"]
    extracted_at = extract_result["extracted_at"]

    gold_user_load = load_comment_gold_users(
        user_aggregates=transform_result["comment_gold_users"],
        run_id=run_id,
        extracted_at=extracted_at,
        config=load_config,
    )
    gold_joined_load = load_video_comment_gold_features(
        video_records=video_silver_result.records,
        comment_records=comment_silver_result.records,
        run_id=run_id,
        extracted_at=extracted_at,
        config=load_config,
    )

    return {
        "extract": extract_result,
        "transform": {
            "video_silver_records": len(video_silver_result.records),
            "comment_silver_records": len(comment_silver_result.records),
            "comment_gold_users": len(transform_result["comment_gold_users"]),
        },
        "load": {
            "bronze_video_batches": len(bronze_video_results),
            "bronze_comment_batches": len(bronze_comment_results),
            "silver_video": silver_video_load.get("status"),
            "silver_comment": silver_comment_load.get("status"),
            "gold_users": gold_user_load.get("status"),
            "gold_video_comment": gold_joined_load.get("status"),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run full ETL: extract -> transform -> load")
    parser.add_argument("--hashtags", nargs="+", help="Hashtags without #")
    parser.add_argument(
        "--hashtags-csv",
        help="Path to a single-column CSV containing hashtags",
    )
    parser.add_argument("--page-limit", type=int, default=1)
    parser.add_argument("--skip-comments", action="store_true")
    parser.add_argument("--max-comments-per-video", type=int, default=100)
    parser.add_argument("--max-comments-total-per-video", type=int, default=10000)
    parser.add_argument(
        "--include-gold-llm-filter",
        action="store_true",
        help="Enable LLM quality filtering in comment gold transform",
    )
    parser.add_argument("--data-root", default="data")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    summary = run_etl(
        hashtags=args.hashtags or [],
        hashtags_csv=args.hashtags_csv,
        page_limit=max(1, args.page_limit),
        include_comments=not args.skip_comments,
        max_comments_per_video=max(1, args.max_comments_per_video),
        max_comments_total_per_video=max(1, args.max_comments_total_per_video),
        include_gold_llm_filter=args.include_gold_llm_filter,
        data_root=args.data_root,
        overwrite=args.overwrite,
    )

    print(
        "ETL completed: "
        f"video_silver={summary['transform']['video_silver_records']} "
        f"comment_silver={summary['transform']['comment_silver_records']} "
        f"gold_users={summary['transform']['comment_gold_users']} "
        f"gold_join_status={summary['load']['gold_video_comment']}"
    )


if __name__ == "__main__":
    main()
