from http.client import HTTPConnection
from http.server import HTTPServer
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import launch


class SharedTest(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), launch.Page)
        self.server.shared = True
        self.server.manage_models = False
        self.server.installable = []
        self.server.music_key = b"test-only"
        self.server.settings = launch.preferences({})
        self.server.allowed_hosts = {"example.test"}
        thread = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        quiet = patch.object(launch.Page, "log_message")
        quiet.start()
        self.addCleanup(quiet.stop)

    def post(self, headers):
        conn = HTTPConnection(*self.server.server_address, timeout=3)
        self.addCleanup(conn.close)
        headers = {"Host": "example.test", "Origin": "https://example.test", **headers}
        conn.request("POST", "/", b"x", headers)
        r = conn.getresponse()
        r.read()
        return r.status

    def test_origin_and_shared_controls(self):
        status = {"X-Workbench": "status"}
        self.assertEqual(self.post(status), 200)
        self.assertEqual(self.post({**status, "Origin": "https://untrusted.test"}), 403)
        self.assertEqual(self.post({**status, "Host": "untrusted.test"}), 403)
        for action in ("folder", "settings", "cancel-score"):
            self.assertEqual(self.post({"X-Workbench": action}), 403)

    def test_install_only_allowed_missing_models(self):
        headers = {"X-Workbench": "install-model", "X-Model": "restore"}
        with patch.object(launch.library, "start_install", return_value=True) as start, \
                patch.object(launch.library, "inspect_model", return_value={"state": "missing"}) as inspect:
            self.assertEqual(self.post(headers), 403)
            self.server.installable = ["restore", "ace-q4"]
            self.assertEqual(self.post({**headers, "X-Model": "isolate"}), 403)
            self.assertEqual(self.post({**headers, "X-Model": "unknown"}), 403)
            self.assertEqual(self.post({**headers, "Origin": "https://untrusted.test"}), 403)
            self.assertEqual(self.post({**headers, "X-Model": "ace-q4", "X-ACE-Terms": "accepted"}), 403)
            self.assertEqual(self.post({**headers, "X-Model": "ace-q4", "X-Music-Key": "test-only"}), 403)
            self.assertEqual(self.post(headers), 200)
            for state in ("ready", "broken"):
                inspect.return_value = {"state": state}
                self.assertEqual(self.post(headers), 403)
            start.assert_called_once_with("restore")
            self.server.manage_models = True
            self.assertEqual(self.post(headers), 200)
            inspect.return_value = {"state": "ready"}
            self.assertEqual(self.post(headers), 403)

    def test_delete_needs_management_access_and_an_idle_worker(self):
        headers = {"X-Workbench": "remove-model", "X-Model": "restore"}
        self.server.installable = list(launch.worker.CATALOG)
        with tempfile.TemporaryDirectory() as tmp, patch.object(launch.library, "ROOT", Path(tmp)), \
                patch.object(launch.GPU, "key", "restore"), patch.object(launch.GPU, "release") as release:
            target = Path(tmp) / "models" / launch.library.MODELS["restore"]["files"][0]
            target.parent.mkdir(parents=True)
            target.write_bytes(b"model")
            self.assertEqual(self.post(headers), 403)
            self.server.manage_models = True
            self.assertEqual(self.post({**headers, "Origin": "https://untrusted.test"}), 403)
            self.assertEqual(self.post({**headers, "X-Model": "../cache"}), 403)
            self.assertEqual(self.post({**headers, "X-Model": "ace-q4"}), 403)
            for lock in (launch.QUEUE, launch.library.install_lock, launch.library.verify_lock):
                with lock:
                    self.assertEqual(self.post(headers), 409)
            release.assert_not_called()
            release.return_value = "busy"
            self.assertEqual(self.post(headers), 409)
            self.assertTrue(target.exists())
            release.return_value = "released"
            self.assertEqual(self.post(headers), 200)
            self.assertEqual(release.call_count, 2)
            self.assertFalse(target.exists())

    def test_transcript_is_returned_without_music_key_or_wav(self):
        headers = {"Content-Type": "multipart/form-data"}
        with tempfile.TemporaryDirectory() as tmp, patch.object(launch, "ROOT", Path(tmp)), \
             patch.object(launch, "read_form", return_value={"model": "moss"}), \
             patch.object(launch.library, "inspect_model", return_value={"state": "ready"}), \
             patch.object(launch, "generate", return_value={"segments": [{"text": "你好"}]}):
            (Path(tmp) / "cache").mkdir()
            self.assertEqual(self.post(headers), 200)
            self.assertEqual(self.post({"X-Workbench": "status"}), 200)
            self.assertFalse(list((Path(tmp) / "cache").iterdir()))

    def test_private_music_and_temporary_results(self):
        def generate(job, fields):
            (job / "render.wav").write_bytes(b"example")
            return dict(seed=1, reused=False, duration=2, sample_rate=48000, elapsed=1)

        headers = {"Content-Type": "multipart/form-data"}
        with tempfile.TemporaryDirectory() as tmp, patch.object(launch, "ROOT", Path(tmp)), \
             patch.object(launch, "read_form", return_value={"model": "ace-q4"}), \
             patch.object(launch.library, "inspect_model", return_value={"state": "ready"}), \
             patch.object(launch, "generate", side_effect=generate) as infer:
            (Path(tmp) / "cache").mkdir()
            self.assertEqual(self.post(headers), 403)
            headers["X-Music-Key"] = "test-only"
            self.assertEqual(self.post(headers), 422)
            infer.assert_not_called()
            headers["X-ACE-Terms"] = "accepted"
            self.assertEqual(self.post(headers), 200)
            # The next request starts only after the previous handler has cleaned up.
            self.assertEqual(self.post({"X-Workbench": "status"}), 200)
            self.assertFalse(list(Path(tmp).rglob("*.wav")))
