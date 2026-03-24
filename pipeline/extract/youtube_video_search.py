#!/usr/bin/env python3
'''
YouTube Video Search Extraction Module
'''

# library imports
import argparse
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import uuid4

import dotenv
from googleapiclient.discovery import build

logger = logging.getLogger(__name__)

# Constants and configuration dataclasses

@dataclass(frozen=True)
class ExtractConfig:
    youtube_api_key: str                    # API key for YouTube Data API access
    max_results: int = 50                   # Maximum number of results to return per search page (up to 50 due to API limits)
    video_duration: str = "short"           # Filter videos by duration. Valid values are "short", "medium", "long"
    order: str = "relevance"                # Order of search results. Valid values include "relevance", "date", "viewCount", "rating"
    published_after: Optional[str] = None   # ISO 8601 date to filter videos published after this date (e.g., "2023-01-01T00:00:00Z")
    region_code: Optional[str] = None       # ISO 3166-1 alpha-2 country code to filter videos by region (e.g., "US", "GB")
    run_id: str = ""                        # Unique identifier for the extraction run, can be set via environment variable or generated as a UUID
    extracted_at: str = ""                  # Timestamp of when the extraction was performed, in ISO 8601 format


@dataclass(frozen=True)
class SearchPage:
    video_ids: List[str]            # List of video IDs returned by the search query on this page
    next_page_token: Optional[str]  # Token for pagination to retrieve the next page of results, or None if there are no more pages
    raw_response: Dict[str, Any]    # The full raw response from the YouTube Data API for this search query, useful for debugging and auditing


@dataclass(frozen=True)
class ExtractBatch:
    records: List[Dict[str, Any]]       # List of extracted records, where each record contains metadata and payload for a single video
    raw_payloads: List[Dict[str, Any]]  # List of raw API payloads collected during the extraction process, including search results and video details, useful for debugging and auditing
    metrics: Dict[str, Any]             # Dictionary of metrics about the extraction batch, such as number of records extracted, pages processed, and any relevant metadata about the run


# Extraction logic

def build_extract_config_from_env() -> ExtractConfig:
    '''
    Load YouTube API extraction configuration from environment variables.
    Expects the following variables to be set:
    - YOUTUBE_API_KEY: API key for YouTube Data API access (required)
    - MAX_RESULTS: Maximum number of results to return per search page (default: 50)
    - DURATION: Filter videos by duration (default: "short")
    - SEARCH_ORDER: Order of search results (default: "relevance")
    - PUBLISHED_AFTER: ISO 8601 date to filter videos published after this date (optional)
    - REGION_CODE: ISO 3166-1 alpha-2 country code to filter videos by region (optional)
    - RUN_ID: Unique identifier for the extraction run (default: generated UUID)

    :returns: ExtractConfig object populated with values from environment variables
    '''
    dotenv.load_dotenv()

    api_key = os.getenv("YOUTUBE_API_KEY")
    if not api_key:
        raise ValueError("YOUTUBE_API_KEY not found in environment variables")

    return ExtractConfig(
        youtube_api_key=api_key,
        max_results=int(os.getenv("MAX_RESULTS", "50")),
        video_duration=os.getenv("DURATION", "short"),
        order=os.getenv("SEARCH_ORDER", "relevance"),
        published_after=os.getenv("PUBLISHED_AFTER"),
        region_code=os.getenv("REGION_CODE"),
        run_id=os.getenv("RUN_ID", str(uuid4())),
        extracted_at=datetime.now(timezone.utc).isoformat(),
    )


def build_youtube_client(api_key: str) -> Any:
    '''
    Build and return a YouTube Data API client using the provided API key.

    :param api_key: API key for YouTube Data API access
    :returns: Resource object for interacting with the YouTube Data API
    '''
    return build("youtube", "v3", developerKey=api_key)


def chunked(items: List[str], chunk_size: int) -> List[List[str]]:
    '''
    Utility function to split a list of items into chunks of a specified size.
    This is used to batch video ID requests to the YouTube API, which has a limit. 

    :param items: List of items to be chunked
    :param chunk_size: Maximum size of each chunk
    :returns: List of item chunks
    '''
    return [items[i : i + chunk_size] for i in range(0, len(items), chunk_size)]

# Backward compatibility alias for existing imports.
_chunked = chunked


def search_video_ids_by_hashtag(
    client: Any,
    hashtag: str,
    duration: str,
    max_results: int,
    order: str = "relevance",
    page_token: Optional[str] = None,
    published_after: Optional[str] = None,
    region_code: Optional[str] = None,
) -> SearchPage:
    '''
    Search for YouTube video IDs matching a specific hashtag and other optional filters.
    Uses the YouTube Data API's search endpoint to find videos.

    :param client: YouTube Data API client
    :param hashtag: Hashtag to search for (without the # symbol)
    :param duration: Filter videos by duration (e.g., "short", "medium", "long")
    :param max_results: Maximum number of results to return (up to 50 per API limits)
    :param order: Order of search results (e.g., "relevance", "date", "viewCount")
    :param page_token: Token for pagination to retrieve the next page of results (optional)
    :param published_after: ISO 8601 date to filter videos published after this date (optional)
    :param region_code: ISO 3166-1 alpha-2 country code to filter videos by region (optional)
    :returns: SearchPage object containing video IDs, next page token, and raw API response
    '''

    request_args: Dict[str, Any] = {
        "q": f"#{hashtag}",
        "part": "snippet",
        "type": "video",
        "videoDuration": duration,
        "order": order,
        "maxResults": min(max_results, 50),
    }
    if page_token:
        request_args["pageToken"] = page_token
    if published_after:
        request_args["publishedAfter"] = published_after
    if region_code:
        request_args["regionCode"] = region_code
        
    response = client.search().list(**request_args).execute()
    items = response.get("items", [])
    video_ids = [item["id"]["videoId"] for item in items if "videoId" in item.get("id", {})]
    return SearchPage(
        video_ids=video_ids,
        next_page_token=response.get("nextPageToken"),
        raw_response=response,
    )


def fetch_video_metadata(client: Any, video_ids: List[str]) -> List[Dict[str, Any]]:
    '''
    Fetch detailed metadata for a list of YouTube video IDs using the videos endpoint.
    The YouTube Data API allows fetching details for up to 50 video IDs in a single request, so this function handles batching if more than 50 IDs are provided.

    :param client: YouTube Data API client
    :param video_ids: List of YouTube video IDs to fetch metadata for
    :returns: List of video metadata dictionaries returned by the API
    '''
    if not video_ids:
        return []

    all_items: List[Dict[str, Any]] = []
    for chunk in chunked(video_ids, 50):
        response = (
            client.videos()
            .list(part="snippet,contentDetails,statistics", id=",".join(chunk))
            .execute()
        )
        all_items.extend(response.get("items", []))

    return all_items


def extract_videos_for_hashtag(
    client: Any,
    hashtag: str,
    config: ExtractConfig,
    page_limit: int = 1,
) -> ExtractBatch:
    '''
    Extract video metadata for a specific hashtag by iterating through search result pages.
    For each page of search results, it fetches the video IDs, retrieves detailed metadata for those videos, and compiles records and raw payloads for the extraction batch.

    :param client: YouTube Data API client
    :param hashtag: Hashtag to search for (without the # symbol)
    :param config: ExtractConfig object containing extraction parameters and metadata
    :param page_limit: Maximum number of search result pages to process (default: 1)
    :returns: ExtractBatch object containing extracted records, raw API payloads, and extraction metrics
    '''
    records: List[Dict[str, Any]] = []
    raw_payloads: List[Dict[str, Any]] = []

    next_page_token: Optional[str] = None
    pages_processed = 0

    while pages_processed < page_limit:
        # Search for video IDs matching the hashtag and other filters, handling pagination with next_page_token
        page = search_video_ids_by_hashtag(
            client=client,
            hashtag=hashtag,
            duration=config.video_duration,
            max_results=config.max_results,
            order=config.order,
            page_token=next_page_token,
            published_after=config.published_after,
            region_code=config.region_code,
        )

        # Increment the count of pages processed and store the raw API response for this search page
        pages_processed += 1
        raw_payloads.append(
            {
                "source": "youtube.search.list",
                "run_id": config.run_id,
                "hashtag": hashtag,
                "duration_bucket": config.video_duration,
                "extracted_at": config.extracted_at,
                "payload": page.raw_response,
            }
        )

        if not page.video_ids:
            logger.info(
                "No video IDs returned",
                extra={"hashtag": hashtag, "run_id": config.run_id, "page": pages_processed},
            )
            next_page_token = page.next_page_token
            if not next_page_token:
                break
            continue

        # Fetch detailed metadata for the video IDs returned by the search query on this page
        video_items = fetch_video_metadata(client, page.video_ids)
        for item in video_items:
            records.append(
                {
                    "run_id": config.run_id,
                    "extracted_at": config.extracted_at,
                    "source": "youtube.search_plus_videos",
                    "hashtag": hashtag,
                    "duration_bucket": config.video_duration,
                    "video_id": item.get("id"),
                    "payload": item,
                }
            )

        # Store the raw API response for the video details fetch as well, including the list of video IDs and the full metadata returned by the API for auditing and debugging purposes
        raw_payloads.append(
            {
                "source": "youtube.videos.list",
                "run_id": config.run_id,
                "hashtag": hashtag,
                "duration_bucket": config.video_duration,
                "extracted_at": config.extracted_at,
                "video_ids": page.video_ids,
                "payload": video_items,
            }
        )

        # Log details about the extracted page, including the number of videos extracted and whether there is a next page token for pagination
        logger.info(
            "Extracted page",
            extra={
                "hashtag": hashtag,
                "run_id": config.run_id,
                "page": pages_processed,
                "videos": len(video_items),
                "next_page_token": bool(page.next_page_token),
            },
        )

        next_page_token = page.next_page_token
        if not next_page_token:
            break

    metrics = {
        "run_id": config.run_id,
        "hashtag": hashtag,
        "duration_bucket": config.video_duration,
        "pages_processed": pages_processed,
        "records_extracted": len(records),
        "raw_payloads": len(raw_payloads),
        "next_page_token": next_page_token,
    }
    
    return ExtractBatch(records=records, raw_payloads=raw_payloads, metrics=metrics)


def main() -> None:
    parser = argparse.ArgumentParser(description="YouTube video extraction smoke test")
    parser.add_argument("--hashtag", help="Single hashtag to search without #")
    parser.add_argument("--hashtags", nargs="+", help="One or more hashtags without #")
    parser.add_argument("--hashtags-csv", help="Path to a single-column CSV containing hashtags")
    parser.add_argument("--page-limit", type=int, default=1, help="Number of search pages to extract")
    parser.add_argument(
        "--include-comments",
        action="store_true",
        help="Also extract comments for discovered videos using extract orchestrator",
    )
    parser.add_argument("--max-comments-per-video", type=int, default=100)
    parser.add_argument("--max-comments-total-per-video", type=int, default=10000)
    args = parser.parse_args()

    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    hashtag_values: List[str] = []
    if args.hashtags:
        hashtag_values.extend(args.hashtags)
    if args.hashtag:
        hashtag_values.append(args.hashtag)

    hashtag_values = [value for value in hashtag_values if isinstance(value, str) and value.strip()]
    if not hashtag_values and not args.hashtags_csv:
        parser.error("provide --hashtag or --hashtags")

    # Local import avoids circular import at module initialization time.
    from pipeline.extract.orchestrator import run_extract_pipeline

    extract_result = run_extract_pipeline(
        hashtags=hashtag_values,
        hashtags_csv=args.hashtags_csv,
        page_limit=max(1, args.page_limit),
        include_comments=args.include_comments,
        max_comments_per_video=max(1, args.max_comments_per_video),
        max_comments_total_per_video=max(1, args.max_comments_total_per_video),
    )

    print(
        "Extract summary: "
        f"run_id={extract_result['run_id']} "
        f"hashtags={','.join(hashtag_values)} "
        f"video_batches={extract_result['metrics']['video_batches']} "
        f"videos={extract_result['metrics']['video_records']} "
        f"comment_batches={extract_result['metrics']['comment_batches']} "
        f"comments={extract_result['metrics']['comment_records']}"
    )


if __name__ == "__main__":
    main()
