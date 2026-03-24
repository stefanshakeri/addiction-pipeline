import tempfile
import unittest
from pathlib import Path

from pipeline.extract.common_extract_utils import (
    load_hashtags_from_csv,
    normalize_hashtags,
)


class TestCommonExtractUtils(unittest.TestCase):
    def test_normalize_hashtags_strips_hash_whitespace_and_dedupes(self):
        values = ["  #gaming  ", "focus", "#gaming", "", "   ", "#study"]

        result = normalize_hashtags(values)

        self.assertEqual(result, ["gaming", "focus", "study"])

    def test_load_hashtags_from_csv_single_column_without_header(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "hashtags.csv"
            csv_path.write_text("gaming\nfocus\n#study\n", encoding="utf-8")

            result = load_hashtags_from_csv(str(csv_path))

            self.assertEqual(result, ["gaming", "focus", "study"])

    def test_load_hashtags_from_csv_with_header(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "hashtags.csv"
            csv_path.write_text("hashtag\n#gaming\nfocus\n", encoding="utf-8")

            result = load_hashtags_from_csv(str(csv_path))

            self.assertEqual(result, ["gaming", "focus"])


if __name__ == "__main__":
    unittest.main()
