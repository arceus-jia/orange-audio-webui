"""Pinned model sources shared by the CLI and the portable workbench."""
SOURCES = {
    "groovamusic": "https://huggingface.co/inclusionAI/GroovaMusic/resolve/51f5abf61b1aacc19c25e210f2d915931224c577",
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
GROOVA_COMMIT = "93e17df9332a83ea4ce8ccafe55381a8af42f783"
# Portable Python 3.11 omits Pydantic. Keep its optional Windows wheels out of the main runtime.
GROOVA_WHEELS = {
    "groovamusic/annotated_types-0.7.0-py3-none-any.whl": [
        13643,
        "1f02e8b43a8fbbc3f3e0d4f0f4bfc8131bcb4eebe8849b8e5c773f3a1c582a53",
        "https://files.pythonhosted.org/packages/78/b6/6307fbef88d9b5ee7421e68d78a9f162e0da4900bc5f5793f6d3d0e34fb8/annotated_types-0.7.0-py3-none-any.whl"
    ],
    "groovamusic/pydantic-2.12.5-py3-none-any.whl": [
        463580,
        "e561593fccf61e8a20fc46dfc2dfe075b8be7d0188df33f221ad1f0139180f9d",
        "https://files.pythonhosted.org/packages/5a/87/b70ad306ebb6f9b585f114d0ac2137d792b48be34d732d60e597c2f8465a/pydantic-2.12.5-py3-none-any.whl"
    ],
    "groovamusic/pydantic_core-2.41.5-cp311-cp311-win_amd64.whl": [
        2011305,
        "76ee27c6e9c7f16f47db7a94157112a2f3a00e958bc626e2f4ee8bec5c328fbe",
        "https://files.pythonhosted.org/packages/11/66/f14d1d978ea94d1bc21fc98fcf570f9542fe55bfcc40269d4e1a21c19bf7/pydantic_core-2.41.5-cp311-cp311-win_amd64.whl"
    ],
    "groovamusic/typing_inspection-0.4.2-py3-none-any.whl": [
        14611,
        "4ed1cacbdc298c220f1bd249ed5287caa16f34d44ef4e9c3d0cbad5b521545e7",
        "https://files.pythonhosted.org/packages/dc/9b/47798a6c91d8bdb567fe2698fe81e0c6b7cb7ef4d13da4114b41d239f65d/typing_inspection-0.4.2-py3-none-any.whl"
    ]
}
JAPANESE = "f5-ja/model.safetensors"
JAPANESE_SHA = "d1c159337dcd3daf63d7786f258781b4e849de557dc401f5917b24027c0b8be2"
JAPANESE_SIZE = 5398148344


def source_url(name):
    if name == "groovamusic/groova.zip":
        return "https://codeload.github.com/inclusionAI/GroovaMusic/zip/" + GROOVA_COMMIT
    if name in GROOVA_WHEELS:
        return GROOVA_WHEELS[name][2]
    folder, filename = name.split("/", 1)
    if name == JAPANESE:
        filename = "model_21999120.pt"
    return f"{SOURCES[folder]}/{filename}"


def convert_japanese(raw, target):
    import torch
    from safetensors.torch import save_file

    tensors = torch.load(raw, map_location="cpu", mmap=True, weights_only=True)["ema_model_state_dict"]
    save_file(tensors, str(target))
