import tempfile
import unittest
from pathlib import Path

import pandas as pd

from pipeline.load import (
    LoadConfig,
    load_comment_bronze_batch,
    load_comment_gold_users,
    load_video_comment_gold_features,
    load_video_silver_result,
)


class TestLoadMedallion(unittest.TestCase):
    def test_load_video_silver_result_writes_partitioned_parquet(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            config = LoadConfig(root_dir=tmpdir)
            transform_result = {
                "records": [
                    {
                        "video_id": "v1",
                        "channel_id": "c1",
                        "channel_title": "Channel",
                        "title": "Video One",
                        "description": "desc",
                        "published_at": "2026-03-24T10:00:00Z",
                        "duration_iso8601": "PT30S",
                        "duration_seconds": 30,
                        "view_count": 100,
                        "like_count": 10,
                        "comment_count": 2,
                        "hashtag": "focus",
                        "duration_bucket": "short",
                        "source": "youtube.search_plus_videos",
                        "run_id": "run-1",
                        "extracted_at": "2026-03-24T10:30:00Z",
                    }
                ],
                "rejected_records": [],
                "errors": [],
                "metrics": {"run_id": "run-1"},
            }

            result = load_video_silver_result(transform_result, config=config)

            self.assertEqual(result["status"], "loaded")
            self.assertEqual(result["run_date"], "2026-03-24")
            parquet_path = Path(result["canonical"]["path"])
            self.assertTrue(parquet_path.exists())
            self.assertIn("silver", str(parquet_path))

            dataframe = pd.read_parquet(parquet_path)
            self.assertEqual(len(dataframe.index), 1)
            self.assertEqual(dataframe.iloc[0]["video_id"], "v1")

    def test_load_comment_bronze_batch_writes_comment_items_with_video_link(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            config = LoadConfig(root_dir=tmpdir)
            extract_batch = {
                "record": {
                    "video_id": "v100",
                    "run_id": "run-2",
                    "extracted_at": "2026-03-24T11:00:00Z",
                    "comments": [
                        {
                            "comment_id": "c1",
                            "author": "Alice",
                            "text": "Great",
                            "like_count": 5,
                            "published_at": "2026-03-24T11:01:00Z",
                        }
                    ],
                },
                "raw_payload": {
                    "video_id": "v100",
                    "run_id": "run-2",
                    "extracted_at": "2026-03-24T11:00:00Z",
                    "payload": [],
                },
                "metrics": {"run_id": "run-2"},
            }

            result = load_comment_bronze_batch(extract_batch, config=config)

            self.assertEqual(result["status"], "loaded")
            comments_path = Path(result["comments"]["path"])
            dataframe = pd.read_parquet(comments_path)
            self.assertEqual(dataframe.iloc[0]["video_id"], "v100")
            self.assertEqual(dataframe.iloc[0]["comment_id"], "c1")

    def test_load_video_comment_gold_features_joins_on_video_id(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            config = LoadConfig(root_dir=tmpdir)
            videos = [
                {
                    "video_id": "v1",
                    "title": "Video One",
                    "channel_title": "Channel",
                    "published_at": "2026-03-24T08:00:00Z",
                    "view_count": 1000,
                    "like_count": 20,
                    "comment_count": 3,
                    "hashtag": "focus",
                }
            ]
            comments = [
                {
                    "comment_id": "c1",
                    "video_id": "v1",
                    "author": "Alice",
                    "text": "good",
                    "like_count": 2,
                    "published_at": "2026-03-24T08:01:00Z",
                },
                {
                    "comment_id": "c2",
                    "video_id": "missing",
                    "author": "Bob",
                    "text": "bad link",
                    "like_count": 1,
                    "published_at": "2026-03-24T08:02:00Z",
                },
            ]

            result = load_video_comment_gold_features(
                video_records=videos,
                comment_records=comments,
                run_id="run-3",
                extracted_at="2026-03-24T12:00:00Z",
                config=config,
            )

            self.assertEqual(result["status"], "loaded")
            dataframe = pd.read_parquet(result["dataset"]["path"])
            self.assertEqual(len(dataframe.index), 1)
            self.assertEqual(dataframe.iloc[0]["video_id"], "v1")

    def test_load_comment_gold_users_idempotent_skip(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            config = LoadConfig(root_dir=tmpdir)
            user_aggregates = [
                {
                    "author": "Alice",
                    "total_likes": 9,
                    "comments": [{("v1", "Video One"): "nice clip"}],
                }
            ]

            first = load_comment_gold_users(
                user_aggregates=user_aggregates,
                run_id="run-4",
                extracted_at="2026-03-24T12:20:00Z",
                config=config,
            )
            second = load_comment_gold_users(
                user_aggregates=user_aggregates,
                run_id="run-4",
                extracted_at="2026-03-24T12:20:00Z",
                config=config,
            )

            self.assertEqual(first["status"], "loaded")
            self.assertEqual(second["status"], "skipped")


if __name__ == "__main__":
    unittest.main()
