"""Single-pass selection of frames from an OpenCV capture."""

import math
import sys
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass

import cv2


def _seconds(value, name):
    if type(value) not in (int, float) or not 0 <= value <= sys.float_info.max / 1000:
        raise ValueError(f"{name} must contain finite, non-negative seconds")


@dataclass(frozen=True)
class Sampling:
    frame_interval: int | None = None
    interval_seconds: float | None = None
    start_frame: int = 0
    max_frames: int | None = None
    start_seconds: float | None = None
    end_seconds: float | None = None
    frame_indices: Sequence[int] | None = None
    timestamps: Sequence[float] | None = None
    min_change: float | None = None
    scene_threshold: float | None = None

    def __post_init__(self):
        if self.min_change is not None and self.scene_threshold is not None:
            raise ValueError("choose min-change or scene-threshold")
        for value in (self.min_change, self.scene_threshold):
            if value is not None and (type(value) not in (int, float) or not 0 < value <= 1):
                raise ValueError("change thresholds must be greater than 0 and at most 1")
        modes = (self.frame_interval, self.interval_seconds, self.frame_indices, self.timestamps)
        if sum(mode is not None for mode in modes) > 1:
            raise ValueError("choose one interval, frame-indices or timestamps")
        for name, value in (("interval", self.frame_interval), ("max-frames", self.max_frames)):
            if value is not None and (type(value) is not int or not 1 <= value <= sys.maxsize):
                raise ValueError(f"{name} must be a positive integer up to {sys.maxsize}")
        if type(self.start_frame) is not int or self.start_frame < 0:
            raise ValueError("start-frame must be a non-negative integer")
        if self.interval_seconds is not None:
            _seconds(self.interval_seconds, "interval-seconds")
            if self.interval_seconds == 0:
                raise ValueError("interval-seconds must be positive")
        if self.start_seconds is not None:
            _seconds(self.start_seconds, "start-seconds")
            if self.start_frame:
                raise ValueError("use either start-frame or start-seconds")
        if self.end_seconds is not None:
            _seconds(self.end_seconds, "end-seconds")
            if self.end_seconds <= (self.start_seconds or 0):
                raise ValueError("end-seconds must be after the start")
        if self.targets is None:
            return
        if self.start_frame or self.start_seconds is not None or self.end_seconds is not None:
            raise ValueError("explicit targets cannot be combined with a start or end")
        if not isinstance(self.targets, Sequence) or not self.targets:
            raise ValueError("provide a non-empty sequence of targets")
        # Snapshot mutable inputs before yielding control to the caller.
        if not isinstance(self.targets, (tuple, range)):
            key = "timestamps" if self.timestamps is not None else "frame_indices"
            object.__setattr__(self, key, tuple(self.targets))
        targets = self.targets
        if isinstance(targets, range):
            # A range is monotone. Its endpoints also cover singleton and
            # descending ranges without visiting every intermediate value.
            try:
                size = len(targets)
            except OverflowError as exc:
                raise ValueError("too many targets") from exc
            targets = (targets[0], targets[-1]) if size > 1 else (targets[0],)
        previous = -1
        for target in targets:
            if self.timestamps is not None:
                _seconds(target, "timestamps")
            elif type(target) is not int or target < 0:
                raise ValueError("frame-indices must be non-negative integers")
            if target <= previous:
                raise ValueError("targets must be strictly increasing")
            previous = target

    @property
    def targets(self):
        return self.frame_indices if self.frame_indices is not None else self.timestamps

    @property
    def threshold(self):
        return self.min_change or self.scene_threshold

    @property
    def interval(self):
        return self.frame_interval or (1 if self.scene_threshold is not None else 10)


class Clock:
    """Normalize source times to frame zero and switch to FPS on broken timestamps."""

    def __init__(self, *, optional=False):
        self.optional = optional
        self.origin = self.last = self.step = None
        self.ticks = 0

    def read(self, cap):
        if self.step is None:
            timestamp = cap.get(cv2.CAP_PROP_POS_MSEC)
            if (
                not math.isfinite(timestamp)
                or timestamp < 0
                or (self.last is not None and timestamp <= self.last)
            ):
                fps = cap.get(cv2.CAP_PROP_FPS)
                if not math.isfinite(fps) or fps <= 0:
                    raise OSError("Time sampling needs advancing timestamps or a valid FPS")
                self.step = 1000 / fps
                if not math.isfinite(self.step):
                    raise OSError("Invalid frame duration")
        if self.step is not None:
            # Avoid accumulating floating-point error on long recordings.
            base = self.last - self.origin if self.last is not None else 0.0
            if self.last is not None:
                self.ticks += 1
            else:
                self.last = self.origin = 0.0
            return base + self.ticks * self.step
        if self.origin is None:
            self.origin = timestamp
        self.last = timestamp
        return timestamp - self.origin


def _candidates(cap, options: Sampling, bar, clock, on_eof):
    """Yield (index, image, optional milliseconds), retrieving only matching frames."""
    targets = options.targets
    time_range = options.start_seconds is not None or options.end_seconds is not None
    timed = options.interval_seconds is not None
    requires_time = time_range or timed or options.timestamps is not None
    if requires_time and clock is None:
        clock = Clock()
    interval = options.interval
    period = max((options.interval_seconds or 0) * 1000, 1e-6)
    start = (options.start_seconds or 0) * 1000
    end = options.end_seconds * 1000 if options.end_seconds is not None else math.inf
    anchor = None
    deadline = 0
    index = -1
    cursor = 0
    while cap.grab():
        index += 1
        if bar is not None:
            bar.update(index + 1)
        try:
            ms = clock.read(cap) if clock else None
        except (OSError, cv2.error):
            if requires_time or not clock.optional:
                raise
            # A broken clock must not change frame-based selection. Once
            # lost, we cannot reconstruct the original time origin reliably.
            clock = ms = None
        now = ms + 1e-6 if clock else 0
        if now >= end:
            break
        if index < options.start_frame or now < start:
            continue
        if targets is not None:
            position = now / 1000 if options.timestamps is not None else index
            if position < targets[cursor]:
                continue
            # One frame can satisfy multiple times in a timestamp gap.
            while cursor < len(targets) and targets[cursor] <= position:
                cursor += 1
        else:
            if anchor is None:
                anchor = index
                if options.start_seconds is None and timed:
                    start = ms
            if timed:
                elapsed = now - start
                if elapsed < deadline:
                    continue
                deadline = (math.floor(elapsed / period) + 1) * period
            elif (index - anchor) % interval:
                continue
        ok, frame = cap.retrieve()
        if not ok or frame is None:
            raise OSError(f"Could not decode frame {index}")
        yield index, frame, ms
        if targets is not None and cursor == len(targets):
            return
    else:
        # Only a failed grab indicates EOF. Reaching a time bound, limit or
        # explicit target must never trigger the short-read diagnostic.
        if anchor is not None and on_eof is not None:
            on_eof(cap, index + 1)
    if targets is not None:
        raise OSError(f"Video ended before requested target {targets[cursor]}")
    if anchor is None:
        if time_range:
            raise OSError("No readable frame in the requested time range")
        raise OSError(f"No readable frame at index {options.start_frame}")


def _preview(frame):
    return cv2.resize(frame, (32, 32), interpolation=cv2.INTER_AREA)


# Scheduling a task per frame can cost more than resizing small images.
_MIN_PREVIEW_PIXELS = 640 * 360


def _previews(candidates, parallel):
    for item in candidates:
        if parallel and item[1].shape[0] * item[1].shape[1] >= _MIN_PREVIEW_PIXELS:
            break
        yield item, _preview(item[1])
    else:
        return

    # Decode the next candidate while one thumbnail is being computed.
    # Only the reader advances the capture and compares previews in order.
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = item, pool.submit(_preview, item[1])
        for item in candidates:
            task = pool.submit(_preview, item[1])
            yield pending[0], pending[1].result()
            pending = item, task
        yield pending[0], pending[1].result()


def sample_frames(cap, options: Sampling, bar=None, *, clock=None, parallel=False, on_eof=None):
    """Keep streaming and limited reads exact, even when filtering rejects frames."""
    candidates = _candidates(cap, options, bar, clock, on_eof)
    threshold = options.threshold
    if threshold is None:
        yield from candidates
        return
    previous = None
    with closing(_previews(candidates, parallel and options.max_frames is None)) as previews:
        for item, preview in previews:
            keep = previous is None or (
                cv2.norm(preview, previous, cv2.NORM_L1) / (255 * preview.size) >= threshold
            )
            if keep or options.scene_threshold is not None:
                previous = preview
            if keep:
                yield item
