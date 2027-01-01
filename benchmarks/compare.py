"""Compare the original sequential JPEG loop with the installed extractor."""

import argparse
import hashlib
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

import cv2

from video_to_frames import extract_frames


def sequential(video, destination, interval):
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
                path = destination / f"frame_{count:04d}.jpg"
                if not cv2.imwrite(str(path), frame):
                    raise OSError(f"Could not write {path}")
                count += 1
            index += 1
    finally:
        cap.release()
    return count


def measure(video, interval, workers, baseline):
    with TemporaryDirectory(dir=".") as tmp:
        folder = Path(tmp) / video.stem
        start = perf_counter()
        if baseline:
            count = sequential(video, folder, interval)
        else:
            count = extract_frames(video, tmp, interval, workers=workers)
        elapsed = perf_counter() - start
        if not count:
            raise RuntimeError(f"No frames read from {video}")
        # File names, count and bytes must agree. Verification is outside the timer.
        digest = hashlib.sha256()
        for i in range(count):
            path = folder / f"frame_{i:04d}.jpg"
            digest.update(hashlib.sha256(path.read_bytes()).digest())
        return elapsed, (count, digest.digest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--runs", type=int, default=3, help="timed runs per implementation")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--interval", type=int, nargs="+", default=[10, 1])
    args = parser.parse_args()
    if not args.video.is_file() or args.video.stem in {".", ".."}:
        parser.error("provide a local video file")
    if min(args.runs, args.workers, *args.interval) < 1:
        parser.error("runs, workers and intervals must be positive")

    print(f"OpenCV {cv2.__version__}, {args.workers} writer(s)")
    for interval in args.interval:
        old, new = [], []
        reference = None
        for run in range(args.runs + 1):
            for baseline in (True, False) if run % 2 == 0 else (False, True):
                seconds, result = measure(args.video, interval, args.workers, baseline)
                if reference is None:
                    reference = result
                elif result != reference:
                    raise RuntimeError(f"JPEG output differs at interval {interval}")
                if run:  # Exclude one warm-up per implementation.
                    (old if baseline else new).append(seconds)
        print(f"Interval {interval}, {reference[0]} matching JPEGs")
        print(
            f"Sequential {median(old):.3f}s, current {median(new):.3f}s, "
            f"speedup {median(old) / median(new):.2f}x"
        )


if __name__ == "__main__":
    main()
