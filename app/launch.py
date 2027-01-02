"""Personal or shared audio workbench. Serve the UI and return each result to its owner."""
import argparse
import sqlite3
from http.cookies import SimpleCookie, CookieError
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser

APP = Path(__file__).resolve().parent
ROOT = APP.parent
WEB = APP / "web"
VERSION = "2.0"
PORTABLE = (ROOT / "runtime/python/python.exe").is_file()
sys.path.insert(0, str(APP))
import worker
import library
from accounts import Accounts, Denied, fingerprint
from resident import ModelWorker

GPU = ModelWorker()
QUEUE = threading.Lock()
SCORES = {}
ASSETS = {
    "avatar.jpg": "image/jpeg", "sample.mp3": "audio/mpeg", "phone.wav": "audio/wav", "style.css": "text/css",
    "basic_ref_zh.wav": "audio/wav", "basic_ref_en.wav": "audio/wav",
    **{name + ".js": "text/javascript" for name in ("transcript", "abcjs", "score", "english", "main", "updates", "profile", "login")},
}


def probe_gpu(job):
    cmd = [sys.executable, "-IB", "-X", "utf8", str(APP / "worker.py"), str(job), "--probe"]
    with (ROOT / "startup.log").open("wb") as log:
        try:
            proc = subprocess.run(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, timeout=90)
        except subprocess.TimeoutExpired:
            return {"error": "显卡检测超时。"}
    result = job / "result.json"
    if proc.returncode or not result.is_file():
        return {"error": "显卡检测异常退出。"}
    return json.loads(result.read_text(encoding="utf-8"))


def run_worker(job, params):
    (job / "params.json").write_text(json.dumps(params), encoding="utf-8")
    python = sys.executable
    if not PORTABLE and params["model"].startswith("seed-"):
        python = str(ROOT / ".venv-seed" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
    cmd = [python, "-IBu", "-X", "utf8", str(APP / "worker.py"), "--serve"]
    if PORTABLE:
        cmd.append("seed" if params["model"].startswith("seed-") else "tts")
    return GPU.run(job, params, cmd)


def generate(job, fields):
    start = time.monotonic()
    try:
        params = worker.validate(fields)
        worker.prepare(job, params)
    except worker.InputError as exc:
        return {"error": str(exc)}
    if (job / "cancel").exists():
        return {"error": "已取消扒谱。"}
    result = run_worker(job, params)
    result["elapsed"] = round(time.monotonic() - start, 1)
    return result


def read_form(handler, job):
    from python_multipart import parse_form

    fields = {}

    def field(f):
        fields[f.field_name.decode()] = (f.value or b"").decode("utf-8")

    def audio(f):
        with f.file_object as stream:
            if f.field_name not in (b"source", b"reference"):
                raise ValueError("Invalid file field")
            stream.seek(0)
            with (job / (f.field_name.decode() + ".input")).open("wb") as target:
                shutil.copyfileobj(stream, target)

    headers = {key: handler.headers[key].encode() for key in ("Content-Length", "Content-Type")}
    parse_form(headers, handler.rfile, field, audio)
    return fields


def preferences(data):
    if not isinstance(data, dict):
        data = {}
    saved = data.get("selected")
    remember = data.get("remember") is not False
    disabled = data.get("disabled")
    return {
        "disabled": [k for k in worker.CATALOG if isinstance(disabled, list) and k in disabled],
        "autoUpdates": data.get("autoUpdates") is not False,
        "aceTerms": data.get("aceTerms") is True,
        "language": "en" if data.get("language") == "en" else "zh",
        "idle": data.get("idle") if data.get("idle") in (0, 1, 5, 10, 30, 60) else 10,
        "remember": remember,
        "selected": {m["group"]: key for key, m in worker.CATALOG.items()
                     if remember and isinstance(saved, dict) and saved.get(m["group"]) == key},
    }


def visible(entries, research):
    return entries if research else {k: v for k, v in entries.items() if k != "groovamusic"}


class Page(BaseHTTPRequestHandler):
    def send(self, data, kind="text/plain; charset=utf-8", status=200, **headers):
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", f"default-src 'self'; style-src 'self' 'sha256-BCpnf71gZdCsSCHDzyB1RsBbZ0qQdqseK6v+yJsgg30='; media-src 'self' blob:; connect-src 'self' blob: {self.server.update_source} https://api.github.com/repos/arceus-jia/orange-audio-webui/contents/windows-release.json; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'")
        for key, value in headers.items():
            self.send_header(key, str(value))
        try:
            self.end_headers()
            self.wfile.write(data)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass

    def valid_host(self):
        host = self.headers.get("Host")
        local = self.connection.getsockname()[0]
        return host == f"{local}:{self.server.server_port}" or host in self.server.allowed_hosts

    def music_access(self):
        key = self.server.music_key
        return not key or secrets.compare_digest(key, self.headers.get("X-Music-Key", "").encode())

    def research_access(self, uid, page_id):
        # On a shared listener only an authenticated admin may run research jobs.
        return uid == 1 and (page_id != "local" or not self.server.shared)

    def cookie(self):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except CookieError:
            return ""
        name = self.server.cookie
        return cookies[name].value if name in cookies else ""

    def local_owner(self):
        # Never grant implicit host privileges on a headless or proxied listener.
        port = self.server.server_port
        return (not self.server.forced and self.client_address[0] == "127.0.0.1"
                and self.connection.getsockname()[0] == "127.0.0.1"
                and self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")
                and not any(h in self.headers for h in ("Forwarded", "X-Forwarded-For", "X-Real-IP")))

    def identity(self):
        store = self.server.accounts
        required = store.requires_login()
        if not required and self.local_owner():
            return store.user(1), "local"
        token = self.cookie()
        user = store.session(token)
        if user is None and not required and self.server.shared:
            return {"id": 0, "name": "", "prefs": "{}", "password": None}, "guest"
        return user, fingerprint(token)

    def json(self, data, **headers):
        return self.send(json.dumps(data), "application/json", **headers)

    def payload(self):
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or not 0 < int(length) <= 16384 or self.headers.get("Transfer-Encoding"):
            raise ValueError("请检查输入。")
        try:
            body = json.loads(self.rfile.read(int(length)))
        except (ValueError, RecursionError):
            raise ValueError("请检查输入。") from None
        if not isinstance(body, dict):
            raise ValueError("请检查输入。")
        return body

    def do_GET(self):
        if not self.valid_host():
            return self.send_error(403)
        if self.path in ("/", "/login"):
            user, page_id = self.identity()
            if user is None or (self.path == "/login" and page_id == "guest"):
                login = (WEB / "login.html").read_text(encoding="utf-8")
                login = login.replace("__SETUP__", "yes" if self.server.accounts.code else "no")
                login = login.replace("__OPTIONAL__", "yes" if page_id == "guest" else "no")
                return self.send(login.replace("__VERSION__", VERSION), "text/html; charset=utf-8")
            if self.path == "/login":
                return self.send("", status=303, Location="/")
            admin = user["id"] == 1
            research = self.research_access(user["id"], page_id)
            models = visible(worker.CATALOG, research)
            prefs = preferences(json.loads(user["prefs"]))
            if not research:
                prefs["disabled"] = [k for k in prefs["disabled"] if k in models]
                prefs["selected"] = {k: v for k, v in prefs["selected"].items() if v in models}
            cfg = {**self.server.config, "shared": page_id != "local", "settings": prefs,
                   "models": models, "sources": visible(self.server.config.get("sources", {}), research),
                   "inventory": visible(library.inventory(), research), "pageId": page_id,
                   "manageModels": admin, "installable": list(models) if admin else [],
                   "account": {"name": user["name"], "id": user["id"], "admin": admin,
                               "guest": page_id == "guest", "setup": bool(self.server.accounts.code),
                               "hasPassword": bool(user["password"]), "forced": self.server.forced,
                               "network": self.server.shared, "requireLogin": self.server.accounts.requires_login(),
                               "nextShared": self.server.accounts.shared()}}
            config = json.dumps(cfg, ensure_ascii=False).replace("<", "\\u003c")
            return self.send(self.server.page.replace("__CONFIG__", config), "text/html; charset=utf-8")
        if self.path == "/ace-license.txt":
            return self.send((ROOT / "licenses/ACE/LICENSE").read_bytes())
        name = self.path[1:]
        if name not in ASSETS:
            return self.send_error(404)
        self.send((WEB / name).read_bytes(), ASSETS[name])

    def send_file(self, path, **headers):
        kind = {".wav": "audio/wav", ".zip": "application/zip"}.get(path.suffix, "text/plain; charset=utf-8")
        with path.open("rb") as stream:
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(os.fstat(stream.fileno()).st_size))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for key, value in headers.items():
                self.send_header(key, str(value))
            self.end_headers()
            shutil.copyfileobj(stream, self.wfile, 1024 * 1024)

    def save_voice(self, uid):
        with tempfile.TemporaryDirectory(dir=ROOT / "cache") as tmp:
            job = Path(tmp)
            try:
                fields = read_form(self, job)
            except (ValueError, AttributeError):
                return self.send("请检查上传的音频和文字。", status=400)
            name = fields.get("name", "").strip()
            text = fields.get("transcript", "").strip()
            if not 1 <= len(name) <= 48 or len(text) > 600 or "\0" in name + text:
                raise ValueError("请填写音色名称，逐字稿最多 600 字。")
            if not (job / "reference.input").exists():
                raise ValueError("请先上传角色参考音频。")
            worker.decode(job, {"key": "reference", "label": "参考录音", "maxSeconds": 25})
            self.server.accounts.save(uid, job / "reference.wav", name, transcript=text)
        return self.json(True)

    def remove_model(self, key, research):
        with ExitStack() as locks:
            for lock in (library.install_lock, QUEUE, library.verify_lock):
                if not lock.acquire(blocking=False):
                    return self.send("busy", status=409)
                locks.callback(lock.release)
            if GPU.key == key and GPU.release() == "busy":
                return self.send("busy", status=409)
            try:
                library.remove_model(key)
            except (OSError, RuntimeError):
                return self.send("failed", status=500)
        return self.json(visible(library.inventory(), research))

    def do_POST(self):
        if self.path != "/":
            return self.send_error(404)
        host = self.headers.get("Host")
        if not self.valid_host() or self.headers.get("Origin") not in (f"http://{host}", f"https://{host}"):
            return self.send_error(403)
        try:
            self.dispatch()
        except Denied:
            self.send("没有操作权限。", status=403)
        except (ValueError, worker.InputError) as exc:
            self.send(str(exc), status=400)
        except OverflowError:
            self.send("请检查输入。", status=400)
        except (ConnectionAbortedError, BrokenPipeError, ConnectionResetError):
            pass
        except (OSError, sqlite3.Error, subprocess.TimeoutExpired):
            self.send("无法读写文件，请检查文件夹权限和磁盘空间。", status=500)

    def dispatch(self):
        action = self.headers.get("X-Workbench")
        store = self.server.accounts
        if action == "login" and (self.server.shared or store.requires_login()):
            token = store.login(self.payload(), self.client_address[0])
            secure = "; Secure" if self.headers["Origin"].startswith("https://") else ""
            cookie = f"{self.server.cookie}={token}; HttpOnly; SameSite=Strict; Path=/{secure}"
            return self.json(True, **{"Set-Cookie": cookie})
        user, page_id = self.identity()
        if user is None or self.headers.get("X-Page") != page_id:
            return self.send("请重新登录。", status=401)
        uid = user["id"]
        research = self.research_access(uid, page_id)
        target = self.headers.get("X-Model", "")
        if target == "groovamusic" and (not research or not self.music_access()):
            raise Denied
        if uid == 0 and action not in (None, "status", "inventory", "voices", "read-item", "cancel-score"):
            raise Denied
        if action == "logout":
            store.logout(self.cookie())
            return self.json(True, **{"Set-Cookie": self.server.cookie + "=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict"})
        admin_actions = ("users", "create-user", "enable-user", "delete-user", "reset-password",
                         "sharing", "login-policy", "admin-password", "publish-voice", "install-status", "install-model", "remove-model",
                         "folder", "verify", "release")
        if uid != 1 and action in admin_actions:
            raise Denied
        if action in ("users", "create-user", "enable-user", "delete-user", "reset-password"):
            return self.json(store.manage(action, self.payload()))
        if action == "change-password":
            data = self.payload()
            if not isinstance(data.get("current"), str) or not user["password"]:
                raise Denied
            store.password(uid, data.get("password"), data["current"])
            return self.json(True)
        if action == "sharing":
            if self.server.forced:
                raise Denied
            data = self.payload()
            store.sharing(data.get("enabled"))
            return self.json(True)
        if action in ("login-policy", "admin-password"):
            data = self.payload()
            if action == "admin-password":
                if page_id != "local":
                    raise Denied
                store.login_policy(None, data.get("password"))
            else:
                if type(data.get("required")) is not bool:
                    raise Denied
                store.login_policy(data["required"], data.get("password"))
            return self.json(True)
        if action in ("voices", "outputs"):
            return self.json(store.items(uid, action))
        if action in ("read-item", "delete-item", "publish-voice"):
            path = store.media(uid, action, self.payload())
            if action == "read-item":
                if not path or not path.is_file():
                    return self.send("文件已移走或删除。", status=404)
                return self.send_file(path)
            return self.json(True)
        if action == "settings":
            data = preferences(self.payload())
            if uid != 1:
                data.pop("idle")
            elif not research:
                # The LAN owner page cannot see or edit the personal research switch.
                previous = preferences(json.loads(user["prefs"]))
                data["disabled"] = [k for k in data["disabled"] if k != "groovamusic"]
                if "groovamusic" in previous["disabled"]:
                    data["disabled"].append("groovamusic")
                if data["remember"] and previous["selected"].get("music") == "groovamusic":
                    data["selected"].setdefault("music", "groovamusic")
            store.save_prefs(uid, data)
            if uid == 1:
                GPU.set_idle(data["idle"] * 60)
                if page_id == "local" and GPU.key and not library.available(GPU.key, data):
                    GPU.release()
            return self.json(True)
        if action == "folder" and page_id != "local":
            raise Denied
        if action == "cancel-score":
            if not self.music_access():
                return self.send_error(403)
            job = SCORES.get((uid, self.headers.get("X-Score", "")))
            if job:
                try:
                    (job / "cancel").touch()
                except FileNotFoundError:
                    pass
            return self.send(json.dumps(bool(job)), "application/json")
        if action == "install-status":
            info = library.installation.copy()
            return self.json({} if not research and info.get("model") == "groovamusic" else info)
        if action in ("install-model", "remove-model"):
            key = target
            if key not in worker.CATALOG:
                return self.send_error(403)
            if (key.startswith("ace-") or key == "sheetsage2") and not self.music_access():
                return self.send_error(403)
            if action == "remove-model":
                return self.remove_model(key, research)
            if key == "groovamusic" and self.headers.get("X-Groova-Research") != "accepted":
                raise Denied
            if key.startswith("ace-") and self.headers.get("X-ACE-Terms") != "accepted":
                return self.send_error(403)
            if self.server.shared:
                state = library.inspect_model(key)["state"]
                if state == "ready":
                    return self.send_error(403)
            return self.send(json.dumps(library.start_install(key)), "application/json")
        if action == "inventory":
            return self.json(visible(library.inventory(), research))
        if action == "verify":
            key = target
            if key not in worker.CATALOG or not library.verify_lock.acquire(blocking=False):
                return self.send("busy", status=409)
            try:
                library.inspect_model(key, verify=True)
                return self.json(visible(library.inventory(), research))
            finally:
                library.verify_lock.release()
        if action == "folder":
            try:
                if os.name == "nt":
                    os.startfile(str(ROOT / "models"))
                elif os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
                    subprocess.Popen(["xdg-open", str(ROOT / "models")])
                else:
                    return self.send("false", "application/json")
                return self.send("true", "application/json")
            except (AttributeError, OSError):
                return self.send("false", "application/json")
        if action == "status":
            status = GPU.status()
            if not research and status["model"] == "groovamusic":
                status["model"] = None
            return self.json(status)
        if action == "release":
            state = "busy" if QUEUE.locked() else GPU.release()
            return self.send(json.dumps(state), "application/json")
        if action and action != "save-voice":
            return self.send_error(403)
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or not 0 < int(length) <= 48 * 1024**2 or self.headers.get("Transfer-Encoding"):
            return self.send("每次音频总计最多 48 MB。", status=413)
        if self.headers.get_content_type() != "multipart/form-data":
            return self.send_error(415)
        if action == "save-voice":
            return self.save_voice(uid)
        with tempfile.TemporaryDirectory(dir=ROOT / "cache") as tmp:
            job = Path(tmp)
            try:
                fields = read_form(self, job)
            except (ValueError, AttributeError):
                return self.send("请检查上传的音频和文字。", status=400)
            model = fields.get("model", "")
            if model == "groovamusic" and (not research or self.headers.get("X-Groova-Research") != "accepted"):
                raise Denied
            if model.startswith("ace-") or model in ("sheetsage2", "groovamusic"):
                if not self.music_access():
                    return self.send_error(403)
            score_id = self.headers.get("X-Score") if model == "sheetsage2" else None
            if score_id:
                SCORES[uid, score_id] = job
            try:
                with QUEUE:
                    try:
                        active, current = self.identity()
                        if not active or current != page_id:
                            return self.send("请重新登录。", status=401)
                        settings = preferences(json.loads(active["prefs"]))
                        if uid == 0:
                            settings["aceTerms"] = self.headers.get("X-ACE-Terms") == "accepted"
                        if not library.available(model, settings):
                            return self.send("请先安装并启用模型。", status=422)
                        result = generate(job, fields)
                    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                        print(exc, file=sys.stderr)
                        return self.send("任务中断或运行超时，请重试。", status=500)
            finally:
                if score_id:
                    SCORES.pop((uid, score_id), None)
            if "error" in result:
                return self.send(result["error"] + " 可查看 last-job.log。", status=422)
            active, current = self.identity()
            if not active or current != page_id:
                return self.send("请重新登录。", status=401)
            local = page_id == "local"
            if "abc" in result or "segments" in result:
                if not uid:
                    return self.json(result)
                if "abc" in result:
                    path = job / "score.abc"
                    path.write_text(result["abc"], encoding="utf-8")
                    store.save(uid, path, model, local=local)
                elif fields.get("purpose") != "reference":
                    path = job / "transcript.txt"
                    lines = [(s.get("speaker") + " " if s.get("speaker") else "") + s["text"]
                             for s in result["segments"]]
                    path.write_text("\n".join(lines), encoding="utf-8")
                    store.save(uid, path, model, local=local)
                return self.json(result)
            suffix = ".zip" if "tracks" in result else ".wav"
            path = job / ("render" + suffix)
            if uid:
                path = store.save(uid, path, model, local=local)
            filename = path.name if uid else "Orange_Audio_WebUI_" + secrets.token_hex(6) + suffix
            if "tracks" in result:
                return self.send_file(path, **{"X-Tracks": json.dumps(dict(result, filename=filename))})
            self.send_file(path, **{
                "X-Reused": int(result["reused"]), "X-Wav": filename, "X-Duration": result["duration"],
                "X-Rate": result["sample_rate"], "X-Elapsed": result["elapsed"],
                "X-Seed": result["seed"] if result["seed"] is not None else "",
            })


def update_source():
    path = ROOT / "update-source.txt"
    if path.is_file():
        try:
            url = path.read_text(encoding="utf-8-sig").strip()
            if re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?/(?:[a-zA-Z0-9_-]+/)*windows-release[.]json", url):
                return url
        except (OSError, UnicodeError):
            pass
    return ""


def main():
    parser = argparse.ArgumentParser(description="Orange Audio WebUI")
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--listen", action="store_true", help="allow network access independently of login settings")
    parser.add_argument("--allow-install", action="append", choices=worker.CATALOG, default=[],
                        help=argparse.SUPPRESS)
    parser.add_argument("--manage-models", action="store_true",
                        help=argparse.SUPPRESS)
    parser.add_argument("--allow-host", action="append", default=[], help="additional Host header, including port")
    parser.add_argument("--music-key-file", type=Path, help="require a private link for music on a shared server")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--reset-admin", action="store_true", help="reset the administrator password locally and exit")
    args = parser.parse_args()
    try:
        legacy = json.loads((ROOT / "cache/settings.json").read_text(encoding="utf-8"))
    except (ValueError, OSError):
        legacy = {}
    accounts = Accounts(ROOT, preferences(legacy))
    if args.reset_admin:
        import getpass
        password = getpass.getpass("请输入新的 admin 密码（10–128 个字符） ")
        if password != getpass.getpass("请再次输入密码 "):
            parser.error("两次密码不一致。")
        try:
            accounts.password(1, password)
        except ValueError as exc:
            parser.error(str(exc))
        print("已重置管理员密码。")
        return
    shared = args.listen or accounts.shared()
    if args.manage_models or args.allow_install:
        print("2.0 仅允许管理员管理模型，旧版访客安装参数已忽略。")
    key = b""
    if args.music_key_file:
        key = args.music_key_file.read_bytes().strip()
        if not shared or not re.fullmatch(rb"[A-Za-z0-9_-]{24,}", key):
            parser.error("--music-key-file requires sharing and a key of at least 24 URL-safe characters")
    for directory in ("cache", "output", "models"):
        (ROOT / directory).mkdir(exist_ok=True)
    print("正在检测 NVIDIA 显卡，请稍候…", flush=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "cache") as tmp:
        gpu = probe_gpu(Path(tmp))
    if "error" in gpu:
        gpu["error"] += " 请查看 startup.log。"
        print(gpu["error"])
    bind = "0.0.0.0" if shared else "127.0.0.1"
    with ThreadingHTTPServer((bind, args.port), Page) as server, tempfile.TemporaryDirectory(prefix="orange-research-") as deps:
        os.environ["ORANGE_RESEARCH_DIR"] = deps
        server.shared = shared
        server.forced = args.listen
        server.cookie = f"orange_{server.server_port}"
        server.accounts = accounts
        accounts.start_setup(shared)
        if accounts.code:
            print("如需远程设置管理员密码，请在本机查看一次性设置码文件", accounts.code_file, flush=True)
        server.music_key = key
        server.allowed_hosts = {f"localhost:{server.server_port}"}
        if shared:
            server.allowed_hosts.update(args.allow_host)
        GPU.set_idle(preferences(json.loads(accounts.user(1)["prefs"]))["idle"] * 60)
        server.update_source = update_source()
        server.config = {"gpu": gpu, "privateMusic": bool(key),
                         "sources": library.sources(), "updateSource": server.update_source,
                         "windowsVersion": VERSION if PORTABLE else None}
        server.page = (WEB / "index.html").read_text(encoding="utf-8").replace("__VERSION__", VERSION)
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Orange Audio WebUI   {url}", flush=True)
        if shared:
            print("允许网络访问。请仅在可信网络使用。", flush=True)
        if accounts.requires_login():
            print("需要账号登录。作品按账号保存到", ROOT / "data/users", flush=True)
        else:
            if not args.listen:
                print("本机免登录作品保存到", ROOT / "output", flush=True)
            if shared:
                print("未要求账号登录。访客结果仅保留在当前页面。", flush=True)
        if not args.no_browser and not args.listen:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            GPU.release()


if __name__ == "__main__":
    main()
