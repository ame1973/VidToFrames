"""Compare sequential exports with VidToFrames and verify image bytes."""

import argparse
import hashlib
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

import cv2

from vidtoframes import extract_frames, iter_frames, video_info


def sequential(video, destination, interval, fmt):
    """Reproduce the read/imwrite loop from 6833668, checking for write errors."""
    destination.mkdir()
    cap = cv2.VideoCapture(str(video))
    index = count = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if index % interval == 0:
                path = destination / f"frame_{count:04d}.{fmt}"
                if not cv2.imwrite(str(path), frame):
                    raise OSError(f"Could not write {path}")
                count += 1
            index += 1
    finally:
        cap.release()
    return count


def measure(video, interval, workers, baseline, fmt, threshold):
    with TemporaryDirectory(dir=".") as tmp:
        folder = Path(tmp) / video.stem
        start = perf_counter()
        if baseline and threshold is None:
            count = sequential(video, folder, interval, fmt)
        else:
            count = extract_frames(
                video,
                tmp,
                interval,
                image_format=fmt,
                workers=1 if baseline else workers,
                scene_threshold=threshold,
                filename_template="{frame:04d}" if threshold else None,
            )
        elapsed = perf_counter() - start
        if not count:
            raise RuntimeError(f"No frames read from {video}")
        # File names, count and bytes must agree. Verification is outside the timer.
        digest = hashlib.sha256()
        size = 0
        paths = sorted(folder.iterdir())
        if len(paths) != count:
            raise RuntimeError("Output count differs from files on disk")
        for path in paths:
            data = path.read_bytes()
            size += len(data)
            digest.update(path.name.encode())
            digest.update(hashlib.sha256(data).digest())
        return elapsed, (count, digest.digest(), size)


def timing(times):
    return f"{median(times):.3f}s [{min(times):.3f}-{max(times):.3f}]"


def measure_read(video, interval, threshold, runs):
    times = []
    for run in range(runs + 1):
        start = perf_counter()
        count = sum(1 for _ in iter_frames(video, interval, scene_threshold=threshold))
        elapsed = perf_counter() - start
        if run:
            times.append(elapsed)
    print(f"Interval {interval}, read {count} images in {timing(times)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--runs", type=int, default=3, help="timed runs per implementation")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--interval", type=int, nargs="+", default=[10, 1])
    parser.add_argument("--format", choices=("jpg", "png"), default="jpg")
    parser.add_argument("--scene-threshold", type=float)
    parser.add_argument("--read-only", action="store_true", help="measure iteration without files")
    args = parser.parse_args()
    if not args.video.is_file() or args.video.stem in {".", ".."}:
        parser.error("provide a local video file")
    if min(args.runs, args.workers, *args.interval) < 1:
        parser.error("runs, workers and intervals must be positive")

    if args.scene_threshold is not None and not 0 < args.scene_threshold <= 1:
        parser.error("scene threshold must be in (0, 1]")
    print(f"OpenCV {cv2.__version__}, {args.workers} writer(s), {video_info(args.video)}")
    for interval in args.interval:
        if args.read_only:
            measure_read(args.video, interval, args.scene_threshold, args.runs)
            continue
        old, new = [], []
        reference = None
        for run in range(args.runs + 1):
            for baseline in (True, False) if run % 2 == 0 else (False, True):
                seconds, result = measure(
                    args.video, interval, args.workers, baseline, args.format, args.scene_threshold
                )
                if reference is None:
                    reference = result
                elif result != reference:
                    raise RuntimeError(f"Image output differs at interval {interval}")
                if run:  # Exclude one warm-up per implementation.
                    (old if baseline else new).append(seconds)
        print(
            f"Interval {interval}, {reference[0]} matching {args.format} files, {reference[2]} bytes"
        )
        print(
            f"Sequential {timing(old)}, current {timing(new)}, "
            f"speedup {median(old) / median(new):.2f}x"
        )


if __name__ == "__main__":
    main()
