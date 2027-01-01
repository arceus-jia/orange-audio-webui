"""One model per process. Only the parent can start a job or unload the model."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
import traceback


class ModelWorker:
    def __init__(self):
        self.lock = threading.Lock()
        self.proc = self.timer = self.key = None
        self.active = None
        self.idle_seconds = 600

    def status(self):
        # Read without waiting for the inference lock.
        active = self.active
        if active:
            key, job = active
            return {"model": key, "state": "running" if (job / "loaded").exists() else "loading"}
        proc, key = self.proc, self.key
        if proc and proc.poll() is None and key:
            return {"model": key, "state": "ready"}
        return {"model": None, "state": "empty"}

    def _stop(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None
        if self.proc:
            self.proc.stdin.close()
            try:
                self.proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                if os.name == "nt":
                    self.proc.kill()
                else:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                self.proc.wait()
            self.proc = self.key = None

    def _start_timer(self):
        if self.idle_seconds:
            self.timer = threading.Timer(self.idle_seconds, self._expire)
            self.timer.daemon = True
            self.timer.start()

    def set_idle(self, seconds):
        if self.idle_seconds == seconds:
            return
        self.idle_seconds = seconds
        # A running job will start its timer on completion.
        if self.lock.acquire(blocking=False):
            try:
                if self.timer:
                    self.timer.cancel()
                    self.timer = None
                if self.proc:
                    self._start_timer()
            finally:
                self.lock.release()

    def _expire(self):
        with self.lock:
            # A cancelled timer may already be waiting for the lock.
            if self.timer is threading.current_thread():
                self._stop()

    def release(self):
        if not self.lock.acquire(blocking=False):
            return "busy"
        try:
            loaded = self.proc and self.proc.poll() is None
            self._stop()
            return "released" if loaded else "empty"
        finally:
            self.lock.release()

    def run(self, job, params, cmd):
        key = params["model"]
        with self.lock:
            if self.timer:
                self.timer.cancel()
                self.timer = None
            reused = key == self.key and self.proc.poll() is None
            self.active = (key, job)
            try:
                if not reused:
                    self._stop()
                    self.proc = subprocess.Popen(
                        cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                        start_new_session=os.name != "nt", bufsize=0,
                    )
                    self.key = key
                self.proc.stdin.write((json.dumps(str(job)) + "\n").encode())
                reply = job / "reply.json"
                deadline = time.monotonic() + 900
                while not reply.exists():
                    if key == "sheetsage2" and (job / "cancel").exists():
                        self._stop()
                        return {"error": "已取消扒谱。"}
                    if self.proc.poll() is not None:
                        raise RuntimeError("推理进程异常退出。")
                    if time.monotonic() >= deadline:
                        raise TimeoutError("推理超过 15 分钟，请缩短素材后重试。")
                    time.sleep(0.05)
                result = json.loads(reply.read_text(encoding="utf-8"))
                if "error" in result:
                    self._stop()
                else:
                    result["reused"] = reused
                    if key == "sheetsage2":
                        self._stop()
                    else:
                        self._start_timer()
                return result
            except BaseException:
                self._stop()
                raise
            finally:
                self.active = None


def serve(execute, log_path=None):
    # The private pipe carries only paths created by the parent. EOF stops an idle worker.
    for line in sys.stdin.buffer:
        job = Path(json.loads(line))
        with (log_path or job / "worker.log").open("wb") as log:
            os.dup2(log.fileno(), 1)
            os.dup2(log.fileno(), 2)
        try:
            result = execute(job)
        except Exception as exc:
            traceback.print_exc()
            result = {"error": "加载或运行失败。"}
            reason = str(exc).lower()
            if any(msg in reason for msg in ("out of memory", "backend buffer allocation failed",
                                             "cannot reserve graph activation workspace")):
                result["error"] = "显存不足，请关闭其他占用显卡的软件或缩短素材。"
        sys.stdout.flush()
        sys.stderr.flush()
        tmp = job / "reply.tmp"
        tmp.write_text(json.dumps(result), encoding="utf-8")
        tmp.replace(job / "reply.json")
        if "error" in result:
            return
