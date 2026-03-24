#!/usr/bin/env python3
"""Orchestrates extraction for videos and linked comments."""

from __future__ import annotations

import argparse
from typing import Any, Dict, List

from pipeline.extract.common_extract_utils import (
    build_comment_extract_config_from_video_config,
    collect_unique_video_ids,
    load_hashtags_from_csv,
    normalize_hashtags,
    summarize_extract_batches,
)
from pipeline.extract.youtube_comment_search import (
    ExtractConfig as CommentExtractConfig,
    extract_comments_for_video_id,
)
from pipeline.extract.youtube_video_search import (
    build_extract_config_from_env,
    build_youtube_client,
    extract_videos_for_hashtag,
)


def run_extract_pipeline(
    hashtags: List[str],
    hashtags_csv: str | None = None,
    page_limit: int = 1,
    include_comments: bool = True,
    max_comments_per_video: int = 100,
    max_comments_total_per_video: int = 10000,
) -> Dict[str, Any]:
    """Run extraction stage for provided hashtags and optional per-video comments."""

    combined_hashtags = list(hashtags)
    if hashtags_csv:
        combined_hashtags.extend(load_hashtags_from_csv(hashtags_csv))
    resolved_hashtags = normalize_hashtags(combined_hashtags)

    if not resolved_hashtags:
        raise ValueError("hashtags must contain at least one value")

    video_config = build_extract_config_from_env()
    client = build_youtube_client(video_config.youtube_api_key)

    video_batches = [
        extract_videos_for_hashtag(
            client=client,
            hashtag=hashtag,
            config=video_config,
            page_limit=max(1, page_limit),
        )
        for hashtag in resolved_hashtags
    ]

    comment_batches: List[Any] = []
    if include_comments:
        comment_config = build_comment_extract_config_from_video_config(
            video_config=video_config,
            youtube_api_key=video_config.youtube_api_key,
            comment_extract_config_type=CommentExtractConfig,
        )
        for video_id in collect_unique_video_ids(video_batches):
            comment_batch = extract_comments_for_video_id(
                client=client,
                video_id=video_id,
                config=comment_config,
                max_comments=max_comments_per_video,
                max_total=max_comments_total_per_video,
            )
            comment_batches.append(comment_batch)

    return {
        "run_id": video_config.run_id,
        "extracted_at": video_config.extracted_at,
        "video_batches": video_batches,
        "comment_batches": comment_batches,
        "metrics": summarize_extract_batches(video_batches, comment_batches),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run extract orchestration for video hashtags")
    parser.add_argument(
        "--hashtags",
        nargs="+",
        help="One or more hashtags without # symbols",
    )
    parser.add_argument(
        "--hashtags-csv",
        help="Path to a single-column CSV containing hashtags",
    )
    parser.add_argument("--page-limit", type=int, default=1)
    parser.add_argument("--skip-comments", action="store_true")
    parser.add_argument("--max-comments-per-video", type=int, default=100)
    parser.add_argument("--max-comments-total-per-video", type=int, default=10000)
    args = parser.parse_args()

    result = run_extract_pipeline(
        hashtags=args.hashtags or [],
        hashtags_csv=args.hashtags_csv,
        page_limit=max(1, args.page_limit),
        include_comments=not args.skip_comments,
        max_comments_per_video=max(1, args.max_comments_per_video),
        max_comments_total_per_video=max(1, args.max_comments_total_per_video),
    )

    print(
        "Extract completed: "
        f"run_id={result['run_id']} "
        f"video_batches={result['metrics']['video_batches']} "
        f"comment_batches={result['metrics']['comment_batches']} "
        f"videos={result['metrics']['video_records']} "
        f"comments={result['metrics']['comment_records']}"
    )


if __name__ == "__main__":
    main()
