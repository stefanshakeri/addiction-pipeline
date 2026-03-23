import unittest

from pipeline.transform.youtube_video_transform import (
    is_strict_iso8601_timestamp,
    map_extract_record_to_canonical,
    normalize_optional_non_negative_int,
    parse_iso8601_duration_to_seconds,
    transform_extract_batch,
    transform_extract_records,
    validate_canonical_video_record,
)


class TestYoutubeVideoTransform(unittest.TestCase):
    def test_is_strict_iso8601_timestamp(self):
        self.assertTrue(is_strict_iso8601_timestamp("2026-03-22T12:34:56Z"))
        self.assertTrue(is_strict_iso8601_timestamp("2026-03-22T12:34:56+00:00"))
        self.assertFalse(is_strict_iso8601_timestamp("2026-03-22"))
        self.assertFalse(is_strict_iso8601_timestamp("2026/03/22T12:34:56Z"))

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

    def test_transform_extract_records_continues_after_mapping_exception(self):
        extract_records = [
            {
                "run_id": "run-1",
                "extracted_at": "2026-03-22T00:00:00+00:00",
                "source": "youtube.search_plus_videos",
                "hashtag": "focus",
                "duration_bucket": "short",
                "video_id": "bad-record",
                "payload": "not-a-dict",
            },
            {
                "run_id": "run-1",
                "extracted_at": "2026-03-22T00:00:00+00:00",
                "source": "youtube.search_plus_videos",
                "hashtag": "focus",
                "duration_bucket": "short",
                "video_id": "good-record",
                "payload": {
                    "id": "good-record",
                    "snippet": {
                        "channelId": "ch1",
                        "channelTitle": "Channel One",
                        "title": "Valid title",
                        "description": "Valid description",
                        "publishedAt": "2026-01-01T00:00:00Z",
                    },
                    "contentDetails": {"duration": "PT30S"},
                    "statistics": {},
                },
            },
        ]

        result = transform_extract_records(extract_records)

        self.assertEqual(result.metrics["input_records"], 2)
        self.assertEqual(result.metrics["output_records"], 1)
        self.assertEqual(result.metrics["rejected_records"], 1)
        self.assertEqual(result.records[0]["video_id"], "good-record")
        self.assertIn("record_index=0: invalid extract record", result.errors[0])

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

    def test_transform_extract_records_stamps_schema_version_when_provided(self):
        extract_records = [
            {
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
                    "statistics": {},
                },
            }
        ]

        result = transform_extract_records(extract_records, schema_version="silver_v1")

        self.assertEqual(result.records[0]["schema_version"], "silver_v1")
        self.assertEqual(result.metrics["schema_version"], "silver_v1")

    def test_transform_extract_records_does_not_stamp_schema_version_when_missing(self):
        extract_records = [
            {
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
                    "statistics": {},
                },
            }
        ]

        result = transform_extract_records(extract_records)

        self.assertNotIn("schema_version", result.records[0])
        self.assertIsNone(result.metrics["schema_version"])

    def test_transform_extract_batch_passes_schema_version(self):
        extract_batch = {
            "schema_version": "silver_v2",
            "records": [
                {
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
                        "statistics": {},
                    },
                }
            ],
        }

        result = transform_extract_batch(extract_batch)

        self.assertEqual(result.records[0]["schema_version"], "silver_v2")
        self.assertEqual(result.metrics["schema_version"], "silver_v2")

    def test_transform_extract_records_dedupes_by_video_id_first_seen_wins(self):
        extract_records = [
            {
                "run_id": "run-1",
                "extracted_at": "2026-03-22T00:00:00+00:00",
                "source": "youtube.search_plus_videos",
                "hashtag": "focus",
                "duration_bucket": "short",
                "video_id": "dup-1",
                "payload": {
                    "id": "dup-1",
                    "snippet": {
                        "channelId": "ch1",
                        "channelTitle": "Channel One",
                        "title": "First title",
                        "description": "first",
                        "publishedAt": "2026-01-01T00:00:00Z",
                    },
                    "contentDetails": {"duration": "PT10S"},
                    "statistics": {},
                },
            },
            {
                "run_id": "run-1",
                "extracted_at": "2026-03-22T00:00:00+00:00",
                "source": "youtube.search_plus_videos",
                "hashtag": "focus",
                "duration_bucket": "short",
                "video_id": "dup-1",
                "payload": {
                    "id": "dup-1",
                    "snippet": {
                        "channelId": "ch2",
                        "channelTitle": "Channel Two",
                        "title": "Second title",
                        "description": "second",
                        "publishedAt": "2026-01-02T00:00:00Z",
                    },
                    "contentDetails": {"duration": "PT20S"},
                    "statistics": {},
                },
            },
        ]

        result = transform_extract_records(extract_records)

        self.assertEqual(result.metrics["input_records"], 2)
        self.assertEqual(result.metrics["output_records"], 1)
        self.assertEqual(result.metrics["duplicates_dropped"], 1)
        self.assertEqual(result.records[0]["title"], "First title")
        self.assertIn("record_index=1: duplicate video_id: dup-1", result.errors)

    def test_transform_extract_records_includes_richer_metrics(self):
        extract_records = [
            {
                "run_id": "run-1",
                "extracted_at": "2026-03-22T00:00:00+00:00",
                "source": "youtube.search_plus_videos",
                "hashtag": "focus",
                "duration_bucket": "short",
                "video_id": "v1",
                "payload": {
                    "id": "v1",
                    "snippet": {
                        "channelId": "ch1",
                        "channelTitle": "Channel One",
                        "title": "First",
                        "description": "Has description",
                        "publishedAt": "2026-01-01T00:00:00Z",
                    },
                    "contentDetails": {"duration": "PT10S"},
                    "statistics": {"viewCount": "10", "likeCount": "1", "commentCount": "1"},
                },
            },
            {
                "run_id": "run-1",
                "extracted_at": "2026-03-22T00:00:00+00:00",
                "source": "youtube.search_plus_videos",
                "hashtag": "study",
                "duration_bucket": "short",
                "video_id": "v2",
                "payload": {
                    "id": "v2",
                    "snippet": {
                        "channelId": "ch2",
                        "channelTitle": "Channel Two",
                        "title": "Second",
                        "description": "",
                        "publishedAt": "2026-01-02T00:00:00Z",
                    },
                    "contentDetails": {"duration": "PT20S"},
                    "statistics": {"viewCount": "20", "likeCount": "2"},
                },
            },
        ]

        result = transform_extract_records(extract_records)

        self.assertEqual(result.metrics["per_hashtag_output_counts"], {"focus": 1, "study": 1})
        self.assertEqual(result.metrics["null_counts_by_field"]["description"], 1)
        self.assertEqual(result.metrics["null_counts_by_field"]["comment_count"], 1)
        self.assertEqual(result.metrics["null_rates_by_field"]["description"], 0.5)
        self.assertEqual(result.metrics["null_rates_by_field"]["comment_count"], 0.5)

    def test_validate_canonical_video_record_invalid_published_at_timestamp(self):
        record = {
            "video_id": "abc123",
            "published_at": "2026-03-22",
            "run_id": "run-1",
            "extracted_at": "2026-03-22T00:00:00+00:00",
        }

        errors = validate_canonical_video_record(record)

        self.assertIn("invalid ISO 8601 timestamp: published_at", errors)

    def test_validate_canonical_video_record_invalid_extracted_at_timestamp(self):
        record = {
            "video_id": "abc123",
            "published_at": "2026-03-22T00:00:00Z",
            "run_id": "run-1",
            "extracted_at": "not-a-timestamp",
        }

        errors = validate_canonical_video_record(record)

        self.assertIn("invalid ISO 8601 timestamp: extracted_at", errors)

    def test_validate_canonical_video_record_valid_timestamps(self):
        record = {
            "video_id": "abc123",
            "published_at": "2026-03-22T00:00:00Z",
            "run_id": "run-1",
            "extracted_at": "2026-03-22T00:00:00+00:00",
            "duration_bucket": "short",
        }

        errors = validate_canonical_video_record(record)

        self.assertEqual(errors, [])

    def test_validate_canonical_video_record_coerces_numeric_fields(self):
        record = {
            "video_id": "abc123",
            "published_at": "2026-03-22T00:00:00Z",
            "run_id": "run-1",
            "extracted_at": "2026-03-22T00:00:00+00:00",
            "duration_seconds": "60",
            "view_count": "100",
            "like_count": "5",
            "comment_count": "2",
            "duration_bucket": "short",
        }

        errors = validate_canonical_video_record(record)

        self.assertEqual(errors, [])
        self.assertEqual(record["duration_seconds"], 60)
        self.assertEqual(record["view_count"], 100)
        self.assertEqual(record["like_count"], 5)
        self.assertEqual(record["comment_count"], 2)

    def test_validate_canonical_video_record_rejects_negative_numeric_value(self):
        record = {
            "video_id": "abc123",
            "published_at": "2026-03-22T00:00:00Z",
            "run_id": "run-1",
            "extracted_at": "2026-03-22T00:00:00+00:00",
            "view_count": -1,
            "duration_bucket": "short",
        }

        errors = validate_canonical_video_record(record)

        self.assertIn("invalid non-negative integer: view_count", errors)

    def test_validate_canonical_video_record_rejects_non_numeric_string(self):
        record = {
            "video_id": "abc123",
            "published_at": "2026-03-22T00:00:00Z",
            "run_id": "run-1",
            "extracted_at": "2026-03-22T00:00:00+00:00",
            "like_count": "oops",
            "duration_bucket": "short",
        }

        errors = validate_canonical_video_record(record)

        self.assertIn("invalid non-negative integer: like_count", errors)

    def test_validate_canonical_video_record_rejects_non_short_duration_bucket(self):
        record = {
            "video_id": "abc123",
            "published_at": "2026-03-22T00:00:00Z",
            "run_id": "run-1",
            "extracted_at": "2026-03-22T00:00:00+00:00",
            "duration_bucket": "medium",
        }

        errors = validate_canonical_video_record(record)

        self.assertIn("invalid duration_bucket: expected one of ['short']", errors)

    def test_validate_canonical_video_record_rejects_duration_over_shorts_limit(self):
        record = {
            "video_id": "abc123",
            "published_at": "2026-03-22T00:00:00Z",
            "run_id": "run-1",
            "extracted_at": "2026-03-22T00:00:00+00:00",
            "duration_bucket": "short",
            "duration_seconds": 61,
        }

        errors = validate_canonical_video_record(record)

        self.assertIn("invalid shorts duration: duration_seconds must be <= 60", errors)

    def test_validate_canonical_video_record_accepts_duration_at_shorts_limit(self):
        record = {
            "video_id": "abc123",
            "published_at": "2026-03-22T00:00:00Z",
            "run_id": "run-1",
            "extracted_at": "2026-03-22T00:00:00+00:00",
            "duration_bucket": "short",
            "duration_seconds": 60,
        }

        errors = validate_canonical_video_record(record)

        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
