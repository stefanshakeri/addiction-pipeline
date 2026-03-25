#!/usr/bin/env python3
'''
YouTube Comment Search Extraction Module
'''

# library imports
import argparse
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List
from uuid import uuid4

import dotenv
from googleapiclient.discovery import build

try:
    from pipeline.extract.youtube_video_search import build_youtube_client
except ImportError:
    from youtube_video_search import build_youtube_client

try:
    from pipeline.extract.common_extract_utils import summarize_extract_batches
except ImportError:
    from common_extract_utils import summarize_extract_batches

logger = logging.getLogger(__name__)

# Constants and configuration dataclasses

@dataclass(frozen=True)
class CommentRecord:
    author: str
    text: str
    like_count: int
    published_at: str
    comment_id: str

@dataclass(frozen=True)
class ExtractConfig:
    youtube_api_key: str
    run_id: str = ""
    extracted_at: str = ""

@dataclass(frozen=True)
class ExtractBatch:
    record: Dict[str, Any]
    raw_payload: Dict[str, Any]
    metrics: Dict[str, Any]

# Extraction logic

def _is_comments_disabled_error(error: Exception) -> bool:
    """Return True when API response indicates comments are disabled for the video."""

    details = str(error).lower()
    return "commentsdisabled" in details or "disabled comments" in details

def build_extract_config_from_env() -> ExtractConfig:
    '''
    Build the ExtractConfig from environment variables. 

    :returns: ExtractConfig instance with the YouTube API key and metadata about the extraction run.
    '''
    dotenv.load_dotenv()

    api_key = os.getenv("YOUTUBE_API_KEY")
    if not api_key:
        raise ValueError("YOUTUBE_API_KEY environment variable is required")
    
    return ExtractConfig(
        youtube_api_key=api_key,
        run_id=str(uuid4()),
        extracted_at=datetime.now(timezone.utc).isoformat(),
    )


def get_comments_for_video(client: Any, video_id: str, max_comments: int = 100, max_total: int = 10000) -> List[Dict[str, Any]]:
    '''
    Fetch comments for a given YouTube video ID using the YouTube Data API.
    
    :param client: An authenticated YouTube API client instance.
    :param video_id: The YouTube video ID for which to fetch comments.
    :returns: A list of comment data dictionaries.
    '''

    comments: List[Dict[str, Any]] = []
    request = client.commentThreads().list(
        part="snippet",
        videoId=video_id,
        maxResults=max_comments,
    )

    while request:
        try:
            response = request.execute()
        except Exception as error:
            if _is_comments_disabled_error(error):
                logger.warning(
                    f"Comments disabled for video_id={video_id}; returning empty comments set"
                )
                return []
            raise

        for item in response.get("items", []):
            snippet = item["snippet"]["topLevelComment"]["snippet"]
            comment = CommentRecord(
                author=snippet["authorDisplayName"],
                text=snippet["textDisplay"],
                like_count=snippet["likeCount"],
                published_at=snippet["publishedAt"],
                comment_id=item["id"],
            )
            comments.append(comment.__dict__)
        
        if len(comments) >= max_total:
            break

        request = client.commentThreads().list_next(request, response)
    
    return comments[:max_comments]


def extract_comments_for_video_id(
    client: Any,
    video_id: str,
    config: ExtractConfig,
    max_comments: int = 100,
    max_total: int = 10000,
) -> ExtractBatch:
    '''
    Extract comments for a given YouTube video ID and build the ExtractBatch with records, raw payload, and metrics.

    :param client: An authenticated YouTube API client instance.
    :param video_id: The YouTube video ID for which to extract comments.
    :param config: ExtractConfig instance containing configuration for the extraction run.
    :param max_comments: Maximum number of comments to extract.
    :param max_total: Maximum total number of comments to extract across all pages.
    :returns: An ExtractBatch containing the extracted records, raw payload, and metrics.
    '''
    
    record: Dict[str, Any] = {}
    raw_payload: Dict[str, Any] = {}

    comments = get_comments_for_video(
        client=client, 
        video_id=video_id,
        max_comments=max_comments,
        max_total=max_total
        )
    
    raw_payload = {
        "video_id": video_id,
        "run_id": config.run_id,
        "extracted_at": config.extracted_at,
        "payload": comments,
    }

    if not comments:
        logger.warning(f"No comments found for video_id={video_id}")
    else:
        record = {
            "video_id": video_id,
            "run_id": config.run_id,
            "extracted_at": config.extracted_at,
            "comments": comments,
        }
    
    logger.info(
        f"Extracted {len(comments)} comments for video_id={video_id}",
        extra={
            "video_id": video_id,
            "run_id": config.run_id,
            "extracted_at": config.extracted_at,
            "comments_extracted": len(comments),
        }
    )

    metrics = {
        "run_id": config.run_id,
        "video_id": video_id,
        "pages_processed": (len(comments) + max_comments - 1) // max_comments,
        "records_extracted": len(comments),
    }

    return ExtractBatch(
        record=record,
        raw_payload=raw_payload,
        metrics=metrics,
    )
    

def main():
    parser = argparse.ArgumentParser(description="Extract YouTube comments for a given video ID.")
    parser.add_argument("--video-id", required=True, help="YouTube video ID")
    parser.add_argument("--max-comments", type=int, default=100, help="Maximum number of comments to extract")
    parser.add_argument("--max-total", type=int, default=10000, help="Maximum total number of comments to extract")
    args = parser.parse_args()

    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    config = build_extract_config_from_env()
    client = build_youtube_client(config.youtube_api_key)
    batch = extract_comments_for_video_id(
        client=client,
        video_id=args.video_id,
        config=config,
        max_comments=args.max_comments,
        max_total=args.max_total
    )

    summary = summarize_extract_batches(video_batches=[], comment_batches=[batch])

    print(
        "Run summary: "
        f"run_id={batch.metrics['run_id']} "
        f"video_id={batch.metrics['video_id']} "
        f"pages={batch.metrics['pages_processed']} "
        f"records={batch.metrics['records_extracted']} "
        f"comment_batches={summary['comment_batches']}"
    )

if __name__ == "__main__":
    main()