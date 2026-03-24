'''
The purpose of this module is to transform the silver layer YouTube comment data into gold layer data, ready for use in experiments. 
This is done by performing the following: 
- clean comment text
- organize comments by user as primary key
- sort users by total like counts across comments
- evaluate users as high-quality vs low-quality based on LLM evaluation
- remove low-quality users

Necessary methods:
- clean_comment_text
- aggregate_comments_by_user
- evaluate_user_quality
- remove_low_quality_users
- transform_silver_to_gold
'''

import os
import random
import re
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Deque, Dict, List, Optional, Tuple

import dotenv
from openai import OpenAI

try:
    from pipeline.transform.youtube_comment_transform import CANONICAL_COMMENT_FIELDS
except ImportError:
    from youtube_comment_transform import CANONICAL_COMMENT_FIELDS

# Load environment variables
dotenv.load_dotenv()

openai_api_key = os.getenv("OPENAI_API_KEY")
client = OpenAI(api_key=openai_api_key)


class OpenAIRateLimiter:
    """Simple one-minute sliding-window limiter for requests and tokens."""

    def __init__(self, max_requests_per_minute: int, max_tokens_per_minute: int) -> None:
        self.window_seconds = 60.0
        self.max_requests_per_minute = max(1, max_requests_per_minute)
        self.max_tokens_per_minute = max(1, max_tokens_per_minute)
        self.min_request_interval = self.window_seconds / float(self.max_requests_per_minute)
        self.request_timestamps: Deque[float] = deque()
        self.token_events: Deque[Tuple[float, int]] = deque()

    def _prune_expired(self, now: float) -> None:
        while self.request_timestamps and (now - self.request_timestamps[0]) >= self.window_seconds:
            self.request_timestamps.popleft()

        while self.token_events and (now - self.token_events[0][0]) >= self.window_seconds:
            self.token_events.popleft()

    def wait_for_capacity(self, estimated_tokens: int) -> None:
        estimated_tokens = max(1, estimated_tokens)

        while True:
            now = time.monotonic()
            self._prune_expired(now)

            request_count = len(self.request_timestamps)
            used_tokens = sum(token_count for _, token_count in self.token_events)
            has_request_budget = request_count < self.max_requests_per_minute
            has_token_budget = (used_tokens + estimated_tokens) <= self.max_tokens_per_minute
            has_spacing_budget = (
                not self.request_timestamps
                or (now - self.request_timestamps[-1]) >= self.min_request_interval
            )

            if has_request_budget and has_token_budget and has_spacing_budget:
                self.request_timestamps.append(now)
                self.token_events.append((now, estimated_tokens))
                return

            wait_times: List[float] = []

            if not has_spacing_budget and self.request_timestamps:
                wait_times.append(
                    self.min_request_interval - (now - self.request_timestamps[-1])
                )

            if not has_request_budget and self.request_timestamps:
                wait_times.append(self.window_seconds - (now - self.request_timestamps[0]))

            if not has_token_budget and self.token_events:
                wait_times.append(self.window_seconds - (now - self.token_events[0][0]))

            positive_waits = [wait for wait in wait_times if wait > 0]
            sleep_seconds = min(positive_waits) if positive_waits else 0.05
            time.sleep(max(0.05, sleep_seconds))


def _estimate_tokens_from_text(text: str) -> int:
    """Estimate token count with a conservative chars-to-tokens heuristic."""

    return max(1, (len(text) // 4) + 1)


def _is_rate_limit_error(error: Exception) -> bool:
    """Return True when error likely indicates OpenAI rate limiting."""

    status_code = getattr(error, "status_code", None)
    if status_code == 429:
        return True

    message = str(error).lower()
    return "rate limit" in message or "too many requests" in message


def _parse_retry_after_seconds(error: Exception) -> Optional[float]:
    """Extract retry-after delay from HTTP headers when available."""

    response = getattr(error, "response", None)
    headers = getattr(response, "headers", None)
    if not headers:
        return None

    retry_after = headers.get("retry-after") or headers.get("Retry-After")
    if retry_after is None:
        return None

    try:
        retry_after_seconds = float(retry_after)
        if retry_after_seconds > 0:
            return retry_after_seconds
    except (TypeError, ValueError):
        return None

    return None


def _create_quality_evaluation_completion(prompt: str):
    """Call OpenAI with limiter + bounded retries for rate limits."""

    estimated_tokens = _estimate_tokens_from_text(prompt) + 16
    max_attempts = 5

    for attempt in range(max_attempts):
        OPENAI_RATE_LIMITER.wait_for_capacity(estimated_tokens)
        try:
            return client.chat.completions.create(
                model="gpt-4.1-nano",
                messages=[
                    {
                        "role": "system",
                        "content": "You are a helpful assistant that evaluates YouTube commenters.",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.0,
                max_tokens=3,
            )
        except Exception as error:
            if not _is_rate_limit_error(error):
                raise

            retry_after = _parse_retry_after_seconds(error)
            backoff_seconds = min(30.0, (2 ** attempt) + random.uniform(0.0, 1.0))
            sleep_seconds = max(retry_after or 0.0, backoff_seconds)
            time.sleep(sleep_seconds)

    return None


OPENAI_RATE_LIMITER = OpenAIRateLimiter(
    max_requests_per_minute=int(os.getenv("OPENAI_MAX_REQUESTS_PER_MINUTE", "45")),
    max_tokens_per_minute=int(os.getenv("OPENAI_MAX_TOKENS_PER_MINUTE", "20000")),
)


@dataclass(frozen=True)
class UserAggregate:
    author: str
    total_likes: int
    comments: List[Dict[Tuple[str, str], str]]


# transform logic

def clean_comment_text(text: str) -> str:
    '''
    Clean comment text by removing any tags

    :param text: the original comment string
    :returns: the cleaned comment string
    '''
    # Remove <br> and <br/> tags
    text = re.sub(r'<br\s*/?>', ' ', text, flags=re.IGNORECASE)
    # Remove the <a href="..."> but keep the inner text
    text = re.sub(r'<a\s+href="[^"]*">(.*?)</a>', r'\1', text, flags=re.IGNORECASE | re.DOTALL)
    return text.strip()


def aggregate_comments_by_user(comment_records: List[Dict[str, Any]]) -> List[UserAggregate]:
    '''
    Aggregate comments by user from across all videos, summing like counts and labeling comments by video_id:
    - iterate through comment_records and build a mapping of author to UserAggregate, summing like counts and appending comments with video_id and cleaned text

    :param comment_records: a list of comment records
    :returns: a list of UserAggregate objects containing the author, total_likes, and list of comments with video_id and cleaned text
    '''

    grouped_users: Dict[str, Dict[str, Any]] = {}

    for record in comment_records:
        author = record.get("author")
        if not isinstance(author, str) or author.strip() == "":
            continue

        if author not in grouped_users:
            grouped_users[author] = {"total_likes": 0, "comments": []}

        # sum like counts
        raw_like_count = record.get("like_count", 0)
        like_count = 0
        if isinstance(raw_like_count, int) and raw_like_count >= 0:
            like_count = raw_like_count
        elif isinstance(raw_like_count, str) and raw_like_count.strip().isdigit():
            like_count = int(raw_like_count.strip())

        grouped_users[author]["total_likes"] += like_count

        video_id = record.get("video_id")
        title = record.get("title")
        comment_text = clean_comment_text(str(record.get("text", "")))
        grouped_users[author]["comments"].append({(str(video_id), str(title)): comment_text})

    user_aggregates: List[UserAggregate] = []
    for author, aggregate in grouped_users.items():
        user_aggregates.append(
            UserAggregate(
                author=author,
                total_likes=aggregate["total_likes"],
                comments=aggregate["comments"],
            )
        )

    return user_aggregates


def evaluate_user_quality(user_aggregate: UserAggregate) -> str:
    '''
    Evaluate user quality as "high" vs "low" based on LLM evaluation of their aggregated comments and total like counts.

    :param user_aggregate: a UserAggregate object containing the author, total_likes, and list of comments with video_id and cleaned text
    :returns: a string label of "high" or "low" quality for the user
    '''

    prompt = f"""
    You are a helpful assistant tasked with evaluating the quality of a YouTube commenter based on their comment history and total like counts. 

    The commenter has made {len(user_aggregate.comments)} comments across various videos, with a total of {user_aggregate.total_likes} likes. 

    Here are some examples of their comments (with video titles):
    """

    for comment in user_aggregate.comments[:5]:
        for (video_id, title), text in comment.items():
            prompt += f"\n- Video Title: {title}\n  Comment: {text}\n"

    prompt += "\nBased on this information, would you classify this commenter as a 'high quality' real user or a 'low quality' bot user? Please only respond with 'high' or 'low'."

    response = _create_quality_evaluation_completion(prompt)
    if response is None:
        return "low"

    if not response.choices[0].message.content:
        return "low"
    quality_label = response.choices[0].message.content.strip().lower()
    if quality_label not in ["high", "low"]:
        quality_label = "low"

    return quality_label


def remove_low_quality_users(user_aggregates: List[UserAggregate]) -> List[UserAggregate]:
    '''
    Remove low-quality users from the list of UserAggregate objects based on LLM evaluation

    :param user_aggregates: a list of UserAggregate objects
    :returns: a filtered list of UserAggregate objects containing only high-quality users
    '''

    high_quality_users: List[UserAggregate] = []

    for user_aggregate in user_aggregates:
        # ensure OpenAI API rate limits are not exceeded
        quality_label = evaluate_user_quality(user_aggregate)

        if quality_label == "high":
            high_quality_users.append(user_aggregate)

    return high_quality_users


def transform_silver_to_gold(comment_records: List[Dict[str, Any]]) -> List[UserAggregate]:
    '''
    Transform silver layer comment records into gold layer user aggregates by cleaning text, aggregating by user, evaluating quality, and filtering.
    
    :param comment_records: a list of comment records
    :returns: a list of UserAggregate objects containing only high-quality users with their aggregated comments and total like counts
    '''

    user_aggregates = aggregate_comments_by_user(comment_records)
    high_quality_users = remove_low_quality_users(user_aggregates)
    return high_quality_users