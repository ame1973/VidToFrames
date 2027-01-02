"""Compare sparse frame seeks against sequential pixel hashes on a local video."""

import argparse
import hashlib
from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

import cv2

from vidtoframes import FrameIndex, _seek, iter_frames

from ._packets import packet_frames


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
    hashes = []
    elapsed = 0
    start = perf_counter()
    for index, image in frames:
        elapsed += perf_counter() - start
        hashes.append((index, image.shape, image.dtype.str, hashlib.sha256(image).digest()))
        start = perf_counter()
    return elapsed + (perf_counter() - start), hashes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("targets", nargs="+", type=int)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--mode", choices=("verified", "direct", "packets"), default="verified")
    args = parser.parse_args()
    if not args.video.is_file() or args.runs < 1:
        parser.error("provide a local video and a positive run count")
    if args.targets[0] < 0 or args.targets != sorted(set(args.targets)):
        parser.error("use increasing non-negative frame indices")
    video, targets = args.video, args.targets
    outcomes = Counter()
    index = FrameIndex()
    original = _seek._seek

    def track(*params):
        # Observe the decision without changing the public API or timer.
        try:
            batch = original(*params)
        except (cv2.error, OSError):
            outcomes["fallback"] += 1
            raise
        outcomes["verified seek" if batch is not None else "fallback"] += 1
        return batch

    methods = {"scan": lambda: iter_frames(video, frame_indices=targets)}
    if args.mode == "verified":
        methods["first"] = lambda: iter_frames(
            video, frame_indices=targets, frame_index=FrameIndex()
        )
        methods["repeat"] = lambda: iter_frames(video, frame_indices=targets, frame_index=index)
    elif args.mode == "packets":
        methods["packets"] = lambda: packet_frames(video, targets, outcomes)
    else:
        methods["direct"] = lambda: seek(video, targets)

    results = {mode: [] for mode in methods}
    reference = None
    with patch.object(_seek, "_seek", track):
        for run in range(args.runs + 1):
            for mode in methods if run % 2 == 0 else reversed(methods):
                try:
                    elapsed, hashes = measure(methods[mode]())
                except (OSError, cv2.error) as exc:
                    raise SystemExit(f"{mode} could not verify all frames. {exc}") from exc
                if [item[0] for item in hashes] != targets:
                    raise SystemExit(f"{mode} returned different indices or counts")
                if reference is None:
                    reference = hashes
                if hashes != reference:
                    mismatches = [a[0] for a, b in zip(reference, hashes, strict=True) if a != b]
                    raise SystemExit(f"{mode} pixel mismatch at source indices {mismatches}")
                if run:
                    results[mode].append(elapsed)
            if not run:
                outcomes.clear()

    baseline = median(results["scan"])
    print(f"OpenCV {cv2.__version__}, {len(reference)} matching frames, {args.runs} runs")
    for mode, values in results.items():
        elapsed = median(values)
        print(f"{mode:8} {1000 * elapsed:8.2f} ms  {baseline / elapsed:.2f}x")
    if args.mode != "direct":
        outcomes["sequential"] = args.runs - sum(outcomes.values())
        print(dict(outcomes))


if __name__ == "__main__":
    main()
