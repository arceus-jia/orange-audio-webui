"""Prepare Python 3.11 environments with uv. Model weights are installed separately."""
import argparse
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
import zipfile

from download import ROOT, fetch


def environment(suffix):
    folder = ROOT / (".venv" + suffix)
    python = folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        subprocess.run(["uv", "venv", "--python", "3.11", str(folder)], check=True)
    command = ["uv", "pip", "install", "--python", str(python)]
    if os.name == "nt":
        subprocess.run(command + ["--index-url", "https://download.pytorch.org/whl/cu128",
                                  "torch==2.8.0", "torchaudio==2.8.0", "torchvision==0.23.0"], check=True)
    subprocess.run(command + ["-r", str(ROOT / f"requirements{suffix}.txt")], check=True)


def music_engine():
    windows = os.name == "nt"
    if windows:
        archive = "audio-v0.9.9-lib-windows-x64-cuda12.4.zip"
        digest = "0b2d286f1aecbfa199de530c14dffe85aeab213351de405a2ca65f3923df2de0"
    else:
        archive = "audio-v0.9.9-lib-ubuntu-x64-cuda12.8.tar.gz"
        digest = "82a993c70fbdc1d24047f53afb337fca40f8492a0e25230dfee935f884de295d"
    path = ROOT / "cache" / archive
    fetch("https://github.com/0xShug0/audio.cpp/releases/download/v0.9.9/" + archive, path, digest)
    engine = ROOT / "runtime/ace"
    engine.mkdir(parents=True, exist_ok=True)
    if windows:
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if name.startswith("libs/") and name.endswith(".dll"):
                    with z.open(name) as src, (engine / Path(name).name).open("wb") as dst:
                        shutil.copyfileobj(src, dst)
    else:
        with tarfile.open(path) as tar:
            member = next(x for x in tar if x.isfile() and Path(x.name).name.startswith("libaudiocpp.so"))
            with tar.extractfile(member) as src, (engine / "libaudiocpp.so").open("wb") as dst:
                shutil.copyfileobj(src, dst)


def main():
    if platform.system() not in ("Linux", "Windows") or platform.machine().lower() not in ("amd64", "x86_64"):
        raise SystemExit("Orange Audio WebUI requires x64 Windows or Linux.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-music", action="store_true", help="skip the audio.cpp native library")
    args = parser.parse_args()
    environment("")
    environment("-seed")
    if not args.skip_music:
        music_engine()
    print("Ready. Use the .venv Python interpreter to run download.py and app/launch.py.")


if __name__ == "__main__":
    main()
