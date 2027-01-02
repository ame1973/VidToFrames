# VidToFrames

[English](README.md) · [贡献指南](CONTRIBUTING.md) · [更新日志](CHANGELOG.md) · [MIT 许可证](LICENSE)

VidToFrames（原名 VideoFramer）用 OpenCV 在本地按帧号或时间间隔抽帧。可以从单个视频或整个目录导出 JPG 和 PNG，也可以[在 Python 中直接读取图像](#python-调用)。

## 从 PyPI 安装

使用 Python 3.10 或更高版本，在虚拟环境中安装 [VidToFrames](https://pypi.org/project/vidtoframes/)。安装后可直接使用命令行和 Python 接口。

```sh
python -m pip install --upgrade vidtoframes
python -m vidtoframes --version
```

例如，从第 30 帧开始，每隔 15 帧保存一张图片。

```sh
vidtoframes clip.mp4 --start-frame 30 --interval 15 --max-frames 3
```

如果视频至少有 61 帧，这条命令会提取源视频中编号为 **30、45、60** 的三帧，依次保存为 `frames/clip/frame_0000.jpg`、`frame_0001.jpg` 和 `frame_0002.jpg`。源帧号和输出序号都从 0 开始。

## 直接下载命令行工具

打开[最新版本](https://github.com/ame1973/VidToFrames/releases/latest)，在 **Assets** 中按平台下载**一个文件**即可。从 v0.1.1 起，程序内置 Python 和 OpenCV，可单独移动，无需解压或保留 `_internal` 目录。

| 平台 | 文件名后缀 |
| --- | --- |
| Windows x64 | `-windows-x64.exe` |
| macOS（Apple 芯片） | `-macos-arm64` |
| macOS（Intel 芯片） | `-macos-x64` |
| Linux x64（在 Ubuntu 24.04 上构建） | `-linux-x64` |

如需校验下载文件，可将 SHA-256 与 `SHA256SUMS.txt` 中对应的一行比对。Windows PowerShell 使用 `Get-FileHash <文件名>`，macOS 使用 `shasum -a 256 <文件名>`，Linux 使用 `sha256sum <文件名>`。请将 `<文件名>` 换成下载的实际文件名。

为方便输入，Windows 用户可将文件重命名为 `vidtoframes.exe`，macOS 和 Linux 用户可重命名为 `vidtoframes`。在文件所在目录打开终端。

**Windows PowerShell**

```powershell
.\vidtoframes.exe --version
.\vidtoframes.exe "C:\Videos\clip.mp4" --interval-seconds 0.5
```

**macOS 和 Linux**

```sh
chmod +x ./vidtoframes
./vidtoframes --version
./vidtoframes "/path/to/clip.mp4" --interval-seconds 0.5
```

请换成实际视频路径。如果没有把程序加入 PATH，使用下方示例时请将 `vidtoframes` 换成 `.\vidtoframes.exe` 或 `./vidtoframes`。

程序每次启动时会自动将运行依赖解包到系统临时目录，请预留空间，启动时可能需要稍等。Windows 版未做发布者签名，macOS 版未做开发者签名和公证，首次运行时系统可能会提示安全警告。

## 从源码安装

请使用 Python 3.10 或更高版本。在仓库根目录创建虚拟环境。

```sh
python -m venv .venv
```

Windows PowerShell 用户执行 `./.venv/Scripts/Activate.ps1` 激活环境。使用 Bash 或 Zsh 时执行 `source .venv/bin/activate`。接着安装本地项目及依赖。

```sh
python -m pip install .
vidtoframes --help
```

原有的 `python -m pip install -r requirements.txt` 也可以安装项目。若已有其他版本的 OpenCV 包，建议使用新的虚拟环境，避免包冲突。

## 常用命令

| 需求 | 命令 |
| --- | --- |
| 处理 `video/` 下的视频，每 10 帧取 1 张 | `vidtoframes` |
| 逐帧导出 PNG | `vidtoframes clip.mp4 -i 1 -f png -o stills` |
| 每 500 毫秒保存一张图片 | `vidtoframes clip.mp4 --interval-seconds 0.5 -o samples` |
| 导出 640 × 640 的图片并保持画面比例 | `vidtoframes clip.mp4 --width 640 --height 640 --resize-mode pad -o squares` |
| 包括子目录，每个视频最多取 12 张预览图 | `vidtoframes "my videos" -r -i 60 --max-frames 12 -o previews` |
| 减小 JPG 文件体积，使用单线程写入 | `vidtoframes clip.mp4 --jpeg-quality 80 -j 1 -o compact` |

也可以在仓库根目录继续使用 `python video_to_frames.py`，参数完全相同。所有相对路径都从当前工作目录算起。

## 参数

| 参数 | 默认值 | 用途 |
| --- | --- | --- |
| `--version` | | 显示 VidToFrames 版本号并退出 |
| `input` | `video` | 本地视频文件或目录 |
| `-o`、`--output` | `frames` | 输出根目录 |
| `-i`、`--interval` | `10` | 相邻两张图片的源帧号之差，设为 `1` 可逐帧导出 |
| `--interval-seconds` | 关闭 | 以秒为单位的正数，可含小数，与 `-i` 互斥 |
| `--start-frame` | `0` | 第一张图片对应的源帧号 |
| `--info` | 关闭 | 读取单个视频的 JSON 信息后退出 |
| `--start-seconds`、`--end-seconds` | 无 | 起点包含，终点排除，单位为秒 |
| `--frame-indices`、`--timestamps` | 无 | 选择一组递增的帧号或时间点，单位为帧或秒 |
| `--filename-template` | `frame_{index:04d}` | 不含扩展名的文件名模板 |
| `--min-change`、`--scene-threshold` | 关闭 | 只选一种，阈值范围 (0, 1] |
| `--max-frames` | 不限 | 每个视频最多保存的图片数，须为正整数 |
| `-f`、`--format` | `jpg` | 图片格式，可选 `jpg` 或 `png` |
| `--jpeg-quality` | `95` | JPG 质量，范围为 0 到 100，输出 PNG 时忽略 |
| `--width`、`--height` | 原始尺寸 | 输出宽度和高度，单位为像素，须为正整数 |
| `--resize-mode` | `fit` | 缩放模式，可选 `fit`、`pad`、`stretch` |
| `-j`、`--workers` | `4` | 图片编码和写入线程数，设为 `1` 时串行处理 |
| `-r`、`--recursive` | 关闭 | 扫描子目录并保留相对路径 |
| `--progress`、`--no-progress` | 自动 | 强制显示或关闭进度信息，输出到标准错误流 |
| `--overwrite` | 关闭 | 允许替换已有输出目录中的同名图片 |

### 按时间抽帧

每 30 帧取一张用 `-i 30`，每秒取一张用 `--interval-seconds 1`。按时间抽帧时，程序将 `--start-frame` 指定的帧作为时间零点，每次选取到达或超过目标时间的第一帧。即使视频时间戳一次跨过多个采样点，同一帧也只保存一次。

程序优先使用视频时间戳，支持可变帧率。时间戳缺失或不再递增时，改用视频报告的帧率估算后续时间。两者都不可用时，请改用按帧号抽取。

### 选取时间范围或指定帧

```sh
vidtoframes clip.mp4 --start-seconds 2.5 --end-seconds 5 --interval-seconds 0.5
vidtoframes clip.mp4 --frame-indices 0 15 60 -o selected
vidtoframes clip.mp4 --timestamps 0.25 1 3.5 -o timed
```

Python 中使用下划线参数名，例如 `iter_frames("clip.mp4", timestamps=[0.25, 1, 3.5])`。时间从视频首帧算起，包含 `start_seconds`，不包含 `end_seconds`。按秒取样从指定时间起算，按帧取样从范围内首帧起算，默认间隔 10 帧。要取范围内全部帧请加 `-i 1`。起点只选一种单位。

Python 中选择大量等间隔目标时，可用 `frame_indices=range(0, 1000000, 30)`，只校验首尾，无需创建列表。

`frame_indices` 和 `timestamps` 只能选一个，列表必须非负、严格递增，不能与间隔或范围混用。命令行中把视频路径放在列表前面。多个时间点落在同一帧时只取一次。达到最后一个目标或 `max_frames` 上限后停止读取。目标越界或范围内没有帧会引发 `OSError`，迭代器已返回的帧仍可用。上述采样错误会在替换旧文件前丢弃暂存图片。

### 查看视频信息

运行 `vidtoframes clip.mp4 --info` 输出单个 JSON 对象，或在 Python 中用 `from vidtoframes import video_info` 导入后调用 `video_info("clip.mp4")` 获取只读的 `VideoInfo`。字段为 `width`、`height`、`fps`、`frame_count`、`duration_seconds`。不可用的值在 JSON 中为 `null`，在 Python 中为 `None`。只读元数据，不逐帧扫描或导出图片。时长由总帧数除以帧率估算，可变帧率视频可能有偏差。信息模式忽略导出设置。读取失败时退出码为 1，错误写入标准错误流，标准输出保持为空。

### 过滤重复画面或查找突变

`vidtoframes clip.mp4 -i 1 --min-change 0.03` 将候选帧与**上一次输出的帧**对比，适合过滤重复画面。`vidtoframes clip.mp4 --scene-threshold 0.2` 与**上一个候选帧**对比，默认逐帧查找画面突变。指定间隔可减少计算，但可能错过短暂变化。Python 参数为 `min_change` 和 `scene_threshold`。

两种模式默认关闭，只能选一种，都会保留首个候选帧。阈值大于 0 且不超过 1。程序将候选帧缩为 32 × 32 彩色预览图，各通道绝对差的均值除以 255 得到分数，达到阈值就保留。快速移动或闪光也可能触发。过滤在采样之后、输出缩放和数量限制之前进行。

### 调整图片尺寸

只指定 `--width 640` 或 `--height 360` 时，图片会等比缩小或放大。同时指定宽高时可以选择缩放模式。以 1920 × 1080 的视频和 640 × 640 的目标尺寸为例。

| 模式 | 输出尺寸 | 处理方式 |
| --- | --- | --- |
| `fit` | 640 × 360 | 等比缩放，完整保留画面，宽高均不超出指定范围 |
| `pad` | 640 × 640 | 将 640 × 360 的画面居中，上下补黑边 |
| `stretch` | 640 × 640 | 拉伸至目标尺寸，画面比例会改变 |

`pad` 和 `stretch` 都需要同时指定宽高。程序在编码 JPG 或 PNG 前完成缩放，省略宽高时保留原始分辨率。

输入和按比例计算出的宽、高都必须在 1 到 2,147,483,647 像素之间。实际可处理的尺寸还受可用内存限制。

### 进度条与预计剩余时间

标准错误流连接终端时，命令行会自动显示进度条。用 `--no-progress` 关闭，或用 `--progress` 在重定向日志中定期记录进度。批处理时，`Processing [2/5]` 表示正在处理 5 个视频中的第 2 个，每个视频单独估算剩余时间。

```text
[############--------]  64% 386/600 frames ETA 00:00:02 192.8 fps
```

进度条统计**已读取的源帧数**，包括跳过的帧。最终汇总统计保存的图片数。预计剩余时间会考虑 `--max-frames`，按时间抽帧时会用视频报告的帧率估算，实际耗时受编码速度和视频元数据影响。指定时间点、时间范围、启用画面变化过滤、总帧数未知或读取数量超过预估时，处理过程中只显示已读帧数和速度。图片全部写入成功后才会显示完成。

### 自定义导出文件名

`vidtoframes clip.mp4 --frame-indices 15 30 --filename-template "{video}_{frame:06d}_{time_ms}"` 在 25 FPS 视频上生成类似 `clip_000015_600.jpg` 的文件名。Python 中给 `extract_frames` 或 `process_video_directory` 传入 `filename_template`。

必须包含 `{frame}`（源帧号）或 `{index}`（输出序号），两者均从 0 开始。还可加入 `{video}`（视频名，不含扩展名）和 `{time_ms}`（从视频首帧算起的毫秒数，取整，需时间戳或帧率）。数字可补零至 12 位。请省略目录和扩展名，默认模板为 `frame_{index:04d}`。

## 输出目录和重复运行

扫描目录时识别 `.mp4`、`.avi`、`.mov`、`.mkv`、`.webm` 和 `.m4v`，扩展名不区分大小写。其他格式可以直接指定文件路径。能否读取取决于本机 OpenCV 可用的解码器。

运行 `vidtoframes video -r` 后，`video/day1/clip.mp4` 的第一张图片会保存为 `frames/day1/clip/frame_0000.jpg`。

- **默认保护已有结果。** 如果视频对应的输出子目录已经存在，请用 `-o` 选择新目录，或明确指定 `--overwrite`。覆盖时只替换同名图片，上一次导出多出的帧和其他文件都会保留。制作数据集时建议使用全新目录。
- 同一目录里的 `clip.mov` 和 `clip.mp4` 会对应同一个输出目录。即使开启覆盖，两者也都会报错。请重命名其中一个文件，或分两次指定不同的输出目录。
- 每个视频的图片先写入输出目录旁的临时目录，请为整组图片预留空间。开启覆盖后，程序预检目标，暂存同名旧文件，再逐个替换。写入失败时会尝试恢复旧文件并撤回新文件。若恢复失败，错误信息会列出备份目录和受影响的路径。进程被强制终止或断电时无法保证恢复。请勿同时写入同一目录。

## 性能与排错

程序默认按顺序读取视频，只取回需要保存的帧。图片编码和写入可以与读取并行，排队等待写入的帧数有上限。任一写入任务完成后即可腾出位置，文件名仍按采样顺序分配。启用画面变化筛选、使用多个写入线程且画面达到 23.04 万像素时，一个后台线程可在读取下一帧期间生成预览图，比较顺序保持不变。Python 迭代器、单线程导出或设置了最大输出张数的任务会同步生成预览图，避免提前读取。部分编码格式仍需解码中间帧，起始帧号很大时可能需要等待。提取相隔较远的帧时，建议一次传入全部递增目标，避免反复从头扫描。直接跳转在可变帧率视频上可能定位错误。

- 分辨率固定时，写入队列按原始画面大小控制在约 128 MiB 以内，至少容纳一帧。解码、生成预览图、缩放和编码还需要额外内存。内存紧张时可试用 `-j 1` 或 `-j 2`。如果主要耗时在图片编码上，可以尝试增加线程数。
- 没有输出时，请检查输入路径、解码器、输出目录写入权限和起始帧号。读到结尾时，如果比报告的总帧数少超过 2 帧且差距超过 5%，命令行会在标准错误流提示。元数据可能失准，因此仍保留图片和成功状态。此提示无法识别所有损坏，明确指定的帧不可达时仍会报错。
- 批处理遇到单个视频出错会继续处理其他文件，最后汇总结果。退出码 `0` 表示全部成功，`1` 表示输入不存在、目录中没有匹配的视频或至少有一个视频失败，`2` 表示参数有误。

## Python 调用

在其他项目的 `pyproject.toml` 中，可将 `"vidtoframes>=1.0,<2"` 加入 `[project].dependencies`。如需固定已发布的版本，以 1.0.0 为例，使用 `python -m pip install vidtoframes==1.0.0`。也可从 [GitHub Releases](https://github.com/ame1973/VidToFrames/releases) 下载 wheel，在下载目录执行 `python -m pip install ./vidtoframes-1.0.0-py3-none-any.whl`。

### 1.x 兼容性

从包顶层导入下表中的函数以及 `VideoInfo`、`VideoResult`、`VIDEO_EXTENSIONS` 和 `__version__`。1.x 保留已记录的位置参数、默认行为、返回值和命令行退出码。新选项通过关键字传递。自动化程序应使用返回值或 JSON，终端进度和错误文本可能调整。

| 函数 | 结果 |
| --- | --- |
| `iter_frame_samples` | 源帧号、时间、时间来源和图像 |
| `iter_frames` | 按需返回源帧号和图像 |
| `extract_frames` | 单视频保存的图片数 |
| `process_video_directory` | 批处理失败的视频数 |
| `iter_video_results` | 每个视频一个 `VideoResult` |
| `video_info` | 一个 `VideoInfo` |

旧的 `video_to_frames` 导入方式仍可用。命令行可用 `python -m vidtoframes` 或 `vidtoframes` 启动。

### 在内存中处理图像

```python
from vidtoframes import iter_frames

for index, image in iter_frames("clip.mp4", interval_seconds=0.5, width=640):
    print(index, image.shape, image.mean())
```

若下游库需要 RGB，请使用 `iter_frames("clip.mp4", color_order="rgb")`。只对选中且缩放后的帧转换颜色顺序，默认值为 `"bgr"`。

每次迭代返回从 0 开始的**源帧号**和一张 NumPy `uint8` 图像。数组形状为（高、宽、通道数），默认颜色通道顺序为 OpenCV 使用的 BGR。程序按需读取，不编码、不写图片。例如设置 `start_frame=3, frame_interval=4, max_frames=3`，视频足够长时会得到第 3、7、11 帧。采样和缩放规则与命令行一致。

第一次迭代时才会校验参数并打开视频。遍历完成或读取出错时会释放视频。如果可能提前退出循环，请用 `contextlib.closing` 确保及时关闭。

```python
from contextlib import closing
from vidtoframes import iter_frames

with closing(iter_frames("clip.mp4", frame_interval=1)) as frames:
    for index, image in frames:
        if image.mean() > 20:
            print(index)
            break
```

### 读取帧时间

```python
from vidtoframes import iter_frame_samples

for sample in iter_frame_samples("clip.mp4", frame_indices=[0, 10, 20]):
    print(sample.index, sample.time_ms, sample.time_source, sample.image.shape)
```

从 1.2.0 起，`FrameSample` 提供相对源视频第 0 帧的毫秒数。`timestamp` 表示使用解码器报告的时间戳。时间戳停止递增后，`fps` 表示从最后有效时间开始按帧率估算。两者均不可用时，按帧号读取返回 `None` 和 `unavailable`，按时间采样仍会抛出 `OSError`。参数及关闭方式与 `iter_frames` 一致。只需帧号和图像时继续用 `iter_frames`，可省去时间查询。

### 重复抽取稀疏帧时使用校验定位

```python
from vidtoframes import FrameIndex, extract_frames, iter_frames

index = FrameIndex()
targets = [1700, 1701, 1704, 1711]
for number, preview in iter_frames("clip.mp4", frame_indices=targets, frame_index=index, width=320):
    print(number, preview.shape)

extract_frames("clip.mp4", "full", frame_indices=targets, frame_index=index, image_format="png")
```

从 1.2.0 起，可在同一 Python 进程中复用 `FrameIndex`。先完整迭代一次，顺序读取并在内存中记录一组目标帧的摘要，不保留图片或写索引文件。再次读取同一文件的这些帧或其中的稀疏子集时，可以跳过较长的间隔。每次调用期间请保持文件不变。

若平均帧率推算的位置与记录时间明显不符，程序会尝试跳到记录时间稍早处，再逐帧读到目标。程序核对整个源文件的摘要，并在缩放、颜色转换前逐张核对解码时间、形状、数据类型和 BGR 原始像素的 SHA-256。**整批通过后才返回第一帧**。跳转失败或任一项不匹配时，丢弃整批候选，重新打开视频顺序读取。仅凭解码器报告的帧号无法确认画面正确。

此选项只配合显式 `frame_indices` 使用，适合最多 64 张、原图合计不超过 128 MiB、至少有一处可跳过 120 帧的请求。画面变化筛选、显示进度或文件名含 `{time_ms}` 时仍按顺序读取。首次建索引、全文件摘要和失败回退可能使总耗时增加。命令行及未传索引的调用仍按原方式单遍读取。

### 导出图片

```python
from vidtoframes import extract_frames, process_video_directory

count = extract_frames("clip.mp4", "stills", 5, image_format="png", max_frames=20)
samples = extract_frames("clip.mp4", "samples", interval_seconds=0.5)
tiles = extract_frames("clip.mp4", "tiles", width=640, height=640, resize_mode="pad")
failed = process_video_directory("video", "batch", frame_interval=30, recursive=True, progress=True)
```

`extract_frames` 返回成功保存的图片数量。配置错误会抛出 `ValueError`，文件或编解码异常会抛出 `OSError` 或 `cv2.error`。批处理函数支持相同的抽帧选项，会报告各视频的错误并返回失败数量。输入目录不存在或没有匹配视频时会抛出 `FileNotFoundError`。

Python 调用默认关闭进度条。两个函数都可以用 `progress=True` 开启。

### 批量收集结果

`iter_video_results` 接受与 `process_video_directory` 相同的参数，不打印批处理消息。第一次迭代时会固定整批视频的目标列表。每次迭代处理一个视频并返回只读的 `VideoResult`，包含输入路径、目标目录、保存数量和错误信息。单个文件失败后可继续处理，提前退出即可跳过剩余视频。

```python
from vidtoframes import iter_video_results

for result in iter_video_results("video", "stills", recursive=True):
    print(result.video, result.destination, result.saved, result.error)
```

测试、性能复测和问题反馈方式见[贡献指南](CONTRIBUTING.md)。
