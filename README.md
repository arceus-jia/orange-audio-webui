# Orange Audio WebUI 1.2

在浏览器里配音、改词、换声、转录、分离音轨和创作音乐。模型在自己的 NVIDIA 显卡上运行，界面支持中文和英文。只下载要用的模型，切换标签页不会触发加载。

**Windows 10 / 11 想解压即用？** [百度网盘](https://pan.baidu.com/s/1o7-fcb750WaOmq2PRvFwfw?pwd=k9j2) · [夸克网盘](https://pan.quark.cn/s/c7f9f330d854)

Windows 整合包和 GitHub 源码分开发布。到「关于与教程」点「检查更新」，或直接打开上方网盘原分享链接查看 `00_下载说明.txt`。Windows 整合包默认每天在后台查询一次 GitHub 上的 `windows-release.json`，可在设置里关闭。查询只读取版本信息，不发送音频或台词，不自动下载或安装。断网时可以继续使用已安装的模型。源码版支持手动查看整合包版本。

第一次用推荐轻量版。在「02_整合包」里选 `lite` 或 `full`，只下载对应版本。单个 ZIP 直接解压，分卷请全部下载到同一文件夹，用 7-Zip 解压 `.zip.001`。双击 `启动.bat`。

| 1.2 版本 | 预装模型 |
| --- | --- |
| Lite 轻量版 | 千问 0.6B 配音和克隆、F5 中英、Seed-VC v1、ACE Q4、自动扒谱、MOSS 语音转文字、影视三轨 |
| Full 完整版 | 千问两档配音和克隆、F5 中英及日语、Seed-VC v1 和 v2、ACE Q8、自动扒谱、MOSS 语音转文字、影视三轨。Q4 可另下 |
| Core 纯净版 | 仅程序和运行环境，模型自选 |

影视三轨可独立使用。要拆分歌曲，在本地「声音分离」页点「下载并安装歌曲六轨」。如果没有看到按钮，先在模型列表中选择「歌曲六轨」。程序会尝试国内镜像和上游，校验通过后自动安装。也可以打开「模型管理」，选择上游或国内镜像手动下载 `bs-roformer-sw-q8_0.gguf`，放入 `models/roformer/` 后重新扫描并校验。使用前请查看[模型许可说明](NOTICE.md)。

### 如何给 Windows 整合包添加模型

1. 打开「模型管理」，找到要用的模型和对应的 ZIP 文件名。已停用的模型可以直接打开开关。
2. 打开上方任一网盘，在 `03_模型` 下载同名 ZIP。若模型要求更高的工作台版本，先按下方说明升级。
3. 把模型 ZIP 放到 `启动.bat` 旁边，右键选择「解压到当前文件夹」，允许合并 `models` 和 `licenses` 文件夹。
4. 回到「模型管理」点「重新扫描」，看到「已启用」即可使用。

「打开模型目录」会进入 `models`，请先返回上一层再解压。例如，安装 `ACE-Music-Q8.zip` 后应在 `models/ace/` 里看到模型文件。如果出现了 `models/models/`，请检查解压位置。

### 如何升级 Windows 整合包

先在要升级的电脑上打开工作台，查看浏览器标签页里的版本号。**有匹配的升级补丁时，只需下载补丁。**

1. 打开网盘的 `04_升级补丁`。补丁文件名中 `_to_` 前是起始版本，后是目标版本。只下载起始版本与已安装版本一致的补丁。
2. 关闭工作台和启动窗口，备份 `output` 文件夹和 `cache/settings.json`。
3. 把补丁 ZIP 放到原来的 `启动.bat` 旁边，选择「解压到当前文件夹」，允许合并文件夹并替换同名文件。
4. 双击原来的 `启动.bat`，确认浏览器标签页显示补丁的目标版本号。

如果没有直接升级的补丁，请按网盘说明逐版升级，每次升级后核对版本号。也可以下载新版整合包，解压到新文件夹。新功能如需额外模型，按上面的步骤单独安装。

## 从源码运行

适用于 x86-64 Linux 和 Windows 10 / 11，使用 Python 3.11、PyTorch 2.8 和 NVIDIA CUDA 12.8。准备好支持该版本 CUDA 的显卡驱动、[Git](https://git-scm.com/downloads)、[uv](https://docs.astral.sh/uv/getting-started/installation/) 和 `curl`。可先运行 `nvidia-smi` 检查驱动。建议预留至少 25 GB 磁盘空间，安装全部模型时建议预留 65 GB 或更多。

### 1. 下载代码并安装依赖

```sh
git clone https://github.com/arceus-jia/orange-audio-webui.git
cd orange-audio-webui
uv run --no-project --python 3.11 install.py
```

安装脚本会准备两个独立的虚拟环境，避免不同模型依赖的 Transformers 版本冲突。它还会从 [audio.cpp v0.9.9](https://github.com/0xShug0/audio.cpp/releases/tag/v0.9.9) 下载音乐、歌曲六轨和 MOSS 共用的推理库并校验。无需音乐、歌曲六轨和语音转文字时，可在命令末尾加 `--skip-music`，以后重新运行完整命令即可补装。模型权重单独安装。

### 2. 下载一个模型，生成第一句话

**Linux**

```sh
.venv/bin/python download.py qwen-0.6B-custom
.venv/bin/python app/launch.py
```

**Windows PowerShell**

```powershell
.\.venv\Scripts\python.exe download.py qwen-0.6B-custom
.\.venv\Scripts\python.exe app\launch.py
```

打开 [http://127.0.0.1:7860](http://127.0.0.1:7860)，在「文字生成」里点「载入示例」，再点「生成语音」。默认会自动打开浏览器。本机模式将 WAV 存到 `output/`。退出时在终端按 Ctrl+C。

首次提交需要加载模型，页面会显示加载和推理进度。同一个模型会复用，切换模型并提交任务时才替换。可以点「释放显存」，或在本机的设置中修改空闲时间，默认 10 分钟。

### 3. 根据需要添加模型

工具页的模型列表优先显示已启用的模型。选择未安装的模型，可查看安装方式，切换选项不会自动下载。自动扒谱是音乐创作的辅助功能，相关模型请在「模型管理」查看。

以下命令中的 `python` 指项目 `.venv` 的 Python，路径同上。下载脚本从指定版本的 Hugging Face 或 Zenodo 仓库获取权重，校验 SHA-256，并跳过校验通过的文件。

| 工具 | 模型 ID | 建议显存 |
| --- | --- | ---: |
| 文字生成，9 种预设音色 | `qwen-0.6B-custom` / `qwen-1.7B-custom` | 6 / 8 GB |
| 音色克隆，上传参考声音 | `qwen-0.6B` / `qwen-1.7B` | 6 / 8 GB |
| 局部改词，试听后拖动选区 | `f5` 中英 / `f5-ja` 日语 | 4 GB |
| 音色转换，保留原台词 | `seed-v1` / `seed-v2` | 4 / 6 GB |
| 音乐创作，选择一种量化版本即可 | `ace-q4` / `ace-q8` | 8 / 12 GB |
| 语音转文字、克隆参考音频逐字稿 | `moss` | 4 GB 起，长录音建议更多 |
| 影视原声分成对白、配乐、音效 | `bandit` | 4 GB 起 |
| 歌曲分成人声、鼓、贝斯、吉他、钢琴和其他 | `roformer` | 6 GB 起 |
| 从歌曲自动扒谱 | `sheetsage2` | 10 GB |

显存需求随音频时长和其他程序变化。日语 F5 首次下载需要临时保存约 5.4 GB 的原始检查点，导出推理权重后自动清理。

```sh
python download.py
python download.py f5 seed-v1 qwen-0.6B
```

已有网盘「03_模型」的 ZIP 也可以直接用。将 ZIP **解压到含有 install.py 的项目根目录**，允许合并目录。在网页点击「模型管理 → 重新扫描」。点「导出模型清单 TXT」可保存当前版本号、各模型的用途、安装状态、显存建议和安装方式。例如最终路径应为 `models/ace/ace-music-v1-flash-q4_0.gguf`，避免多套一层 `models`。更新已加载的权重时请先关闭工作台。

### 声音分离

```sh
python download.py bandit roformer
```

可只安装其中一个模型。进入「声音分离」，选影视三轨或歌曲六轨。点「载入示例」听一段混合素材，也可上传不超过 5 分钟、小于 48 MB 的音频或带声音的 MP4。长视频请先截取片段或导出音频。选「开始分离」后可逐轨试听、保存单个 WAV 或下载全部音轨 ZIP。本机模式还会将 ZIP 保存到 `output/`。

- 影视三轨保留立体声并输出 48 kHz 的对白、配乐和音效。去配乐时将对白和音效同步叠放。环境声和动作声通常在同一条音效轨里。
- 歌曲六轨输出 44.1 kHz。缺少某种乐器时对应轨道可能接近静音，复杂混音也可能串音。SW 权重的再分发许可未明确，请查看 [来源与许可](NOTICE.md)。

### 语音转文字与克隆逐字稿

开源版可选装 [MOSS-Transcribe-Diarize](https://github.com/OpenMOSS/MOSS-Transcribe-Diarize)。1.2 的 Lite、Full 整合包和相应下载预设均包含 MOSS。如果安装时用过 `--skip-music`，请先按第 1 步补装完整推理库。

```sh
python download.py moss
```

权重约 1.13 GB，可自动识别包括中、英、日、韩在内的 50 多种语言。已打开的页面请在「模型管理」中重新扫描。两种用法都在点击按钮后加载 MOSS，与其他模型共用一个推理队列。

- **语音转文字**支持 10 分钟以内的单段音频，文件请小于 48 MB。点击时间可从对应位置试听，校对文字和说话人后导出 TXT 或 SRT。勾选「保留说话人」可在每段前加上标签。分段和说话人可能有误，尤其是多人同时说话时。结果仅保留在当前页面，请在更换文件、重新转录或关闭页面前导出。
- **音色克隆**中，上传 5 至 15 秒的清晰单人录音（最长 25 秒），再点「识别逐字稿」。核对识别结果后填入新台词，点击「生成配音」。此时会切换到 Qwen。留空逐字稿时仅提取音色，填写后模型也会参考原来的说话方式。未安装 MOSS 时仍可手填。

### 音乐创作

基于 [ACE Music](https://acemusic.ai) v1 Flash 和 [SheetSage2](https://huggingface.co/m-a-p/SheetSage2)。请先阅读 [ACE 社区许可和可接受使用政策](licenses/ACE/LICENSE)，同意后再执行以下命令。也可将模型 ID 换成 `lite`、`full` 或 `all`，前两者与上面的整合包搭配相同，最后一个安装全部 14 个模型，含 MOSS 和分轨模型。

```sh
python download.py ace-q4 sheetsage2 --accept-ace-license
```

- **自由生成**可以直接生成 WAV，也可以先生成乐谱、试听并修改。建议用英文描述曲风、乐器和人声，例如 `warm acoustic pop, soft piano, gentle female vocals`。歌词按演唱语言填写，纯音乐留空。
- **Cover 翻唱**可以导入 ABC 乐谱，或上传有权使用的歌曲自动扒谱。扒谱完成后会释放模型，再由 ACE 按乐谱生成。可以先用 15 至 30 秒的片段试效果。想保留乐谱请在刷新前导出 ABC。
- **演唱语言**默认自动识别，也可以指定中文、英语、日语或韩语。歌词留空时生成纯音乐。
- **高级参数**中，推理深度默认选「标准」。想快速试写可选「快速」，选「深度」会增加计算时间。推理步数和采样器只影响音频生成，建议先用 15 步和 AB3。比较不同设置时可以固定随机种子。

## 在另一台电脑访问

个人使用推荐通过 SSH 转发端口。在装有显卡的主机运行 `.venv/bin/python app/launch.py --no-browser`，在自己电脑上运行 `ssh -L 7860:127.0.0.1:7860 用户名@主机`，再打开本机的 7860 端口。

在受信任的局域网可运行以下命令。共享模式监听所有 IPv4 网卡，没有通用账号验证。请用防火墙限制来源，不要直接暴露在公网。

```sh
.venv/bin/python app/launch.py --listen --port 7860
```

用服务器 IP 和端口访问。通过域名访问时，加 `--allow-host audio.example.org:7860`，与浏览器实际发送的 Host 一致。共享模式按浏览器保存界面设置，所有人共用一个推理队列。生成的 WAV 返回浏览器，页面关闭前请自行下载。共享模式不会将结果存入主机的 `output/`。

若需限制音乐入口，可在共享模式添加 `--music-key-file cache/music.key`，文件内容为至少 24 位随机英文字母、数字、下划线或短横线。通过 `/#music/密钥` 打开，密钥仅限当前标签页。该选项只保护音乐入口。请通过 HTTPS 或 SSH 传输私密信息。

## 更新和排查

- 更新源码时先停服务，再执行 `git pull --ff-only` 和第 1 步的安装命令。原有 `models/`、`output/`、`cache/` 会保留。Windows 整合包补丁仅适用于整合包。
- 下载中断可以重新执行相同命令。校验失败时先移走提示的文件再重试。若使用网盘模型包，检查解压层级和「模型管理」的校验结果。
- 界面提示显卡不可用时检查 `startup.log`。推理失败时检查 `last-job.log`，可先缩短输入并切换较小模型。音频解码优先使用系统 FFmpeg，未找到时使用 imageio-ffmpeg。
- 开发者可以用 `python -m unittest discover -s tests` 运行不依赖显卡和权重的测试。提交问题前请隐去日志中的个人路径和私密内容。

## 开源许可和模型来源

Orange Audio WebUI 源码采用 [GPL-3.0](LICENSE)。模型权重、第三方代码和示例保留各自许可，详见 [来源与修改说明](NOTICE.md)。仓库不包含模型权重、虚拟环境或用户生成的音频。

使用自己拥有或获授权的声音、音乐和歌词。F5 和自动扒谱的相关模型有非商业使用限制。ACE Music 的托管服务、商业使用和模型训练另有条款，发布服务前请阅读[原始协议](https://huggingface.co/ACE-Music/ACE-Music-V1-Flash/blob/main/LICENSE)。
