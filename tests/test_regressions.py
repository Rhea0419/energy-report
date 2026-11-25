import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("HF_SPACE", "true")

import main
import storage
from models import CollectionStatus, SystemState


class SecurityTests(unittest.TestCase):
    def test_safe_file_accepts_expected_child(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self.assertEqual(main.safe_file(base, "report.md", {".md"}), (base / "report.md").resolve())

    def test_safe_file_rejects_traversal_and_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            for filename in ("../secret.md", "/tmp/secret.md", "report.exe"):
                with self.subTest(filename=filename), self.assertRaises(main.HTTPException):
                    main.safe_file(Path(tmp), filename, {".md"})


class StatePersistenceTests(unittest.TestCase):
    def test_collection_state_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(storage, "SYSTEM_DIR", Path(tmp)):
            original = SystemState(
                accounts={"测试号": CollectionStatus(account_name="测试号", biz="gh_test")},
                total_articles_collected=3,
            )
            storage.save_state(original)
            loaded = storage.load_state()
            self.assertIsInstance(loaded.accounts["测试号"], CollectionStatus)
            self.assertEqual(loaded.total_articles_collected, 3)


if __name__ == "__main__":
    unittest.main()
