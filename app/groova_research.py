"""Opt-in local evaluation using the upstream Producer. No upstream code is vendored."""
from functools import cache
import hashlib
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import library
from model_sources import GROOVA_COMMIT, GROOVA_WHEELS


def checked_archive(name):
    content = (library.ROOT / "models" / name).read_bytes()
    if hashlib.sha256(content).hexdigest() != library.FILES[name][1]:
        raise RuntimeError("GroovaMusic dependency checksum mismatch")
    return ZipFile(BytesIO(content))


@cache
def load():
    # Load verified code only inside the dedicated worker. The parent owns this
    # temporary folder so that Windows can release the native module on exit.
    deps = Path(os.environ["ORANGE_RESEARCH_DIR"])
    if (library.ROOT / "runtime/python/python.exe").is_file():
        for name in GROOVA_WHEELS:
            with checked_archive(name) as wheel:
                wheel.extractall(deps)
    source = "GroovaMusic-" + GROOVA_COMMIT
    with checked_archive("groovamusic/groova.zip") as archive:
        archive.extractall(deps, [n for n in archive.namelist() if n.startswith(source + "/groova/")])
    sys.path[:0] = [str(deps / source), str(deps)]
    os.environ["TORCH_COMPILE_DISABLE"] = "1"
    from groova import GroovaMusic
    return GroovaMusic(library.ROOT / "models/groovamusic", backend="native").model


def render(engine, target, params):
    import torch
    from groova import Msvae
    # One acoustic patch is 160 ms. Decode in chunks to bound GPU memory.
    parts = engine.generate_streaming(
        natural_prompt=params["caption"], target_lyrics=params["lyrics"] or "[instrumental]",
        seed=params["seed"], max_len=params["duration_sec"] * 100 // 16,
        inference_timesteps=params["num_inference_steps"], cot=params["cot"] == "full",
        streaming_chunk_seconds=5.0,
    )
    audio = torch.cat([part for part, _ in parts], dim=-1)
    Msvae(Msvae.encode(audio, normalize=True)).save(target)
