from http.client import HTTPConnection
from http.server import HTTPServer
from pathlib import Path
import json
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
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = self.server.accounts = launch.Accounts(self.root, {})
        self.server.forced = True
        self.server.update_source = ""
        self.server.page = "__CONFIG__"
        self.server.config = {}
        self.server.cookie = "orange_test"
        self.store.start_setup(True)
        self.token = self.store.login({"password": "test-only-admin", "code": self.store.code}, "local")
        self.store.login_policy(True)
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

    def request(self, headers, body=b"x", method="POST"):
        conn = HTTPConnection(*self.server.server_address, timeout=3)
        self.addCleanup(conn.close)
        headers = {"Host": "example.test", "Origin": "https://example.test",
                   "Cookie": "orange_test=" + self.token, "X-Page": launch.fingerprint(self.token), **headers}
        conn.request(method, "/", body, headers)
        r = conn.getresponse()
        return r.status, r.read()

    def post(self, headers):
        return self.request(headers)[0]

    def action(self, action, **data):
        return self.request({"X-Workbench": action}, json.dumps(data))

    def ordinary(self, name="user"):
        self.assertEqual(self.action("create-user", name=name, password="example-tests")[0], 200)
        return self.store.login(dict(name=name, password="example-tests"), "local")

    def test_origin_and_shared_controls(self):
        status = {"X-Workbench": "status"}
        self.assertEqual(self.post(status), 200)
        self.assertEqual(self.post({**status, "Origin": "https://untrusted.test"}), 403)
        self.assertEqual(self.post({**status, "Host": "untrusted.test"}), 403)
        for action in ("folder", "sharing", "cancel-score"):
            self.assertEqual(self.post({"X-Workbench": action}), 403)

    def test_local_owner_with_lan_enabled_and_optional_login(self):
        self.server.forced = False
        self.store.login_policy(False)
        self.token = ""
        host = f"127.0.0.1:{self.server.server_port}"
        local = {"Host": host, "Origin": "http://" + host, "X-Page": "local"}
        config = json.loads(self.request(local, method="GET")[1])
        self.assertTrue(config["account"]["admin"])
        self.assertTrue(config["account"]["network"])
        self.assertFalse(config["shared"])
        for remote in ({}, {**local, "X-Forwarded-For": "192.0.2.5"}):
            self.assertTrue(json.loads(self.request(remote, method="GET")[1])["account"]["guest"])
        self.assertEqual(self.request({**local, "X-Workbench": "login-policy"}, '{"required":true}')[0], 200)
        self.assertIn(b'id="login"', self.request(local, method="GET")[1])
        self.assertEqual(self.post({**local, "X-Workbench": "status"}), 401)

    def test_guest_can_use_public_voices_but_has_no_account_or_server_controls(self):
        self.store.login_policy(False)
        file = self.root / "preview.wav"
        file.write_bytes(b"demo")
        self.store.save(1, file, "demo", transcript="text")
        item, = self.store.items(1, "voices")
        self.token = ""
        def guest(action, **body):
            return self.request({"X-Workbench": action, "X-Page": "guest"}, json.dumps(body))
        config = json.loads(self.request({}, method="GET")[1])
        self.assertEqual(config["pageId"], "guest")
        self.assertFalse(config["manageModels"])
        self.assertEqual(guest("voices"), (200, b"[]"))
        self.assertEqual(guest("read-item", id=item["id"])[0], 403)
        self.store.media(1, "publish-voice", dict(id=item["id"], public=True))
        self.assertEqual(guest("read-item", id=item["id"]), (200, b"demo"))
        for action in ("settings", "save-voice", "delete-item", "publish-voice", "outputs", "change-password",
                       "users", "create-user", "admin-password", "sharing", "login-policy", "install-status",
                       "install-model", "remove-model", "release", "verify", "folder"):
            self.assertEqual(guest(action, id=1)[0], 403, action)
        self.assertEqual(guest("status")[0], 200)
        self.store.login_policy(True)
        self.assertEqual(guest("status")[0], 401)

    def test_guest_outputs_are_temporary_for_all_result_types(self):
        self.store.login_policy(False)
        self.token = ""
        headers = {"Content-Type": "multipart/form-data", "X-Page": "guest", "X-Music-Key": "test-only"}
        (self.root / "cache").mkdir()
        result = {}
        def generate(job, fields):
            (job / "render.wav").write_bytes(b"sample")
            (job / "render.zip").write_bytes(b"stems")
            return result
        with patch.object(launch, "ROOT", self.root), patch.object(launch.library, "inspect_model", return_value={"state": "ready"}), \
             patch.object(launch, "read_form") as read, patch.object(launch, "generate", side_effect=generate):
            for model, result in (("restore", dict(seed=0, duration=1, sample_rate=48000, elapsed=1, reused=False)),
                                  ("bandit", dict(tracks=[])), ("moss", dict(segments=[{"text":"demo"}])),
                                  ("ace-q4", dict(abc="score"))):
                read.return_value = {"model": model}
                if model == "ace-q4":
                    self.assertEqual(self.post(headers), 422)
                    headers["X-ACE-Terms"] = "accepted"
                status, content = self.request(headers)
                self.assertEqual(status, 200)
                self.assertTrue(content)
        # HTTPServer dispatches this request after the preceding handler has removed the job.
        self.assertEqual(self.post({"X-Workbench": "status", "X-Page": "guest"}), 200)
        self.assertFalse(list((self.root / "cache").iterdir()))
        self.assertFalse((self.root / "data/users").exists())
        self.assertEqual(self.store.items(1, "outputs"), [])

    def test_hidden_research_preferences_survive_lan_toggle(self):
        self.server.forced = False
        self.store.login_policy(False)
        self.server.shared = False
        host = f"127.0.0.1:{self.server.server_port}"
        headers = {"Host": host, "Origin": "http://" + host, "X-Page": "local"}
        save = {**headers, "X-Workbench": "settings"}
        settings = dict(disabled=["seed-v1", "groovamusic"], selected={"music": "groovamusic"})
        self.assertEqual(self.request(save, json.dumps(settings))[0], 200)
        self.server.shared = True
        visible = json.loads(self.request(headers, method="GET")[1])["settings"]
        self.assertEqual(visible["disabled"], ["seed-v1"])
        self.assertNotIn("music", visible["selected"])
        self.assertEqual(self.request(save, json.dumps({**visible, "language": "en"}))[0], 200)
        self.server.shared = False
        restored = json.loads(self.request(headers, method="GET")[1])["settings"]
        self.assertEqual(restored["language"], "en")
        self.assertEqual(restored["disabled"], settings["disabled"])
        self.assertEqual(restored["selected"], settings["selected"])

    def test_research_personal_and_shared(self):
        key = "groovamusic"
        self.server.config["sources"] = launch.library.sources()
        self.assertIn(key, json.loads(self.request({}, method="GET")[1])["installable"])
        accepted = {"X-Music-Key": "test-only", "X-Groova-Research": "accepted"}
        install = {"X-Workbench": "install-model", "X-Model": key}
        form = {"Content-Type": "multipart/form-data"}
        (self.root / "cache").mkdir()
        with patch.object(launch, "ROOT", self.root), \
             patch.object(launch.library, "start_install", return_value=True) as start, \
             patch.object(launch, "read_form", return_value={"model": key}), \
             patch.object(launch, "generate", return_value={"error": "test"}) as infer:
            self.assertEqual(self.post({**install, "X-Music-Key": "test-only"}), 403)
            self.assertEqual(self.post({**install, "X-Groova-Research": "accepted"}), 403)
            self.assertEqual(self.post({**form, "X-Music-Key": "test-only", "X-ACE-Terms": "accepted"}), 403)
            with patch.object(launch.library, "inspect_model", return_value={"state": "missing"}):
                self.assertEqual(self.post({**install, **accepted}), 200)
            with patch.object(launch.library, "inspect_model", return_value={"state": "ready"}):
                self.assertEqual(self.post({**form, **accepted}), 422)
            self.token = self.ordinary()
            for role in ("user", "guest", "local"):
                headers = {}
                if role == "guest":
                    self.store.login_policy(False)
                    self.token = ""
                    headers = {"X-Page": "guest"}
                if role == "local":
                    self.server.forced = False
                    host = f"127.0.0.1:{self.server.server_port}"
                    headers = {"Host": host, "Origin": "http://" + host, "X-Page": "local"}
                self.assertNotIn(key.encode(), self.request(headers, method="GET")[1])
                self.assertNotIn(key.encode(), self.request({**headers, "X-Workbench": "inventory"})[1])
                self.assertEqual(self.post({**headers, **accepted, **form}), 403)
                for action in ("install-model", "verify", "remove-model"):
                    self.assertEqual(self.post({**headers, **accepted, **install, "X-Workbench": action}), 403)
            self.server.shared = False
            self.assertIn(key, json.loads(self.request(headers, method="GET")[1])["models"])
            start.assert_called_once_with(key)
            infer.assert_called_once()

    def test_install_requires_admin_and_music_consent(self):
        headers = {"X-Workbench": "install-model", "X-Model": "restore"}
        with patch.object(launch.library, "start_install", return_value=True) as start, \
                patch.object(launch.library, "inspect_model", return_value={"state": "missing"}) as inspect:
            admin = self.token
            self.token = self.ordinary()
            self.assertEqual(self.post(headers), 403)
            self.assertEqual(self.post({**headers, "X-Model": "isolate"}), 403)
            self.token = admin
            self.assertEqual(self.post({**headers, "X-Model": "unknown"}), 403)
            self.assertEqual(self.post({**headers, "Origin": "https://untrusted.test"}), 403)
            self.assertEqual(self.post({**headers, "X-Model": "ace-q4", "X-ACE-Terms": "accepted"}), 403)
            self.assertEqual(self.post({**headers, "X-Model": "ace-q4", "X-Music-Key": "test-only"}), 403)
            self.assertEqual(self.post(headers), 200)
            start.assert_called_once_with("restore")
            inspect.return_value = {"state": "broken"}
            self.assertEqual(self.post(headers), 200)
            inspect.return_value = {"state": "ready"}
            self.assertEqual(self.post(headers), 403)

    def test_delete_needs_management_access_and_an_idle_worker(self):
        headers = {"X-Workbench": "remove-model", "X-Model": "restore"}
        with tempfile.TemporaryDirectory() as tmp, patch.object(launch.library, "ROOT", Path(tmp)), \
                patch.object(launch.GPU, "key", "restore"), patch.object(launch.GPU, "release") as release:
            target = Path(tmp) / "models" / launch.library.MODELS["restore"]["files"][0]
            target.parent.mkdir(parents=True)
            target.write_bytes(b"model")
            admin = self.token
            self.token = self.ordinary()
            self.assertEqual(self.post(headers), 403)
            self.token = admin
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

    def test_private_music_and_personal_results(self):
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
            self.assertEqual(self.action("settings", aceTerms=True)[0], 200)
            self.assertEqual(self.post(headers), 200)
            # The next request starts only after the previous handler has cleaned up.
            self.assertEqual(self.post({"X-Workbench": "status"}), 200)
            self.assertFalse(list(Path(tmp).rglob("*.wav")))
            item, = self.store.items(1, "outputs")
            self.assertEqual(self.action("read-item", id=item["id"]), (200, b"example"))

    def test_login_required_and_no_self_registration(self):
        self.token = ""
        status, login = self.request({}, method="GET")
        self.assertIn(b'id="login"', login)
        self.assertNotIn(b"inventory", login)
        for action in ("status", "users", "create-user", "settings", "read-item", "inventory", "voices"):
            self.assertEqual(self.action(action)[0], 401)
        self.assertEqual(self.post({"Content-Type": "multipart/form-data"}), 401)
        self.assertEqual(self.action("login", name="admin", password="wrong")[0], 400)
        self.assertEqual(self.action("login", name="admin", password="test-only-admin")[0], 200)

    def test_settings_and_authority_are_per_account(self):
        admin = self.token
        self.token = self.ordinary()
        with patch.object(launch.GPU, "set_idle") as idle:
            self.assertEqual(self.action("settings", language="en", idle=60, disabled=["restore"])[0], 200)
            idle.assert_not_called()
        self.assertEqual(self.post({"X-Page": launch.fingerprint(admin), "X-Workbench": "status"}), 401)
        for action in ("create-user", "users", "reset-password", "enable-user", "delete-user", "release",
                       "install-status", "install-model", "verify", "remove-model", "sharing", "publish-voice"):
            self.assertEqual(self.action(action, id=1)[0], 403, action)
        ordinary = json.loads(self.request({}, method="GET")[1])
        self.assertFalse(ordinary["manageModels"])
        self.assertEqual(ordinary["settings"]["language"], "en")
        self.assertEqual(ordinary["settings"]["disabled"], ["restore"])
        self.assertNotIn("password", ordinary["account"])
        self.token = admin
        config = json.loads(self.request({}, method="GET")[1])
        self.assertTrue(config["manageModels"])
        self.assertEqual(config["settings"]["disabled"], [])
        self.assertEqual(config["settings"]["language"], "zh")

    def test_disable_reset_delete_and_logout_revoke_sessions(self):
        user = self.ordinary()
        uid = self.store.session(user)["id"]
        for action in ("enable-user", "delete-user", "reset-password"):
            self.assertEqual(self.action(action, id=1)[0], 403)
        self.assertEqual(self.action("create-user", name="ADMIN", password="new secret")[0], 400)
        self.assertEqual(self.action("enable-user", id=uid, enabled=False)[0], 200)
        self.assertIsNone(self.store.session(user))
        self.assertEqual(self.action("login", name="user", password="example-tests")[0], 400)
        self.assertEqual(self.action("enable-user", id=uid, enabled=True)[0], 200)
        user = self.store.login(dict(name="user", password="example-tests"), "local")
        self.assertEqual(self.action("reset-password", id=uid, password="different secret")[0], 200)
        self.assertIsNone(self.store.session(user))
        user = self.store.login(dict(name="user", password="different secret"), "local")
        self.assertEqual(self.action("delete-user", id=uid)[0], 200)
        self.assertIsNone(self.store.session(user))
        self.assertEqual(self.action("logout")[0], 200)
        self.assertEqual(self.action("status")[0], 401)

    def test_change_password_requires_current_password(self):
        self.token = self.ordinary()
        for current in ("", None, "wrong"):
            self.assertEqual(self.action("change-password", current=current, password="another secret")[0] // 100, 4)
        self.assertEqual(self.action("change-password", current="example-tests", password="another secret")[0], 200)
        self.assertEqual(self.action("status")[0], 401)
        self.assertEqual(self.action("login", name="user", password="another secret")[0], 200)

    def test_public_voices_and_private_outputs(self):
        admin, alice, bob = self.token, self.ordinary("alice"), self.ordinary("bob")
        path = self.root / "file.wav"
        path.write_bytes(b"voice")
        self.store.save(1, path, "demo", transcript="words")
        voice, = self.store.items(1, "voices")
        self.token = alice
        self.assertEqual(self.action("read-item", id=voice["id"])[0], 403)
        self.token = admin
        self.assertEqual(self.action("publish-voice", id=voice["id"], public=True)[0], 200)
        self.token = alice
        self.assertEqual(self.action("read-item", id=voice["id"]), (200, b"voice"))
        self.assertEqual(self.action("delete-item", id=voice["id"])[0], 403)
        uid = self.store.session(alice)["id"]
        path.write_bytes(b"result")
        result = self.store.save(uid, path, "restore")
        item, = json.loads(self.action("outputs")[1])
        self.token = bob
        self.assertEqual(json.loads(self.action("outputs")[1]), [])
        for action in ("read-item", "delete-item"):
            self.assertEqual(self.action(action, id=item["id"])[0], 403)
        self.token = admin
        self.assertEqual(self.action("read-item", id=item["id"])[0], 403)
        self.assertEqual(self.action("publish-voice", id=voice["id"], public=False)[0], 200)
        self.assertEqual(self.action("delete-user", id=uid)[0], 200)
        self.assertFalse(result.exists())
        self.token = bob
        self.assertEqual(self.action("read-item", id=voice["id"])[0], 403)
