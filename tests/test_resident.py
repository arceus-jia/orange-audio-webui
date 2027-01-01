from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import resident


class ResidentTest(unittest.TestCase):
    def setUp(self):
        logs = tempfile.TemporaryDirectory()
        self.addCleanup(logs.cleanup)
        self.gpu = resident.ModelWorker()
        self.addCleanup(self.gpu.release)
        self.cmd = [sys.executable, "-B", "-c", """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from resident import serve
def execute(job):
    if (job / 'fail').exists():
        raise RuntimeError((job / 'fail').read_text())
    return {'pid': os.getpid()}
serve(execute, Path(sys.argv[2]) / "last-job.log")
""", str(Path(resident.__file__).parent), logs.name]

    def generate(self, text="中文", fail=False, model="f5"):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp)
            if fail:
                (job / "fail").write_text(fail if isinstance(fail, str) else "failed")
            return self.gpu.run(job, {"model": model, "after": text}, self.cmd)

    def test_sheet_releases_before_music(self):
        self.generate(model="ace-q4")
        previous = self.gpu.proc
        sheet = self.generate(model="sheetsage2")
        self.assertFalse(sheet["reused"])
        self.assertIsNotNone(previous.poll())
        self.assertIsNone(self.gpu.proc)
        self.assertEqual(self.gpu.status()["state"], "empty")
        self.assertFalse(self.generate(model="ace-q4")["reused"])
        self.assertTrue(self.generate(model="ace-q4")["reused"])

    def test_reuse_switch_and_manual_release(self):
        first = self.generate()
        self.assertFalse(first["reused"])
        second = self.generate("かな")
        self.assertTrue(second["reused"])
        self.assertEqual(first["pid"], second["pid"])
        old = self.gpu.proc
        self.assertFalse(self.generate("東京駅", model="f5-ja")["reused"])
        self.assertEqual(self.gpu.status(), {"model": "f5-ja", "state": "ready"})
        self.assertIsNotNone(old.poll())
        self.assertEqual(self.gpu.release(), "released")
        self.assertEqual(self.gpu.status(), {"model": None, "state": "empty"})
        self.assertEqual(self.gpu.release(), "empty")
        self.assertFalse(self.generate("東京駅", model="f5-ja")["reused"])

    def test_idle_timer_and_busy_release(self):
        self.generate()
        timer = self.gpu.timer
        self.gpu.set_idle(0)
        self.assertIsNone(self.gpu.timer)
        self.assertTrue(self.generate()["reused"])
        self.assertIsNone(self.gpu.timer)
        self.gpu.set_idle(.2)
        self.assertTrue(timer.finished.is_set())
        with self.gpu.lock:
            self.assertEqual(self.gpu.release(), "busy")
            self.assertIsNone(self.gpu.proc.poll())
        self.gpu.timer.join(timeout=6)
        self.assertIsNone(self.gpu.proc)

    def test_memory_errors_release_model_and_explain_recovery(self):
        for reason in ("CUDA out of memory", "SheetSage2 encoder backend buffer allocation failed",
                       "cannot reserve graph activation workspace"):
            with self.subTest(reason=reason):
                self.assertIn("显存不足", self.generate(fail=reason)["error"])
                self.assertIsNone(self.gpu.proc)

    def test_error_discards_worker_and_next_call_recovers(self):
        self.assertEqual(self.generate(fail=True)["error"], "加载或运行失败。")
        self.assertIsNone(self.gpu.proc)
        self.assertFalse(self.generate()["reused"])
        self.gpu.proc.kill()
        self.gpu.proc.wait()
        self.assertFalse(self.generate()["reused"])


if __name__ == "__main__":
    unittest.main()
