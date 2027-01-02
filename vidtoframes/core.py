"""Extract numbered images from local videos using OpenCV."""

import math
import re
import sys
import warnings
from collections import Counter
from collections.abc import Generator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager, nullcontext
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from queue import SimpleQueue
from shutil import rmtree
from string import Formatter
from tempfile import TemporaryDirectory, mkdtemp
from time import perf_counter, sleep
from typing import Literal

import cv2
import numpy as np
from numpy.typing import NDArray

from ._sampling import Clock, Sampling, sample_frames
from ._seek import FrameIndex

VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".m4v"}


_MAX_DIMENSION = 2**31 - 1


@dataclass(frozen=True)
class _Resize:
    width: int | None
    height: int | None
    mode: str

    def __post_init__(self):
        for size in (self.width, self.height):
            if size is not None and (type(size) is not int or not 1 <= size <= _MAX_DIMENSION):
                raise ValueError(f"width and height must be integers from 1 to {_MAX_DIMENSION}")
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

        if max(width, height) > _MAX_DIMENSION:
            raise ValueError("scaled dimensions exceed the OpenCV size limit")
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


def _publish_directory(staging, destination):
    """Allow a short grace period for transient Windows directory locks."""
    for delay in (0.02, 0.05, 0.1):
        try:
            return staging.rename(destination)
        except PermissionError as exc:
            if getattr(exc, "winerror", None) not in {5, 32, 33} or destination.exists():
                raise
            sleep(delay)
    return staging.rename(destination)


def _replace_images(staging, destination):
    """Roll back failed updates without touching unrelated files."""
    if not destination.is_dir() or destination.is_symlink():
        raise OSError(f"Expected an output directory: {destination}")
    names = [path.name for path in staging.iterdir()]
    for name in names:
        target = destination / name
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise OSError(f"Expected a regular output file: {target}")

    # Keep backups outside the auto-cleaned staging area in case recovery fails.
    backup = Path(mkdtemp(dir=destination.parent, prefix=".vidtoframes-backup-"))
    changed = []
    try:
        for name in names:
            target = destination / name
            original = backup / name if target.exists() else None
            if original is not None:
                target.replace(original)
            changed.append((target, original))
            (staging / name).replace(target)
    except BaseException as failure:
        errors = []
        for target, original in reversed(changed):
            try:
                if original is None:
                    target.unlink(missing_ok=True)
                else:
                    original.replace(target)
            except OSError as exc:
                errors.append(f"{target}: {exc}")
        if errors:
            raise OSError(
                f"{failure}. Rollback incomplete. Backups in {backup}. " + ", ".join(errors)
            ) from failure
        backup.rmdir()
        raise
    try:
        rmtree(backup)
    except OSError as exc:
        # The export has already committed. Report leftover files separately.
        warnings.warn(f"Could not clean up backups in {backup}: {exc}", stacklevel=2)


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


def _video_path(video_path: str | Path) -> Path:
    video = Path(video_path)
    if not video.is_file():
        raise FileNotFoundError(f"Video file not found: {video}")
    return video


@dataclass(frozen=True)
class VideoInfo:
    """Reported stream properties. Unavailable values are None."""

    width: int | None
    height: int | None
    fps: float | None
    frame_count: int | None
    duration_seconds: float | None


@contextmanager
def _capture(video):
    cap = cv2.VideoCapture(str(video))
    try:
        if not cap.isOpened():
            raise OSError(f"Could not open video: {video}")
        yield cap
    finally:
        cap.release()


def video_info(video_path: str | Path) -> VideoInfo:
    """Read stream metadata without scanning frames. Duration is an estimate."""
    with _capture(_video_path(video_path)) as cap:

        def integer(key):
            value = cap.get(key)
            return int(value) if math.isfinite(value) and value >= 1 else None

        fps = cap.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(fps) or fps <= 0:
            fps = None
        count = integer(cv2.CAP_PROP_FRAME_COUNT)
        duration = count / fps if count and fps else None
        return VideoInfo(
            integer(cv2.CAP_PROP_FRAME_WIDTH),
            integer(cv2.CAP_PROP_FRAME_HEIGHT),
            fps,
            count,
            duration if duration and math.isfinite(duration) else None,
        )


@contextmanager
def _open_frames(
    video, options, progress=False, *, clock=None, parallel=False, on_eof=None, frame_index=None
):
    if frame_index is not None:
        if not isinstance(frame_index, FrameIndex) or options.frame_indices is None:
            raise ValueError("provide a FrameIndex and explicit frame_indices")
        if clock is None and not progress and options.threshold is None:
            with closing(frame_index._read(video, options, _capture)) as frames:
                yield frames
            return
    with _capture(video) as cap:
        bar = None
        if progress:
            if options.threshold is not None:
                total = None
            elif options.targets is not None:
                last = options.targets[
                    min(options.max_frames or len(options.targets), len(options.targets)) - 1
                ]
                total = last + 1 if options.frame_indices is not None else None
            elif options.start_seconds is not None or options.end_seconds is not None:
                total = None
            else:
                total = _estimated_frames(
                    cap,
                    options.start_frame,
                    options.interval,
                    options.interval_seconds,
                    options.max_frames,
                )
            bar = _Progress(total)
        frames = sample_frames(cap, options, bar, clock=clock, parallel=parallel, on_eof=on_eof)
        completed = False
        try:
            with closing(frames):
                yield islice(frames, options.max_frames)
            completed = True
        finally:
            if bar is not None:
                bar.finish(completed)


def _validate_template(template):
    """Allow plain fields and bounded decimal padding, never paths or expressions."""
    if not isinstance(template, str):
        raise ValueError("filename-template must be a string")
    fields = set()
    for text, name, spec, conversion in Formatter().parse(template):
        if re.search(r'[<>:"/\\|?*\x00-\x1f]', text):
            raise ValueError("filename-template must be a portable filename without a path")
        if name is None:
            continue
        if name not in {"video", "frame", "index", "time_ms"} or conversion is not None:
            raise ValueError("use only {video}, {frame}, {index} and {time_ms}")
        if spec and (name == "video" or not re.fullmatch(r"0(?:[1-9]|1[0-2])d", spec)):
            raise ValueError("only zero padding from 01d through 012d is supported")
        fields.add(name)
    if not fields.intersection({"index", "frame"}):
        raise ValueError("include {index} or {frame} in filename-template")
    return "time_ms" in fields


def _write_limit(workers, frame_bytes):
    # Approximate the raw writer input budget for constant-size video.
    # Always allow one image, even if the image alone exceeds the budget.
    return min(workers + 1, max(1, (128 * 1024**2) // frame_bytes))


def _save_frames(frames, staging, image_format, jpeg_quality, workers, resize, template, stem):
    params = [cv2.IMWRITE_JPEG_QUALITY, jpeg_quality] if image_format == "jpg" else []
    count = 0
    completed = SimpleQueue()
    pending = 0
    with ThreadPoolExecutor(max_workers=workers) if workers > 1 else nullcontext() as pool:
        for index, frame, ms in frames:
            if template is None:
                name = f"frame_{count:04d}"
            else:
                name = template.format(
                    video=stem,
                    index=count,
                    frame=index,
                    time_ms=round(ms) if ms is not None else None,
                )
                if re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
                    raise OSError("Video name contains characters unsafe for output filenames")
            path = staging / f"{name}.{image_format}"
            if pool is None:
                _write_image(path, frame, params, resize)
            else:
                # Names follow source order. Any finished write can free a slot.
                task = pool.submit(_write_image, path, frame, params, resize)
                task.add_done_callback(completed.put)
                pending += 1
                limit = _write_limit(workers, frame.nbytes)
                while pending >= limit or not completed.empty():
                    completed.get().result()
                    pending -= 1
            count += 1
        for _ in range(pending):
            completed.get().result()
    return count


def _validate_options(image_format, jpeg_quality, workers):
    if type(workers) is not int or workers < 1:
        raise ValueError("workers must be a positive integer")
    if image_format not in {"jpg", "png"}:
        raise ValueError("format must be jpg or png")
    if type(jpeg_quality) is not int or not 0 <= jpeg_quality <= 100:
        raise ValueError("JPEG quality must be an integer from 0 to 100")


@dataclass(frozen=True, eq=False)
class FrameSample:
    """Selected source frame with time relative to the first decoded frame."""

    index: int
    time_ms: float | None
    time_source: Literal["timestamp", "fps", "unavailable"]
    image: NDArray[np.uint8]


def iter_frames(
    video_path: str | Path,
    frame_interval: int | None = None,
    *,
    interval_seconds: float | None = None,
    start_frame: int = 0,
    max_frames: int | None = None,
    start_seconds: float | None = None,
    end_seconds: float | None = None,
    frame_indices: Sequence[int] | None = None,
    timestamps: Sequence[float] | None = None,
    min_change: float | None = None,
    scene_threshold: float | None = None,
    width: int | None = None,
    height: int | None = None,
    resize_mode: str = "fit",
    color_order: Literal["bgr", "rgb"] = "bgr",
    frame_index: FrameIndex | None = None,
) -> Generator[tuple[int, NDArray[np.uint8]], None, None]:
    """Yield (source index, image) pairs in BGR order by default or RGB on request.

    Use [start_seconds, end_seconds) or strictly increasing absolute
    frame_indices or timestamps (seconds). Missing targets raise OSError.
    Pass a reusable frame_index for verified repeated frame_indices reads.
    Sampling and resizing match extract_frames. Validation and opening happen
    on first iteration. Exhaust or close the generator to release the video.
    """
    options = Sampling(
        frame_interval,
        interval_seconds,
        start_frame,
        max_frames,
        start_seconds,
        end_seconds,
        frame_indices,
        timestamps,
        min_change,
        scene_threshold,
    )
    yield from _iter_images(
        video_path, options, width, height, resize_mode, color_order, frame_index=frame_index
    )


def iter_frame_samples(
    video_path: str | Path,
    frame_interval: int | None = None,
    *,
    interval_seconds: float | None = None,
    start_frame: int = 0,
    max_frames: int | None = None,
    start_seconds: float | None = None,
    end_seconds: float | None = None,
    frame_indices: Sequence[int] | None = None,
    timestamps: Sequence[float] | None = None,
    min_change: float | None = None,
    scene_threshold: float | None = None,
    width: int | None = None,
    height: int | None = None,
    resize_mode: str = "fit",
    color_order: Literal["bgr", "rgb"] = "bgr",
) -> Generator[FrameSample, None, None]:
    """Yield images and relative milliseconds using the same rules as iter_frames.

    time_source is "timestamp" for reported times, "fps" for estimates or
    "unavailable" for missing times. Time-based sampling requires a clock.
    Exhaust or close the generator to release the video.
    """
    options = Sampling(
        frame_interval,
        interval_seconds,
        start_frame,
        max_frames,
        start_seconds,
        end_seconds,
        frame_indices,
        timestamps,
        min_change,
        scene_threshold,
    )
    yield from _iter_images(
        video_path, options, width, height, resize_mode, color_order, Clock(optional=True)
    )


def _iter_images(
    video_path, options, width, height, resize_mode, color_order, clock=None, frame_index=None
):
    resize = _Resize(width, height, resize_mode)
    if color_order not in ("bgr", "rgb"):
        raise ValueError("color_order must be bgr or rgb")
    # Iterator previews are synchronous, so the clock still belongs to
    # the yielded frame even when the change filter skipped candidates.
    with _open_frames(
        _video_path(video_path), options, clock=clock, frame_index=frame_index
    ) as frames:
        for index, frame, ms in frames:
            image = resize.apply(frame)
            if color_order == "rgb":
                image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            if clock is None:
                yield index, image
            else:
                source = "fps" if clock.step is not None else "timestamp"
                yield FrameSample(index, ms, "unavailable" if ms is None else source, image)


def extract_frames(
    video_path: str | Path,
    output_dir: str | Path,
    frame_interval: int | None = None,
    *,
    interval_seconds: float | None = None,
    start_frame: int = 0,
    max_frames: int | None = None,
    start_seconds: float | None = None,
    end_seconds: float | None = None,
    frame_indices: Sequence[int] | None = None,
    timestamps: Sequence[float] | None = None,
    min_change: float | None = None,
    scene_threshold: float | None = None,
    image_format: str = "jpg",
    filename_template: str | None = None,
    jpeg_quality: int = 95,
    width: int | None = None,
    height: int | None = None,
    resize_mode: str = "fit",
    workers: int = 4,
    overwrite: bool = False,
    progress: bool = False,
    frame_index: FrameIndex | None = None,
) -> int:
    """Save sampled frames under output_dir/<stem> and return the image count.

    Default to every tenth frame. Alternatively, interval_seconds uses
    timestamps relative to start_frame. Optional width and height fit the
    image proportionally unless resize_mode is pad or stretch. Raise ValueError for
    invalid options and OSError or cv2.error for input/output failures.
    Pass a reusable frame_index for verified repeated frame_indices reads.
    """
    export = _prepare_export(
        frame_interval,
        interval_seconds=interval_seconds,
        start_frame=start_frame,
        max_frames=max_frames,
        start_seconds=start_seconds,
        end_seconds=end_seconds,
        frame_indices=frame_indices,
        timestamps=timestamps,
        min_change=min_change,
        scene_threshold=scene_threshold,
        image_format=image_format,
        filename_template=filename_template,
        jpeg_quality=jpeg_quality,
        width=width,
        height=height,
        resize_mode=resize_mode,
        workers=workers,
        overwrite=overwrite,
        progress=progress,
    )
    return export(video_path, output_dir, frame_index=frame_index)


def _prepare_export(
    frame_interval,
    *,
    image_format="jpg",
    filename_template=None,
    jpeg_quality=95,
    width=None,
    height=None,
    resize_mode="fit",
    workers=4,
    overwrite=False,
    progress=False,
    **selection,
):
    """Freeze configuration once per batch. Each capture has its own clock and cursor."""
    options = Sampling(frame_interval, **selection)
    _validate_options(image_format, jpeg_quality, workers)
    need_time = filename_template is not None and _validate_template(filename_template)
    resize = _Resize(width, height, resize_mode)

    def export(video_path, output_dir, *, announce=False, frame_index=None):
        video = _video_path(video_path)
        if video.stem in {".", ".."}:
            raise OSError(f"Invalid video name: {video.name}")
        destination = Path(output_dir) / video.stem
        if destination.is_symlink():
            raise OSError(f"Output directory is a symbolic link: {destination}")
        if destination.exists() and not overwrite:
            raise FileExistsError(f"{destination} already exists. Use -o or --overwrite.")

        short_read = None

        def check_length(cap, received):
            nonlocal short_read
            try:
                expected = cap.get(cv2.CAP_PROP_FRAME_COUNT)
            except cv2.error:
                return
            if math.isfinite(expected) and int(expected) - received > max(2, expected * 0.05):
                short_read = (received, int(expected))

        with _open_frames(
            video,
            options,
            progress,
            clock=Clock() if need_time else None,
            parallel=workers > 1,
            on_eof=check_length if announce else None,
            frame_index=frame_index,
        ) as frames:
            destination.parent.mkdir(parents=True, exist_ok=True)
            # Stage on the same filesystem. Failed encodes leave old outputs intact.
            with TemporaryDirectory(dir=destination.parent) as tmp:
                staging = Path(tmp)
                count = _save_frames(
                    frames,
                    staging,
                    image_format,
                    jpeg_quality,
                    workers,
                    resize,
                    filename_template,
                    video.stem,
                )

                if overwrite and destination.exists():
                    _replace_images(staging, destination)
                else:
                    _publish_directory(staging, destination)
        if short_read:
            received, expected = short_read
            print(
                f"Warning: {video} ended early. Read {received} of {expected} reported frames. "
                f"Saved {count} images. Check the input or frame count.",
                file=sys.stderr,
            )
        return count

    return export


@dataclass(frozen=True)
class VideoResult:
    """Result of one export. A failed export has zero saved images and an error message."""

    video: Path
    destination: Path
    saved: int
    error: str | None


def _batch_inputs(video_dir, output_dir, recursive):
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
    return videos, targets, counts


def _batch_results(inputs, export, *, announce):
    videos, targets, counts = inputs
    for number, (video, target) in enumerate(zip(videos, targets), 1):
        if announce:
            print(f"Processing [{number}/{len(videos)}] {video}", flush=True)
        try:
            if counts[str(target).casefold()] > 1:
                raise FileExistsError(f"Multiple videos map to {target}. Rename one.")
            saved = export(video, target.parent, announce=announce)
        except (OSError, cv2.error) as exc:
            yield VideoResult(video, target, 0, str(exc))
        else:
            yield VideoResult(video, target, saved, None)


def iter_video_results(
    video_dir: str | Path,
    output_dir: str | Path,
    frame_interval: int | None = None,
    *,
    recursive: bool = False,
    **options,
) -> Generator[VideoResult, None, None]:
    """Export one video per iteration without printing batch messages.

    Accept the same options as process_video_directory. Input discovery and
    validation happen on iteration. Stop iterating to skip remaining videos.
    """
    inputs = _batch_inputs(video_dir, output_dir, recursive)
    yield from _batch_results(inputs, _prepare_export(frame_interval, **options), announce=False)


def process_video_directory(
    video_dir: str | Path,
    output_dir: str | Path,
    frame_interval: int | None = None,
    *,
    recursive: bool = False,
    **options,
) -> int:
    """Process a directory or one video. Return the number of failed inputs."""
    export = _prepare_export(frame_interval, **options)
    inputs = _batch_inputs(video_dir, output_dir, recursive)
    failures = total = 0
    started = perf_counter()
    for result in _batch_results(inputs, export, announce=True):
        if result.error is not None:
            failures += 1
            print(f"Error: {result.video}: {result.error}", file=sys.stderr)
        else:
            total += result.saved
            print(f"Saved {result.saved} frames to {result.destination}")
    elapsed = perf_counter() - started
    print(f"{len(inputs[0])} video(s), {failures} failed, {total} frames in {elapsed:.2f}s")
    return failures
