"""Portable, offline inference functions for the Orange Audio WebUI workbench."""
from functools import cache
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import f5_japanese

APP = Path(__file__).resolve().parent
MODELS = APP.parent / "models"


@cache
def seed_runner(v2):
    folder = APP / "seed"
    os.chdir(folder)
    sys.path.insert(0, str(folder))
    if v2:
        import inference_v2
        args = SimpleNamespace(ar_checkpoint_path=None, cfm_checkpoint_path=None, compile=False)
        inference_v2.vc_wrapper_v2 = inference_v2.load_v2_models(args)
        return inference_v2.main

    import torch
    from seed import inference as pipeline
    # V1 calls load_models on every invocation. The workbench fixes all loader options.
    with torch.no_grad():
        weights = pipeline.load_models(SimpleNamespace(fp16=True, f0_condition=False, checkpoint=None))
    pipeline.load_models = lambda args: weights
    return pipeline.main


def run_seed(job, p):
    v2 = p["model"] == "seed-v2"
    args = SimpleNamespace(source=str(job / "source.wav"), target=str(job / "reference.wav"),
                           output=str(job), length_adjust=p["length"], diffusion_steps=p["steps"])
    if v2:
        args.convert_style = p["style"] == "style"
        args.similarity_cfg_rate = p["similarity"]
        args.intelligibility_cfg_rate = p["clarity"]
        args.top_p, args.temperature, args.repetition_penalty = 0.9, 1.0, 1.0
        args.compile = args.anonymization_only = False
        args.ar_checkpoint_path = args.cfm_checkpoint_path = None
    else:
        args.inference_cfg_rate = p["cfg"]
        args.f0_condition = args.auto_f0_adjust = False
        args.semi_tone_shift = 0
    seed_runner(v2)(args)
    (output,) = job.glob("vc_*.wav")
    output.rename(job / "render.wav")


@cache
def load_qwen(name):
    import torch
    from qwen_tts import Qwen3TTSModel

    return Qwen3TTSModel.from_pretrained(
        str(MODELS / name),
        local_files_only=True,
        device_map="cuda:0",
        dtype=torch.bfloat16 if torch.cuda.is_bf16_supported(including_emulation=False) else torch.float16,
        attn_implementation="sdpa",
    )


def run_qwen(job, p):
    import soundfile as sf
    from transformers import set_seed

    model = load_qwen(p["model"])
    set_seed(p["seed"])
    options = dict(text=p["text"], language=p["language"], temperature=p["temperature"])
    if p["model"] == "qwen-1.7B-design":
        waves, sr = model.generate_voice_design(instruct=p["instruct"], **options)
    elif "speaker" in p:
        waves, sr = model.generate_custom_voice(
            speaker=p["speaker"], instruct=p.get("instruct") or None, **options
        )
    else:
        waves, sr = model.generate_voice_clone(
            ref_audio=str(job / "reference.wav"),
            ref_text=p["ref_text"] or None,
            x_vector_only_mode=not bool(p["ref_text"]),
            **options,
        )
    sf.write(job / "render.wav", waves[0], sr)


@cache
def load_f5(japanese):
    from f5_tts.loader import F5TTS

    vocoder = str(MODELS / "vocos")
    if japanese:
        print("F5 edit: Japanese (Jmica JA_21999120)", flush=True)
        return F5TTS(
            model="F5TTS_Base", ckpt_file=str(MODELS / "f5-ja/model.safetensors"),
            vocab_file=str(MODELS / "f5-ja/vocab_japanese.txt"), vocoder_local_path=vocoder, device="cuda",
        )
    else:
        print("F5 edit: Chinese/English (F5TTS_v1_Base)", flush=True)
        return F5TTS(
            ckpt_file=str(MODELS / "f5/model_1250000.safetensors"), vocoder_local_path=vocoder, device="cuda"
        )


def load_model(model):
    if model in ("f5", "f5-ja"):
        load_f5(model == "f5-ja")
    elif model.startswith("seed-"):
        seed_runner(model == "seed-v2")
    else:
        load_qwen(model)


def run_f5(job, p):
    import numpy as np
    import soundfile as sf
    import torch
    import torchaudio.functional as af
    from f5_tts.model.utils import convert_char_to_pinyin

    japanese = p["model"] == "f5-ja"
    m = load_f5(japanese)
    tokens = [f5_japanese.hiragana(p["after"])] if japanese else convert_char_to_pinyin([p["after"]])
    original, sr = sf.read(job / "source.wav", dtype="float32")
    audio = af.resample(torch.from_numpy(original)[None], sr, m.target_sample_rate).to("cuda")
    gain = max(1.0, 0.1 / max(audio.square().mean().sqrt().item(), 1e-5))
    with torch.inference_mode():
        mel = m.ema_model.mel_spec(audio * gain).permute(0, 2, 1)
        hop = m.ema_model.mel_spec.hop_length
        start_frame, end_frame = [round(p[k] * m.target_sample_rate / hop) for k in ("start", "end")]
        keep = torch.ones(mel.shape[:2], device=mel.device, dtype=torch.bool)
        keep[:, start_frame:end_frame] = False
        mel[:, start_frame:end_frame] = 0
        generated, trajectory = m.ema_model.sample(
            cond=mel,
            text=tokens,
            duration=mel.shape[1],
            steps=p["steps"],
            cfg_strength=2.0,
            sway_sampling_coef=-1,
            seed=p["seed"],
            edit_mask=keep,
        )
        del trajectory
        wav = m.vocoder.decode(generated.float().permute(0, 2, 1)).cpu() / gain
        synthesized = af.resample(wav, m.target_sample_rate, sr).reshape(-1).numpy()
    # Copy only the edit region into the decoded source, including the short fades.
    a, b = [round(p[k] * sr) for k in ("start", "end")]
    segment = synthesized[a:b]
    if len(segment) < b - a:
        segment = np.pad(segment, (0, b - a - len(segment)))
    mix = np.ones(b - a, dtype=np.float32)
    fade = min(int(sr * 0.009), len(mix) // 2)
    if fade:
        mix[:fade] = np.linspace(0, 1, fade)
        mix[-fade:] = mix[:fade][::-1].copy()
    original[a:b] = original[a:b] * (1 - mix) + segment * mix
    sf.write(job / "render.wav", original, sr, subtype="PCM_16")
