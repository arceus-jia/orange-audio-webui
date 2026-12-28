import json
from pathlib import Path
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
import audio_cpp
import worker


class MossTest(unittest.TestCase):
    def test_milliseconds_and_bounds(self):
        model = object.__new__(audio_cpp.AudioModel)
        rows = [(4000, 19440, b"S01", "你好"), (24000, 40000, b"S02", "Hi"),
                (33000, 52480, b"S03", "past end"), (2000, 2000, b"S01", "empty")]

        def read(_, index, start, end, speaker, confidence, words):
            a, b, label, text = rows[index]
            start._obj.value, end._obj.value = a, b
            speaker._obj.value, words._obj.value = label, text.encode()
            return 0

        model.turn_count = lambda _: len(rows)
        model.turn = read
        self.assertEqual(model.speech(None, 16000, 32000), [
            dict(start=250, end=1215, speaker="S01", text="你好"),
            dict(start=1500, end=2000, speaker="S02", text="Hi"),
        ])

    def test_decode_and_reference_limit(self):
        with TemporaryDirectory() as tmp:
            job = Path(tmp)
            with wave.open(str(job / "source.input"), "wb") as w:
                w.setparams((1, 2, 8000, 0, "NONE", ""))
                w.writeframes(bytes(26 * 8000 * 2))
            with self.assertRaisesRegex(worker.InputError, "25"):
                worker.prepare(job, worker.validate(dict(model="moss", purpose="reference")))
            (job / "source.wav").unlink()
            worker.prepare(job, worker.validate(dict(model="moss")))
            with wave.open(str(job / "source.wav")) as wav:
                self.assertEqual((wav.getframerate(), wav.getnframes()), (16000, 26 * 16000))

    def test_worker_returns_text_without_rendering_audio(self):
        with TemporaryDirectory() as tmp, patch.object(audio_cpp, "load_audio_model") as load:
            job = Path(tmp)
            (job / "params.json").write_text(json.dumps({"model": "moss"}))
            copyfile(APP / "web/basic_ref_zh.wav", job / "source.wav")
            engine = load.return_value
            engine.transcribe.return_value = [{"text": "你好"}]
            self.assertEqual(worker.execute(job), {"segments": [{"text": "你好"}]})
            self.assertTrue((job / "loaded").exists())
            engine.transcribe.assert_called_once_with(job / "source.wav", speech=True)
            engine.transcribe.return_value = []
            self.assertIn("未识别到语音", worker.execute(job)["error"])
