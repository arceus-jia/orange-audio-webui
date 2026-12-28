"""Install selected, pinned weights. Reuse models from an existing Windows model pack."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
MANIFEST = json.loads((ROOT / "app/models.json").read_text(encoding="utf-8"))
MODELS = MANIFEST["models"]
FILES = MANIFEST["files"]
SOURCES = {
    "bandit": "https://zenodo.org/records/12701995/files",
    "roformer": "https://huggingface.co/audio-cpp/audio.cpp-gguf/resolve/b0cc520b36ebcf0434a97184224a670677379895/BS-RoFormer-SW-GGUF",
    "ASTRAL-quantization": "https://huggingface.co/Plachta/ASTRAL-quantization/resolve/4a2e9679f76eb03753adc8c503e3c23bb9c22f26",
    "Seed-VC": "https://huggingface.co/Plachta/Seed-VC/resolve/257283f9f41585055e8f858fba4fd044e5caed6e",
    "ace": "https://huggingface.co/audio-cpp/ACE-Music-V1-Flash-GGUF/resolve/61ee69f3f79198fad2618a53cb94059f6c5697f7",
    "bigvgan": "https://huggingface.co/nvidia/bigvgan_v2_22khz_80band_256x/resolve/633ff708ed5b74903e86ff1298cf4a98e921c513",
    "campplus": "https://huggingface.co/funasr/campplus/resolve/4fabf087b172c8d3c2e461a824025321bfab0240",
    "f5": "https://huggingface.co/SWivid/F5-TTS/resolve/84e5a410d9cead4de2f847e7c9369a6440bdfaca/F5TTS_v1_Base",
    "f5-ja": "https://huggingface.co/Jmica/F5TTS/resolve/6bed3f318d92e37b97164ece0e2f90153b09a4e5/JA_21999120",
    "moss": "https://huggingface.co/audio-cpp/audio.cpp-gguf/resolve/b0cc520b36ebcf0434a97184224a670677379895/MOSS-Transcribe-Diarize-GGUF",
    "hubert": "https://huggingface.co/facebook/hubert-large-ll60k/resolve/ff022d095678a2995f3c49bab18a96a9e553f782",
    "qwen-0.6B": "https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base/resolve/5d83992436eae1d760afd27aff78a71d676296fc",
    "qwen-0.6B-custom": "https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice/resolve/85e237c12c027371202489a0ec509ded67b5e4b5",
    "qwen-1.7B": "https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base/resolve/fd4b254389122332181a7c3db7f27e918eec64e3",
    "qwen-1.7B-custom": "https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice/resolve/0c0e3051f131929182e2c023b9537f8b1c68adfe",
    "sheetsage2": "https://huggingface.co/audio-cpp/SheetSage2-GGUF/resolve/4e88814450385334524e50df43724af583f74206",
    "vocos": "https://huggingface.co/charactr/vocos-mel-24khz/resolve/0feb3fdd929bcd6649e0e7c5a688cf7dd012ef21",
    "whisper": "https://huggingface.co/openai/whisper-small/resolve/973afd24965f72e36ca33b3055d56a652f456b4d",
}
JAPANESE = "f5-ja/model.safetensors"
JAPANESE_SHA = "d1c159337dcd3daf63d7786f258781b4e849de557dc401f5917b24027c0b8be2"


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(url, target, digest):
    if target.exists():
        if sha(target) != digest:
            raise SystemExit(f"Unexpected checksum. Move this file aside before retrying: {target}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".partial")
    subprocess.run(["curl", "-fL", "--retry", "3", "--connect-timeout", "30",
                    "-C", "-", "-o", str(part), url], check=True)
    if sha(part) != digest:
        part.unlink()
        raise SystemExit(f"Checksum mismatch: {target.name}")
    part.replace(target)


def install(name):
    target = ROOT / "models" / name
    folder, rel = name.split("/", 1)
    digest = FILES[name][1]
    if name != JAPANESE or target.exists():
        fetch(f"{SOURCES[folder]}/{rel}", target, digest)
        return

    # Jmica distributes a training checkpoint. Only keep EMA inference tensors.
    import torch
    from safetensors.torch import save_file
    raw = ROOT / "cache/model_21999120.pt"
    fetch(f"{SOURCES[folder]}/model_21999120.pt", raw, JAPANESE_SHA)
    tensors = torch.load(raw, map_location="cpu", mmap=True, weights_only=True)["ema_model_state_dict"]
    target.parent.mkdir(parents=True, exist_ok=True)
    converted = target.with_suffix(".partial")
    save_file(tensors, str(converted))
    del tensors
    if sha(converted) != digest:
        raise SystemExit("Unexpected F5 Japanese conversion. Check the safetensors version.")
    converted.replace(target)
    raw.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="*", help="model IDs or lite, full, all")
    parser.add_argument("--accept-ace-license", action="store_true",
                        help="I agree to licenses/ACE/LICENSE including the Acceptable Use Policy")
    args = parser.parse_args()
    if not args.models:
        for key, model in MODELS.items():
            size = sum(FILES[f][0] for f in model["files"]) / 1e9
            print(f"{key:20} {size:5.2f} GB  {model['archive'] or 'source install'}")
        return
    presets = {"lite": ["qwen-0.6B-custom", "qwen-0.6B", "seed-v1", "f5", "ace-q4", "sheetsage2"],
               "full": [m for m in MODELS if m not in ("ace-q4", "moss", "bandit", "roformer")], "all": list(MODELS)}
    selected = [key for name in args.models for key in presets.get(name, [name])]
    for key in selected:
        if key not in MODELS:
            parser.error(f"unknown model: {key}")
        if key.startswith("ace-") and not args.accept_ace_license:
            parser.error("Read licenses/ACE/LICENSE first. To agree, add --accept-ace-license.")
    for name in dict.fromkeys(f for key in selected for f in MODELS[key]["files"]):
        print(name, flush=True)
        install(name)
    print("Ready. Rescan in the Models dialog if the WebUI is already running.")


if __name__ == "__main__":
    main()
