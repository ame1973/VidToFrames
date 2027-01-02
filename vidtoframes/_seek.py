"""Verified random access for repeated sparse requests on stable local files."""

from contextlib import closing
from hashlib import sha256
from itertools import islice
from pathlib import Path

import cv2
import numpy as np

from ._sampling import sample_frames

_MIN_SKIP = 120
_MAX_TARGETS = 64
_MAX_BYTES = 128 * 1024**2


def _stamp(video: Path):
    info = video.stat()
    return (
        video.absolute(),
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


def _digest(video):
    digest = sha256()
    with video.open("rb") as stream:
        while chunk := stream.read(1024**2):
            digest.update(chunk)
    return digest.digest()


def _signature(cap, image):
    # Compare time as well, so a repeated picture at a different timestamp
    # cannot validate the jump. Missing or broken clocks may force a scan.
    try:
        ms = cap.get(cv2.CAP_PROP_POS_MSEC)
    except cv2.error:
        return None
    if not np.isfinite(ms) or ms < 0:
        return None
    return ms, image.shape, image.dtype.str, sha256(np.ascontiguousarray(image)).digest()


def _jump(cap, index, ms):
    """Grab a candidate. Timing only guides the seek, never acceptance."""
    fps = cap.get(cv2.CAP_PROP_FPS)
    if np.isfinite(fps) and fps > 0 and abs(ms * fps / 1000 - index) > 2:
        # The average frame rate predicts a different position. Allow a
        # short preroll and bound work even on stalled or broken clocks.
        if not cap.set(cv2.CAP_PROP_POS_MSEC, max(0, ms - 100)):
            return False
        for _ in range(_MIN_SKIP):
            if not cap.grab():
                return False
            current = cap.get(cv2.CAP_PROP_POS_MSEC)
            if not np.isfinite(current) or current >= ms:
                return current == ms
        return False
    return cap.set(cv2.CAP_PROP_POS_FRAMES, index) and cap.grab()


def _seek(cap, targets, reference):
    # set() can succeed at the wrong frame. Validate the whole batch before
    # releasing any pixels to the caller, including frames after a short gap.
    batch = []
    position = 0
    remaining = _MAX_BYTES
    for index in targets:
        if index - position >= _MIN_SKIP:
            if not _jump(cap, index, reference[index][0]):
                return None
        else:
            for _ in range(position, index + 1):
                if not cap.grab():
                    return None
        position = index + 1
        ok, image = cap.retrieve()
        if not ok or image is None or image.nbytes > remaining:
            return None
        if _signature(cap, image) != reference[index]:
            return None
        batch.append((index, image, None))
        remaining -= image.nbytes
    return batch


class FrameIndex:
    """Reuse one sparse selection across iter_frames and extract_frames calls.

    Pass the same object as frame_index with explicit frame_indices. The
    first complete pass records source and BGR fingerprints in memory.
    Later requests for those indices can seek and verify before returning.
    Keep the local input unchanged during each read. No images are cached.
    """

    def __init__(self):
        self._record = None

    def _read(self, video, options, capture):
        targets = options.frame_indices
        if options.max_frames is not None:
            targets = targets[: options.max_frames]
        previous = -1
        sparse = False
        if len(targets) <= _MAX_TARGETS:
            for target in targets:
                if target - previous - 1 >= _MIN_SKIP:
                    sparse = True
                    break
                previous = target
        if not sparse:
            yield from self._scan(video, options, capture)
            return

        try:
            stamp = _stamp(video)
            identity = stamp, _digest(video)
        except OSError:
            yield from self._scan(video, options, capture)
            return
        record = self._record
        if record is not None and identity == record[0] and all(i in record[1] for i in targets):
            try:
                with capture(video) as cap:
                    batch = _seek(cap, targets, record[1])
            except (cv2.error, OSError):
                batch = None
            if batch is not None and _stamp(video) == stamp:
                yield from batch
                return
            # A failed seek may have disturbed decoder state. Reopen and
            # leave no candidate alive when restarting from frame zero.
            del batch
            yield from self._scan(video, options, capture)
            return

        reference = {}
        remaining = _MAX_BYTES
        with capture(video) as cap, closing(sample_frames(cap, options)) as frames:
            for item in islice(frames, options.max_frames):
                index, image, _ = item
                remaining -= image.nbytes
                if remaining >= 0:
                    # Hash before a caller can mutate the array or resize it.
                    signature = _signature(cap, image)
                    if signature is not None:
                        reference[index] = signature
                yield item
        if len(reference) == len(targets) and _stamp(video) == stamp:
            self._record = identity, reference

    @staticmethod
    def _scan(video, options, capture):
        with capture(video) as cap, closing(sample_frames(cap, options)) as frames:
            yield from islice(frames, options.max_frames)
