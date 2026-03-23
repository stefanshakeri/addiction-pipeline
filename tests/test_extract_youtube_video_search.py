import unittest
from unittest.mock import patch

from pipeline.extract.youtube_video_search import (
    ExtractConfig,
    _chunked,
    extract_videos_for_hashtag,
    fetch_video_metadata,
)


class _FakeVideosExecute:
    def __init__(self, items):
        self._items = items

    def execute(self):
        return {"items": self._items}


class _FakeVideosResource:
    def __init__(self, call_log):
        self._call_log = call_log

    def list(self, part, id):
        ids = id.split(",") if id else []
        self._call_log.append({"part": part, "ids": ids})
        items = [{"id": video_id} for video_id in ids]
        return _FakeVideosExecute(items)


class _FakeClient:
    def __init__(self):
        self.calls = []

    def videos(self):
        return _FakeVideosResource(self.calls)


class TestYoutubeVideoSearchExtract(unittest.TestCase):
    def test_chunked_splits_list_by_size(self):
        items = ["a", "b", "c", "d", "e"]
        chunks = _chunked(items, 2)
        self.assertEqual(chunks, [["a", "b"], ["c", "d"], ["e"]])

    def test_fetch_video_metadata_batches_by_50_ids(self):
        client = _FakeClient()
        video_ids = [f"id_{i}" for i in range(55)]

        items = fetch_video_metadata(client, video_ids)

        self.assertEqual(len(items), 55)
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(len(client.calls[0]["ids"]), 50)
        self.assertEqual(len(client.calls[1]["ids"]), 5)

    @patch("pipeline.extract.youtube_video_search.fetch_video_metadata")
    @patch("pipeline.extract.youtube_video_search.search_video_ids_by_hashtag")
    def test_extract_videos_for_hashtag_builds_records_and_metrics(
        self, mock_search, mock_fetch
    ):
        mock_search.return_value = type(
            "SearchPageObj",
            (),
            {
                "video_ids": ["v1", "v2"],
                "next_page_token": None,
                "raw_response": {"items": [{"id": {"videoId": "v1"}}]},
            },
        )()
        mock_fetch.return_value = [
            {"id": "v1", "snippet": {}, "contentDetails": {}, "statistics": {}},
            {"id": "v2", "snippet": {}, "contentDetails": {}, "statistics": {}},
        ]

        config = ExtractConfig(
            youtube_api_key="fake-key",
            max_results=10,
            video_duration="short",
            order="relevance",
            run_id="run-123",
            extracted_at="2026-03-22T00:00:00+00:00",
        )

        batch = extract_videos_for_hashtag(
            client=object(), hashtag="gaming", config=config, page_limit=1
        )

        self.assertEqual(len(batch.records), 2)
        self.assertEqual(batch.records[0]["source"], "youtube.search_plus_videos")
        self.assertEqual(batch.records[0]["hashtag"], "gaming")
        self.assertEqual(batch.records[0]["payload"]["id"], "v1")

        self.assertEqual(batch.metrics["run_id"], "run-123")
        self.assertEqual(batch.metrics["pages_processed"], 1)
        self.assertEqual(batch.metrics["records_extracted"], 2)
        self.assertEqual(batch.metrics["raw_payloads"], 2)


if __name__ == "__main__":
    unittest.main()
