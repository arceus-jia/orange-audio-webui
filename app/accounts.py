"""Local accounts, per-user preferences and saved media for the workbench."""
from contextlib import contextmanager
import hashlib
import json
import re
import secrets
import shutil
import sqlite3
import threading
import time


class Denied(Exception):
    pass


def password_hash(password):
    if not isinstance(password, str) or not 10 <= len(password) <= 128 or not password.strip():
        raise ValueError("密码需为 10–128 个字符。")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    return salt + digest


def matches(password, stored):
    if not isinstance(password, str) or len(password) > 128:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), stored[:16], 600_000)
    return secrets.compare_digest(digest, stored[16:])


def fingerprint(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Accounts:
    def __init__(self, root, legacy):
        self.root = root
        self.data = root / "data"
        self.data.mkdir(mode=0o700, exist_ok=True)
        self.code_file = self.data / "setup-code.txt"
        self.code = None
        self.lock = threading.Lock()
        self.failures = {}
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE COLLATE NOCASE,
                    password BLOB, enabled INTEGER DEFAULT 1, prefs TEXT DEFAULT '{}');
                CREATE TABLE IF NOT EXISTS startup (shared INTEGER, require_login INTEGER DEFAULT 0);
                CREATE TABLE IF NOT EXISTS sessions (
                    digest TEXT PRIMARY KEY, owner INTEGER REFERENCES users ON DELETE CASCADE, expires INTEGER);
                CREATE TABLE IF NOT EXISTS media (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, owner INTEGER REFERENCES users ON DELETE CASCADE,
                    kind TEXT, name TEXT, filename TEXT, local INTEGER, created INTEGER,
                    transcript TEXT, public INTEGER DEFAULT 0);
            """)
            if "require_login" not in {col["name"] for col in db.execute("PRAGMA table_info(startup)")}:
                # Earlier shared installations with accounts must keep their sign-in requirement.
                db.execute("BEGIN IMMEDIATE")
                db.execute("ALTER TABLE startup ADD COLUMN require_login INTEGER DEFAULT 0")
                db.execute("""UPDATE startup SET require_login=1 WHERE shared=1 OR
                              EXISTS(SELECT 1 FROM users WHERE id=1 AND password IS NOT NULL)""")
            if not db.execute("SELECT 1 FROM users WHERE id=1").fetchone():
                db.execute("INSERT INTO users(id,name,prefs) VALUES(1,'admin',?)", (json.dumps(legacy),))
                db.execute("INSERT INTO startup(shared) VALUES(0)")

    @contextmanager
    def db(self, write=False):
        db = sqlite3.connect(self.data / "orange.db")
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def shared(self):
        with self.db() as db:
            return bool(db.execute("SELECT shared FROM startup").fetchone()[0])

    def requires_login(self):
        with self.db() as db:
            return bool(db.execute("SELECT require_login FROM startup").fetchone()[0])

    def start_setup(self, shared):
        self.code_file.unlink(missing_ok=True)
        self.code = None
        if not shared and not self.requires_login():
            with self.db() as db:
                db.execute("DELETE FROM sessions")
        elif not self.user(1)["password"]:
            self.code = secrets.token_urlsafe(18)
            with self.code_file.open("x", encoding="utf-8") as stream:
                self.code_file.chmod(0o600)
                stream.write(self.code + "\n")

    def user(self, uid):
        with self.db() as db:
            return db.execute("SELECT * FROM users WHERE id=? AND enabled=1", (uid,)).fetchone()

    def session(self, token):
        if not token:
            return None
        with self.db() as db:
            return db.execute("""SELECT users.* FROM users JOIN sessions ON owner=users.id
                                 WHERE digest=? AND expires>? AND enabled=1""",
                              (fingerprint(token), time.time())).fetchone()

    def logout(self, token):
        with self.db() as db:
            db.execute("DELETE FROM sessions WHERE digest=?", (fingerprint(token),))

    def login(self, data, address):
        # Serialize the expensive password check and limit retries per client.
        with self.lock:
            now = time.time()
            self.failures = {k: v for k, v in self.failures.items() if v[1] > now}
            count, until = self.failures.get(address, (0, now + 60))
            if count >= 8:
                raise ValueError("尝试过于频繁，请稍后再试。")
            self.failures[address] = (count + 1, until)
            name, password = data.get("name"), data.get("password")
            with self.db(write=True) as db:
                if self.code:
                    code = data.get("code")
                    if not isinstance(code, str) or not secrets.compare_digest(code.encode(), self.code.encode()):
                        raise ValueError("设置码无效，请在主机上查看。")
                    db.execute("UPDATE users SET password=? WHERE id=1 AND password IS NULL",
                               (password_hash(password),))
                    name = "admin"
                if not isinstance(name, str):
                    raise ValueError("请输入用户名。")
                row = db.execute("SELECT * FROM users WHERE name=? AND enabled=1", (name.strip(),)).fetchone()
                stored = row["password"] if row else None
                if not matches(password, stored or bytes(48)) or not stored:
                    raise ValueError("用户名或密码不正确，或账号已停用。")
                token = secrets.token_urlsafe(32)
                db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
                db.execute("INSERT INTO sessions VALUES(?,?,?)", (fingerprint(token), row["id"], now + 86400))
            if self.code:
                self.code = None
                self.code_file.unlink(missing_ok=True)
            self.failures.pop(address, None)
            return token

    def sharing(self, enabled):
        if type(enabled) is not bool:
            raise ValueError("请选择网络访问方式。")
        with self.db() as db:
            db.execute("UPDATE startup SET shared=?", (enabled,))

    def login_policy(self, required, password=None):
        # A local owner can set the first password independently of requiring login.
        if type(required) is not bool and not (required is None and password is not None):
            raise Denied
        with self.lock:
            with self.db(write=True) as db:
                configured = db.execute("SELECT password IS NOT NULL FROM users WHERE id=1").fetchone()[0]
                if required is None and configured:
                    raise Denied
                if not configured and (required or password is not None):
                    db.execute("UPDATE users SET password=? WHERE id=1", (password_hash(password),))
                if required is not None:
                    db.execute("UPDATE startup SET require_login=?", (required,))
            if self.code and self.user(1)["password"]:
                self.code = None
                self.code_file.unlink(missing_ok=True)

    def password(self, uid, password, current=None):
        with self.db(write=True) as db:
            row = db.execute("SELECT password FROM users WHERE id=?", (uid,)).fetchone()
            if not row or (current is not None and not matches(current, row[0])):
                raise ValueError("当前密码不正确。")
            db.execute("UPDATE users SET password=? WHERE id=?", (password_hash(password), uid))
            db.execute("DELETE FROM sessions WHERE owner=?", (uid,))

    def manage(self, action, data):
        uid = data.get("id")
        if action not in ("users", "create-user") and (type(uid) is not int or uid <= 1):
            raise Denied
        if action == "reset-password":
            self.password(uid, data.get("password"))
        with self.db(write=True) as db:
            if action == "create-user":
                name = data.get("name")
                if not isinstance(name, str) or not re.fullmatch(r"[\w.-]{1,32}", name.strip()):
                    raise ValueError("用户名限 1–32 个字母、汉字、数字、点、横线或下划线。")
                try:
                    db.execute("INSERT INTO users(name,password) VALUES(?,?)",
                               (name.strip(), password_hash(data.get("password"))))
                except sqlite3.IntegrityError:
                    raise ValueError("用户名已被使用。") from None
            elif action == "enable-user":
                if type(data.get("enabled")) is not bool:
                    raise Denied
                db.execute("UPDATE users SET enabled=? WHERE id=?", (data["enabled"], uid))
                db.execute("DELETE FROM sessions WHERE owner=?", (uid,))
            elif action == "delete-user":
                if not db.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone():
                    raise Denied
                folder = self.data / "users" / str(uid)
                if folder.is_dir():
                    shutil.rmtree(folder)
                db.execute("DELETE FROM users WHERE id=?", (uid,))
            return [dict(r) for r in db.execute("SELECT id,name,enabled FROM users WHERE id>1 ORDER BY id")]

    def save_prefs(self, uid, prefs):
        with self.db() as db:
            db.execute("UPDATE users SET prefs=? WHERE id=?", (json.dumps(prefs), uid))

    def media_dir(self, uid, kind, local):
        if local:
            return self.root / "output"
        return self.data / "users" / str(uid) / kind

    def save(self, uid, path, name, *, transcript=None, local=False):
        kind = "voices" if transcript is not None else "outputs"
        if local and (uid != 1 or kind != "outputs"):
            raise Denied
        filename = time.strftime("Orange_Audio_WebUI_%Y%m%d_%H%M%S_") + secrets.token_hex(8) + path.suffix
        with self.db(write=True) as db:
            if not db.execute("SELECT 1 FROM users WHERE id=? AND enabled=1", (uid,)).fetchone():
                raise Denied
            folder = self.media_dir(uid, kind, local)
            folder.mkdir(parents=True, exist_ok=True)
            db.execute("""INSERT INTO media(owner,kind,name,filename,local,created,transcript)
                          VALUES(?,?,?,?,?,?,?)""", (uid, kind, name, filename, local, int(time.time()), transcript))
            target = path.replace(folder / filename)
        return target

    def items(self, uid, kind):
        with self.db() as db:
            return [dict(r) for r in db.execute("""SELECT id,owner,name,filename,created,transcript,public
                FROM media WHERE kind=? AND (owner=? OR public=1) ORDER BY id DESC""", (kind, uid))]

    def media(self, uid, action, data):
        if type(data.get("id")) is not int:
            raise Denied
        with self.db(write=action != "read-item") as db:
            item = db.execute("SELECT * FROM media WHERE id=?", (data["id"],)).fetchone()
            if not item or (item["owner"] != uid and not (item["public"] and action == "read-item")):
                raise Denied
            folder = self.media_dir(item["owner"], item["kind"], item["local"])
            path = folder / item["filename"]
            if action == "publish-voice":
                if uid != 1 or item["kind"] != "voices" or type(data.get("public")) is not bool:
                    raise Denied
                db.execute("UPDATE media SET public=? WHERE id=?", (data["public"], item["id"]))
            elif action == "delete-item":
                path.unlink(missing_ok=True)
                db.execute("DELETE FROM media WHERE id=?", (item["id"],))
            elif action == "read-item" and not path.is_symlink():
                return path
