# Changelog

## Unreleased

## 1.2.0

- Add `iter_frame_samples` and `FrameSample` for source indices, relative milliseconds, time sources and images.
- Reuse an optional Python `FrameIndex` for repeated sparse reads and exports. Verify the file and all decoded frames against a sequential pass before returning any seek results. Default and CLI reads stay sequential.
- Use recorded times to guide variable-rate seeks. Add real cut and variable-rate regressions and distinguish first reads, verified repeats and packet experiments in the benchmark.

- 新增 `iter_frame_samples` 与 `FrameSample`，返回源帧号、相对毫秒、时间来源和图像。
- 在 Python 中复用可选的 `FrameIndex`，加速重复读取或导出稀疏帧。与首次顺序读取的参考核对源文件及整批帧后才返回定位结果。默认读取及命令行保持顺序解码。
- 利用记录时间辅助变帧率定位。新增真实剪切与变帧率回归，基准分别测量首次读取、重复定位和压缩包索引实验。

## 1.1.1

- Warn after a substantial short read while keeping successfully exported images. Unreachable explicit targets still fail.
- Reject oversized resize dimensions before passing them to OpenCV.
- Require the real variable-rate MP4 regression in the Linux Python 3.10 test job.

- 解码明显提前结束时提示实际读取量，保留成功导出的图片。明确指定的目标不可达时仍会报错。
- 缩放前校验输入和推算尺寸，避免超出 OpenCV 的整数范围。
- Linux Python 3.10 测试任务强制运行真实变帧率 MP4 回归。

## 1.1.0

- Reuse validated batch settings and collect completed writes without waiting for earlier images. Limit queued raw inputs by frame size.
- Overlap preview generation and decoding on larger filtered exports. Keep comparisons ordered and preserve lazy reads and exact frame limits.
- Retry short-lived Windows directory locks when publishing a new output directory.
- Add a pixel-checked sparse seek benchmark. Production sampling remains sequential for accuracy on variable-rate input.

- 批处理复用已校验的配置，按任务完成顺序释放写入位置，并根据画面大小限制写入队列。
- 较大画面的筛选导出可并行生成预览图和解码，仍按源帧顺序比较。迭代器保持按需读取，达到数量限制时及时停止。
- 在 Windows 上创建最终输出目录时遇到临时锁定会短暂重试。
- 新增逐帧核对像素的稀疏定位基准。为保持变帧率视频的采样准确性，正式抽帧仍使用顺序读取。

## 1.0.1

- Preflight overwrite targets and attempt rollback after failed replacements. Keep recoverable backups if restoration fails.
- Report OpenCV metadata errors on stderr with exit code 1.
- Validate Python range targets in constant time. Add variable-rate MP4 coverage and compare read-only, PNG and filtered workloads.

- 覆盖前检查目标文件，替换失败时尝试回滚。若恢复失败，保留备份并提示路径。
- 读取视频信息遇到 OpenCV 异常时，向标准错误流报告并返回退出码 1。
- Python 的 range 目标只需校验首尾。新增变帧率 MP4 回归测试和只读、PNG、画面筛选性能测试。

## 1.0.0 - 2027-01-01

### Install or upgrade / 安装或升级

Install from [PyPI](https://pypi.org/project/vidtoframes/1.0.0/) with Python 3.10+ or download one executable from **Assets** for Windows x64, macOS ARM64, macOS Intel or Linux x64. On macOS and Linux, give the downloaded file execute permission with `chmod +x`. Check the download against `SHA256SUMS.txt`.

使用 Python 3.10 及以上版本可从 PyPI 安装。也可在 **Assets** 中下载 Windows x64、macOS Apple 芯片、macOS Intel 或 Linux x64 对应的单文件程序。macOS 和 Linux 需用 `chmod +x` 添加执行权限。可通过 `SHA256SUMS.txt` 核对文件。

```sh
python -m pip install --upgrade vidtoframes==1.0.0
python -m vidtoframes --version
vidtoframes clip.mp4 --timestamps 0 0.5 1 --filename-template "{video}_{frame:06d}"
```

[English guide](https://github.com/ame1973/VidToFrames/blob/v1.0.0/README.md) · [中文指南](https://github.com/ame1973/VidToFrames/blob/v1.0.0/README_CN.md)

### Sampling and Python API / 抽帧与 Python 接口

- Select a half-open time range, exact frame indices or timestamps from Python and the CLI. Stop reading at the last requested target.
- Inspect video dimensions, frame rate, frame count and estimated duration with `video_info` or `--info`.
- Customize image filenames with source indices, output numbers, video names and timestamps.
- Optionally filter near duplicates or sample abrupt visual changes with small color previews.
- Request RGB arrays from `iter_frames` while keeping BGR as the default.
- Collect per-video export results with `iter_video_results`.
- Keep positional arguments, default filenames, BGR arrays, legacy imports and exit codes compatible with v0.2.0.
- Calculate fallback timestamps from a fixed origin to avoid cumulative drift.

支持按时间范围、指定帧号和时间点抽帧，查看视频信息，自定义输出文件名，过滤相似画面和采样画面突变。Python 可按需获取 RGB 图像和逐视频的批处理结果。保留 v0.2.0 的位置参数、默认命名、BGR 图像、旧版导入和退出码。帧率回退时按固定起点计算时间，避免累积偏差。

## 0.2.0 - 2027-01-01

### Python library / Python 依赖包

Use VidToFrames in a Python 3.10+ project. Download the wheel from **Assets** and install it with the command below. The four standalone CLI downloads still work without Python.

现在可以在 Python 3.10 及以上的项目中直接调用 VidToFrames。从 **Assets** 下载 wheel 后运行以下命令。四个单文件命令行版本仍然无需安装 Python。

```sh
python -m pip install ./vidtoframes-0.2.0-py3-none-any.whl
python -m vidtoframes --version
```

```python
from vidtoframes import iter_frames

for index, image in iter_frames("clip.mp4", interval_seconds=0.5, width=640):
    print(index, image.shape)
```

- Read sampled BGR images and source indices without saving intermediate files. Sampling and resizing match image export.
- Keep using `extract_frames`, `process_video_directory` and existing `video_to_frames` imports.
- Verify the wheel built from the source archive and include both with the standalone downloads and SHA-256 checksums.

直接读取源帧号和 NumPy BGR 图像，采样和缩放规则与导出图片一致，无需写入中间文件。保留旧版导入方式和批处理接口。发布文件包含经过安装测试的 wheel、源码包、四个平台构建和 SHA-256 校验清单。

[English guide](https://github.com/ame1973/VidToFrames/blob/v0.2.0/README.md) · [中文指南](https://github.com/ame1973/VidToFrames/blob/v0.2.0/README_CN.md)

## 0.1.1 - 2027-01-01

### Single-file downloads / 单文件下载

Download **one executable** from **Assets**. Python and OpenCV are built in. You can move the file on its own. The old v0.1.0 downloads still need their original `_internal` folder.

在 **Assets** 中下载对应平台的**单个可执行文件**即可。新版内置 Python 和 OpenCV，可独立移动，无需手动解压。若继续使用 v0.1.0，请保留旧版的 `_internal` 目录。

| Platform / 平台 | File / 下载文件 |
| --- | --- |
| Windows x64 | `vidtoframes-v0.1.1-windows-x64.exe` |
| macOS Apple Silicon | `vidtoframes-v0.1.1-macos-arm64` |
| macOS Intel | `vidtoframes-v0.1.1-macos-x64` |
| Linux x64 (Ubuntu 24.04) | `vidtoframes-v0.1.1-linux-x64` |

Open a terminal in the download folder. To follow the examples, rename the file to `vidtoframes.exe` on Windows or `vidtoframes` on macOS and Linux.

在下载目录打开终端。使用下列示例前，请将文件重命名为 `vidtoframes.exe`（Windows）或 `vidtoframes`（macOS 和 Linux）。

**Windows PowerShell**

```powershell
.\vidtoframes.exe --version
.\vidtoframes.exe "C:\Videos\clip.mp4" --interval-seconds 0.5
```

**macOS / Linux**

```sh
chmod +x ./vidtoframes
./vidtoframes --version
./vidtoframes "/path/to/clip.mp4" --interval-seconds 0.5
```

The CLI unpacks its runtime in temporary storage at startup. Windows and macOS may warn about missing publisher signatures or notarization. See the [English guide](https://github.com/ame1973/VidToFrames/blob/v0.1.1/README.md) for SHA-256 verification.

启动时程序会自动将运行依赖解包到系统临时目录。Windows 版未做发布者签名，macOS 版未做开发者签名和公证，系统可能会提示安全警告。SHA-256 校验方法见[中文指南](https://github.com/ame1973/VidToFrames/blob/v0.1.1/README_CN.md)。

## 0.1.0 - 2027-01-01

VidToFrames turns local videos into numbered JPEG or PNG files. Sample by frame or time, resize the images and process entire folders in one command.

VidToFrames 首个正式版支持按帧或按时间间隔抽帧、批量处理目录、缩放图片，以及显示进度和预计剩余时间。

### Downloads / 下载与使用

Choose the archive for your computer under **Assets**. Extract the full folder and open a terminal there. Keep `_internal` beside the executable. Python and OpenCV are included.

在 **Assets** 中下载对应的压缩包，完整解压后在该目录打开终端。请保留程序旁的 `_internal` 目录。无需另装 Python 或 OpenCV。

| Platform / 平台 | Archive / 压缩包 | Example / 示例 |
| --- | --- | --- |
| Windows x64 | `windows-x64.zip` | `.\vidtoframes.exe "C:\Videos\clip.mp4" --interval-seconds 0.5` |
| macOS Apple Silicon | `macos-arm64.tar.gz` | `./vidtoframes ~/Movies/clip.mp4 --interval-seconds 0.5` |
| macOS Intel | `macos-x64.tar.gz` | `./vidtoframes ~/Movies/clip.mp4 --interval-seconds 0.5` |
| Linux x64 (Ubuntu 24.04) | `linux-x64.tar.gz` | `./vidtoframes ~/Videos/clip.mp4 --interval-seconds 0.5` |

Compare your download with `SHA256SUMS.txt`. Windows and macOS builds have no publisher signature or notarization. See the [English guide](https://github.com/ame1973/VidToFrames/blob/v0.1.0/README.md) for details.

可用 `SHA256SUMS.txt` 校验下载文件。Windows 版未做发布者签名，macOS 版未做开发者签名和公证。详见[中文指南](https://github.com/ame1973/VidToFrames/blob/v0.1.0/README_CN.md)。

### Added

- Standalone command-line downloads and a `--version` option.
- Time-based sampling with `--interval-seconds`, including fractional intervals and an FPS fallback.
- Image resizing by width or height, with fit, centered padding and stretch modes.
- Per-video progress, processing speed and remaining time with controls for terminals and logs.
- Installable `vidtoframes` command with single-file input, recursive directory scans, start index, interval and per-video limits.
- PNG output, JPEG quality control and configurable image writer threads.
- WebM and M4V directory discovery, batch summaries and exit codes.
- Automated extraction tests and a Windows, Linux and macOS CI workflow.

### Changed

- The project now uses the repository name VidToFrames. The `video_to_frames.py` script and the original positional Python arguments remain available.
- Extraction retrieves only sampled frames and uses a bounded queue for parallel image encoding and writing.
- Installation uses Python 3.10+ and resolves compatible OpenCV 4.x dependencies through `pyproject.toml`.

### Migration notes

- Existing per-video output directories are protected by default. Use a new output root or `--overwrite` to replace matching files. Old unmatched images remain.
- Unreadable videos, failed writes and conflicting output names are reported as failures. Batch processing continues with other videos. Check the exit code in scripts.
- `extract_frames` raises an exception on failure. `process_video_directory` returns the number of failed videos.
