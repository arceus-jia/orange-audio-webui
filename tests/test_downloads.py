import hashlib
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import library


class ModelDownloadTest(unittest.TestCase):
    def test_research_is_explicit_and_uses_upstream_only(self):
        import download
        from groova_research import checked_archive
        key = "groovamusic"
        files = library.sources()[key]
        self.assertIn("groovamusic/groova.zip", files)
        self.assertFalse(library.MODELS[key]["archive"])
        for url in files.values():
            self.assertTrue(url.startswith(("https://huggingface.co/inclusionAI/GroovaMusic/",
                                            "https://codeload.github.com/inclusionAI/GroovaMusic/",
                                            "https://files.pythonhosted.org/")))
        with patch.object(download, "install") as install, patch("sys.stdout", io.StringIO()):
            with patch.object(sys, "argv", ["download.py", "lite", "full", "all", "--accept-ace-license"]):
                download.main()
            self.assertTrue(set(files).isdisjoint(c.args[0] for c in install.call_args_list))
            install.reset_mock()
            with patch.object(sys, "argv", ["download.py", key]), patch("sys.stderr", io.StringIO()):
                with self.assertRaises(SystemExit):
                    download.main()
                install.assert_not_called()
                sys.argv.append("--accept-groova-research")
                download.main()
            self.assertEqual(set(files), {c.args[0] for c in install.call_args_list})
        with TemporaryDirectory() as tmp, patch.object(library, "ROOT", Path(tmp)):
            path = Path(tmp) / "models/groovamusic/groova.zip"
            path.parent.mkdir(parents=True)
            path.write_bytes(b"unverified archive")
            with self.assertRaisesRegex(RuntimeError, "checksum"):
                checked_archive("groovamusic/groova.zip")

    def test_design_full_and_optional_install(self):
        import download
        key = "qwen-1.7B-design"
        files = set(library.MODELS[key]["files"])
        self.assertEqual(set(library.sources()[key]), files)
        for preset in ("lite", "full", key):
            with patch.object(sys, "argv", ["download.py", preset, "--accept-ace-license"]), \
                    patch.object(download, "install") as install, patch("sys.stdout", io.StringIO()):
                download.main()
            selected = {call.args[0] for call in install.call_args_list}
            self.assertEqual(files & selected, set() if preset == "lite" else files)

    def test_delete_preserves_other_models_and_user_files(self):
        for first, second in (("f5-ja", "f5"), ("f5", "f5-ja"), ("seed-v1", "seed-v2"), ("seed-v2", "seed-v1")):
            with self.subTest(model=first), TemporaryDirectory() as folder, patch.object(library, "ROOT", Path(folder)):
                root = Path(folder) / "models"
                names = set(library.MODELS[first]["files"] + library.MODELS[second]["files"])
                for name in names:
                    (root / name).parent.mkdir(parents=True, exist_ok=True)
                    (root / name).write_bytes(b"x")
                custom = (root / library.MODELS[first]["files"][0]).with_name("my-model.bin")
                custom.write_bytes(b"mine")
                with patch.dict(library.FILES, {name: [1, hashlib.sha256(b"x").hexdigest()] for name in names}):
                    library.remove_model(first)
                    self.assertEqual(library.inspect_model(first)["state"], "missing")
                    self.assertEqual(library.inspect_model(second, verify=True)["state"], "ready")
                    library.remove_model(second)
                    self.assertFalse(any((root / name).exists() for name in names))
                    self.assertEqual(custom.read_bytes(), b"mine")

    def test_delete_rejects_linked_directory_before_touching_files(self):
        with TemporaryDirectory() as folder, patch.object(library, "ROOT", Path(folder)):
            root = Path(folder) / "models"
            weight = root / library.MODELS["f5"]["files"][0]
            weight.parent.mkdir(parents=True)
            weight.write_bytes(b"keep")
            other = Path(folder) / "other"
            other.mkdir()
            config = other / "config.yaml"
            config.write_bytes(b"keep")
            try:
                (root / "vocos").symlink_to(other, target_is_directory=True)
            except OSError:
                self.skipTest("Creating symlinks is unavailable")
            with self.assertRaises(OSError):
                library.remove_model("f5")
            self.assertTrue(weight.exists())
            self.assertTrue(config.exists())

    def test_download_and_verify(self):
        name, = library.MODELS["roformer"]["files"]
        expected = [4, hashlib.sha256(b"good").hexdigest()]
        with TemporaryDirectory() as folder, patch.object(library, "ROOT", Path(folder)), \
                patch.dict(library.FILES, {name: expected}), patch("urllib.request.urlopen") as request:
            target = Path(folder) / "models" / name
            request.side_effect = [OSError(), io.BytesIO(b"bad!")]
            with self.assertRaises(OSError):
                library.install_model("roformer")
            self.assertEqual(list(target.parent.iterdir()), [])
            request.side_effect = [io.BytesIO(b"extra bytes"), io.BytesIO(b"good")]
            library.install_model("roformer")
            self.assertEqual(target.read_bytes(), b"good")
            library.install_model("roformer")
            self.assertEqual(request.call_count, 4)

    def test_one_or_many_files_keep_verified_dependencies(self):
        names = ["f5/vocab.txt", "vocos/config.yaml"]
        expected = [4, hashlib.sha256(b"good").hexdigest()]
        with TemporaryDirectory() as folder, patch.object(library, "ROOT", Path(folder)), \
                patch.dict(library.MODELS["f5"], files=names), \
                patch.dict(library.FILES, {n: expected for n in names}), \
                patch("urllib.request.urlopen") as request:
            request.side_effect = [io.BytesIO(b"good"), OSError(), OSError(), io.BytesIO(b"good")]
            with self.assertRaises(OSError):
                library.install_model("f5")
            self.assertEqual(library.inspect_model("f5")["state"], "broken")
            updates = []
            library.install_model("f5", lambda done, total: updates.append((done, total)))
            self.assertEqual(library.inspect_model("f5", verify=True)["state"], "ready")
            self.assertEqual(updates[-1], (8, 8))
            self.assertEqual(request.call_count, 4)

    def test_japanese_checkpoint_verified_before_and_after_conversion(self):
        name = library.JAPANESE
        expected = [4, hashlib.sha256(b"good").hexdigest()]
        with TemporaryDirectory() as folder, patch.object(library, "ROOT", Path(folder)), \
                patch.dict(library.MODELS["f5-ja"], files=[name]), \
                patch.dict(library.FILES, {name: expected}), patch.object(library, "JAPANESE_SIZE", 3), \
                patch.object(library, "JAPANESE_SHA", hashlib.sha256(b"raw").hexdigest()), \
                patch.object(library, "convert_japanese") as convert, patch("urllib.request.urlopen") as request:
            request.side_effect = [io.BytesIO(b"bad"), io.BytesIO(b"bad"), io.BytesIO(b"raw"), io.BytesIO(b"raw")]
            with self.assertRaises(OSError):
                library.install_model("f5-ja")
            convert.assert_not_called()
            target = Path(folder) / "models" / name
            convert.side_effect = lambda raw, out: out.write_bytes(b"oops")
            with self.assertRaises(OSError):
                library.install_model("f5-ja")
            self.assertFalse(target.exists())
            convert.side_effect = lambda raw, out: out.write_bytes(b"good")
            library.install_model("f5-ja")
            self.assertEqual(list(target.parent.iterdir()), [target])
            self.assertEqual(target.read_bytes(), b"good")

    def test_use_working_mirror_for_remaining_files(self):
        names = ["f5/vocab.txt", "vocos/config.yaml"]
        expected = [4, hashlib.sha256(b"good").hexdigest()]
        with TemporaryDirectory() as folder, patch.object(library, "ROOT", Path(folder)), \
                patch.dict(library.MODELS["f5"], files=names), \
                patch.dict(library.FILES, {n: expected for n in names}), \
                patch("urllib.request.urlopen") as request:
            request.side_effect = [TimeoutError(), io.BytesIO(b"good"), io.BytesIO(b"good")]
            library.install_model("f5")
            hosts = [call.args[0].split("/")[2] for call in request.call_args_list]
            self.assertEqual(hosts, ["huggingface.co", "hf-mirror.com", "hf-mirror.com"])

    def test_failed_installs_report_a_safe_reason_and_allow_a_retry(self):
        name, = library.MODELS["restore"]["files"]
        expected = [4, hashlib.sha256(b"good").hexdigest()]

        def install(state, reason):
            self.assertTrue(library.start_install("restore"))
            self.assertTrue(library.install_lock.acquire(timeout=3))
            library.install_lock.release()
            self.assertEqual(library.installation["state"], state)
            self.assertEqual(library.installation["reason"], reason)

        with TemporaryDirectory() as folder, patch.object(library, "ROOT", Path(folder)), \
                patch.dict(library.FILES, {name: expected}), patch.dict(library.installation), \
                patch("urllib.request.urlopen") as request:
            request.side_effect = [TimeoutError("private detail"), OSError("connection failed"),
                                   io.BytesIO(b"bad!"), io.BytesIO(b"bad!"), io.BytesIO(b"good")]
            install("error", "network")
            install("error", "verification")
            with patch("tempfile.TemporaryDirectory", side_effect=PermissionError("private path")):
                install("error", "storage")
            self.assertEqual(request.call_count, 4)
            self.assertEqual(list((Path(folder) / "models" / name).parent.iterdir()), [])
            install("done", None)
            self.assertEqual(library.inspect_model("restore", verify=True)["state"], "ready")
