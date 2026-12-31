import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import launch
from accounts import Accounts


class AccountTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Accounts(self.root, launch.preferences({"language": "en"}))

    def test_legacy_import_and_sharing_survive_restart(self):
        self.assertFalse(self.store.shared())
        self.assertEqual(json.loads(self.store.user(1)["prefs"])["language"], "en")
        with self.assertRaises(ValueError):
            self.store.login_policy(True, "short")
        self.assertFalse(self.store.shared())
        self.store.sharing(True)
        self.store.login_policy(True, "sample password")
        self.store.save_prefs(1, {"language": "zh"})
        restarted = Accounts(self.root, {"language": "en"})
        self.assertTrue(restarted.shared())
        self.assertEqual(json.loads(restarted.user(1)["prefs"])["language"], "zh")
        self.assertNotIn(b"sample password", (self.root / "data/orange.db").read_bytes())
        token = restarted.login(dict(name="admin", password="sample password"), "local")
        restarted.manage("create-user", dict(name="someone", password="example user"))
        visitor = restarted.login(dict(name="someone", password="example user"), "local")
        restarted.sharing(False)
        restarted.login_policy(False)
        self.assertIsNotNone(restarted.session(visitor))
        restarted.start_setup(False)
        self.assertIsNone(restarted.session(visitor))
        self.assertIsNone(restarted.session(token))
        restarted.sharing(True)
        restarted.login_policy(True, "ignored value")
        self.assertTrue(restarted.login(dict(name="admin", password="sample password"), "local"))

    def test_network_password_and_login_are_independent(self):
        self.assertFalse(self.store.requires_login())
        self.store.sharing(True)
        self.assertFalse(self.store.requires_login())
        self.store.start_setup(True)
        self.assertIsNotNone(self.store.code)
        self.store.login_policy(None, "first test password")
        self.assertFalse(self.store.code_file.exists())
        self.assertIsNone(self.store.code)
        self.assertFalse(self.store.requires_login())
        self.store.login_policy(True)
        self.store.sharing(False)
        restarted = Accounts(self.root, {})
        self.assertTrue(restarted.requires_login())
        self.assertFalse(restarted.shared())
        restarted.start_setup(False)
        self.assertTrue(restarted.login(dict(name="admin", password="first test password"), "local"))

    def test_old_account_database_preserves_login(self):
        self.store.login_policy(None, "old password")
        with self.store.db() as db:
            db.execute("DROP TABLE startup")
            db.execute("CREATE TABLE startup (shared INTEGER)")
            db.execute("INSERT INTO startup VALUES(0)")
        restarted = Accounts(self.root, {})
        self.assertTrue(restarted.requires_login())
        restarted.login_policy(False)
        self.assertFalse(Accounts(self.root, {}).requires_login())

    def test_headless_setup_is_one_time_and_bound_to_host_code(self):
        self.store.start_setup(True)
        stale = self.store.code
        self.store.start_setup(True)
        for code in (None, stale):
            with self.assertRaises(ValueError):
                self.store.login(dict(code=code, password="sample password"), "local")
        self.assertIsNone(self.store.user(1)["password"])
        code = self.store.code_file.read_text().strip()
        token = self.store.login(dict(code=code, password="sample password"), "local")
        self.assertEqual(self.store.session(token)["name"], "admin")
        self.assertFalse(self.store.code_file.exists())
        with self.assertRaises(ValueError):
            self.store.login(dict(code=code, password="another password"), "local")
        restarted = Accounts(self.root, {})
        restarted.start_setup(True)
        self.assertIsNone(restarted.code)
        self.assertTrue(restarted.login(dict(name="admin", password="sample password"), "local"))

    def test_reset_before_gpu_probe_and_expiry(self):
        self.store.sharing(True)
        self.store.login_policy(True, "sample password")
        token = self.store.login(dict(name="admin", password="sample password"), "local")
        with patch("accounts.time.time", return_value=10**10):
            self.assertIsNone(self.store.session(token))
        with patch.object(launch, "ROOT", self.root), patch.object(sys, "argv", ["launch", "--reset-admin"]), \
                patch("getpass.getpass", return_value="replacement password"), patch.object(launch, "probe_gpu") as probe:
            launch.main()
            probe.assert_not_called()
        self.assertIsNone(self.store.session(token))
        self.assertTrue(self.store.login(dict(name="admin", password="replacement password"), "local"))

    def test_optional_update_address(self):
        with patch.object(launch, "ROOT", self.root):
            path = self.root / "update-source.txt"
            self.assertEqual(launch.update_source(), "")
            for bad in ("http://example.org/windows-release.json", "https://example.org/other", "file:///x"):
                path.write_text(bad)
                self.assertEqual(launch.update_source(), "")
            url = "https://192.0.2.1/orange/windows-release.json"
            path.write_text(url + "\n", encoding="utf-8-sig")
            self.assertEqual(launch.update_source(), url)
