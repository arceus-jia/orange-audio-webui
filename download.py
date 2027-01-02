"""Install selected, pinned weights. Reuse models from an existing Windows model pack."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from app.model_sources import JAPANESE, JAPANESE_SHA, SOURCES, convert_japanese, source_url

ROOT = Path(__file__).resolve().parent
MANIFEST = json.loads((ROOT / "app/models.json").read_text(encoding="utf-8"))
MODELS = MANIFEST["models"]
FILES = MANIFEST["files"]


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
    digest = FILES[name][1]
    if name != JAPANESE or target.exists():
        fetch(source_url(name), target, digest)
        return

    # Jmica distributes a training checkpoint. Only keep EMA inference tensors.
    raw = ROOT / "cache/model_21999120.pt"
    fetch(source_url(name), raw, JAPANESE_SHA)
    target.parent.mkdir(parents=True, exist_ok=True)
    converted = target.with_suffix(".partial")
    convert_japanese(raw, converted)
    if sha(converted) != digest:
        raise SystemExit("Unexpected F5 Japanese conversion. Check the safetensors version.")
    converted.replace(target)
    raw.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="*", help="model IDs or lite, full, all")
    parser.add_argument("--accept-ace-license", action="store_true",
                        help="I agree to licenses/ACE/LICENSE including the Acceptable Use Policy")
    parser.add_argument("--accept-groova-research", action="store_true",
                        help="I agree to the GroovaMusic non-commercial academic research license")
    args = parser.parse_args()
    if not args.models:
        for key, model in MODELS.items():
            size = sum(FILES[f][0] for f in model["files"]) / 1e9
            print(f"{key:20} {size:5.2f} GB  {model['archive'] or 'source install'}")
        return
    presets = {"lite": ["qwen-0.6B-custom", "qwen-0.6B", "seed-v1", "f5", "ace-q4", "sheetsage2", "moss", "bandit", "denoise"],
               "full": [m for m in MODELS if m not in ("ace-q4", "roformer", "groovamusic")],
               "all": [m for m in MODELS if m != "groovamusic"]}
    selected = [key for name in args.models for key in presets.get(name, [name])]
    for key in selected:
        if key not in MODELS:
            parser.error(f"unknown model: {key}")
        if key == "groovamusic" and not args.accept_groova_research:
            parser.error("Read https://huggingface.co/inclusionAI/GroovaMusic/blob/main/LICENSE.txt "
                         "first. For non-commercial academic research only. Add --accept-groova-research.")
        if key.startswith("ace-") and not args.accept_ace_license:
            parser.error("Read licenses/ACE/LICENSE first. To agree, add --accept-ace-license.")
    for name in dict.fromkeys(f for key in selected for f in MODELS[key]["files"]):
        print(name, flush=True)
        install(name)
    print("Ready. Rescan in the Models dialog if the WebUI is already running.")


if __name__ == "__main__":
    main()
