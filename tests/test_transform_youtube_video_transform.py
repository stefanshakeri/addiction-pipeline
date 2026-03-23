import unittest

from pipeline.transform.youtube_video_transform import (
    map_extract_record_to_canonical,
    normalize_optional_non_negative_int,
    parse_iso8601_duration_to_seconds,
    transform_extract_batch,
    transform_extract_records,
    validate_canonical_video_record,
)


class TestYoutubeVideoTransform(unittest.TestCase):
    def test_normalize_optional_non_negative_int(self):
        self.assertEqual(normalize_optional_non_negative_int("100"), 100)
        self.assertEqual(normalize_optional_non_negative_int(42), 42)
        self.assertIsNone(normalize_optional_non_negative_int(None))
        self.assertIsNone(normalize_optional_non_negative_int(""))
        self.assertIsNone(normalize_optional_non_negative_int("abc"))
        self.assertIsNone(normalize_optional_non_negative_int(-1))

    def test_parse_iso8601_duration_to_seconds_valid_duration(self):
        self.assertEqual(parse_iso8601_duration_to_seconds("PT3M10S"), 190)

    def test_parse_iso8601_duration_to_seconds_invalid_duration(self):
        self.assertIsNone(parse_iso8601_duration_to_seconds("invalid"))

    def test_map_extract_record_to_canonical_happy_path(self):
        extract_record = {
            "run_id": "run-1",
            "extracted_at": "2026-03-22T00:00:00+00:00",
            "source": "youtube.search_plus_videos",
            "hashtag": "focus",
            "duration_bucket": "short",
            "video_id": "abc123",
            "payload": {
                "id": "abc123",
                "snippet": {
                    "channelId": "ch1",
                    "channelTitle": "Channel One",
                    "title": "Sample Title",
                    "description": "Sample description",
                    "publishedAt": "2026-01-01T00:00:00Z",
                },
                "contentDetails": {"duration": "PT3M10S"},
                "statistics": {
                    "viewCount": "100",
                    "likeCount": "5",
                    "commentCount": "2",
                },
            },
        }

        record = map_extract_record_to_canonical(extract_record)

        self.assertEqual(record["video_id"], "abc123")
        self.assertEqual(record["channel_id"], "ch1")
        self.assertEqual(record["duration_iso8601"], "PT3M10S")
        self.assertEqual(record["duration_seconds"], 190)
        self.assertEqual(record["view_count"], 100)
        self.assertEqual(record["like_count"], 5)
        self.assertEqual(record["comment_count"], 2)

    def test_map_extract_record_to_canonical_missing_statistics_values_become_none(self):
        extract_record = {
            "run_id": "run-1",
            "extracted_at": "2026-03-22T00:00:00+00:00",
            "source": "youtube.search_plus_videos",
            "hashtag": "focus",
            "duration_bucket": "short",
            "video_id": "abc123",
            "payload": {
                "id": "abc123",
                "snippet": {
                    "channelId": "ch1",
                    "channelTitle": "Channel One",
                    "title": "Sample Title",
                    "description": "Sample description",
                    "publishedAt": "2026-01-01T00:00:00Z",
                },
                "contentDetails": {"duration": "PT10S"},
                "statistics": {
                    "viewCount": "",
                    "likeCount": None,
                },
            },
        }

        record = map_extract_record_to_canonical(extract_record)

        self.assertIsNone(record["view_count"])
        self.assertIsNone(record["like_count"])
        self.assertIsNone(record["comment_count"])

    def test_map_extract_record_to_canonical_raises_without_payload_dict(self):
        with self.assertRaises(ValueError):
            map_extract_record_to_canonical({"payload": "invalid"})

    def test_transform_extract_records_rejects_invalid_required_fields(self):
        extract_records = [
            {
                "run_id": "run-1",
                "extracted_at": "2026-03-22T00:00:00+00:00",
                "source": "youtube.search_plus_videos",
                "hashtag": "focus",
                "duration_bucket": "short",
                "video_id": "abc123",
                "payload": {
                    "snippet": {
                        "publishedAt": "",
                    },
                    "contentDetails": {},
                    "statistics": {},
                },
            }
        ]

        result = transform_extract_records(extract_records)

        self.assertEqual(len(result.records), 0)
        self.assertEqual(len(result.rejected_records), 1)
        self.assertGreaterEqual(result.metrics["error_count"], 1)

    def test_transform_extract_batch_uses_records_key(self):
        extract_batch = {
            "records": [
                {
                    "run_id": "run-1",
                    "extracted_at": "2026-03-22T00:00:00+00:00",
                    "source": "youtube.search_plus_videos",
                    "hashtag": "focus",
                    "duration_bucket": "short",
                    "video_id": "abc123",
                    "payload": {
                        "snippet": {"publishedAt": "2026-01-01T00:00:00Z"},
                        "contentDetails": {},
                        "statistics": {},
                    },
                }
            ]
        }

        result = transform_extract_batch(extract_batch)

        self.assertEqual(result.metrics["input_records"], 1)


if __name__ == "__main__":
    unittest.main()
