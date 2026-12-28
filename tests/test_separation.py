import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
import wave
from zipfile import ZipFile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import worker


class SeparationTest(TestCase):
    def test_stereo_input_and_packaged_previews(self):
        for key, rate, names in [
            ("bandit", 48000, ["speech", "music", "sfx"]),
            ("roformer", 44100, ["vocals", "drums", "bass", "guitar", "piano", "other"]),
        ]:
            with self.subTest(key=key), TemporaryDirectory() as tmp:
                job = Path(tmp)
                with wave.open(str(job / "source.input"), "wb") as wav:
                    wav.setparams((2, 2, 16000, 0, "NONE", ""))
                    wav.writeframes(b"\x00\x10\x00\xf0" * 8000)
                worker.prepare(job, worker.validate(dict(model=key)))
                with wave.open(str(job / "source.wav")) as wav:
                    self.assertEqual((wav.getnchannels(), wav.getframerate()), (2, rate))
                    self.assertEqual(wav.getnframes(), rate // 2)
                    left, right = np.frombuffer(wav.readframes(1), dtype="<i2")
                    self.assertGreater(left, right)
                samples = np.tile(np.array([0.5, -0.5], dtype="float32"), (rate // 2, 1))
                tracks = {name: samples / (i+1) for i, name in enumerate(names)}
                result = worker.render_tracks(job, key, tracks)
                blob = (job / "render.zip").read_bytes()
                with ZipFile(io.BytesIO(blob)) as archive:
                    self.assertEqual(archive.namelist(), [name + ".wav" for name in names])
                    for name, offset, size in result["tracks"]:
                        preview = blob[offset:offset+size]
                        self.assertEqual(preview, archive.read(name + ".wav"))
                        with wave.open(io.BytesIO(preview)) as wav:
                            self.assertEqual((wav.getframerate(), wav.getnframes()), (rate, rate // 2))
                tracks[names[0]][0, 0] = np.nan
                with self.assertRaises(ValueError):
                    worker.render_tracks(job, key, tracks)
                del tracks[names[0]]
                with self.assertRaises(ValueError):
                    worker.render_tracks(job, key, tracks)
