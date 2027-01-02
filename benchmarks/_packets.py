"""Experimental timing only. Packet order cannot establish decoded frame identity."""

import math
from bisect import bisect_left

import cv2

from vidtoframes import iter_frames


class _Unsupported(Exception):
    pass


def _timeline(video):
    raw = cv2.VideoCapture(str(video), cv2.CAP_FFMPEG, [cv2.CAP_PROP_FORMAT, -1])
    try:
        if not raw.isOpened() or raw.get(cv2.CAP_PROP_FORMAT) != -1:
            raise _Unsupported("raw mode")
        stamps = []
        while raw.grab():
            if not stamps and raw.get(cv2.CAP_PROP_LRF_HAS_KEY_FRAME) != 1:
                raise _Unsupported("non-keyframe start")
            ms = raw.get(cv2.CAP_PROP_POS_MSEC)
            if not math.isfinite(ms) or ms < 0:
                raise _Unsupported("invalid timestamp")
            stamps.append(ms)
        if not stamps or len(stamps) != raw.get(cv2.CAP_PROP_FRAME_COUNT):
            raise _Unsupported("packet count")
    finally:
        raw.release()
    stamps.sort()
    if stamps[0] != 0 or any(b - a <= 1e-5 for a, b in zip(stamps, stamps[1:])):
        raise _Unsupported("ambiguous timeline")
    return stamps


def _trial(video, targets):
    if all(i - j <= 120 for i, j in zip(targets, [-1, *targets])):
        raise _Unsupported("dense")
    stamps = _timeline(video)
    cap = cv2.VideoCapture(str(video))
    try:
        if (
            not cap.isOpened()
            or cap.getBackendName() != "FFMPEG"
            or len(stamps) != cap.get(cv2.CAP_PROP_FRAME_COUNT)
            or targets[-1] >= len(stamps)
        ):
            raise _Unsupported("metadata")
        if not cap.grab() or not math.isclose(cap.get(cv2.CAP_PROP_POS_MSEC), 0, abs_tol=1e-6):
            raise _Unsupported("first timestamp")
        position = 0
        batch = []
        for target in targets:
            if target - position > 120:
                if not cap.set(cv2.CAP_PROP_POS_MSEC, max(0, stamps[target] - 100)):
                    raise _Unsupported("seek")
                position = None
            while position != target:
                if not cap.grab():
                    raise _Unsupported("early end")
                ms = cap.get(cv2.CAP_PROP_POS_MSEC)
                if not math.isfinite(ms) or ms > stamps[target] + 1e-6:
                    raise _Unsupported("overshoot")
                if position is None:
                    position = bisect_left(stamps, ms - 1e-6)
                    if position >= target:
                        raise _Unsupported("missing predecessor")
                else:
                    position += 1
                if abs(ms - stamps[position]) > 1e-6:
                    raise _Unsupported("discontinuity")
            ok, frame = cap.retrieve()
            if not ok or frame is None:
                raise _Unsupported("decode")
            batch.append((target, frame))
        return batch
    finally:
        cap.release()


def packet_frames(video, targets, outcomes):
    try:
        batch = _trial(video, targets)
    except (_Unsupported, cv2.error) as exc:
        outcomes[f"scan after {exc}" if isinstance(exc, _Unsupported) else "backend failure"] += 1
    else:
        outcomes["packet seek"] += 1
        yield from batch
        return
    yield from iter_frames(video, frame_indices=targets)
