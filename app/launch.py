"""Local web page. Each form submission returns its audio, transcript or score directly."""
import argparse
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
VERSION = "1.3"
PORTABLE = (ROOT / "runtime/python/python.exe").is_file()
sys.path.insert(0, str(APP))
import worker
import library
from resident import ModelWorker

GPU = ModelWorker()
QUEUE = threading.Lock()
SCORES = {}
ASSETS = {
    "avatar.jpg": "image/jpeg", "sample.mp3": "audio/mpeg", "phone.wav": "audio/wav", "style.css": "text/css",
    "basic_ref_zh.wav": "audio/wav", "basic_ref_en.wav": "audio/wav",
    **{name + ".js": "text/javascript" for name in ("transcript", "abcjs", "score", "english", "main", "updates")},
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


class Page(BaseHTTPRequestHandler):
    def send(self, data, kind="text/plain; charset=utf-8", status=200, **headers):
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'sha256-BCpnf71gZdCsSCHDzyB1RsBbZ0qQdqseK6v+yJsgg30='; media-src 'self' blob:; connect-src 'self' blob: https://api.github.com/repos/arceus-jia/orange-audio-webui/contents/windows-release.json; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'")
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

    def do_GET(self):
        if not self.valid_host():
            return self.send_error(403)
        if self.path == "/":
            config = json.dumps({**self.server.config, "settings": self.server.settings, "inventory": library.inventory()}, ensure_ascii=False)
            page = self.server.page.replace("__CONFIG__", config.replace("<", "\\u003c"))
            return self.send(page, "text/html; charset=utf-8")
        if self.path == "/ace-license.txt":
            return self.send((ROOT / "licenses/ACE/LICENSE").read_bytes())
        name = self.path[1:]
        if name not in ASSETS:
            return self.send_error(404)
        self.send((WEB / name).read_bytes(), ASSETS[name])

    def remove_model(self, key):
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
        return self.send(json.dumps(library.inventory()), "application/json")

    def do_POST(self):
        if self.path != "/":
            return self.send_error(404)
        host = self.headers.get("Host")
        if not self.valid_host() or self.headers.get("Origin") not in (f"http://{host}", f"https://{host}"):
            return self.send_error(403)
        action = self.headers.get("X-Workbench")
        if self.server.shared and action in ("folder", "settings"):
            return self.send_error(403)
        if action == "cancel-score":
            if not self.music_access():
                return self.send_error(403)
            job = SCORES.get(self.headers.get("X-Score", ""))
            if job:
                try:
                    (job / "cancel").touch()
                except FileNotFoundError:
                    pass
            return self.send(json.dumps(bool(job)), "application/json")
        if action == "install-status":
            return self.send(json.dumps(library.installation.copy()), "application/json")
        if action in ("install-model", "remove-model"):
            key = self.headers.get("X-Model", "")
            if key not in worker.CATALOG or key not in self.server.installable:
                return self.send_error(403)
            if (key.startswith("ace-") or key == "sheetsage2") and not self.music_access():
                return self.send_error(403)
            if action == "remove-model":
                if not self.server.manage_models:
                    return self.send_error(403)
                return self.remove_model(key)
            if key.startswith("ace-") and self.headers.get("X-ACE-Terms") != "accepted":
                return self.send_error(403)
            if self.server.shared:
                state = library.inspect_model(key)["state"]
                if state == "ready" or (state == "broken" and not self.server.manage_models):
                    return self.send_error(403)
            return self.send(json.dumps(library.start_install(key)), "application/json")
        if action == "inventory":
            return self.send(json.dumps(library.inventory()), "application/json")
        if action == "verify":
            key = self.headers.get("X-Model", "")
            if key not in worker.CATALOG or not library.verify_lock.acquire(blocking=False):
                return self.send("busy", status=409)
            try:
                library.inspect_model(key, verify=True)
                return self.send(json.dumps(library.inventory()), "application/json")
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
        if action == "settings":
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 1024 or self.headers.get("Transfer-Encoding"):
                    raise ValueError
                data = preferences(json.loads(self.rfile.read(size)))
                with self.server.settings_lock:
                    path = ROOT / "cache/settings.json"
                    tmp = path.with_suffix(".tmp")
                    tmp.write_text(json.dumps(data), encoding="utf-8")
                    tmp.replace(path)
                    self.server.settings = data
                    GPU.set_idle(data["idle"] * 60)
                    if GPU.key and not library.available(GPU.key, data):
                        GPU.release()
                return self.send("true", "application/json")
            except ValueError:
                return self.send("请检查设置。", status=400)
            except OSError:
                return self.send("无法保存设置，请检查文件夹权限。", status=500)
        if action == "status":
            return self.send(json.dumps(GPU.status()), "application/json")
        if action == "release":
            state = "busy" if QUEUE.locked() else GPU.release()
            return self.send(json.dumps(state), "application/json")
        if action:
            return self.send_error(403)
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or not 0 < int(length) <= 48 * 1024**2 or self.headers.get("Transfer-Encoding"):
            return self.send("每次音频总计最多 48 MB。", status=413)
        if self.headers.get_content_type() != "multipart/form-data":
            return self.send_error(415)
        try:
            with tempfile.TemporaryDirectory(dir=ROOT / "cache") as tmp:
                job = Path(tmp)
                try:
                    fields = read_form(self, job)
                except (ValueError, AttributeError):
                    return self.send("请检查上传的音频和文字。", status=400)
                model = fields.get("model", "")
                if model.startswith("ace-") or model == "sheetsage2":
                    if not self.music_access():
                        return self.send_error(403)
                uid = self.headers.get("X-Score") if model == "sheetsage2" else None
                if uid:
                    SCORES[uid] = job
                try:
                    with QUEUE:
                        try:
                            settings = self.server.settings
                            if self.server.shared:
                                settings = {"aceTerms": self.headers.get("X-ACE-Terms") == "accepted"}
                            if not library.available(model, settings):
                                return self.send("请先安装并启用模型。", status=422)
                            result = generate(job, fields)
                        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                            print(exc, file=sys.stderr)
                            return self.send("任务中断或运行超时，请重试。", status=500)
                finally:
                    if uid:
                        SCORES.pop(uid, None)
                if "error" in result:
                    return self.send(result["error"] + " 可查看 last-job.log。", status=422)
                if "abc" in result or "segments" in result:
                    return self.send(json.dumps(result, ensure_ascii=False), "application/json")
                suffix = ".zip" if "tracks" in result else ".wav"
                filename = time.strftime("Orange_Audio_WebUI_%Y%m%d_%H%M%S_") + job.name[3:] + suffix
                path = job / ("render" + suffix)
                if not self.server.shared:
                    path = path.replace(ROOT / "output" / filename)
                if "tracks" in result:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/zip")
                    self.send_header("Content-Length", str(path.stat().st_size))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Tracks", json.dumps(dict(result, filename=filename)))
                    self.end_headers()
                    with path.open("rb") as stream:
                        shutil.copyfileobj(stream, self.wfile, 1024 * 1024)
                    return
                self.send(path.read_bytes(), "audio/wav", **{
                    "X-Reused": int(result["reused"]), "X-Wav": filename, "X-Duration": result["duration"], "X-Rate": result["sample_rate"],
                    "X-Elapsed": result["elapsed"], "X-Seed": result["seed"] if result["seed"] is not None else "",
                })
        except (ConnectionAbortedError, BrokenPipeError, ConnectionResetError):
            pass
        except OSError:
            self.send("无法读写文件，请检查文件夹权限和磁盘空间。", status=500)


def main():
    parser = argparse.ArgumentParser(description="Orange Audio WebUI")
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--listen", action="store_true", help="serve on the network, keep results in the browser only")
    parser.add_argument("--allow-install", action="append", choices=worker.CATALOG, default=[],
                        help="permit visitors to install this missing model on a shared host (repeatable)")
    parser.add_argument("--manage-models", action="store_true",
                        help="allow all visitors to install and delete models on a trusted shared host")
    parser.add_argument("--allow-host", action="append", default=[], help="additional Host header, including port")
    parser.add_argument("--music-key-file", type=Path, help="require a private link for music on a shared server")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    key = b""
    if args.music_key_file:
        key = args.music_key_file.read_bytes().strip()
        if not args.listen or not re.fullmatch(rb"[A-Za-z0-9_-]{24,}", key):
            parser.error("--music-key-file requires --listen and a key of at least 24 URL-safe characters")
    for directory in ("cache", "output", "models"):
        (ROOT / directory).mkdir(exist_ok=True)
    print("正在检测 NVIDIA 显卡，请稍候…", flush=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "cache") as tmp:
        gpu = probe_gpu(Path(tmp))
    if "error" in gpu:
        gpu["error"] += " 请查看 startup.log。"
        print(gpu["error"])
    bind = "0.0.0.0" if args.listen else "127.0.0.1"
    with ThreadingHTTPServer((bind, args.port), Page) as server:
        server.shared = args.listen
        server.manage_models = not args.listen or args.manage_models
        server.installable = list(worker.CATALOG) if server.manage_models else args.allow_install
        server.music_key = key
        server.allowed_hosts = {f"localhost:{server.server_port}", *args.allow_host}
        server.settings_lock = threading.Lock()
        try:
            saved = json.loads((ROOT / "cache/settings.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        server.settings = preferences({} if args.listen else saved)
        GPU.set_idle(server.settings["idle"] * 60)
        server.config = {"gpu": gpu, "models": worker.CATALOG, "shared": args.listen, "privateMusic": bool(key),
                         "sources": library.sources(), "installable": server.installable, "manageModels": server.manage_models,
                         "windowsVersion": VERSION if PORTABLE else None}
        server.page = (WEB / "index.html").read_text(encoding="utf-8").replace("__VERSION__", VERSION)
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Orange Audio WebUI   {url}", flush=True)
        if not args.listen:
            print("音频保存到", ROOT / "output", flush=True)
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
