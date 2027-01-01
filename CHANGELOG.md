# Changelog

## Unreleased

- Import the library as `vidtoframes` or run `python -m vidtoframes`. Existing `video_to_frames` imports and the standalone CLI remain supported.
- Stream source indices and NumPy BGR images with `iter_frames`, using the same sampling and resizing as image export without encoding or writing files.
- Build and test a wheel from the source distribution. Include both Python packages alongside the four executables in future GitHub releases.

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
