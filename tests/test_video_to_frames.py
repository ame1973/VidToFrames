"""Regression tests with tiny, generated videos. No external media required."""

import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import cv2
import numpy as np

import video_to_frames as legacy
import vidtoframes as vtf
from vidtoframes import core
from vidtoframes.cli import main


class ExtractionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "video"
        self.source.mkdir()
        self.video = self.source / "clip.AVI"
        self.output = self.root / "frames"
        self.dest = self.output / "clip"
        writer = cv2.VideoWriter(str(self.video), cv2.VideoWriter_fourcc(*"MJPG"), 25, (64, 48))
        self.assertTrue(writer.isOpened(), "OpenCV needs MJPEG support for these tests")
        try:
            for i in range(23):
                writer.write(np.full((48, 64, 3), i * 10, np.uint8))
        finally:
            writer.release()

    def cli(self, *args):
        self.stdout, self.stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(self.stdout), redirect_stderr(self.stderr):
            return main([str(x) for x in args])

    def test_iter_frames_streams_source_indices_without_files_or_encoding(self):
        with patch.object(cv2, "imencode") as encode:
            samples = list(vtf.iter_frames(self.video, 4, start_frame=3, max_frames=3))
            encode.assert_not_called()
        self.assertEqual([index for index, _ in samples], [3, 7, 11])
        for index, image in samples:
            self.assertEqual(image.shape, (48, 64, 3))
            self.assertEqual(image.dtype, np.uint8)
            self.assertAlmostEqual(image.mean(), index * 10, delta=2)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_iter_frames_matches_timed_padded_png_export(self):
        options = dict(
            interval_seconds=0.1,
            start_frame=2,
            max_frames=5,
            width=32,
            height=33,
            resize_mode="pad",
        )
        frames = list(vtf.iter_frames(self.video, **options))
        self.assertEqual([index for index, _ in frames], [2, 5, 7, 10, 12])
        count = vtf.extract_frames(self.video, self.output, image_format="png", **options)
        self.assertEqual(count, len(frames))
        for number, (_, image) in enumerate(frames):
            saved = cv2.imread(str(self.dest / f"frame_{number:04d}.png"))
            np.testing.assert_array_equal(image, saved)

    def test_iter_frames_is_lazy_and_can_be_closed_early(self):
        with patch.object(cv2, "VideoCapture") as capture:
            cap = capture.return_value
            cap.retrieve.return_value = True, np.zeros((4, 4, 3), np.uint8)
            frames = vtf.iter_frames(self.video)
            capture.assert_not_called()
            self.assertEqual(next(frames)[0], 0)
            frames.close()
            cap.grab.assert_called_once()
            cap.release.assert_called_once()

    def test_iter_frames_releases_on_failure_and_exhaustion(self):
        for ok in (True, False):
            with self.subTest(ok=ok), patch.object(cv2, "VideoCapture") as capture:
                cap = capture.return_value
                cap.grab.side_effect = [True]
                cap.retrieve.return_value = ok, np.zeros((4, 4, 3), np.uint8)
                frames = vtf.iter_frames(self.video, max_frames=1)
                if ok:
                    self.assertEqual(len(list(frames)), 1)
                else:
                    with self.assertRaisesRegex(OSError, "frame 0"):
                        next(frames)
                cap.release.assert_called_once()

    def test_iter_frames_errors(self):
        with self.assertRaises(ValueError):
            next(vtf.iter_frames(self.video, 2, interval_seconds=1))
        with self.assertRaises(ValueError):
            next(vtf.iter_frames(self.video, resize_mode="pad"))
        with self.assertRaises(FileNotFoundError):
            next(vtf.iter_frames(self.root / "missing.mp4"))
        with self.assertRaisesRegex(OSError, "index 23"):
            next(vtf.iter_frames(self.video, start_frame=23))

    def test_overwrite_preflights_all_conflicts(self):
        self.dest.mkdir(parents=True)
        old = self.dest / "frame_0000.jpg"
        old.write_bytes(b"old")
        (self.dest / "frame_0001.jpg").mkdir()
        with patch.object(Path, "replace") as replace, self.assertRaises(OSError):
            vtf.extract_frames(self.video, self.output, overwrite=True)
        replace.assert_not_called()
        self.assertEqual(old.read_bytes(), b"old")

    def test_overwrite_rolls_back_replacements_and_new_images(self):
        self.dest.mkdir(parents=True)
        replace = Path.replace
        for existing in (False, True):
            for i in range(3):
                path = self.dest / f"frame_{i:04d}.jpg"
                if existing:
                    path.write_bytes(bytes([i]))
            before = {p.name: p.read_bytes() for p in self.dest.iterdir()}
            writes = []

            def fail_second(path, target):
                if target.parent == self.dest and not path.parent.name.startswith(".vidtoframes"):
                    writes.append(path.name)
                    if len(writes) == 2:
                        raise OSError("write blocked")
                return replace(path, target)

            with patch.object(Path, "replace", fail_second):
                result = next(vtf.iter_video_results(self.video, self.output, overwrite=True))
            self.assertIn("write blocked", result.error)
            self.assertEqual(result.saved, 0)
            self.assertEqual({p.name: p.read_bytes() for p in self.dest.iterdir()}, before)
            self.assertEqual(list(self.output.iterdir()), [self.dest])

    def test_failed_rollback_keeps_recoverable_backup(self):
        self.dest.mkdir(parents=True)
        name = "frame_0000.jpg"
        (self.dest / name).write_bytes(b"old")
        replace = Path.replace

        def block_destination(path, target):
            if target.parent == self.dest:
                raise PermissionError("locked")
            return replace(path, target)

        with (
            patch.object(Path, "replace", block_destination),
            self.assertRaisesRegex(OSError, "Rollback incomplete") as caught,
        ):
            vtf.extract_frames(self.video, self.output, max_frames=1, overwrite=True)
        (backup,) = self.output.glob(".vidtoframes-backup-*")
        self.assertIn(str(backup), str(caught.exception))
        self.assertEqual((backup / name).read_bytes(), b"old")

    def test_backup_cleanup_warning_after_successful_overwrite(self):
        self.dest.mkdir(parents=True)
        old = self.dest / "frame_0000.jpg"
        old.write_bytes(b"old")
        with (
            patch.object(core, "rmtree", side_effect=OSError("locked")),
            self.assertWarnsRegex(UserWarning, "clean up backups"),
        ):
            self.assertEqual(vtf.extract_frames(self.video, self.output, overwrite=True), 3)
        self.assertNotEqual(old.read_bytes(), b"old")

    def test_info_reports_backend_failures_without_json(self):
        with patch.object(cv2, "VideoCapture") as capture:
            cap = capture.return_value
            cap.get.side_effect = cv2.error("metadata unavailable")
            self.assertEqual(self.cli(self.video, "--info"), 1)
            cap.release.assert_called_once()
            self.assertIn("metadata unavailable", self.stderr.getvalue())
            self.assertEqual(self.stdout.getvalue(), "")
            capture.side_effect = cv2.error("cannot open")
            self.assertEqual(self.cli(self.video, "--info"), 1)
            self.assertIn("cannot open", self.stderr.getvalue())
            self.assertEqual(self.stdout.getvalue(), "")

    def test_target_ranges_validate_only_endpoints(self):
        from vidtoframes import _sampling

        with patch.object(_sampling, "_seconds", wraps=_sampling._seconds) as seconds:
            frames = vtf.iter_frames(self.video, timestamps=range(1_000_000), max_frames=1)
            self.assertEqual([i for i, _ in frames], [0])
            self.assertEqual(seconds.call_count, 2)
        indices = range(3, 1_000_000, 5)
        frames = vtf.iter_frames(self.video, frame_indices=indices, max_frames=2)
        self.assertEqual([i for i, _ in frames], [3, 8])
        singleton = vtf.iter_frames(self.video, frame_indices=range(2, 1, -1))
        self.assertEqual([i for i, _ in singleton], [2])
        for invalid in (range(0), range(-1, 3), range(2, 0, -1), range(sys.maxsize + 1)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                next(vtf.iter_frames("missing", frame_indices=invalid))
        with self.assertRaises(ValueError):
            next(vtf.iter_frames("missing", timestamps=range(0, 10**308, 10**307)))

    def ffmpeg_executable(self):
        try:
            import imageio_ffmpeg
        except ImportError:
            ffmpeg = shutil.which("ffmpeg")
            if not ffmpeg:
                self.skipTest("requires ffmpeg or the CLI build dependencies")
        else:
            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        return ffmpeg

    def test_real_variable_frame_rate_timestamps(self):
        ffmpeg = self.ffmpeg_executable()

        # Keep frames 0..9, 10, 12, 14, 16, 18 on the original 10 Hz clock.
        clip = self.root / "vfr.mp4"
        subprocess.run(
            [
                ffmpeg,
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=96x64:rate=10:duration=2",
                "-vf",
                "select='lt(n,10)+not(mod(n,2))'",
                "-fps_mode",
                "vfr",
                "-c:v",
                "libx264",
                "-g",
                "5",
                str(clip),
            ],
            check=True,
            timeout=30,
        )
        times = [0, 0.05, 0.9, 1, 1.01, 1.15, 1.2, 1.39, 1.8]
        frames = list(vtf.iter_frames(clip, timestamps=times))
        samples = list(vtf.iter_frame_samples(clip, timestamps=times))
        self.assertEqual([round(f.time_ms) for f in samples], [0, 100, 900, 1000, 1200, 1400, 1800])
        self.assertTrue(all(f.time_source == "timestamp" for f in samples))
        self.assertEqual([i for i, _ in frames], [0, 1, 9, 10, 11, 12, 14])
        count = vtf.extract_frames(
            clip,
            self.output,
            start_seconds=0.9,
            end_seconds=1.8,
            interval_seconds=0.1,
            filename_template="{frame}_{time_ms}",
        )
        self.assertEqual(count, 5)
        self.assertEqual(
            {p.stem for p in (self.output / "vfr").iterdir()},
            {"9_900", "10_1000", "11_1200", "12_1400", "13_1600"},
        )

    def test_batch_freezes_selection_and_validates_once(self):
        shutil.copyfile(self.video, self.source / "second.avi")
        indices = [0, 5]
        with patch.object(core, "Sampling", wraps=core.Sampling) as sampling:
            batch = vtf.iter_video_results(self.source, self.output, frame_indices=indices)
            sampling.assert_not_called()
            self.assertEqual(next(batch).saved, 2)
            indices.clear()
            self.assertEqual(next(batch).saved, 2)
            sampling.assert_called_once()
        with patch.object(core, "_validate_template", wraps=core._validate_template) as validate:
            self.assertEqual(
                self.cli(
                    self.source, "-o", self.output, "--overwrite", "--filename-template", "{frame}"
                ),
                0,
            )
            validate.assert_called_once()

    def test_slow_first_write_does_not_block_other_writers(self):
        from threading import Event

        fourth = Event()
        write = core._write_image

        def slow_first(path, *args):
            if path.stem == "frame_0000":
                self.assertTrue(fourth.wait(timeout=10))
            if path.stem == "frame_0003":
                fourth.set()
            write(path, *args)

        with patch.object(core, "_write_image", slow_first):
            count = vtf.extract_frames(self.video, self.output, 1, max_frames=4, workers=2)
        self.assertEqual(count, 4)
        for i, path in enumerate(sorted(self.dest.iterdir())):
            self.assertAlmostEqual(
                cv2.imdecode(np.fromfile(path, np.uint8), 1).mean(), i * 10, delta=2
            )

    def test_serial_writer_skips_thread_pool(self):
        with patch.object(core, "ThreadPoolExecutor") as pool:
            self.assertEqual(vtf.extract_frames(self.video, self.output, workers=1), 3)
            pool.assert_not_called()

    def test_writer_limit_scales_with_raw_image_size(self):
        self.assertEqual(core._write_limit(4, 1920 * 1080 * 3), 5)
        self.assertEqual(core._write_limit(8, 3840 * 2160 * 3), 5)
        self.assertEqual(core._write_limit(8, 7680 * 4320 * 3), 1)
        self.assertEqual(core._write_limit(4, 200 * 1024**2), 1)

    def test_large_frame_writer_releases_before_next_read(self):
        # A strided view exercises the 8K input budget without allocating 95 MiB.
        frame = np.broadcast_to(np.uint8(0), (4320, 7680, 3))
        completed = []

        def frames():
            for i in range(3):
                self.assertEqual(len(completed), i)
                yield i, frame, None

        def consume(path, image, params, resize):
            completed.append(path)

        with patch.object(core, "_write_image", consume):
            count = core._save_frames(frames(), self.root, "jpg", 95, 8, None, None, "clip")
        self.assertEqual(count, 3)

    def test_publish_retries_transient_windows_locks_only(self):
        locked = PermissionError("locked")
        locked.winerror = 5
        staging = Mock()
        with patch.object(core, "sleep") as sleep:
            staging.rename.side_effect = [locked, self.dest]
            core._publish_directory(staging, self.dest)
            sleep.assert_called_once()
            sleep.reset_mock()
            staging.rename.side_effect = locked
            with self.assertRaises(PermissionError):
                core._publish_directory(staging, self.dest)
            self.assertEqual(sleep.call_count, 3)
            sleep.reset_mock()
            self.dest.mkdir(parents=True)
            with self.assertRaises(PermissionError):
                core._publish_directory(staging, self.dest)
            sleep.assert_not_called()

    @patch("vidtoframes._sampling._MIN_PREVIEW_PIXELS", 1)
    def test_parallel_previews_match_serial_exports_including_last_candidate(self):
        for i, selection in enumerate(
            (
                dict(scene_threshold=0.03),
                dict(min_change=0.11, frame_indices=[0, 1, 3, 4, 12, 20, 21]),
                dict(scene_threshold=0.1, timestamps=[0, 0.04, 0.3, 0.68, 0.88]),
                dict(min_change=0.7, frame_indices=[4]),
            )
        ):
            expected = {f"{idx}.png" for idx, _ in vtf.iter_frames(self.video, **selection)}
            outputs = []
            for workers in (1, 4):
                root = self.output / f"{i}-{workers}"
                n = vtf.extract_frames(
                    self.video,
                    root,
                    workers=workers,
                    image_format="png",
                    filename_template="{frame}",
                    **selection,
                )
                self.assertEqual(n, len(expected))
                outputs.append({p.name: p.read_bytes() for p in (root / "clip").iterdir()})
            self.assertEqual(set(outputs[0]), expected)
            self.assertEqual(outputs[0], outputs[1])

    def test_preview_overlaps_decode_and_propagates_failure(self):
        from threading import Event

        from vidtoframes import _sampling

        decoded = Event()
        image = np.zeros((360, 640, 3), np.uint8)

        def preview(frame):
            self.assertTrue(decoded.wait(timeout=10))
            raise cv2.error("thumbnail failed")

        with (
            patch.object(cv2, "VideoCapture") as capture,
            patch.object(_sampling, "_preview", preview),
        ):
            cap = capture.return_value
            cap.grab.side_effect = [True, True, False]

            def second():
                decoded.set()
                return True, image

            cap.retrieve.side_effect = lambda: (
                second() if cap.retrieve.call_count == 2 else (True, image)
            )
            with self.assertRaisesRegex(cv2.error, "thumbnail failed"):
                vtf.extract_frames(self.video, self.output, scene_threshold=0.1)
            cap.release.assert_called_once()
        self.assertFalse(self.dest.exists())

    def test_filtered_limits_and_streams_do_not_prefetch(self):
        from vidtoframes import _sampling

        with (
            patch.object(_sampling, "ThreadPoolExecutor") as pool,
            patch.object(cv2, "VideoCapture") as capture,
        ):
            cap = capture.return_value
            cap.grab.side_effect = [True, True]
            cap.retrieve.return_value = True, np.zeros((360, 640, 3), np.uint8)
            frames = vtf.iter_frames(self.video, scene_threshold=0.1)
            next(frames)
            frames.close()
            self.assertEqual(cap.grab.call_count, 1)
            vtf.extract_frames(self.video, self.output, scene_threshold=0.1, max_frames=1)
            self.assertEqual(cap.grab.call_count, 2)
            pool.assert_not_called()

    def test_small_exports_use_synchronous_previews(self):
        with patch("vidtoframes._sampling.ThreadPoolExecutor") as pool:
            count = vtf.extract_frames(self.video, self.output, scene_threshold=0.03)
            self.assertGreater(count, 1)
            pool.assert_not_called()

    def test_cli_reports_short_reads_only_after_unexpected_eof(self):
        for flags, length, warn in [
            ([], 100, True),
            (["--max-frames", "1"], 100, False),
            (["--frame-indices", "1"], 100, False),
            (["--end-seconds", "0.04"], 100, False),
            (["--end-seconds", "3"], 100, True),
            ([], float("nan"), False),
            ([], 0, False),
            ([], 6, False),
        ]:
            with (
                self.subTest(flags=flags, length=length),
                patch.object(cv2, "VideoCapture") as capture,
            ):
                cap = capture.return_value
                cap.grab.side_effect = [True] * 4 + [False]
                cap.get.side_effect = lambda key: (
                    length if key == cv2.CAP_PROP_FRAME_COUNT else (cap.grab.call_count - 1) * 40
                )
                cap.retrieve.return_value = True, np.zeros((4, 4, 3), np.uint8)
                self.assertEqual(
                    self.cli(self.video, "-o", self.output, "--overwrite", "--no-progress", *flags),
                    0,
                )
                self.assertEqual("ended early" in self.stderr.getvalue(), warn)
                if warn:
                    self.assertIn(
                        "Read 4 of 100 reported frames. Saved 1 images", self.stderr.getvalue()
                    )
                self.assertEqual(len(list(self.dest.iterdir())), 1)

    def test_truncated_avi_warns_and_preserves_decoded_images(self):
        data = self.video.read_bytes()
        # Cut between MJPEG chunks, leaving the original AVI header intact.
        start = data.index(b"movi") + 4
        for _ in range(10):
            size = int.from_bytes(data[start + 4 : start + 8], "little")
            start += 8 + size + size % 2
        self.video.write_bytes(data[:start])
        # Some readers require the trailing idx1 chunk even to open an AVI.
        cap = cv2.VideoCapture(str(self.video))
        try:
            opened = cap.isOpened()
        finally:
            cap.release()
        code = self.cli(self.video, "-o", self.output, "-i", 1, "--progress")
        if opened:
            self.assertEqual(code, 0)
            self.assertIn("Read 10 of 23 reported frames", self.stderr.getvalue())
            self.assertEqual(len(list(self.dest.iterdir())), 10)
        else:
            self.assertEqual(code, 1)
            self.assertFalse(self.dest.exists())
            self.assertNotIn("ended early", self.stderr.getvalue())
        self.assertEqual(
            self.cli(self.video, "-o", self.root / "missing", "--frame-indices", 0, 20), 1
        )
        self.assertFalse((self.root / "missing" / "clip").exists())

    def test_resize_limits_before_capture_and_before_allocation(self):
        with patch.object(cv2, "VideoCapture") as capture:
            for size in (2**31, 10**400):
                with self.assertRaises(ValueError):
                    next(vtf.iter_frames(self.video, width=size))
                with self.assertRaises(SystemExit) as error:
                    self.cli(self.video, "--height", size)
                self.assertEqual(error.exception.code, 2)
            capture.assert_not_called()
        with patch.object(cv2, "resize") as resize:
            with self.assertRaisesRegex(ValueError, "scaled dimensions"):
                vtf.extract_frames(self.video, self.output, height=2**31 - 1)
            resize.assert_not_called()
        self.assertFalse(self.dest.exists())

    def test_sample_metadata_matches_filtered_stream_and_rgb_resize(self):
        options = dict(
            start_seconds=0.04,
            end_seconds=0.7,
            frame_interval=2,
            width=16,
            color_order="rgb",
            min_change=0.11,
            max_frames=3,
        )
        expected = list(vtf.iter_frames(self.video, **options))
        actual = list(vtf.iter_frame_samples(self.video, **options))
        self.assertEqual(len(actual), 3)
        for sample, (i, image) in zip(actual, expected, strict=True):
            self.assertIsInstance(sample, vtf.FrameSample)
            self.assertEqual(sample.index, i)
            self.assertAlmostEqual(sample.time_ms, i * 40)
            self.assertIn(sample.time_source, ("timestamp", "fps"))
            np.testing.assert_array_equal(sample.image, image)

    def test_samples_track_clock_fallback_and_missing_time(self):
        for fps, source, last in [(25, "fps", 110), (0, "unavailable", None)]:
            with patch.object(cv2, "VideoCapture") as capture:
                cap = capture.return_value
                cap.grab.side_effect = [True] * 4
                cap.get.side_effect = [500, 530, 530, fps]
                cap.retrieve.return_value = True, np.zeros((2, 2, 3), np.uint8)
                samples = vtf.iter_frame_samples(self.video, frame_indices=[1, 3])
                capture.assert_not_called()
                first = next(samples)
                self.assertEqual((first.time_ms, first.time_source), (30, "timestamp"))
                self.assertEqual(cap.grab.call_count, 2)
                final = next(samples)
                self.assertEqual((final.time_ms, final.time_source), (last, source))
                samples.close()
                cap.release.assert_called_once()

    def test_samples_require_time_only_for_time_selection(self):
        for options in ({}, dict(timestamps=[0]), dict(end_seconds=1), dict(interval_seconds=1)):
            with patch.object(cv2, "VideoCapture") as capture:
                cap = capture.return_value
                cap.get.return_value = float("nan")
                cap.grab.side_effect = [True, False]
                cap.retrieve.return_value = True, np.zeros((2, 2, 3), np.uint8)
                frames = vtf.iter_frame_samples(self.video, **options)
                if options:
                    with self.assertRaises(OSError):
                        next(frames)
                else:
                    (sample,) = frames
                    self.assertEqual((sample.time_ms, sample.time_source), (None, "unavailable"))
                cap.release.assert_called_once()

    def assert_sparse_reads(self, clip, targets):
        expected = list(vtf.iter_frames(clip, frame_indices=targets))
        index = vtf.FrameIndex()
        for _ in range(2):
            actual = list(vtf.iter_frames(clip, frame_indices=targets, frame_index=index))
            self.assertEqual([i for i, _ in actual], targets)
            for (_, image), (_, ref) in zip(actual, expected, strict=True):
                np.testing.assert_array_equal(image, ref)
        count = vtf.extract_frames(
            clip,
            self.output,
            frame_indices=targets,
            frame_index=index,
            image_format="png",
            filename_template="{frame}",
        )
        self.assertEqual(count, len(targets))
        for i, image in expected:
            np.testing.assert_array_equal(
                cv2.imread(str(self.output / clip.stem / f"{i}.png")), image
            )

    def test_real_seek_with_misleading_average_frame_rate(self):
        # Keep the 30 fps average while alternating 30, 60, 30, 15 and 30 fps.
        # Position and nominal time can both look right on a wrong direct seek.
        ffmpeg = self.ffmpeg_executable()
        clip = self.root / "variable.mp4"
        subprocess.run(
            [
                ffmpeg,
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=96x64:rate=60:duration=60",
                "-vf",
                "select='if(between(n,600,959),1,if(between(n,1920,2639),not(mod(n,4)),not(mod(n,2))))'",
                "-fps_mode",
                "vfr",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-sc_threshold",
                "0",
                "-g",
                "60",
                "-video_track_timescale",
                "15360",
                str(clip),
            ],
            check=True,
            timeout=60,
        )
        equal = self.root / "equal.mp4"
        subprocess.run(
            [
                ffmpeg,
                "-loglevel",
                "error",
                "-i",
                str(clip),
                "-c:v",
                "copy",
                "-bsf:v",
                "setts=pts=PTS:dts=DTS:duration=512",
                str(equal),
            ],
            check=True,
            timeout=30,
        )
        self.assertAlmostEqual(vtf.video_info(equal).fps, 30, delta=0.05)
        self.assert_sparse_reads(equal, [0, 600, 750, 900, 1799])

    def test_real_seek_after_non_keyframe_cut(self):
        ffmpeg = self.ffmpeg_executable()
        clip = self.root / "long.mp4"
        cut = self.root / "cut.mp4"
        subprocess.run(
            [
                ffmpeg,
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=96x64:rate=30:duration=21",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-sc_threshold",
                "0",
                "-g",
                "60",
                str(clip),
            ],
            check=True,
            timeout=30,
        )
        subprocess.run(
            [
                ffmpeg,
                "-loglevel",
                "error",
                "-i",
                str(clip),
                "-ss",
                "3.9",
                "-c:v",
                "copy",
                "-copyinkf",
                str(cut),
            ],
            check=True,
            timeout=30,
        )
        targets = [300, 301, 482]
        # A non-keyframe start can end decoding before the next keyframe
        # on some backends. Establish reachability independently of our API.
        cap = cv2.VideoCapture(str(cut))
        try:
            reachable = all(cap.grab() for _ in range(targets[-1] + 1))
        finally:
            cap.release()
        if reachable:
            self.assert_sparse_reads(cut, targets)
        else:
            options = dict(frame_indices=targets, frame_index=vtf.FrameIndex())
            with self.assertRaises(OSError):
                list(vtf.iter_frames(cut, **options))
            with self.assertRaises(OSError):
                vtf.extract_frames(cut, self.output, **options)
            self.assertFalse((self.output / cut.stem).exists())
            # Still exercise real sparse reads on the original intact video.
            self.assert_sparse_reads(clip, targets)

    def test_defaults_match_original_read_and_write(self):
        self.assertEqual(vtf.extract_frames(self.video, self.output), 3)
        cap = cv2.VideoCapture(str(self.video))
        self.addCleanup(cap.release)
        for index in range(23):
            ok, frame = cap.read()
            self.assertTrue(ok)
            if index % 10 == 0:
                expected = self.root / "expected.jpg"
                self.assertTrue(cv2.imwrite(str(expected), frame))
                path = self.dest / f"frame_{index // 10:04d}.jpg"
                self.assertEqual(path.read_bytes(), expected.read_bytes())

    def test_png_start_interval_limit_and_unicode(self):
        video = self.video.rename(self.source / "旅行 片段.avi")
        self.assertEqual(
            self.cli(
                video,
                "-o",
                self.output,
                "-f",
                "png",
                "--start-frame",
                3,
                "-i",
                4,
                "--max-frames",
                3,
            ),
            0,
        )
        files = sorted((self.output / video.stem).iterdir())
        self.assertEqual([p.name for p in files], [f"frame_{i:04d}.png" for i in range(3)])
        for path, index in zip(files, [3, 7, 11]):
            frame = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
            self.assertEqual(frame.shape, (48, 64, 3))
            self.assertAlmostEqual(frame.mean(), index * 10, delta=2)

    def test_fractional_seconds_anchor_at_start_without_drift(self):
        # At 25 fps the first frame at or after each 100 ms is 3, 5, 8... frames later.
        self.assertEqual(
            self.cli(
                self.video,
                "-o",
                self.output,
                "--interval-seconds",
                0.1,
                "--start-frame",
                2,
                "--max-frames",
                5,
            ),
            0,
        )
        files = sorted(self.dest.glob("*.jpg"))
        self.assertEqual(len(files), 5)
        for path, index in zip(files, [2, 5, 7, 10, 12]):
            image = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
            self.assertAlmostEqual(image.mean(), index * 10, delta=2)

    def test_variable_timestamps_skip_missed_deadlines(self):
        cap = Mock()
        cap.get.side_effect = [700, 740, 810, 890, 1150, 1160, 1200]
        cap.grab.side_effect = [True] * 7 + [False]
        cap.retrieve.return_value = True, np.zeros((4, 4, 3), np.uint8)
        with patch.object(cv2, "VideoCapture", return_value=cap):
            self.assertEqual(
                [i for i, _ in vtf.iter_frames(self.video, interval_seconds=0.1)], [0, 2, 4, 6]
            )

    def test_fps_fallback_and_missing_clock(self):
        with patch.object(cv2, "VideoCapture") as capture:
            cap = capture.return_value
            cap.retrieve.return_value = True, np.zeros((4, 4, 3), np.uint8)
            cap.get.side_effect = lambda key: 25 if key == cv2.CAP_PROP_FPS else 0
            frames = vtf.iter_frames(self.video, interval_seconds=0.1, max_frames=4)
            self.assertEqual([i for i, _ in frames], [0, 3, 5, 8])
            cap.get.side_effect = [float("nan"), 0]
            with self.assertRaisesRegex(OSError, "FPS"):
                next(vtf.iter_frames(self.video, interval_seconds=1))

    def test_time_sampling_never_duplicates_a_frame(self):
        self.assertEqual(vtf.extract_frames(self.video, self.output, interval_seconds=0.001), 23)

    def test_time_options_are_mutually_exclusive(self):
        with self.assertRaises(SystemExit) as error:
            self.cli(self.video, "-i", 10, "--interval-seconds", 1)
        self.assertEqual(error.exception.code, 2)
        with self.assertRaises(ValueError):
            vtf.extract_frames(self.video, self.output, 10, interval_seconds=1)

    def test_parallel_and_serial_match(self):
        serial = self.root / "serial"
        self.assertEqual(vtf.extract_frames(self.video, serial, 1, workers=1), 23)
        self.assertEqual(vtf.extract_frames(self.video, self.output, 1, workers=2), 23)
        for i in range(23):
            name = f"frame_{i:04d}.jpg"
            self.assertEqual((self.dest / name).read_bytes(), (serial / "clip" / name).read_bytes())

    def test_only_retrieves_requested_frames_and_stops_early(self):
        with patch.object(cv2, "VideoCapture") as capture:
            cap = capture.return_value
            cap.retrieve.return_value = True, np.zeros((4, 4, 3), np.uint8)
            cap.grab.side_effect = [True] * 11
            self.assertEqual(vtf.extract_frames(self.video, self.output, max_frames=2), 2)
            self.assertEqual(cap.retrieve.call_count, 2)
            self.assertEqual(cap.grab.call_count, 11)
            cap.release.assert_called_once()

    def test_overwrite_preserves_other_files(self):
        self.dest.mkdir(parents=True)
        old = self.dest / "frame_0000.jpg"
        old.write_bytes(b"old")
        extra = self.dest / "notes.txt"
        extra.write_text("keep")
        with self.assertRaises(FileExistsError):
            vtf.extract_frames(self.video, self.output)
        self.assertEqual(old.read_bytes(), b"old")
        self.assertEqual(self.cli(self.video, "-o", self.output, "--overwrite"), 0)
        self.assertNotEqual(old.read_bytes(), b"old")
        self.assertEqual(extra.read_text(), "keep")

    def test_failed_encode_does_not_publish_partial_results(self):
        self.dest.mkdir(parents=True)
        old = self.dest / "frame_0000.jpg"
        old.write_bytes(b"old")
        with (
            patch.object(cv2, "imencode", return_value=(False, None)),
            self.assertRaisesRegex(OSError, "encode"),
        ):
            vtf.extract_frames(self.video, self.output, overwrite=True)
        self.assertEqual(old.read_bytes(), b"old")
        self.assertEqual(list(self.output.iterdir()), [self.dest])

    def test_unreadable_or_empty_capture_releases_resources(self):
        for opened in [False, True]:
            cap = Mock()
            cap.isOpened.return_value = opened
            cap.grab.return_value = False
            with patch.object(cv2, "VideoCapture", return_value=cap):
                with self.assertRaises(OSError):
                    vtf.extract_frames(self.video, self.output)
                cap.release.assert_called_once()
            self.assertFalse(self.dest.exists())

    def test_start_beyond_last_frame(self):
        self.assertEqual(self.cli(self.video, "-o", self.output, "--start-frame", 23), 1)
        self.assertFalse(self.dest.exists())

    def test_recursive_mirrors_subdirectories(self):
        nested = self.source / "sub"
        nested.mkdir()
        shutil.copyfile(self.video, nested / self.video.name)
        (self.source / "ignored.txt").touch()
        (self.source / "directory.mp4").mkdir()
        self.assertEqual(self.cli(self.source, "-o", self.output, "-r"), 0)
        self.assertTrue((self.output / "sub" / "clip" / "frame_0000.jpg").is_file())
        self.assertIn("6 frames", self.stdout.getvalue())

    def test_conflicts_never_overwrite_each_other(self):
        (self.source / "CLIP.mov").touch()
        self.assertEqual(self.cli(self.source, "-o", self.output, "--overwrite"), 1)
        self.assertIn("2 failed", self.stdout.getvalue())
        self.assertFalse(self.dest.exists())

    def test_batch_continues_on_write_error(self):
        bad = self.source / "bad.avi"
        shutil.copyfile(self.video, bad)
        write = core._write_image

        def fail_once(path, frame, params, resize):
            if not failures:
                failures.append(path)
                raise OSError("disk full")
            write(path, frame, params, resize)

        failures = []
        with patch.object(core, "_write_image", side_effect=fail_once):
            self.assertEqual(self.cli(self.source, "-o", self.output, "-j", 1), 1)
        self.assertFalse((self.output / "bad").exists())
        self.assertIn("disk full", self.stderr.getvalue())
        self.assertIn("1 failed, 3 frames", self.stdout.getvalue())
        self.assertTrue(self.dest.exists())

    def test_legacy_imports_share_the_public_implementation(self):
        self.assertIs(legacy.extract_frames, vtf.extract_frames)
        self.assertIs(legacy.process_video_directory, vtf.process_video_directory)
        self.assertIs(legacy.main, main)
        self.assertEqual(legacy.__version__, vtf.__version__)

    def test_package_entry_point(self):
        result = subprocess.run(
            [sys.executable, "-m", "vidtoframes", "--version"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(result.stdout.strip(), f"VidToFrames {vtf.__version__}")

    def test_script_without_arguments(self):
        (self.source / "nested").mkdir()
        shutil.copyfile(self.video, self.source / "nested" / self.video.name)
        result = subprocess.run(
            [sys.executable, legacy.__file__], cwd=self.root, capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(list(self.dest.glob("*.jpg"))), 3)
        self.assertFalse((self.output / "nested").exists())

    def test_retrieve_error_does_not_publish_partial_results(self):
        cap = Mock()
        cap.retrieve.side_effect = [(True, np.zeros((4, 4, 3), np.uint8)), (False, None)]
        with (
            patch.object(cv2, "VideoCapture", return_value=cap),
            self.assertRaisesRegex(OSError, "frame 10"),
        ):
            vtf.extract_frames(self.video, self.output)
        cap.release.assert_called_once()
        self.assertFalse(self.dest.exists())

    def test_quality_reaches_jpeg_encoder(self):
        with patch.object(cv2, "imencode", wraps=cv2.imencode) as encode:
            self.assertEqual(
                self.cli(self.video, "-o", self.output, "--jpeg-quality", 72, "--max-frames", 1), 0
            )
            self.assertEqual(encode.call_args.args[2], [cv2.IMWRITE_JPEG_QUALITY, 72])

    def test_resize_preserves_aspect_ratio_and_supports_exact_sizes(self):
        for options, expected in [
            ({"width": 32}, (24, 32)),
            ({"height": 96}, (96, 128)),
            ({"width": 32, "height": 32}, (24, 32)),
            ({"width": 1, "height": 1}, (1, 1)),
            ({"width": 17, "height": 32, "resize_mode": "stretch"}, (32, 17)),
        ]:
            with self.subTest(options=options):
                count = vtf.extract_frames(
                    self.video, self.output, workers=1, overwrite=True, **options
                )
                self.assertEqual(count, 3)
                image = cv2.imread(str(self.dest / "frame_0001.jpg"))
                self.assertEqual(image.shape[:2], expected)

    def test_time_sampling_with_centered_padding(self):
        code = self.cli(
            self.video,
            "-o",
            self.output,
            "--interval-seconds",
            "0.4",
            "--width",
            32,
            "--height",
            33,
            "--resize-mode",
            "pad",
            "-f",
            "png",
        )
        self.assertEqual(code, 0)
        image = cv2.imread(str(self.dest / "frame_0001.png"))
        self.assertEqual(image.shape, (33, 32, 3))
        self.assertFalse(image[:4].any())
        self.assertFalse(image[-5:].any())
        self.assertAlmostEqual(image[4:-5].mean(), 100, delta=2)

    def test_resize_skips_unchanged_dimensions(self):
        with patch.object(cv2, "resize") as resize:
            vtf.extract_frames(self.video, self.output, width=64)
            resize.assert_not_called()

    def test_exact_modes_require_both_dimensions(self):
        for mode in ("pad", "stretch"):
            with self.assertRaises(ValueError):
                vtf.extract_frames(self.video, self.output, width=20, resize_mode=mode)
        self.assertFalse(self.output.exists())

    def test_progress_defaults_to_terminal_and_can_be_disabled(self):
        for flags, active in [((), True), (("--no-progress",), False)]:
            stream = io.StringIO()
            with (
                patch.object(stream, "isatty", return_value=True),
                redirect_stderr(stream),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(
                    main([str(self.video), "-o", str(self.output), "--overwrite", *flags]), 0
                )
            self.assertEqual("100%" in stream.getvalue(), active)
            if active:
                self.assertIn("\r", stream.getvalue())
                self.assertTrue(stream.getvalue().endswith("\n"))

    def test_progress_respects_sampling_limits_and_output_streams(self):
        self.assertEqual(
            self.cli(
                self.video,
                "-o",
                self.output,
                "--interval-seconds",
                "0.1",
                "--start-frame",
                2,
                "--max-frames",
                3,
                "--progress",
            ),
            0,
        )
        self.assertIn("0/8 frames", self.stderr.getvalue())
        self.assertIn("100% 8/8 frames", self.stderr.getvalue())
        self.assertNotIn("\r", self.stderr.getvalue())
        self.assertNotIn("ETA", self.stdout.getvalue())
        self.assertIn("Saved 3 frames", self.stdout.getvalue())
        self.assertEqual(self.cli(self.video, "-o", self.output, "--overwrite"), 0)
        self.assertEqual(self.stderr.getvalue(), "")

    def test_progress_eta_and_throttling(self):
        stream = io.StringIO()
        with (
            redirect_stderr(stream),
            patch.object(core, "perf_counter", side_effect=[0, 0.2, 2, 4]),
        ):
            bar = core._Progress(100)
            bar.update(5)
            bar.update(50)
            bar.finish(True)
        self.assertNotIn("5/100", stream.getvalue())
        self.assertIn("50% 50/100 frames ETA 00:00:02 25.0 fps", stream.getvalue())
        self.assertEqual(len(stream.getvalue().splitlines()), 3)

    def test_progress_handles_missing_or_inaccurate_metadata(self):
        cap = Mock()
        cap.get.return_value = float("nan")
        self.assertIsNone(core._estimated_frames(cap, 0, 10, None, None))
        cap.get.return_value = 100
        self.assertEqual(core._estimated_frames(cap, 5, 10, None, 3), 26)
        for total in [None, 2]:
            stream = io.StringIO()
            with redirect_stderr(stream), patch.object(core, "perf_counter", side_effect=[0, 1]):
                bar = core._Progress(total)
                bar.update(10)
                bar.finish(False)
            self.assertIn("10 frames 10.0 fps", stream.getvalue())
            self.assertNotIn("ETA", stream.getvalue())
            self.assertNotIn("100%", stream.getvalue())

    def test_progress_does_not_finish_before_writes_succeed(self):
        with patch.object(core, "_write_image", side_effect=OSError("write failed")):
            self.assertEqual(self.cli(self.video, "-o", self.output, "--progress"), 1)
        self.assertIn("write failed", self.stderr.getvalue())
        self.assertNotIn("100%", self.stderr.getvalue())

    def test_no_input_and_empty_directory(self):
        missing = self.root / "missing"
        self.assertEqual(self.cli(missing, "-o", self.output), 1)
        missing.mkdir()
        self.assertEqual(self.cli(missing, "-o", self.output), 1)
        self.assertFalse(self.output.exists())

    def test_version_exits_without_processing_input(self):
        with self.assertRaises(SystemExit) as result:
            self.cli("--version")
        self.assertEqual(result.exception.code, 0)
        self.assertEqual(self.stdout.getvalue().strip(), f"VidToFrames {vtf.__version__}")
        self.assertEqual(self.stderr.getvalue(), "")

    def test_help_explains_implicit_defaults(self):
        with self.assertRaises(SystemExit) as result:
            self.cli("--help")
        self.assertEqual(result.exception.code, 0)
        help_text = " ".join(self.stdout.getvalue().split())
        self.assertIn("default: 10", help_text)
        self.assertIn("terminals only", help_text)
        self.assertNotIn("default: None", help_text)

    def test_invalid_options_exit_two_before_opening(self):
        for option, value in [
            ("-i", 0),
            ("--interval-seconds", 0),
            ("--interval-seconds", "nan"),
            ("--interval-seconds", "inf"),
            ("-j", -1),
            ("--start-frame", -1),
            ("--max-frames", 0),
            ("--width", 0),
            ("--height", -10),
            ("--resize-mode", "pad"),
            ("-f", "gif"),
            ("--jpeg-quality", 101),
        ]:
            with self.subTest(option=option), self.assertRaises(SystemExit) as exc:
                self.cli(self.video, "-o", self.output, option, value)
            self.assertEqual(exc.exception.code, 2)
        self.assertFalse(self.output.exists())

    def test_time_window_is_half_open_and_anchored_to_requested_start(self):
        options = dict(start_seconds=0.05, end_seconds=0.32)
        samples = vtf.iter_frames(self.video, interval_seconds=0.1, **options)
        self.assertEqual([i for i, _ in samples], [2, 4, 7])
        samples = vtf.iter_frames(self.video, 2, **options)
        self.assertEqual([i for i, _ in samples], [2, 4, 6])
        self.assertEqual(
            self.cli(
                self.video,
                "-o",
                self.output,
                "--start-seconds",
                0.05,
                "--end-seconds",
                0.32,
                "-i",
                2,
            ),
            0,
        )
        self.assertEqual(len(list(self.dest.iterdir())), 3)

    def test_exact_targets_and_coincident_deadlines(self):
        for options in (dict(frame_indices=[0, 2, 22]), dict(timestamps=[0, 0.05, 0.07, 0.88])):
            self.assertEqual([i for i, _ in vtf.iter_frames(self.video, **options)], [0, 2, 22])
        self.assertEqual(
            self.cli(self.video, "-o", self.output, "--timestamps", 0.01, 0.04, 0.2), 0
        )
        self.assertEqual(len(list(self.dest.iterdir())), 2)

    def test_explicit_frames_stop_without_clock_or_extra_reads(self):
        with patch.object(cv2, "VideoCapture") as capture:
            cap = capture.return_value
            cap.grab.side_effect = [True] * 4
            cap.retrieve.return_value = True, np.zeros((4, 4, 3), np.uint8)
            self.assertEqual(
                [i for i, _ in vtf.iter_frames(self.video, frame_indices=[1, 3])], [1, 3]
            )
            self.assertEqual(cap.retrieve.call_count, 2)
            cap.get.assert_not_called()
            cap.release.assert_called_once()

    def test_unreachable_targets_leave_no_partial_output(self):
        for options in (
            dict(frame_indices=[1, 23]),
            dict(timestamps=[0, 1]),
            dict(start_seconds=1),
            dict(start_seconds=0.01, end_seconds=0.02),
        ):
            with self.subTest(options=options), self.assertRaises(OSError):
                vtf.extract_frames(self.video, self.output, **options)
            self.assertFalse(self.dest.exists())
        self.assertEqual(
            vtf.extract_frames(self.video, self.output, frame_indices=[1, 23], max_frames=1), 1
        )

    def test_invalid_targets_rejected_before_open(self):
        for options in (
            dict(frame_indices=[]),
            dict(frame_indices=[1, 1]),
            dict(frame_indices=[1.2]),
            dict(timestamps=[-1]),
            dict(timestamps=[float("nan")]),
            dict(timestamps="1"),
            dict(start_seconds=0.3, end_seconds=0.3),
            dict(start_seconds=0.1, start_frame=1),
            dict(frame_indices=[2], end_seconds=0.2),
            dict(timestamps=[0.2], frame_interval=1),
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                next(vtf.iter_frames("missing", **options))
        with self.assertRaises(SystemExit) as exc:
            self.cli(self.video, "--frame-indices", 1, 0)
        self.assertEqual(exc.exception.code, 2)

    def test_video_info_matches_cli_without_export(self):
        info = vtf.video_info(self.video)
        self.assertEqual(info, vtf.VideoInfo(64, 48, 25, 23, 23 / 25))
        self.assertEqual(self.cli(self.video, "--info", "-o", self.output), 0)
        self.assertEqual(json.loads(self.stdout.getvalue()), vars(info))
        self.assertFalse(self.output.exists())

    def test_missing_properties_are_null_and_capture_is_closed(self):
        with patch.object(cv2, "VideoCapture") as capture:
            cap = capture.return_value
            cap.get.side_effect = [0, float("nan"), -1, float("inf")]
            self.assertEqual(
                vtf.video_info(self.video), vtf.VideoInfo(None, None, None, None, None)
            )
            cap.grab.assert_not_called()
            cap.release.assert_called_once()
        self.assertEqual(self.cli(self.source, "--info"), 1)

    def test_filename_template_uses_absolute_source_time_and_export_order(self):
        code = self.cli(
            self.video,
            "-o",
            self.output,
            "--start-frame",
            3,
            "-i",
            5,
            "--max-frames",
            2,
            "-f",
            "png",
            "--filename-template",
            "{video}_{index:02d}_第{frame}帧_{time_ms}",
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            sorted(p.name for p in self.dest.iterdir()),
            ["clip_00_第3帧_120.png", "clip_01_第8帧_320.png"],
        )

    def test_invalid_templates_do_not_create_files(self):
        for template in (
            "../{index}",
            r"C:\{frame}",
            "{video}",
            "{frame!r}",
            "{frame.x}",
            "{index:{frame}}",
            "{frame:099d}",
            "{video[0]}{index}",
            "{index",
            "",
        ):
            with self.subTest(template=template), self.assertRaises(ValueError):
                vtf.extract_frames(self.video, self.output, filename_template=template)
        self.assertFalse(self.output.exists())

    def test_template_without_time_does_not_require_fps(self):
        with patch.object(cv2, "VideoCapture") as capture:
            cap = capture.return_value
            cap.retrieve.return_value = True, np.zeros((4, 4, 3), np.uint8)
            vtf.extract_frames(
                self.video, self.output, frame_indices=[1], filename_template="{frame}"
            )
            cap.get.assert_not_called()
            self.assertTrue((self.dest / "1.jpg").is_file())

    def test_change_comparison_uses_last_kept_or_previous_candidate(self):
        values = [0, 0, 15, 30, 45, 180, 180, 0]
        for options, expected in [
            (dict(frame_interval=1, min_change=0.1), [0, 3, 5, 7]),
            (dict(scene_threshold=0.1), [0, 5, 7]),
        ]:
            with self.subTest(options=options), patch.object(cv2, "VideoCapture") as capture:
                cap = capture.return_value
                cap.grab.side_effect = [True] * len(values) + [False]
                cap.retrieve.side_effect = [
                    (True, np.full((48, 64, 3), v, np.uint8)) for v in values
                ]
                indices = []
                for i, image in vtf.iter_frames(self.video, **options):
                    indices.append(i)
                    image[:] = 255
                self.assertEqual(indices, expected)

    def test_change_filter_counts_only_outputs_and_handles_rejected_last_target(self):
        self.assertEqual(
            self.cli(
                self.video,
                "-i",
                1,
                "--min-change",
                0.1,
                "--max-frames",
                3,
                "--filename-template",
                "{frame}",
                "-o",
                self.output,
            ),
            0,
        )
        self.assertEqual(sorted(p.name for p in self.dest.iterdir()), ["0.jpg", "3.jpg", "6.jpg"])
        frames = vtf.iter_frames(self.video, frame_indices=[0, 1, 2], min_change=0.5)
        self.assertEqual([i for i, _ in frames], [0])

    def test_change_threshold_validation(self):
        for opts in (
            dict(min_change=0),
            dict(scene_threshold=1.01),
            dict(min_change=float("nan")),
            dict(scene_threshold=0.1, min_change=0.2),
        ):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                next(vtf.iter_frames(self.video, **opts))

    def test_filters_are_opt_in(self):
        with patch.object(cv2, "norm") as norm, patch.object(cv2, "resize") as resize:
            self.assertEqual([i for i, _ in vtf.iter_frames(self.video)], [0, 10, 20])
            norm.assert_not_called()
            resize.assert_not_called()

    def test_explicit_targets_snapshot_caller_list(self):
        indices = [0, 2]
        frames = vtf.iter_frames(self.video, frame_indices=indices)
        self.assertEqual(next(frames)[0], 0)
        indices.clear()
        self.assertEqual([i for i, _ in frames], [2])

    def test_fps_fallback_does_not_accumulate_roundoff(self):
        from vidtoframes._sampling import Clock

        class Capture:
            def get(self, key):
                return 30 if key == cv2.CAP_PROP_FPS else float("nan")

        clock = Clock()
        cap = Capture()
        for _ in range(216001):
            ms = clock.read(cap)
        self.assertAlmostEqual(ms, 7200000, places=7)

    def test_mixed_clock_and_template_share_sampling_decisions(self):
        for template in (None, "{frame}_{time_ms}"):
            with patch.object(cv2, "VideoCapture") as capture:
                cap = capture.return_value
                cap.grab.side_effect = [True] * 6 + [False]
                cap.get.side_effect = [500, 500, 25]
                cap.retrieve.return_value = True, np.zeros((4, 4, 3), np.uint8)
                self.assertEqual(
                    vtf.extract_frames(
                        self.video,
                        self.output,
                        start_frame=2,
                        interval_seconds=0.1,
                        filename_template=template,
                        overwrite=True,
                    ),
                    2,
                )
        self.assertTrue((self.dest / "5_200.jpg").is_file())

    def test_boolean_dimensions_are_invalid(self):
        with self.assertRaises(ValueError):
            next(vtf.iter_frames(self.video, width=True))

    def test_rgb_stream_is_contiguous_and_opt_in(self):
        bgr = np.full((4, 6, 3), [10, 20, 30], np.uint8)
        with patch.object(cv2, "VideoCapture") as capture:
            capture.return_value.retrieve.return_value = True, bgr
            for order, channels in [("bgr", [10, 20, 30]), ("rgb", [30, 20, 10])]:
                frames = list(vtf.iter_frames(self.video, width=3, color_order=order, max_frames=1))
                image = frames[0][1]
                self.assertEqual(image.shape, (2, 3, 3))
                self.assertTrue(image.flags.c_contiguous)
                self.assertEqual(image[0, 0].tolist(), channels)
        with self.assertRaises(ValueError):
            next(vtf.iter_frames(self.video, color_order="other"))

    def test_structured_batch_is_lazy_and_silent_and_continues_on_error(self):
        later = self.source / "later.avi"
        shutil.copyfile(self.video, later)
        self.dest.mkdir(parents=True)
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            results = vtf.iter_video_results(self.source, self.output, frame_indices=[0, 15])
            first = next(results)
            self.assertEqual(first.video, self.video)
            self.assertEqual(first.saved, 0)
            self.assertIn("already exists", first.error)
            self.assertFalse((self.output / "later").exists())
            self.assertEqual(
                list(results), [vtf.VideoResult(later, self.output / "later", 2, None)]
            )
        self.assertEqual(out.getvalue(), "")

    def test_structured_batch_preserves_recursive_collision_checks(self):
        nested = self.source / "sub"
        nested.mkdir()
        (nested / "clip.MOV").touch()
        (nested / "clip.avi").touch()
        results = list(vtf.iter_video_results(self.source, self.output, recursive=True))
        self.assertEqual([r.saved for r in results], [3, 0, 0])
        self.assertTrue(all("Multiple videos" in r.error for r in results[1:]))
        self.assertFalse((self.output / "sub").exists())

    def test_public_package_contract(self):
        import inspect

        expected = {
            "iter_frames": ["video_path", "frame_interval"],
            "iter_frame_samples": ["video_path", "frame_interval"],
            "extract_frames": ["video_path", "output_dir", "frame_interval"],
            "process_video_directory": ["video_dir", "output_dir", "frame_interval"],
            "iter_video_results": ["video_dir", "output_dir", "frame_interval"],
            "video_info": ["video_path"],
        }
        self.assertTrue(set(expected).issubset(vtf.__all__))
        for name, params in expected.items():
            with self.subTest(name=name):
                sig = inspect.signature(getattr(vtf, name))
                positional = [
                    key
                    for key, p in sig.parameters.items()
                    if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
                ]
                self.assertEqual(positional, params)
        self.assertEqual(
            inspect.signature(vtf.iter_frames).parameters["color_order"].default, "bgr"
        )
        self.assertEqual(
            inspect.signature(vtf.extract_frames).parameters["overwrite"].default, False
        )

    def test_v1_end_to_end_selection_matches_cli_and_stream(self):
        options = dict(
            start_seconds=0.05,
            end_seconds=0.8,
            interval_seconds=0.1,
            min_change=0.11,
            width=24,
            height=24,
            resize_mode="pad",
            max_frames=3,
        )
        expected = list(vtf.iter_frames(self.video, **options))
        self.assertEqual([i for i, _ in expected], [2, 7, 12])
        code = self.cli(
            self.video,
            "-o",
            self.output,
            "--start-seconds",
            0.05,
            "--end-seconds",
            0.8,
            "--interval-seconds",
            0.1,
            "--min-change",
            0.11,
            "--width",
            24,
            "--height",
            24,
            "--resize-mode",
            "pad",
            "--max-frames",
            3,
            "--filename-template",
            "{frame}",
            "-f",
            "png",
        )
        self.assertEqual(code, 0)
        self.assertEqual(len(list(self.dest.iterdir())), 3)
        for index, image in expected:
            np.testing.assert_array_equal(image, cv2.imread(str(self.dest / f"{index}.png")))
