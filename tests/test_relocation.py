import unittest
from pathlib import Path
from unittest.mock import patch

from ml.relocation import PATCHES, compatible_code
from ml.training.config import STATE
from ml.training.experiment_registry import local_path
from ml.resume_audit import inspect_run


class RelocationTests(unittest.TestCase):
    def test_known_roots(self):
        suffix = "data/ml/registry/v1/selection.parquet"
        for key in (suffix, str(STATE), "C:/Users/Temka/CryptoML/" + suffix):
            self.assertEqual(local_path(key), STATE)

    def test_reject_escape(self):
        for key in ("../outside", "C:/elsewhere/x", "C:/Users/Temka/CryptoML2/x", "C:x"):
            with self.assertRaises(ValueError):
                local_path(key)

    def test_only_exact_patches(self):
        for path, (patched, old) in PATCHES.items():
            key = str(Path(path))
            self.assertEqual(compatible_code({key: patched})[key], old)
            self.assertEqual(compatible_code({key: "changed"})[key], "changed")

    @patch("ml.training.checkpoint.load")
    @patch("ml.resume_audit.load")
    def test_corrupt_output(self, read, validate):
        from ml.training.config import sha
        artifacts = {"checkpoints": Path(__file__), "models": Path(__file__)}
        record = dict(signature="sig", files={"models": sha(Path(__file__))})
        read.return_value = validate.return_value = record
        with patch("ml.resume_audit.paths", side_effect=lambda key: artifacts.copy()), \
             patch("ml.training.checkpoint.paths", side_effect=lambda key: artifacts.copy()):
            self.assertEqual(inspect_run("key","sig"), "valid")
            record["files"]["models"] = "bad"
            self.assertIn("SHA-256 mismatch", inspect_run("key","sig"))
            self.assertIn("signature mismatch", inspect_run("key","changed"))
