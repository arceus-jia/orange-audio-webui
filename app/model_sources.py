"""Pinned model sources shared by the CLI and the portable workbench."""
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
    "qwen-1.7B-design": "https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign/resolve/5ecdb67327fd37bb2e042aab12ff7391903235d3",
    "sheetsage2": "https://huggingface.co/audio-cpp/SheetSage2-GGUF/resolve/4e88814450385334524e50df43724af583f74206",
    "vocos": "https://huggingface.co/charactr/vocos-mel-24khz/resolve/0feb3fdd929bcd6649e0e7c5a688cf7dd012ef21",
    "whisper": "https://huggingface.co/openai/whisper-small/resolve/973afd24965f72e36ca33b3055d56a652f456b4d",
    "denoise": "https://huggingface.co/audio-cpp/audio.cpp-gguf/resolve/b0cc520b36ebcf0434a97184224a670677379895/MossFormer2-GGUF",
    "restore": "https://huggingface.co/audio-cpp/audio.cpp-gguf/resolve/b0cc520b36ebcf0434a97184224a670677379895/MossFormer2-GGUF",
    "isolate": "https://huggingface.co/Etherll/voice-isolator-GGUF/resolve/76a44d3262a3f248f02d34142857af0cec9c91ce",
}
JAPANESE = "f5-ja/model.safetensors"
JAPANESE_SHA = "d1c159337dcd3daf63d7786f258781b4e849de557dc401f5917b24027c0b8be2"
JAPANESE_SIZE = 5398148344


def source_url(name):
    folder, filename = name.split("/", 1)
    if name == JAPANESE:
        filename = "model_21999120.pt"
    return f"{SOURCES[folder]}/{filename}"


def convert_japanese(raw, target):
    import torch
    from safetensors.torch import save_file

    tensors = torch.load(raw, map_location="cpu", mmap=True, weights_only=True)["ema_model_state_dict"]
    save_file(tensors, str(target))
