"""Extract numbered images from local videos using OpenCV."""

import argparse
import math
import sys
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import cv2

__version__ = "0.1.0"

VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".m4v"}


@dataclass(frozen=True)
class _Resize:
    width: int | None
    height: int | None
    mode: str

    def __post_init__(self):
        for size in (self.width, self.height):
            if size is not None and (not isinstance(size, int) or size < 1):
                raise ValueError("width and height must be positive integers")
        if self.mode not in {"fit", "pad", "stretch"}:
            raise ValueError("resize-mode must be fit, pad or stretch")
        if self.mode != "fit" and (self.width is None or self.height is None):
            raise ValueError(f"{self.mode} requires both width and height")

    def apply(self, frame):
        if self.width is None and self.height is None:
            return frame
        h, w = frame.shape[:2]
        if self.mode == "stretch":
            width, height = self.width, self.height
        else:
            scale = min(
                self.width / w if self.width else math.inf,
                self.height / h if self.height else math.inf,
            )
            width, height = max(1, round(w * scale)), max(1, round(h * scale))

        if (width, height) != (w, h):
            method = cv2.INTER_AREA if width <= w and height <= h else cv2.INTER_LINEAR
            frame = cv2.resize(frame, (width, height), interpolation=method)
        if self.mode == "pad":
            dx, dy = self.width - width, self.height - height
            if dx or dy:
                frame = cv2.copyMakeBorder(
                    frame,
                    dy // 2,
                    dy - dy // 2,
                    dx // 2,
                    dx - dx // 2,
                    cv2.BORDER_CONSTANT,
                    value=0,
                )
        return frame


def _write_image(path, frame, params, resize):
    # Python handles Unicode filenames even on Windows builds of OpenCV.
    ok, encoded = cv2.imencode(path.suffix, resize.apply(frame), params)
    if not ok:
        raise OSError(f"Could not encode {path.name}")
    with path.open("xb") as stream:
        stream.write(encoded)


class _TimeSampler:
    """Select the first available frame at each deadline relative to the start."""

    def __init__(self, seconds):
        self.period_ms = max(seconds * 1000.0, 1e-6)
        self.origin = None
        self.last = None
        self.fallback_step = None
        self.next_ms = 0.0

    def due(self, cap):
        if self.fallback_step is None:
            timestamp = cap.get(cv2.CAP_PROP_POS_MSEC)
            if (
                not math.isfinite(timestamp)
                or timestamp < 0
                or (self.last is not None and timestamp <= self.last)
            ):
                fps = cap.get(cv2.CAP_PROP_FPS)
                if not math.isfinite(fps) or fps <= 0:
                    raise OSError("Time sampling needs advancing timestamps or a valid FPS")
                self.fallback_step = 1000 / fps
        if self.fallback_step is not None:
            timestamp = 0.0 if self.last is None else self.last + self.fallback_step
        if self.origin is None:
            self.origin = timestamp
        self.last = timestamp

        # Allow for floating-point noise and skip deadlines lost in timestamp gaps.
        elapsed = timestamp - self.origin + 1e-6
        if elapsed < self.next_ms:
            return False
        self.next_ms = (math.floor(elapsed / self.period_ms) + 1) * self.period_ms
        return True


def _estimated_frames(cap, start_frame, interval, interval_seconds, max_frames):
    """Estimate the source reads required, including the skipped prefix."""
    length = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    if not math.isfinite(length) or length < 1:
        return None
    if max_frames is None:
        return int(length)
    if interval_seconds is not None:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(fps) or fps <= 0:
            return None
        interval = max(1, interval_seconds * fps)
    span = (max_frames - 1) * interval
    return min(int(length), start_frame + 1 + math.ceil(span)) if math.isfinite(span) else None


class _Progress:
    """Render source progress from the reader thread, leaving stdout untouched."""

    def __init__(self, total):
        self.total = total
        self.current = 0
        self.stream = sys.stderr
        self.interactive = self.stream.isatty()
        self.started = self.last_update = perf_counter()
        self.line_width = 0
        self._render(0)

    def update(self, current):
        self.current = current
        now = perf_counter()
        if now - self.last_update >= (0.2 if self.interactive else 1.0):
            self.last_update = now
            self._render(now - self.started)

    def finish(self, success):
        if success:
            self._render(perf_counter() - self.started, done=True)
        if self.interactive:
            print(file=self.stream, flush=True)

    def _render(self, elapsed, done=False):
        rate = self.current / elapsed if elapsed else 0
        total = self.current if done else self.total
        if total and self.current <= total:
            percent = 100 if done else min(99, 100 * self.current // total)
            bar = "#" * (percent // 5)
            line = f"[{bar:-<20}] {percent:3}% {self.current}/{total} frames"
            if done:
                line += " ETA 00:00:00"
            elif rate and self.current < total:
                seconds = math.ceil((total - self.current) / rate)
                hours, seconds = divmod(seconds, 3600)
                minutes, seconds = divmod(seconds, 60)
                line += f" ETA {hours:02}:{minutes:02}:{seconds:02}"
        else:
            line = f"{self.current} frames"
        line += f" {rate:.1f} fps"
        if self.interactive:
            self.line_width = max(self.line_width, len(line))
            print("\r" + line.ljust(self.line_width), end="", file=self.stream, flush=True)
        else:
            print(line, file=self.stream, flush=True)


def _sample_frames(cap, start_frame, interval, interval_seconds, bar):
    timer = _TimeSampler(interval_seconds) if interval_seconds is not None else None
    index = 0
    while cap.grab():
        if bar is not None:
            bar.update(index + 1)
        if index >= start_frame and (
            timer.due(cap) if timer else (index - start_frame) % interval == 0
        ):
            ok, frame = cap.retrieve()
            if not ok or frame is None:
                raise OSError(f"Could not decode frame {index}")
            yield frame
        index += 1


def _save_frames(frames, staging, image_format, jpeg_quality, workers, resize):
    params = [cv2.IMWRITE_JPEG_QUALITY, jpeg_quality] if image_format == "jpg" else []
    count = 0
    pending = deque()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for frame in frames:
            path = staging / f"frame_{count:04d}.{image_format}"
            if workers == 1:
                _write_image(path, frame, params, resize)
            else:
                pending.append(pool.submit(_write_image, path, frame, params, resize))
                # Bound memory even if the disk is slower than the decoder.
                if len(pending) >= workers + 1:
                    pending.popleft().result()
            count += 1
        for task in pending:
            task.result()
    return count


def _validate_options(
    frame_interval, start_frame, max_frames, image_format, jpeg_quality, workers, interval_seconds
):
    if interval_seconds is not None:
        if frame_interval is not None:
            raise ValueError("interval and interval-seconds are mutually exclusive")
        if (
            not isinstance(interval_seconds, (float, int))
            or not math.isfinite(interval_seconds)
            or interval_seconds <= 0
        ):
            raise ValueError("interval-seconds must be a finite positive number")
    for name, value in (
        ("interval", 10 if frame_interval is None else frame_interval),
        ("workers", workers),
        ("max-frames", max_frames if max_frames is not None else 1),
    ):
        if not isinstance(value, int) or value < 1:
            raise ValueError(f"{name} must be a positive integer")
    if not isinstance(start_frame, int) or start_frame < 0:
        raise ValueError("start-frame must be a non-negative integer")
    if image_format not in {"jpg", "png"}:
        raise ValueError("format must be jpg or png")
    if not isinstance(jpeg_quality, int) or not 0 <= jpeg_quality <= 100:
        raise ValueError("JPEG quality must be an integer from 0 to 100")


def extract_frames(
    video_path: str | Path,
    output_dir: str | Path,
    frame_interval: int | None = None,
    *,
    interval_seconds: float | None = None,
    start_frame: int = 0,
    max_frames: int | None = None,
    image_format: str = "jpg",
    jpeg_quality: int = 95,
    width: int | None = None,
    height: int | None = None,
    resize_mode: str = "fit",
    workers: int = 4,
    overwrite: bool = False,
    progress: bool = False,
) -> int:
    """Save sampled frames under output_dir/<stem> and return the image count.

    Default to every tenth frame. Alternatively, interval_seconds uses
    timestamps relative to start_frame. Optional width and height fit the
    image proportionally unless resize_mode is pad or stretch. Raise ValueError for
    invalid options and OSError or cv2.error for input/output failures.
    """
    _validate_options(
        frame_interval,
        start_frame,
        max_frames,
        image_format,
        jpeg_quality,
        workers,
        interval_seconds,
    )
    resize = _Resize(width, height, resize_mode)
    video = Path(video_path)
    if not video.is_file():
        raise FileNotFoundError(f"Video file not found: {video}")
    if video.stem in {".", ".."}:
        raise OSError(f"Invalid video name: {video.name}")
    destination = Path(output_dir) / video.stem
    if destination.is_symlink():
        raise OSError(f"Output directory is a symbolic link: {destination}")
    if destination.exists() and not overwrite:
        raise FileExistsError(f"{destination} already exists. Use -o or --overwrite.")

    bar = None
    completed = False
    cap = cv2.VideoCapture(str(video))
    try:
        if not cap.isOpened():
            raise OSError(f"Could not open video: {video}")
        interval = frame_interval or 10
        if progress:
            bar = _Progress(
                _estimated_frames(cap, start_frame, interval, interval_seconds, max_frames)
            )
        destination.parent.mkdir(parents=True, exist_ok=True)
        # Stage on the same filesystem. Failed encodes leave old outputs intact.
        with TemporaryDirectory(dir=destination.parent) as tmp:
            staging = Path(tmp)
            frames = _sample_frames(cap, start_frame, interval, interval_seconds, bar)
            count = _save_frames(
                islice(frames, max_frames), staging, image_format, jpeg_quality, workers, resize
            )
            if not count:
                raise OSError(f"No readable frame at index {start_frame}")

            if overwrite and destination.exists():
                for path in staging.iterdir():
                    path.replace(destination / path.name)
            else:
                staging.rename(destination)
        completed = True
        return count
    finally:
        cap.release()
        if bar is not None:
            bar.finish(completed)


def process_video_directory(
    video_dir: str | Path,
    output_dir: str | Path,
    frame_interval: int | None = None,
    *,
    recursive: bool = False,
    **options,
) -> int:
    """Process a directory or one video. Return the number of failed inputs."""
    source = Path(video_dir)
    if source.is_dir():
        paths = source.rglob("*") if recursive else source.iterdir()
        videos = sorted(
            (p for p in paths if p.suffix.lower() in VIDEO_EXTENSIONS and p.is_file()),
            key=lambda p: (len(p.parts), p),
        )
        if not videos:
            raise FileNotFoundError(f"No supported videos in {source}")
        root = source
    elif source.is_file():
        videos = [source]
        root = source.parent
    else:
        raise FileNotFoundError(f"Input not found: {source}")

    targets = [Path(output_dir) / p.relative_to(root).with_suffix("") for p in videos]
    counts = Counter(str(target).casefold() for target in targets)
    failures = total = 0
    started = perf_counter()
    for number, (video, target) in enumerate(zip(videos, targets), 1):
        print(f"Processing [{number}/{len(videos)}] {video}", flush=True)
        try:
            if counts[str(target).casefold()] > 1:
                raise FileExistsError(f"Multiple videos map to {target}. Rename one.")
            saved = extract_frames(video, target.parent, frame_interval, **options)
        except (OSError, cv2.error) as exc:
            failures += 1
            print(f"Error: {video}: {exc}", file=sys.stderr)
            continue
        total += saved
        print(f"Saved {saved} frames to {target}")
    elapsed = perf_counter() - started
    print(f"{len(videos)} video(s), {failures} failed, {total} frames in {elapsed:.2f}s")
    return failures


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"VidToFrames {__version__}")
    parser.add_argument(
        "input",
        nargs="?",
        type=Path,
        default=Path("video"),
        help="video file or directory (default: %(default)s)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("frames"),
        help="output root (default: %(default)s)",
    )
    sampling = parser.add_mutually_exclusive_group()
    sampling.add_argument(
        "-i",
        "--interval",
        type=int,
        help="save every Nth frame (default: 10), 1 saves all",
    )
    sampling.add_argument(
        "--interval-seconds", type=float, help="sample by elapsed seconds, e.g. 0.5"
    )
    parser.add_argument(
        "--start-frame", type=int, default=0, help="first source frame (default: %(default)s)"
    )
    parser.add_argument("--max-frames", type=int, help="image limit per video (default: unlimited)")
    parser.add_argument(
        "-f",
        "--format",
        choices=("jpg", "png"),
        default="jpg",
        help="image format (default: %(default)s)",
    )
    parser.add_argument(
        "--jpeg-quality", type=int, default=95, help="JPEG quality 0-100 (default: %(default)s)"
    )
    parser.add_argument("--width", type=int, help="output width in pixels")
    parser.add_argument("--height", type=int, help="output height in pixels")
    parser.add_argument(
        "--resize-mode",
        choices=("fit", "pad", "stretch"),
        default="fit",
        help="fit proportionally (default), pad with black or stretch to both dimensions",
    )
    parser.add_argument(
        "-j",
        "--workers",
        type=int,
        default=4,
        help="image writers (default: %(default)s), 1 for serial output",
    )
    parser.add_argument("-r", "--recursive", action="store_true", help="include subdirectories")
    parser.add_argument(
        "--progress",
        action=argparse.BooleanOptionalAction,
        default=sys.stderr.isatty(),
        help="show progress and ETA on stderr (default: terminals only)",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="replace matching images in existing directories",
    )
    args = parser.parse_args(argv)
    try:
        _validate_options(
            args.interval,
            args.start_frame,
            args.max_frames,
            args.format,
            args.jpeg_quality,
            args.workers,
            args.interval_seconds,
        )
        _Resize(args.width, args.height, args.resize_mode)
        failed = process_video_directory(
            args.input,
            args.output,
            args.interval,
            recursive=args.recursive,
            interval_seconds=args.interval_seconds,
            start_frame=args.start_frame,
            max_frames=args.max_frames,
            image_format=args.format,
            jpeg_quality=args.jpeg_quality,
            width=args.width,
            height=args.height,
            resize_mode=args.resize_mode,
            workers=args.workers,
            overwrite=args.overwrite,
            progress=args.progress,
        )
    except ValueError as exc:
        parser.error(str(exc))
    except OSError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return int(failed > 0)


if __name__ == "__main__":
    sys.exit(main())
