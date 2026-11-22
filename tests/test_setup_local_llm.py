"""Offline regression tests for setup planning and model activation."""
from __future__ import annotations

import contextlib
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "setup_local_llm.py"
SPEC = importlib.util.spec_from_file_location("setup_local_llm", SCRIPT)
setup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(setup)


class SetupLocalModelTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.storage = Path(self.temp.name) / "new-storage"

    def run_main(self, *extra):
        args = [str(SCRIPT), "--storage-root", str(self.storage),
                "--model-repo", "Qwen/Example-GGUF", "--quant", "Q4_K_M", *extra]
        output = io.StringIO()
        with mock.patch("sys.argv", args), contextlib.redirect_stdout(output):
            self.assertEqual(setup.main(), 0)
        return output.getvalue()

    def existing_model(self):
        directory = self.storage / "models" / "gguf"
        directory.mkdir(parents=True)
        model = directory / "example-q4_k_m.gguf"
        model.write_bytes(b"test-model")
        pointer = directory / "active_model.txt"
        pointer.write_text("previous-model.gguf\n", encoding="utf-8")
        return model, pointer

    def test_fresh_dry_run_needs_no_downloader_and_creates_nothing(self):
        with mock.patch.object(setup, "resolve_hf_cli", side_effect=AssertionError("dry run consulted downloader")), \
             mock.patch.object(setup.subprocess, "run") as run:
            output = self.run_main("--dry-run")
        run.assert_not_called()
        self.assertFalse(self.storage.exists())
        self.assertIn("would download", output)
        self.assertIn("would activate", output)
        self.assertNotIn("active model:", output)

    def test_existing_dry_run_preserves_model_and_active_pointer(self):
        model, pointer = self.existing_model()
        with mock.patch.object(setup, "download_matching_gguf") as download:
            output = self.run_main("--dry-run")
        download.assert_not_called()
        self.assertEqual(model.read_bytes(), b"test-model")
        self.assertEqual(pointer.read_text(encoding="utf-8"), "previous-model.gguf\n")
        self.assertIn("would activate existing model", output)

    def test_existing_model_can_still_be_activated(self):
        model, pointer = self.existing_model()
        with mock.patch.object(setup, "download_matching_gguf") as download:
            self.run_main()
        download.assert_not_called()
        self.assertEqual(pointer.read_text(encoding="utf-8"), model.name + "\n")

    def test_missing_model_is_downloaded_then_activated(self):
        def fake_download(repo_id, quant, directory, dry_run):
            self.assertEqual(repo_id, "Qwen/Example-GGUF")
            self.assertEqual(quant, "Q4_K_M")
            self.assertFalse(dry_run)
            self.assertTrue(directory.is_dir())
            (directory / "example-q4_k_m.gguf").write_bytes(b"downloaded-model")

        with mock.patch.object(setup, "download_matching_gguf", side_effect=fake_download) as download:
            self.run_main()
        download.assert_called_once()
        pointer = self.storage / "models" / "gguf" / "active_model.txt"
        self.assertEqual(pointer.read_text(encoding="utf-8"), "example-q4_k_m.gguf\n")

    def test_missing_download_does_not_replace_existing_pointer(self):
        directory = self.storage / "models" / "gguf"
        directory.mkdir(parents=True)
        pointer = directory / "active_model.txt"
        pointer.write_text("previous-model.gguf\n", encoding="utf-8")
        with mock.patch.object(setup, "download_matching_gguf"), \
             self.assertRaisesRegex(SystemExit, "No matching GGUF"):
            self.run_main()
        self.assertEqual(pointer.read_text(encoding="utf-8"), "previous-model.gguf\n")


if __name__ == "__main__":
    unittest.main()
