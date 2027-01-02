"""Check both the optimized reads and deliberate failures before publication."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import cv2
import numpy as np

import vidtoframes as vtf
from vidtoframes import _seek


class FrameIndexTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.video = Path(tmp.name) / "input.avi"
        self.video.write_bytes(b"source")
        self.index = vtf.FrameIndex()
        self.targets = [130, 132, 310]

    def capture(self, *, offset=0):
        cap = Mock()
        position = -1

        def grab():
            nonlocal position
            position += 1
            return position < 320

        def seek(key, index):
            nonlocal position
            self.assertEqual(key, cv2.CAP_PROP_POS_FRAMES)
            position = index - 1
            return True

        cap.set.side_effect = seek
        cap.grab.side_effect = grab
        cap.get.side_effect = lambda key: 25 if key == cv2.CAP_PROP_FPS else position * 40
        cap.retrieve.side_effect = lambda: (
            True,
            np.full((2, 3, 3), (position + offset) % 256, np.uint8),
        )
        return cap

    def read(self, **options):
        options.setdefault("frame_indices", self.targets)
        return vtf.iter_frames(self.video, frame_index=self.index, **options)

    def record(self):
        cap = self.capture()
        with patch.object(cv2, "VideoCapture", return_value=cap):
            for _, image in self.read():
                image.fill(0)
        cap.set.assert_not_called()
        cap.release.assert_called_once()

    def test_clustered_reads_and_subset_export_share_raw_references(self):
        self.record()
        grouped, subset = self.capture(), self.capture()
        with patch.object(cv2, "VideoCapture", side_effect=[grouped, subset]):
            images = list(self.read(color_order="rgb", width=6))
            self.assertEqual([i for i, _ in images], self.targets)
            self.assertEqual(images[0][1].shape, (4, 6, 3))
            self.assertEqual(grouped.grab.call_count, 4)
            self.assertEqual(grouped.set.call_count, 2)
            grouped.release.assert_called_once()
            count = vtf.extract_frames(
                self.video,
                self.video.parent,
                frame_indices=[310],
                frame_index=self.index,
                image_format="png",
                filename_template="{frame}",
            )
            self.assertEqual(count, 1)
            image = cv2.imread(str(self.video.parent / "input" / "310.png"))
            self.assertTrue((image == 54).all())
            subset.grab.assert_called_once()
            subset.release.assert_called_once()

    def test_variable_rate_preroll_requires_exact_time_and_pixels(self):
        self.record()
        for outcome in ("hit", "overshoot", "stalled", "pixels"):
            with self.subTest(outcome=outcome):
                cap, scan = self.capture(), self.capture()
                cap.set.side_effect = None
                cap.set.return_value = True
                # The stored frame is at 5200 ms but the average implies 4333 ms.
                readings = [30, 5100, 5160, 5200, 5200]
                if outcome == "overshoot":
                    readings = [30, 5240]
                if outcome == "stalled":
                    readings = [30] + [5100] * 120
                cap.get.side_effect = readings
                cap.retrieve.side_effect = None
                cap.retrieve.return_value = (
                    True,
                    np.full((2, 3, 3), 131 if outcome == "pixels" else 130, np.uint8),
                )
                with patch.object(cv2, "VideoCapture", side_effect=[cap, scan]):
                    image = list(self.read(frame_indices=[130]))[0][1]
                self.assertTrue((image == 130).all())
                cap.set.assert_called_once_with(cv2.CAP_PROP_POS_MSEC, 5100)
                self.assertEqual(scan.grab.call_count, 0 if outcome == "hit" else 131)
                cap.release.assert_called_once()

    def test_failed_batch_reopens_before_first_yield(self):
        self.record()
        for fault in ("pixels", "shape", "timestamp", "missing", "rejected", "exception", "eof"):
            with self.subTest(fault=fault):
                candidate, scan = self.capture(), self.capture()
                if fault in ("pixels", "shape", "missing"):
                    first, second, last = [
                        np.full((2, 3, 3), i % 256, np.uint8) for i in self.targets
                    ]
                    if fault == "pixels":
                        last[0, 1, 1] += 1
                    if fault == "shape":
                        last = last.reshape(3, 2, 3)
                    candidate.retrieve.side_effect = [
                        (True, first),
                        (True, second),
                        (fault != "missing", last),
                    ]
                elif fault == "timestamp":
                    candidate.get.side_effect = [25, 5200, 5280, 25, 12401]
                elif fault == "rejected":
                    candidate.set.side_effect = [False]
                elif fault == "exception":
                    candidate.set.side_effect = cv2.error("seek failed")
                else:
                    candidate.grab.side_effect = [False]
                with patch.object(cv2, "VideoCapture", side_effect=[candidate, scan]):
                    frames = self.read()
                    first = next(frames)
                    candidate.release.assert_called_once()
                    self.assertEqual(scan.grab.call_count, 131)
                    self.assertEqual(
                        [(i, int(f[0, 0, 0])) for i, f in [first, *frames]],
                        [(130, 130), (132, 132), (310, 54)],
                    )
                    scan.set.assert_not_called()
                    scan.release.assert_called_once()

    def test_file_bytes_invalidate_even_when_stat_matches(self):
        with patch.object(_seek, "_stamp", return_value=1):
            self.record()
            self.video.write_bytes(b"edited")
            changed = self.capture(offset=1)
            with patch.object(cv2, "VideoCapture", return_value=changed):
                self.assertEqual(list(self.read())[0][1][0, 0, 0], 131)
                changed.set.assert_not_called()

    def test_partial_and_oversized_passes_do_not_publish_references(self):
        for mode in ("close", "budget", "clock"):
            self.index = vtf.FrameIndex()
            cap, scan = self.capture(), self.capture()
            if mode == "clock":
                cap.get.side_effect = cv2.error("no timestamp")
            with patch.object(cv2, "VideoCapture", side_effect=[cap, scan]) as open_video:
                frames = self.read()
                open_video.assert_not_called()
                with patch.object(_seek, "_MAX_BYTES", 20 if mode == "budget" else 1000):
                    if mode == "close":
                        next(frames)
                        frames.close()
                    else:
                        list(frames)
                cap.release.assert_called_once()
                list(self.read())
                scan.set.assert_not_called()

    def test_limits_dense_filtered_and_invalid_requests(self):
        self.record()
        cap = self.capture()
        with patch.object(cv2, "VideoCapture", return_value=cap):
            self.assertEqual([i for i, _ in self.read(max_frames=1)], [130])
            cap.grab.assert_called_once()
        with patch.object(_seek, "_digest", side_effect=AssertionError):
            for options in [
                dict(frame_indices=[1, 2]),
                dict(frame_indices=range(125, 195)),
                dict(min_change=0.01),
            ]:
                cap = self.capture()
                with patch.object(cv2, "VideoCapture", return_value=cap):
                    list(self.read(**options))
                    cap.set.assert_not_called()
        with self.assertRaises(ValueError):
            next(vtf.iter_frames(self.video, frame_index=self.index))
        with self.assertRaises(ValueError):
            next(vtf.iter_frames(self.video, frame_index=True, frame_indices=[130]))

    def test_failed_rescan_does_not_publish_a_partial_export(self):
        self.record()
        candidate, scan = self.capture(), self.capture()
        candidate.set.side_effect = cv2.error("failed")
        scan.grab.side_effect = [True] * 200 + [False]
        with (
            patch.object(cv2, "VideoCapture", side_effect=[candidate, scan]),
            self.assertRaises(OSError),
        ):
            vtf.extract_frames(
                self.video, self.video.parent, frame_indices=self.targets, frame_index=self.index
            )
        self.assertFalse((self.video.parent / "input").exists())
        scan.release.assert_called_once()
