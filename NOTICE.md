# 组件与模型来源

Orange Audio WebUI 1.1 于 2026-12-28 整理为源码版。本项目的 GPL-3.0 许可适用于工作台代码。下列上游项目的版权及许可声明保留，下载的权重和推理库按各自条款使用。

## 随仓库提供的内容

- [SWivid/F5-TTS](https://github.com/SWivid/F5-TTS/tree/600e5fdfbf319f84735557aca80a7aaf60d487e6) 的推理模块、词表和两个 basic 示例音频采用 [MIT](licenses/F5-TTS.txt)。本版仅保留所需推理代码，修改了本地权重、声码器、词表加载和选区编辑。
- [Plachtaa/seed-vc](https://github.com/Plachtaa/seed-vc/tree/51383efd921027683c89e5348211d93ff12ac2a8) 的推理代码采用 [GPL-3.0](licenses/seed-vc.txt)。本版提取 v1、v2 所需模块，调整离线加载、依赖、缓存位置和 WAV 输出。
- Seed-VC 中包含 [BigVGAN](licenses/BigVGAN/LICENSE) 及其[上游组件](licenses/BigVGAN/incl_licenses)、[EnCodec](licenses/EnCodec.txt)、[gpt-fast](licenses/gpt-fast.txt) 和 [3D-Speaker](licenses/Apache-2.0.txt) 相关代码。文件中的作者和许可声明保留。
- 乐谱显示和试听使用 [abcjs 6.7.3](https://github.com/paulrosen/abcjs)，采用 [MIT](licenses/abcjs.txt)。

## 安装时获取的组件和权重

- [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) 使用 12 Hz 系列的 Base 和 CustomVoice，0.6B 及 1.7B 两档，见 [Apache-2.0](licenses/Apache-2.0.txt)。
- [F5-TTS 中英模型](https://huggingface.co/SWivid/F5-TTS) 采用 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)。[日语模型](https://huggingface.co/Jmica/F5TTS) 采用 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)，下载后将 JA_21999120 的 EMA 权重转换为 safetensors，保留相同许可。声码器使用 [Vocos](https://huggingface.co/charactr/vocos-mel-24khz)。
- 变声使用 [Seed-VC](https://huggingface.co/Plachta/Seed-VC)、[ASTRAL-quantization](https://huggingface.co/Plachta/ASTRAL-quantization)、[CAM++](https://huggingface.co/funasr/campplus)、[HuBERT](https://huggingface.co/facebook/hubert-large-ll60k)、[Whisper](https://huggingface.co/openai/whisper-small) 和 [BigVGAN](https://huggingface.co/nvidia/bigvgan_v2_22khz_80band_256x)。
- 音乐创作基于 [ACE Music](https://acemusic.ai) v1 Flash。[GGUF 权重](https://huggingface.co/audio-cpp/ACE-Music-V1-Flash-GGUF) 由 audio.cpp 团队转换，见 [NOTICE](licenses/ACE/NOTICE) 和 [社区许可及可接受使用政策](licenses/ACE/LICENSE)。推理使用 [audio.cpp v0.9.9](https://github.com/0xShug0/audio.cpp/releases/tag/v0.9.9)，见 [许可](licenses/audio.cpp.txt)。
- 自动扒谱使用 [SheetSage2 和 MERT-v2-FullSong 的 GGUF 版本](https://huggingface.co/audio-cpp/SheetSage2-GGUF)，遵循 [CC BY-NC 4.0](licenses/SheetSage2/LICENSE)。详见[转换说明](licenses/SheetSage2/NOTICE.txt)和[第三方声明](licenses/SheetSage2/THIRD_PARTY_NOTICES.md)。
- 语音转文字使用 [OpenMOSS MOSS-Transcribe-Diarize](https://github.com/OpenMOSS/MOSS-Transcribe-Diarize) 的 [Q8_0 GGUF 权重](https://huggingface.co/audio-cpp/audio.cpp-gguf/tree/b0cc520b36ebcf0434a97184224a670677379895/MOSS-Transcribe-Diarize-GGUF)，模型采用 [Apache-2.0](https://github.com/OpenMOSS/MOSS-Transcribe-Diarize/blob/main/LICENSE) 许可。推理与音乐功能共用 audio.cpp。

各模型下载地址和版本由 [download.py](download.py) 指定，文件大小与 SHA-256 收录在 [模型清单](app/models.json)。
