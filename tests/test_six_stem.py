import hashlib
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import library


class InstallSixStemTest(unittest.TestCase):
    def test_download_and_verify(self):
        name, = library.MODELS["roformer"]["files"]
        expected = [4, hashlib.sha256(b"good").hexdigest()]
        with TemporaryDirectory() as folder, patch.object(library, "ROOT", Path(folder)), \
                patch.dict(library.FILES, {name: expected}), patch("urllib.request.urlopen") as request:
            target = Path(folder) / "models" / name
            request.side_effect = [OSError(), io.BytesIO(b"bad!")]
            with self.assertRaises(OSError):
                library.install_six_stem()
            self.assertEqual(list(target.parent.iterdir()), [])
            request.side_effect = [io.BytesIO(b"extra bytes"), io.BytesIO(b"good")]
            library.install_six_stem()
            self.assertEqual(target.read_bytes(), b"good")
            library.install_six_stem()
            self.assertEqual(request.call_count, 4)
