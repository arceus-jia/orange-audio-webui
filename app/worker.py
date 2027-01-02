"""Input checks and resident inference for the local workbench."""
import json
import math
import os
import re
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import traceback
import wave

APP = Path(__file__).resolve().parent
ROOT = APP.parent
CATALOG = json.loads((APP / "catalog.json").read_text(encoding="utf-8"))


class InputError(Exception):
    pass


def validate(form):
    model = form.get("model")
    if model not in CATALOG:
        raise InputError("请选择本地模型。")
    params = {"model": model}
    for f in CATALOG[model]["fields"]:
        key = f["key"]
        if f["type"] == "audio":
            continue
        v = form.get(key, f["default"])
        if key == "seed" and v == "" and f.get("optional"):
            v = secrets.randbelow(f["max"] + 1)
        if f["type"] == "text":
            v = v.strip()
            limit = f.get("limit", 600)
            if "\x00" in v or len(v) > limit or (not v and not f.get("optional")):
                raise InputError(f'请检查{f["label"]}，最多 {limit} 字。')
        elif f["type"] == "number":
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise InputError(f'{f["label"]}必须是数字。') from None
            if not math.isfinite(v) or not f["min"] <= v <= f["max"] or (f["step"] == 1 and not v.is_integer()):
                raise InputError(f'请检查{f["label"]}，取值范围为 {f["min"]}–{f["max"]}。')
            if f["step"] == 1:
                v = int(v)
        elif v not in {k for k, _ in f["options"]}:
            raise InputError(f'{f["label"]}的选项无效。')
        params[key] = v
    if model == "moss" and form.get("purpose") == "reference":
        params["reference"] = True
    if model == "groovamusic" and (form.get("music_mode", "free") != "free" or form.get("abc")):
        raise InputError("GroovaMusic 仅支持直接生成。")
    if model.startswith("ace-"):
        mode = form.get("music_mode", "free")
        if mode == "score":
            abc = form.get("abc", "").lstrip("\ufeff").strip().replace("\r\n", "\n")
            if (not abc or len(abc) > 65536 or "\x00" in abc or re.search(r"</?abc>", abc, re.I)
                    or not re.search(r"(?m)^K:.+\n", abc) or len(re.findall(r"(?m)^X:", abc)) > 1):
                raise InputError("请提供一首有效的 ABC 乐谱，包含 K: 调号和音符。")
            params["abc"] = abc
        elif mode == "compose":
            params["compose"] = True
        elif mode != "free":
            raise InputError("请选择音乐创作模式。")
    return params


def decode(job, field):
    key, limit = field["key"], field["maxSeconds"]
    wav = job / (key + ".wav")
    bundled = ROOT / "runtime/ffmpeg.exe"
    ffmpeg = str(bundled) if bundled.exists() else shutil.which("ffmpeg")
    if not ffmpeg:
        from imageio_ffmpeg import get_ffmpeg_exe
        ffmpeg = get_ffmpeg_exe()
    rate = str(field.get("sampleRate", 48000))
    result = subprocess.run(
        [ffmpeg, "-nostdin", "-v", "error", "-protocol_whitelist", "file",
         "-format_whitelist", "wav,mp3,mov,flac,ogg,aac,aiff,matroska,webm",
         "-i", str(job / (key + ".input")), "-map", "0:a:0", "-t", str(limit + 0.1),
         "-ac", str(field.get("channels", 1)), "-ar", rate, "-c:a", "pcm_s16le", str(wav)],
        timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode:
        raise InputError("无法读取音频，请用 WAV、MP3、M4A、FLAC 或 OGG。")
    with wave.open(str(wav)) as audio:
        seconds = audio.getnframes() / audio.getframerate()
    if not 0.2 <= seconds <= limit + 0.001:
        raise InputError(f'{field["label"]}时长需要在 0.2 到 {limit} 秒之间。')
    return seconds


def prepare(job, params):
    for f in CATALOG[params["model"]]["fields"]:
        if f["type"] != "audio":
            continue
        if params["model"] == "moss" and params.get("reference"):
            f = dict(f, maxSeconds=25)
        duration = decode(job, f)
        if params["model"] == "sheetsage2":
            if duration < 5:
                raise InputError("请上传 5 到 240 秒的歌曲。")
            params["duration_sec"] = round(duration)
        if params["model"] in ("f5", "f5-ja") and not (
            0 <= params["start"] < params["end"] <= duration and params["end"] - params["start"] >= 0.05 - 1e-8
        ):
            raise InputError(f"选区须在 0–{duration:.2f} 秒内，长度至少 0.05 秒。")


def check_gpu():
    import torch
    if not torch.cuda.is_available():
        raise InputError("没有检测到可用的 NVIDIA 显卡。请更新显卡驱动并重启。")
    gpu = torch.cuda.get_device_properties(0)
    # Check an actual kernel, including cards using a compatible earlier minor architecture.
    torch.ones(1, device="cuda").sum().item()
    return {"name": gpu.name, "memory": round(gpu.total_memory / 2**30, 1),
            "precision": "BF16" if torch.cuda.is_bf16_supported(including_emulation=False) else "FP16"}


def render_tracks(job, model, tracks):
    import numpy as np
    import soundfile as sf
    from zipfile import ZipFile
    names = (("speech", "music", "sfx") if model == "bandit" else
             ("vocals", "drums", "bass", "guitar", "piano", "other"))
    with wave.open(str(job / "source.wav")) as w:
        rate, frames = w.getframerate(), w.getnframes()
    if set(tracks) != set(names) or any(t.shape != (frames, 2) or not np.isfinite(t).all()
                                        for t in tracks.values()):
        raise ValueError("Invalid separated tracks")
    # Keep the relative levels. Uncompressed ZIP entries double as preview WAVs.
    peak = max(1., *(np.max(np.abs(t)) for t in tracks.values()))
    entries = []
    with ZipFile(job / "render.zip", "w") as archive:
        for name in names:
            path = job / (name + ".wav")
            sf.write(path, tracks[name] / peak, rate, subtype="PCM_16")
            archive.write(path, path.name)
            size = path.stat().st_size
            entries.append((name, archive.fp.tell() - size, size))
            path.unlink()
    return dict(tracks=entries, sample_rate=rate, duration=round(frames / rate, 2))


def execute(job):
    params = json.loads((job / "params.json").read_text(encoding="utf-8"))
    model = params["model"]
    repair = CATALOG[model]["group"] == "repair"
    if model == "groovamusic":
        from groova_research import load, render
        engine = load()
    elif model == "bandit":
        from bandit import load_bandit
        engine = load_bandit()
    elif repair or model in ("moss", "sheetsage2", "roformer") or model.startswith("ace-"):
        from audio_cpp import load_audio_model
        engine = load_audio_model(model)
    else:
        from inference import load_model, run_f5, run_qwen, run_seed
        load_model(model)
    (job / "loaded").touch()
    if model in ("bandit", "roformer"):
        return render_tracks(job, model, engine.separate(job / "source.wav"))
    if model == "moss":
        segments = engine.transcribe(job / "source.wav", speech=True)
        if not segments:
            return {"error": "未识别到语音，请换一段清晰的录音。"}
        return {"segments": segments}
    if model == "sheetsage2":
        return {"abc": engine.transcribe(job / "source.wav"), "duration": params["duration_sec"]}
    if model == "groovamusic":
        render(engine, job / "render.wav", params)
    elif repair:
        engine.repair(job / "source.wav", job / "render.wav")
    elif model.startswith("ace-"):
        score = engine.generate(job / "render.wav", params)
        if params.get("compose"):
            return {"abc": score, "seed": params["seed"], "duration": params["duration_sec"]}
    else:
        run = run_f5 if model in ("f5", "f5-ja") else run_seed if model.startswith("seed-") else run_qwen
        run(job, params)
    with wave.open(str(job / "render.wav")) as w:
        if not w.getnframes():
            raise InputError("没有生成有效音频，请更换素材或参数。")
        data = {"duration": round(w.getnframes() / w.getframerate(), 2), "sample_rate": w.getframerate(),
                "seed": params.get("seed")}
    return data


if __name__ == "__main__":
    os.environ.update(
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
        HF_HOME=str(ROOT / "cache/hf"), NUMBA_CACHE_DIR=str(ROOT / "cache/numba"),
        OMP_NUM_THREADS="4", TOKENIZERS_PARALLELISM="false",
    )
    if sys.argv[1] == "--serve":
        if sys.argv[2:] in (["seed"], ["tts"]):
            sys.path.insert(0, str(ROOT / "runtime" / sys.argv[2]))
            os.environ["PATH"] = str(ROOT / "runtime") + os.pathsep + os.environ.get("PATH", "")
        sys.path.insert(0, str(APP))
        from resident import serve
        serve(execute, ROOT / "last-job.log")
        sys.exit()
    job = Path(sys.argv[1]).resolve()
    try:
        result = check_gpu()
    except InputError as exc:
        result = {"error": str(exc)}
    except Exception as exc:
        traceback.print_exc()
        if "out of memory" in str(exc).lower():
            message = "显存不足，请关闭其他占用显卡的程序、缩短音频，或选择 Qwen 0.6B。"
        elif "no kernel image" in str(exc):
            message = "这个 CUDA 版本不支持当前显卡。"
        elif isinstance(exc, FileNotFoundError):
            message = "缺少运行文件或模型，请检查是否完整解压。"
        else:
            message = "加载或运行失败。"
        result = {"error": message}
    (job / "result.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
