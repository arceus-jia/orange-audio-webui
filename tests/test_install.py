import hashlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import download


class InstallTest(unittest.TestCase):
    def test_every_file_has_a_source(self):
        files = {name for item in download.MODELS.values() for name in item["files"]}
        self.assertEqual(files, download.FILES.keys())
        self.assertEqual({name.split("/")[0] for name in files}, download.SOURCES.keys())
        for key, source in download.SOURCES.items():
            if key == "bandit":
                self.assertEqual(source, "https://zenodo.org/records/12701995/files")
                continue
            self.assertRegex(source, r"^https://huggingface[.]co/[^/]+/[^/]+/resolve/[0-9a-f]{40}(/.*)?$")

    def test_preserve_existing(self):
        with TemporaryDirectory() as tmp, patch("download.subprocess.run") as run:
            asset = Path(tmp) / "a"
            asset.write_bytes(b"good")
            download.fetch("https://example.org", asset, hashlib.sha256(b"good").hexdigest())
            with self.assertRaises(SystemExit):
                download.fetch("https://example.org", asset, hashlib.sha256(b"new").hexdigest())
            run.assert_not_called()
            self.assertEqual(asset.read_bytes(), b"good")

    def test_verify_before_publish(self):
        def transfer(args, **kwargs):
            Path(args[args.index("-o") + 1]).write_bytes(b"bad")

        with TemporaryDirectory() as tmp, patch("download.subprocess.run", side_effect=transfer):
            asset = Path(tmp) / "a"
            with self.assertRaises(SystemExit):
                download.fetch("https://example.org", asset, hashlib.sha256(b"good").hexdigest())
            self.assertFalse(asset.exists())

    def test_presets(self):
        for preset, unwanted in [("lite", "ace-q8"), ("full", "ace-q4")]:
            with patch.object(sys, "argv", ["download.py", preset]), patch.object(download, "install") as install:
                with self.assertRaises(SystemExit), patch("sys.stderr"):
                    download.main()
                install.assert_not_called()
                sys.argv.append("--accept-ace-license")
                with patch("builtins.print"):
                    download.main()
                paths = [c.args[0] for c in install.call_args_list]
                self.assertEqual(len(paths), len(set(paths)))
                self.assertIn(download.MODELS["sheetsage2"]["files"][0], paths)
                self.assertIn(download.MODELS["moss"]["files"][0], paths)
                self.assertIn(download.MODELS["bandit"]["files"][0], paths)
                self.assertNotIn(download.MODELS["roformer"]["files"][0], paths)
                self.assertIn(download.MODELS["denoise"]["files"][0], paths)
                for key in ("isolate", "restore"):
                    self.assertEqual(download.MODELS[key]["files"][0] in paths, preset == "full")
                self.assertNotIn(download.MODELS[unwanted]["files"][0], paths)
