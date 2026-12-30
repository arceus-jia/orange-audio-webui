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


class RepairTest(unittest.TestCase):
    def test_mono_decode_worker_routing_and_output(self):
        for key in ("denoise", "isolate", "restore"):
            with self.subTest(key=key), TemporaryDirectory() as tmp, \
                    patch.object(audio_cpp, "load_audio_model") as load:
                job = Path(tmp)
                copyfile(APP / "web/phone.wav", job / "source.input")
                params = worker.validate(dict(model=key))
                worker.prepare(job, params)
                (job / "params.json").write_text(json.dumps(params))
                with wave.open(str(job / "source.wav")) as wav:
                    self.assertEqual((wav.getnchannels(), wav.getframerate()), (1, 48000))
                    duration = round(wav.getnframes() / 48000, 2)
                load.return_value.repair.side_effect = copyfile
                result = worker.execute(job)
                load.assert_called_once_with(key)
                self.assertTrue((job / "loaded").is_file())
                self.assertEqual(result, dict(duration=duration, sample_rate=48000, seed=None))
