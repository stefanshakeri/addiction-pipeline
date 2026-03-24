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
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

import dotenv
from openai import OpenAI

from youtube_comment_transform import CANONICAL_COMMENT_FIELDS

# Load environment variables
dotenv.load_dotenv()

openai_api_key = os.getenv("OPENAI_API_KEY")
client = OpenAI(api_key=openai_api_key)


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

    response = client.chat.completions.create(
        model="gpt-4.1-nano",
        messages=[{"role": "system", "content": "You are a helpful assistant that evaluates YouTube commenters."}, {"role": "user", "content": prompt}],
        temperature=0.0,
        max_tokens=3,
    )

    if not response.choices[0].message.content:
        return "low"
    quality_label = response.choices[0].message.content.strip().lower()
    if quality_label not in ["high", "low"]:
        quality_label = "low"

    return quality_label