import unittest
from dataclasses import dataclass

from pipeline.transform.youtube_comment_transform import (
    build_null_diagnostics,
    is_strict_iso8601_timestamp,
    map_extract_comment_to_canonical,
    normalize_optional_non_negative_int,
    transform_extract_comment_batch,
    validate_canonical_comment_record,
)


class TestYoutubeCommentTransform(unittest.TestCase):
    def test_is_strict_iso8601_timestamp(self):
        self.assertTrue(is_strict_iso8601_timestamp("2026-03-23T12:34:56Z"))
        self.assertTrue(is_strict_iso8601_timestamp("2026-03-23T12:34:56+00:00"))
        self.assertFalse(is_strict_iso8601_timestamp("2026-03-23"))
        self.assertFalse(is_strict_iso8601_timestamp("03/23/2026 12:34:56"))

    def test_normalize_optional_non_negative_int(self):
        self.assertEqual(normalize_optional_non_negative_int("10"), 10)
        self.assertEqual(normalize_optional_non_negative_int(5), 5)
        self.assertIsNone(normalize_optional_non_negative_int(None))
        self.assertIsNone(normalize_optional_non_negative_int(""))
        self.assertIsNone(normalize_optional_non_negative_int("abc"))
        self.assertIsNone(normalize_optional_non_negative_int(-1))

    def test_map_extract_comment_to_canonical(self):
        context = {
            "video_id": "video-1",
            "run_id": "run-1",
            "extracted_at": "2026-03-23T00:00:00+00:00",
            "title": "Sample Video",
        }
        extract_comment = {
            "comment_id": "c1",
            "author": "Alice",
            "text": "Nice short",
            "like_count": "7",
            "published_at": "2026-03-23T01:00:00Z",
        }

        record = map_extract_comment_to_canonical(extract_comment, context)

        self.assertEqual(record["comment_id"], "c1")
        self.assertEqual(record["video_id"], "video-1")
        self.assertEqual(record["run_id"], "run-1")
        self.assertEqual(record["source"], "youtube.commentThreads.list")
        self.assertEqual(record["like_count"], 7)
        self.assertEqual(record["title"], "Sample Video")

    def test_validate_canonical_comment_record_valid(self):
        record = {
            "comment_id": "c1",
            "video_id": "video-1",
            "author": "Alice",
            "text": "Nice short",
            "like_count": 3,
            "published_at": "2026-03-23T01:00:00Z",
            "source": "youtube.commentThreads.list",
            "run_id": "run-1",
            "extracted_at": "2026-03-23T00:00:00+00:00",
            "title": "Sample Video",
        }

        self.assertEqual(validate_canonical_comment_record(record), [])

    def test_validate_canonical_comment_record_invalid(self):
        record = {
            "comment_id": "",
            "video_id": "video-1",
            "text": "",
            "like_count": -3,
            "published_at": "not-a-time",
            "run_id": "run-1",
            "extracted_at": "also-not-a-time",
        }

        errors = validate_canonical_comment_record(record)

        self.assertIn("missing required field: comment_id", errors)
        self.assertIn("missing required field: text", errors)
        self.assertIn("invalid ISO 8601 timestamp: published_at", errors)
        self.assertIn("invalid ISO 8601 timestamp: extracted_at", errors)
        self.assertIn("invalid non-negative integer: like_count", errors)

    def test_build_null_diagnostics(self):
        records = [
            {
                "comment_id": "c1",
                "video_id": "v1",
                "author": "Alice",
                "text": "hello",
                "like_count": 1,
                "published_at": "2026-03-23T01:00:00Z",
                "source": "youtube.commentThreads.list",
                "run_id": "run-1",
                "extracted_at": "2026-03-23T00:00:00+00:00",
                "title": "Video One",
            },
            {
                "comment_id": "c2",
                "video_id": "v1",
                "author": "",
                "text": "world",
                "like_count": None,
                "published_at": "2026-03-23T01:05:00Z",
                "source": "youtube.commentThreads.list",
                "run_id": "run-1",
                "extracted_at": "2026-03-23T00:00:00+00:00",
                "title": "Video One",
            },
        ]

        null_counts, null_rates = build_null_diagnostics(records)

        self.assertEqual(null_counts["author"], 1)
        self.assertEqual(null_counts["like_count"], 1)
        self.assertEqual(null_rates["author"], 0.5)
        self.assertEqual(null_rates["like_count"], 0.5)

    def test_transform_extract_comment_batch_happy_path(self):
        extract_batch = {
            "record": {
                "video_id": "video-1",
                "run_id": "run-1",
                "extracted_at": "2026-03-23T00:00:00+00:00",
                "title": "Video One",
                "comments": [
                    {
                        "comment_id": "c1",
                        "author": "Alice",
                        "text": "first",
                        "like_count": "2",
                        "published_at": "2026-03-23T01:00:00Z",
                    },
                    {
                        "comment_id": "c2",
                        "author": "Bob",
                        "text": "second",
                        "like_count": 4,
                        "published_at": "2026-03-23T01:02:00Z",
                    },
                ],
            },
            "raw_payload": {},
            "metrics": {},
        }

        result = transform_extract_comment_batch(extract_batch)

        self.assertEqual(result.metrics["input_comments"], 2)
        self.assertEqual(result.metrics["output_comments"], 2)
        self.assertEqual(result.metrics["rejected_comments"], 0)
        self.assertEqual(result.metrics["duplicates_dropped"], 0)
        self.assertEqual(result.records[0]["like_count"], 2)

    def test_transform_extract_comment_batch_dedupes_by_comment_id(self):
        extract_batch = {
            "record": {
                "video_id": "video-1",
                "run_id": "run-1",
                "extracted_at": "2026-03-23T00:00:00+00:00",
                "title": "Video One",
                "comments": [
                    {
                        "comment_id": "dup-1",
                        "author": "Alice",
                        "text": "first",
                        "like_count": 1,
                        "published_at": "2026-03-23T01:00:00Z",
                    },
                    {
                        "comment_id": "dup-1",
                        "author": "Bob",
                        "text": "second",
                        "like_count": 2,
                        "published_at": "2026-03-23T01:05:00Z",
                    },
                ],
            },
            "raw_payload": {},
            "metrics": {},
        }

        result = transform_extract_comment_batch(extract_batch)

        self.assertEqual(result.metrics["output_comments"], 1)
        self.assertEqual(result.metrics["duplicates_dropped"], 1)
        self.assertIn("duplicate comment_id: dup-1", result.errors[0])

    def test_transform_extract_comment_batch_rejects_non_dict_comment(self):
        extract_batch = {
            "record": {
                "video_id": "video-1",
                "run_id": "run-1",
                "extracted_at": "2026-03-23T00:00:00+00:00",
                "title": "Video One",
                "comments": ["bad-comment-shape"],
            },
            "raw_payload": {},
            "metrics": {},
        }

        result = transform_extract_comment_batch(extract_batch)

        self.assertEqual(result.metrics["rejected_comments"], 1)
        self.assertEqual(result.metrics["output_comments"], 0)
        self.assertIn("invalid comment payload type", result.errors[0])

    def test_transform_extract_comment_batch_invalid_record_type_raises(self):
        with self.assertRaises(ValueError):
            transform_extract_comment_batch({"record": []})

    def test_transform_extract_comment_batch_invalid_comments_type_raises(self):
        with self.assertRaises(ValueError):
            transform_extract_comment_batch(
                {
                    "record": {
                        "video_id": "video-1",
                        "run_id": "run-1",
                        "extracted_at": "2026-03-23T00:00:00+00:00",
                        "title": "Video One",
                        "comments": "not-a-list",
                    }
                }
            )

    def test_transform_extract_comment_batch_accepts_dataclass_batch(self):
        @dataclass(frozen=True)
        class ExtractBatchLike:
            record: dict
            raw_payload: dict
            metrics: dict

        extract_batch = ExtractBatchLike(
            record={
                "video_id": "video-1",
                "run_id": "run-1",
                "extracted_at": "2026-03-23T00:00:00+00:00",
                "title": "Video One",
                "comments": [
                    {
                        "comment_id": "c1",
                        "author": "Alice",
                        "text": "first",
                        "like_count": 1,
                        "published_at": "2026-03-23T01:00:00Z",
                    }
                ],
            },
            raw_payload={},
            metrics={},
        )

        result = transform_extract_comment_batch(extract_batch)

        self.assertEqual(result.metrics["output_comments"], 1)
        self.assertEqual(result.records[0]["comment_id"], "c1")


if __name__ == "__main__":
    unittest.main()
