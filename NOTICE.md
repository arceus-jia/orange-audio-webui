# 组件与模型来源

本项目的 GPL-3.0 许可适用于工作台代码。下列上游项目的版权及许可声明保留，下载的权重和推理库按各自条款使用。

## 随仓库提供的内容

- [SWivid/F5-TTS](https://github.com/SWivid/F5-TTS/tree/600e5fdfbf319f84735557aca80a7aaf60d487e6) 的推理模块、词表和两个 basic 示例音频采用 [MIT](licenses/F5-TTS.txt)。本版仅保留所需推理代码，修改了本地权重、声码器、词表加载和选区编辑。
- [Plachtaa/seed-vc](https://github.com/Plachtaa/seed-vc/tree/51383efd921027683c89e5348211d93ff12ac2a8) 的推理代码采用 [GPL-3.0](licenses/seed-vc.txt)。本版提取 v1、v2 所需模块，调整离线加载、依赖、缓存位置和 WAV 输出。
- Seed-VC 中包含 [BigVGAN](licenses/BigVGAN/LICENSE) 及其[上游组件](licenses/BigVGAN/incl_licenses)、[EnCodec](licenses/EnCodec.txt)、[gpt-fast](licenses/gpt-fast.txt) 和 [3D-Speaker](licenses/Apache-2.0.txt) 相关代码。文件中的作者和许可声明保留。
- 乐谱显示和试听使用 [abcjs 6.7.3](https://github.com/paulrosen/abcjs)，采用 [MIT](licenses/abcjs.txt)。

- 影视分轨的推理代码基于 [Bandit v2](https://github.com/kwatcharasupat/bandit-v2)，遵循 [Apache-2.0](licenses/Apache-2.0.txt)。本项目只实现固定的多语模型推理，修改了声道处理、分块和权重载入。
- 分离示例 sample.mp3 将 F5-TTS 的中文 basic 示例与程序合成的节奏、旋律、雷雨声和鸟鸣混合。高频修复示例 phone.wav 由同一份中文示例经过带限并降采样至 8 kHz 制成。头像由项目维护者提供，用作 Orange Audio WebUI 的标识。

## 安装时获取的组件和权重

- [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) 使用 12 Hz 系列的 Base 和 CustomVoice（0.6B、1.7B）及 [VoiceDesign 1.7B](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign)，见 [Apache-2.0](licenses/Apache-2.0.txt)。
- [F5-TTS 中英模型](https://huggingface.co/SWivid/F5-TTS) 采用 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)。[日语模型](https://huggingface.co/Jmica/F5TTS) 采用 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)，下载后将 JA_21999120 的 EMA 权重转换为 safetensors，保留相同许可。声码器使用 [Vocos](https://huggingface.co/charactr/vocos-mel-24khz)。
- 变声使用 [Seed-VC](https://huggingface.co/Plachta/Seed-VC)、[ASTRAL-quantization](https://huggingface.co/Plachta/ASTRAL-quantization)、[CAM++](https://huggingface.co/funasr/campplus)、[HuBERT](https://huggingface.co/facebook/hubert-large-ll60k)、[Whisper](https://huggingface.co/openai/whisper-small) 和 [BigVGAN](https://huggingface.co/nvidia/bigvgan_v2_22khz_80band_256x)。
- 音乐创作基于 [ACE Music](https://acemusic.ai) v1 Flash。[GGUF 权重](https://huggingface.co/audio-cpp/ACE-Music-V1-Flash-GGUF) 由 audio.cpp 团队转换，见 [NOTICE](licenses/ACE/NOTICE) 和 [社区许可及可接受使用政策](licenses/ACE/LICENSE)。推理使用 [audio.cpp v0.9.9](https://github.com/0xShug0/audio.cpp/releases/tag/v0.9.9)，见 [许可](licenses/audio.cpp.txt)。
- 自动扒谱使用 [SheetSage2 和 MERT-v2-FullSong 的 GGUF 版本](https://huggingface.co/audio-cpp/SheetSage2-GGUF)，遵循 [CC BY-NC 4.0](licenses/SheetSage2/LICENSE)。详见[转换说明](licenses/SheetSage2/NOTICE.txt)和[第三方声明](licenses/SheetSage2/THIRD_PARTY_NOTICES.md)。
- 语音转文字使用 [OpenMOSS MOSS-Transcribe-Diarize](https://github.com/OpenMOSS/MOSS-Transcribe-Diarize) 的 [Q8_0 GGUF 权重](https://huggingface.co/audio-cpp/audio.cpp-gguf/tree/b0cc520b36ebcf0434a97184224a670677379895/MOSS-Transcribe-Diarize-GGUF)，模型采用 [Apache-2.0](https://github.com/OpenMOSS/MOSS-Transcribe-Diarize/blob/main/LICENSE) 许可。推理与音乐功能共用 audio.cpp。

- 录音降噪与高频修复使用 [MossFormer2 SE 48K](https://huggingface.co/alibabasglab/MossFormer2_SE_48K) 和 [MossFormer2 SR 48K](https://huggingface.co/alibabasglab/MossFormer2_SR_48K) 的 [GGUF 转换权重](https://huggingface.co/audio-cpp/audio.cpp-gguf/tree/b0cc520b36ebcf0434a97184224a670677379895/MossFormer2-GGUF)，见 [Apache-2.0](licenses/Apache-2.0.txt)。
- 前景人声提取使用 [Inworld Voice Isolator v1](https://huggingface.co/inworld/voice-isolator) 的[离线 GGUF 转换权重](https://huggingface.co/Etherll/voice-isolator-GGUF/tree/76a44d3262a3f248f02d34142857af0cec9c91ce)，见 [Apache-2.0](licenses/Apache-2.0.txt)。
- 影视三轨使用 [K. Watcharasupat 等的 Bandit v2 多语权重 checkpoint-multi.ckpt](https://zenodo.org/records/12701995)，按 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) 使用原始权重。
- 歌曲六轨使用 [BS-RoFormer SW Q8_0](https://huggingface.co/audio-cpp/audio.cpp-gguf/tree/b0cc520b36ebcf0434a97184224a670677379895/BS-RoFormer-SW-GGUF)。[上游模型表](https://huggingface.co/audio-cpp/audio.cpp-gguf)没有给 SW 检查点列出明确许可，使用前请核对授权。仓库不附带权重。

- 可选的 GroovaMusic 研究评测由用户从上游下载[代码](https://github.com/inclusionAI/GroovaMusic)和[权重](https://huggingface.co/inclusionAI/GroovaMusic)。两者均未随本项目分发。请遵守[非商业学术研究许可](https://huggingface.co/inclusionAI/GroovaMusic/blob/main/LICENSE.txt)，不得用于生产、商用或为他人生成音乐。

各模型下载地址和版本由[下载源清单](app/model_sources.py)指定，文件大小与 SHA-256 收录在 [模型清单](app/models.json)。
