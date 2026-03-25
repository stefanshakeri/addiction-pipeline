import importlib
import sys
import unittest
from unittest.mock import MagicMock, patch

import pipeline.extract.youtube_video_search as video_search_module

# youtube_comment_search uses a top-level import name `youtube_video_search`.
# Register the package module under that name so tests can import cleanly.
sys.modules.setdefault("youtube_video_search", video_search_module)
youtube_comment_search = importlib.import_module("pipeline.extract.youtube_comment_search")


class TestYoutubeCommentSearchExtract(unittest.TestCase):
    @patch("pipeline.extract.youtube_comment_search.dotenv.load_dotenv")
    @patch("pipeline.extract.youtube_comment_search.os.getenv")
    def test_build_extract_config_from_env(self, mock_getenv, _mock_load_dotenv):
        def getenv_side_effect(key, default=None):
            if key == "YOUTUBE_API_KEY":
                return "fake-api-key"
            return default

        mock_getenv.side_effect = getenv_side_effect

        config = youtube_comment_search.build_extract_config_from_env()

        self.assertEqual(config.youtube_api_key, "fake-api-key")
        self.assertTrue(config.run_id)
        self.assertTrue(config.extracted_at)

    @patch("pipeline.extract.youtube_comment_search.dotenv.load_dotenv")
    @patch("pipeline.extract.youtube_comment_search.os.getenv", return_value=None)
    def test_build_extract_config_from_env_missing_api_key_raises(self, _mock_getenv, _mock_load_dotenv):
        with self.assertRaises(ValueError):
            youtube_comment_search.build_extract_config_from_env()

    def test_get_comments_for_video_handles_pagination_and_returns_comments(self):
        client = MagicMock()
        comment_threads = client.commentThreads.return_value

        request1 = MagicMock()
        request2 = MagicMock()
        comment_threads.list.return_value = request1

        response1 = {
            "items": [
                {
                    "id": "c1",
                    "snippet": {
                        "topLevelComment": {
                            "snippet": {
                                "authorDisplayName": "Alice",
                                "textDisplay": "Nice short!",
                                "likeCount": 5,
                                "publishedAt": "2026-03-22T00:00:00Z",
                            }
                        }
                    },
                }
            ]
        }
        response2 = {
            "items": [
                {
                    "id": "c2",
                    "snippet": {
                        "topLevelComment": {
                            "snippet": {
                                "authorDisplayName": "Bob",
                                "textDisplay": "Great",
                                "likeCount": 2,
                                "publishedAt": "2026-03-22T01:00:00Z",
                            }
                        }
                    },
                }
            ]
        }

        request1.execute.return_value = response1
        request2.execute.return_value = response2
        comment_threads.list_next.side_effect = [request2, None]

        comments = youtube_comment_search.get_comments_for_video(
            client=client,
            video_id="video123",
            max_comments=100,
            max_total=10000,
        )

        self.assertEqual(len(comments), 2)
        self.assertEqual(comments[0]["comment_id"], "c1")
        self.assertEqual(comments[1]["author"], "Bob")

    def test_get_comments_for_video_respects_max_comments_slice(self):
        client = MagicMock()
        comment_threads = client.commentThreads.return_value

        request1 = MagicMock()
        comment_threads.list.return_value = request1
        request1.execute.return_value = {
            "items": [
                {
                    "id": "c1",
                    "snippet": {
                        "topLevelComment": {
                            "snippet": {
                                "authorDisplayName": "A",
                                "textDisplay": "1",
                                "likeCount": 1,
                                "publishedAt": "2026-03-22T00:00:00Z",
                            }
                        }
                    },
                },
                {
                    "id": "c2",
                    "snippet": {
                        "topLevelComment": {
                            "snippet": {
                                "authorDisplayName": "B",
                                "textDisplay": "2",
                                "likeCount": 2,
                                "publishedAt": "2026-03-22T01:00:00Z",
                            }
                        }
                    },
                },
            ]
        }
        comment_threads.list_next.return_value = None

        comments = youtube_comment_search.get_comments_for_video(
            client=client,
            video_id="video123",
            max_comments=1,
            max_total=10000,
        )

        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0]["comment_id"], "c1")

    def test_get_comments_for_video_returns_empty_when_comments_disabled(self):
        client = MagicMock()
        comment_threads = client.commentThreads.return_value

        request1 = MagicMock()
        comment_threads.list.return_value = request1
        request1.execute.side_effect = Exception(
            "HttpError 403: reason=commentsDisabled; disabled comments"
        )

        comments = youtube_comment_search.get_comments_for_video(
            client=client,
            video_id="video123",
            max_comments=100,
            max_total=10000,
        )

        self.assertEqual(comments, [])

    @patch("pipeline.extract.youtube_comment_search.get_comments_for_video")
    def test_extract_comments_for_video_id_with_comments(self, mock_get_comments):
        mock_get_comments.return_value = [
            {
                "author": "Alice",
                "text": "Nice short!",
                "like_count": 5,
                "published_at": "2026-03-22T00:00:00Z",
                "comment_id": "c1",
            }
        ]

        config = youtube_comment_search.ExtractConfig(
            youtube_api_key="fake-key",
            run_id="run-1",
            extracted_at="2026-03-22T00:00:00+00:00",
        )

        batch = youtube_comment_search.extract_comments_for_video_id(
            client=object(),
            video_id="video123",
            config=config,
            max_comments=100,
            max_total=10000,
        )

        self.assertEqual(batch.record["video_id"], "video123")
        self.assertEqual(len(batch.record["comments"]), 1)
        self.assertEqual(batch.raw_payload["video_id"], "video123")
        self.assertEqual(batch.metrics["records_extracted"], 1)

    @patch("pipeline.extract.youtube_comment_search.get_comments_for_video", return_value=[])
    def test_extract_comments_for_video_id_without_comments(self, _mock_get_comments):
        config = youtube_comment_search.ExtractConfig(
            youtube_api_key="fake-key",
            run_id="run-1",
            extracted_at="2026-03-22T00:00:00+00:00",
        )

        batch = youtube_comment_search.extract_comments_for_video_id(
            client=object(),
            video_id="video123",
            config=config,
            max_comments=100,
            max_total=10000,
        )

        self.assertEqual(batch.record, {})
        self.assertEqual(batch.raw_payload["payload"], [])
        self.assertEqual(batch.metrics["records_extracted"], 0)
        self.assertEqual(batch.metrics["pages_processed"], 0)


if __name__ == "__main__":
    unittest.main()
