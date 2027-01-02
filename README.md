# VidToFrames

[简体中文](https://github.com/ame1973/VidToFrames/blob/master/README_CN.md) · [Contributing](https://github.com/ame1973/VidToFrames/blob/master/CONTRIBUTING.md) · [Changelog](https://github.com/ame1973/VidToFrames/blob/master/CHANGELOG.md) · [MIT license](https://github.com/ame1973/VidToFrames/blob/master/LICENSE)

Extract numbered JPEG or PNG images from one video or a directory of videos. You can also [read sampled frames directly in Python](#python-api). VidToFrames (formerly VideoFramer) runs locally with OpenCV.

## Install from PyPI

Install [VidToFrames](https://pypi.org/project/vidtoframes/) in a Python 3.10+ virtual environment to use both the CLI and the Python API.

```sh
python -m pip install --upgrade vidtoframes
python -m vidtoframes --version
```

For example, start at frame 30 and save one image every 15 frames.

```sh
vidtoframes clip.mp4 --start-frame 30 --interval 15 --max-frames 3
```

For a clip with at least 61 frames, this saves source frames **30, 45 and 60** as `frames/clip/frame_0000.jpg`, `frame_0001.jpg` and `frame_0002.jpg`. Both source indices and output numbering start at zero.

## Download the CLI

Download **one file** from **Assets** on the [latest release](https://github.com/ame1973/VidToFrames/releases/latest). Since v0.1.1, each executable includes Python and OpenCV. You can move it anywhere without an `_internal` directory.

| Platform | Filename ending |
| --- | --- |
| Windows x64 | `-windows-x64.exe` |
| macOS on Apple Silicon | `-macos-arm64` |
| macOS on Intel | `-macos-x64` |
| Linux x64 (built on Ubuntu 24.04) | `-linux-x64` |

To verify the download, compare its SHA-256 with the matching line in `SHA256SUMS.txt`. Use `Get-FileHash <file>` in PowerShell, `shasum -a 256 <file>` on macOS or `sha256sum <file>` on Linux. Replace `<file>` with the downloaded filename.

Rename the download to `vidtoframes.exe` on Windows or `vidtoframes` on macOS and Linux. Open a terminal in that folder.

**Windows PowerShell**

```powershell
.\vidtoframes.exe --version
.\vidtoframes.exe "C:\Videos\clip.mp4" --interval-seconds 0.5
```

**macOS and Linux**

```sh
chmod +x ./vidtoframes
./vidtoframes --version
./vidtoframes "/path/to/clip.mp4" --interval-seconds 0.5
```

Use your video's path. In the examples below, replace `vidtoframes` with `.\vidtoframes.exe` or `./vidtoframes` unless the command is on your PATH.

The executable unpacks its runtime in a temporary directory on each launch. Allow space there and expect a short startup delay. Windows and macOS may display a warning because the builds lack publisher signing and macOS notarization.

## Install from source

Use Python 3.10 or newer. From the repository root, create a virtual environment.

```sh
python -m venv .venv
```

Activate it with `./.venv/Scripts/Activate.ps1` in Windows PowerShell or `source .venv/bin/activate` in Bash or Zsh. Then install the local project and its dependencies.

```sh
python -m pip install .
vidtoframes --help
```

The existing `python -m pip install -r requirements.txt` command also installs the local project. Use a fresh environment if you already have another OpenCV package installed.

## Common tasks

| Task | Command |
| --- | --- |
| Save every tenth frame of each video directly inside `video/` | `vidtoframes` |
| Export every frame as PNG | `vidtoframes clip.mp4 -i 1 -f png -o stills` |
| Save one image every 500 ms | `vidtoframes clip.mp4 --interval-seconds 0.5 -o samples` |
| Export 640 × 640 images without distortion | `vidtoframes clip.mp4 --width 640 --height 640 --resize-mode pad -o squares` |
| Make up to 12 previews per video, including subdirectories | `vidtoframes "my videos" -r -i 60 --max-frames 12 -o previews` |
| Reduce JPEG size and use a single writer | `vidtoframes clip.mp4 --jpeg-quality 80 -j 1 -o compact` |

You can also run `python video_to_frames.py` from the repository root with the same arguments. Relative paths use the current working directory.

## Options

| Argument | Default | Behavior |
| --- | --- | --- |
| `--version` | | Print the VidToFrames version and exit |
| `input` | `video` | A local file or directory |
| `-o`, `--output` | `frames` | Parent directory for the results |
| `-i`, `--interval` | `10` | Distance in source frames between images. Use `1` for every frame |
| `--interval-seconds` | Off | Positive time interval in seconds. Mutually exclusive with `-i` |
| `--start-frame` | `0` | First source index to include |
| `--info` | Off | Print JSON metadata for one file and exit |
| `--start-seconds`, `--end-seconds` | Unset | Inclusive start, exclusive end in seconds |
| `--frame-indices`, `--timestamps` | Unset | One increasing list of indices or times in seconds |
| `--filename-template` | `frame_{index:04d}` | Filename without extension |
| `--min-change`, `--scene-threshold` | Off | Choose one threshold in (0, 1] |
| `--max-frames` | Unlimited | Positive limit on images saved per video |
| `-f`, `--format` | `jpg` | `jpg` or `png` |
| `--jpeg-quality` | `95` | JPEG quality from 0 to 100. Ignored for PNG |
| `--width`, `--height` | Original size | Positive output dimensions in pixels |
| `--resize-mode` | `fit` | `fit`, `pad` or `stretch` |
| `-j`, `--workers` | `4` | Image encoding and writing threads. Use `1` for serial processing |
| `-r`, `--recursive` | Off | Scan subdirectories and preserve their relative paths |
| `--progress`, `--no-progress` | Auto | Force or suppress progress on standard error |
| `--overwrite` | Off | Replace matching image files in existing output directories |

### Sampling by time

Use `-i 30` for every 30th frame or `--interval-seconds 1` for one image per second. With time sampling, the frame at `--start-frame` sets time zero. For each target time, the first frame at or after it is saved. A gap spanning several targets yields only one image. A source frame is never repeated.

The sampler follows video timestamps, including variable frame rates. If timestamps are missing or stop advancing, it estimates the remaining times from the reported FPS. If both are unavailable, use frame-based sampling.

### Select a range or individual frames

```sh
vidtoframes clip.mp4 --start-seconds 2.5 --end-seconds 5 --interval-seconds 0.5
vidtoframes clip.mp4 --frame-indices 0 15 60 -o selected
vidtoframes clip.mp4 --timestamps 0.25 1 3.5 -o timed
```

Use the same keywords in Python, e.g. `iter_frames("clip.mp4", timestamps=[0.25, 1, 3.5])`. A time range includes `start_seconds` and excludes `end_seconds`, measured from the first video frame. Time intervals start at the requested time. Frame intervals start at the first eligible frame and default to 10. Use `-i 1` for every frame in the range. Choose one start unit.

For large selections in Python, use `frame_indices=range(0, 1000000, 30)` to validate only the endpoints and avoid building a list.

Explicit `frame_indices` or `timestamps` must be strictly increasing and non-negative. Use one list without intervals or ranges. Put the input before the list. Times landing on one frame yield it once. Reading stops at the last target or `max_frames`. Unreachable targets or an empty range raise `OSError`. Frames already yielded remain available. Sampling errors discard the staged images before any existing outputs are replaced.

### Inspect a video

Run `vidtoframes clip.mp4 --info` for one JSON object or call `from vidtoframes import video_info` and `video_info("clip.mp4")` for a frozen `VideoInfo`. The fields are `width`, `height`, `fps`, `frame_count` and `duration_seconds` (frame count divided by FPS). Missing values are `null` in JSON or `None` in Python. This reads metadata without scanning frames or exporting images. Duration can be inaccurate for variable frame rates. Metadata mode ignores export settings. On a read error it exits with status 1 and writes the error to stderr, leaving stdout empty.

### Filter repeated frames or find cuts

Use `vidtoframes clip.mp4 -i 1 --min-change 0.03` to compare each candidate with the **last saved frame**. For abrupt changes try `vidtoframes clip.mp4 --scene-threshold 0.2`, which compares with the **previous candidate** and defaults to scanning every frame. Specifying an interval reduces work but can miss brief changes. Python accepts `min_change` or `scene_threshold`.

Both modes keep the first candidate. Choose one threshold in (0, 1]. The score is the mean absolute channel difference of 32 × 32 color previews divided by 255. A score at least as high as the threshold passes. Motion or flashes can also trigger cuts. Filtering follows sampling, before resizing and the output limit. Both modes are off by default.

### Resizing

Use `--width 640` or `--height 360` to scale proportionally, including upscaling. With both dimensions, choose a mode. The table shows a 1920 × 1080 source and a 640 × 640 target.

| Mode | Output | Behavior |
| --- | --- | --- |
| `fit` | 640 × 360 | Keep the entire image within the bounds |
| `pad` | 640 × 640 | Center the 640 × 360 image on black |
| `stretch` | 640 × 640 | Fill the target, changing the aspect ratio |

Each requested or calculated dimension must be between 1 and 2,147,483,647 pixels. Available memory can impose much smaller limits. Both `pad` and `stretch` require width and height. Resizing applies to JPEG and PNG before encoding. Omit both dimensions for the original resolution.

### Progress and remaining time

The CLI shows a progress bar when standard error is a terminal. Use `--no-progress` to hide it or `--progress` to get periodic lines in redirected logs. Batch messages identify the current video, for example `Processing [2/5]`. Each video has its own estimate.

```text
[############--------]  64% 386/600 frames ETA 00:00:02 192.8 fps
```

The bar tracks **source frames read**, including skipped frames. The summary counts saved images. The estimate accounts for `--max-frames` and uses the reported FPS for timed sampling. It can vary with encoding speed and video metadata. For explicit times, time ranges, change filters or unknown or underestimated lengths, only the frame count and speed are shown during processing. Completion is reported after all writes succeed.

### Name exported images

`vidtoframes clip.mp4 --frame-indices 15 30 --filename-template "{video}_{frame:06d}_{time_ms}"` writes names like `clip_000015_600.jpg` at 25 FPS. In Python pass `filename_template` to `extract_frames` or `process_video_directory`.

Include `{frame}` (source index) or `{index}` (output number), both zero-based. Optional fields are `{video}` (stem) and `{time_ms}` (rounded milliseconds since the first video frame, requires timestamps or FPS). Numeric fields accept zero padding up to 12 digits. Omit the extension and directory. The default is `frame_{index:04d}`.

## Files and reruns

Directory scans match `.mp4`, `.avi`, `.mov`, `.mkv`, `.webm` and `.m4v` case-insensitively. You can pass other files directly. Decoding depends on the codecs available to OpenCV.

With `vidtoframes video -r`, `video/day1/clip.mp4` becomes `frames/day1/clip/frame_0000.jpg` and so on.

- **Existing results are protected.** If the per-video directory already exists, use a new output root or explicitly pass `--overwrite`. Replacing matching images leaves other files, including extra frames from longer runs, in place. Use a fresh directory for a clean dataset.
- Two inputs such as `clip.mov` and `clip.mp4` in the same folder map to the same target. Both are reported as failures, even with `--overwrite`. Rename one or run them separately with different output roots.
- Each video is encoded into a temporary directory under the output parent. Allow enough free space for a complete set of images. Overwriting checks the targets and backs up matching files before replacing them individually. On failure it attempts to restore originals and remove new files. If recovery fails, the error lists the backup directory and affected paths. Forced termination or power loss can interrupt recovery. Avoid concurrent writes to the same directory.

## Performance and troubleshooting

By default the reader advances sequentially and retrieves only selected frames. A bounded queue lets image writers work alongside the reader. Each completed write frees a slot, while filenames retain sampling order. With change filtering, multiple writers and at least 230,400 pixels per frame, a background thread can prepare one preview while the reader advances. Comparisons stay in source order. The Python iterator, single-writer exports and exports with a frame limit keep synchronous previews to avoid reading ahead. Some codecs still need to decode intermediate frames. Large start indices can take time. For sparse requests, pass all increasing targets in one call so the video is scanned only once. Direct seeks can select the wrong frame on variable-rate inputs.

- For fixed dimensions, the writer queue targets at most 128 MiB of raw input images and allows at least one frame. Decoding, previews, resizing and encoding require additional memory. For limited RAM, try `-j 1` or `-j 2`. More writers may help when image encoding dominates.
- If no frames are saved, check the input path, video codec, output permissions and starting index. OpenCV can signal an early end of a damaged stream the same way as normal end of file. The CLI warns on stderr if input ends more than two frames and more than 5% short of the reported total. It keeps decoded images and the success status because metadata can be inaccurate. This cannot detect every damaged stream. Explicit unreachable targets still fail.
- The command continues after individual video errors and reports a summary. Exit status `0` means success, `1` means missing input, no matching files or at least one failed video, and `2` means invalid arguments.

## Python API

To use VidToFrames in another project, add `"vidtoframes>=1.0,<2"` to `[project].dependencies` in `pyproject.toml`. To pin a specific published version, for example 1.0.0, use `python -m pip install vidtoframes==1.0.0`. You can also download the wheel from [GitHub Releases](https://github.com/ame1973/VidToFrames/releases) and run `python -m pip install ./vidtoframes-1.0.0-py3-none-any.whl` in the download folder.

### 1.x compatibility

Import the functions below and `VideoInfo`, `VideoResult`, `VIDEO_EXTENSIONS` and `__version__` from the top-level package. The 1.x series preserves documented positional arguments, defaults, return values and CLI exit codes. New options are keyword-only. Use return values or JSON for automation. Progress and error text may change.

| Function | Result |
| --- | --- |
| `iter_frame_samples` | Source indices, times, time sources and images |
| `iter_frames` | Stream of source indices and images |
| `extract_frames` | Number of saved images for one video |
| `process_video_directory` | Number of failed videos |
| `iter_video_results` | One `VideoResult` per video |
| `video_info` | A `VideoInfo` record |

Existing `video_to_frames` imports still work. Run the CLI with `python -m vidtoframes` or `vidtoframes`.

### Process frames in memory

```python
from vidtoframes import iter_frames

for index, image in iter_frames("clip.mp4", interval_seconds=0.5, width=640):
    print(index, image.shape, image.mean())
```

Each item contains the zero-based **source frame index** and a NumPy `uint8` image in OpenCV BGR order (height, width, channels). The generator reads on demand without encoding or saving images. For example, `start_frame=3, frame_interval=4, max_frames=3` selects indices 3, 7 and 11 if available. Sampling and resizing follow the CLI rules.

For libraries that expect RGB, use `iter_frames("clip.mp4", color_order="rgb")`. Conversion runs only on selected frames after resizing. The default is `"bgr"`.

Validation and opening happen on the first iteration. Exhaustion and read errors release the video. If you may stop early, use `contextlib.closing`.

```python
from contextlib import closing
from vidtoframes import iter_frames

with closing(iter_frames("clip.mp4", frame_interval=1)) as frames:
    for index, image in frames:
        if image.mean() > 20:
            print(index)
            break
```

### Read frame times

```python
from vidtoframes import iter_frame_samples

for sample in iter_frame_samples("clip.mp4", frame_indices=[0, 10, 20]):
    print(sample.index, sample.time_ms, sample.time_source, sample.image.shape)
```

Added in 1.2.0. Each `FrameSample` reports milliseconds since source frame zero. `timestamp` uses the decoder clock. If it stops advancing, `fps` marks estimates from the last valid time. Without either source, frame-based requests return `None` and `unavailable`. Time-based requests still raise `OSError` if no clock is available. Options and generator lifetime match `iter_frames`. Use that simpler iterator to skip clock queries when selecting by frame number.

### Repeat sparse reads with verified seeks

```python
from vidtoframes import FrameIndex, extract_frames, iter_frames

index = FrameIndex()
targets = [1700, 1701, 1704, 1711]
for number, preview in iter_frames("clip.mp4", frame_indices=targets, frame_index=index, width=320):
    print(number, preview.shape)

extract_frames("clip.mp4", "full", frame_indices=targets, frame_index=index, image_format="png")
```

In 1.2.0, pass the same in-memory `FrameIndex` to reuse a completed sequential read for an unchanged local file. It retains one selection of fingerprints, with no saved images or index file. Exhaust the first iterator. Repeating those indices or a sparse subset can skip long gaps. Keep the file unchanged during each call.

If the average frame rate predicts the wrong position, the reader can seek just before the recorded time and advance to the target. The reader hashes the entire file and checks each target's reported time, shape, data type and SHA-256 of decoded BGR pixels **before** resizing or converting colors. It buffers the entire candidate batch before returning the first frame. If a jump fails or any check disagrees, it discards the batch and reopens the video for sequential reading. Frame numbers reported by a backend alone cannot confirm a match.

Use this option with explicit `frame_indices` only. It targets up to 64 images totaling at most 128 MiB of raw pixels with at least one gap of 120 skipped frames. Change filters, progress reporting and `{time_ms}` filenames use sequential reads. The first pass, full-file hashing and fallbacks can cost more than a plain scan. The CLI and calls without an index keep their single-pass behavior.

### Export images

```python
from vidtoframes import extract_frames, process_video_directory

count = extract_frames("clip.mp4", "stills", 5, image_format="png", max_frames=20)
samples = extract_frames("clip.mp4", "samples", interval_seconds=0.5)
tiles = extract_frames("clip.mp4", "tiles", width=640, height=640, resize_mode="pad")
failed = process_video_directory("video", "batch", frame_interval=30, recursive=True, progress=True)
```

`extract_frames` returns the saved image count. Invalid settings raise `ValueError`. File and codec failures raise `OSError` or `cv2.error`. The batch function accepts the same extraction options, reports individual failures and returns their count. Missing or empty input directories raise `FileNotFoundError`.

Progress is off by default in Python. Pass `progress=True` to either function to enable it.

### Collect batch results

`iter_video_results` takes the same arguments as `process_video_directory` without printing batch messages. The first iteration snapshots the target list for the entire batch. Each iteration exports one video and returns a frozen `VideoResult` with the input path, destination, saved count and an optional error message. Continue after a file error or stop iterating to skip the remaining videos.

```python
from vidtoframes import iter_video_results

for result in iter_video_results("video", "stills", recursive=True):
    print(result.video, result.destination, result.saved, result.error)
```

See [CONTRIBUTING.md](https://github.com/ame1973/VidToFrames/blob/master/CONTRIBUTING.md) for tests, benchmarking and bug reports.
