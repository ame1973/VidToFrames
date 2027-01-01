"""Compare sparse frame seeks against sequential pixel hashes on a local video."""

import argparse
import hashlib
from pathlib import Path
from statistics import median
from time import perf_counter

import cv2

from vidtoframes import iter_frames


def seek(video, targets):
    cap = cv2.VideoCapture(str(video))
    try:
        for target in targets:
            if not cap.set(cv2.CAP_PROP_POS_FRAMES, target):
                raise OSError(f"Backend rejected seek to {target}")
            ok, frame = cap.read()
            if not ok:
                raise OSError(f"Failed to read after seek to {target}")
            yield target, frame
    finally:
        cap.release()


def measure(frames):
    hashes = {}
    elapsed = 0
    start = perf_counter()
    for index, image in frames:
        elapsed += perf_counter() - start
        hashes[index] = (image.shape, hashlib.sha256(image).digest())
        start = perf_counter()
    return elapsed + (perf_counter() - start), hashes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("targets", nargs="+", type=int)
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if not args.video.is_file() or args.runs < 1:
        parser.error("provide a local video and a positive run count")
    if args.targets[0] < 0 or args.targets != sorted(set(args.targets)):
        parser.error("use increasing non-negative frame indices")
    results = {"scan": [], "seek": []}
    reference = None
    for run in range(args.runs + 1):
        for mode in ("scan", "seek") if run % 2 == 0 else ("seek", "scan"):
            frames = (
                iter_frames(args.video, frame_indices=args.targets)
                if mode == "scan"
                else seek(args.video, args.targets)
            )
            try:
                elapsed, hashes = measure(frames)
            except (OSError, cv2.error) as exc:
                raise SystemExit(f"{mode} could not verify all frames. {exc}") from exc
            if reference is None:
                reference = hashes
            mismatches = [i for i in args.targets if reference[i] != hashes.get(i)]
            if mismatches:
                raise SystemExit(f"{mode} pixel mismatch at source indices {mismatches}")
            if run:
                results[mode].append(elapsed)
    scan, jump = median(results["scan"]), median(results["seek"])
    print(
        f"{len(reference)} matching frames. Scan {scan:.3f}s, seek {jump:.3f}s, {scan / jump:.2f}x"
    )


if __name__ == "__main__":
    main()
