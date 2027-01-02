# Contributing to VidToFrames

For setup and usage, see the [English](README.md) or [简体中文](README_CN.md) guide. Issues and pull requests in English or Chinese are welcome.

## Reproduce a problem

Include the command, expected and actual output, exit code, operating system and Python/OpenCV versions. For video-specific issues, include the container, codec, resolution, frame rate and expected frame count if known.

```sh
python -c "import sys, cv2, numpy; print(sys.version, cv2.__version__, numpy.__version__)"
```

Use a small synthetic clip or media you have permission to share. Remove private filenames and paths from logs.

## Develop and test

In an activated virtual environment at the repository root, install an editable copy and run the checks.

```sh
python -m pip install -e . ruff==0.17.8
python -m unittest discover -s tests -v
ruff check vidtoframes video_to_frames.py tests benchmarks scripts
ruff format --check vidtoframes video_to_frames.py tests benchmarks scripts
```

The tests generate tiny MJPEG videos in temporary directories. They exercise real OpenCV reads and writes, compare serial and parallel output, and simulate failures. No sample footage is needed. With FFmpeg (libx264 and `-fps_mode`) on PATH or the CLI build dependencies installed, the suite also generates a variable-frame-rate MP4. It checks the switch from 10 to 5 fps, timestamp gaps and the exclusive end boundary. Seek regressions also generate a variable-rate clip averaging 30 fps and a stream copied at a non-keyframe cut. Both first and repeated reads and exported PNGs must match sequential decoding. If the decoder cannot reach the cut targets, both APIs must fail cleanly and the intact source must still pass the pixel comparison. Some readers also reject truncated AVI files without a trailing index. In that case the CLI must report failure without publishing images. Install `imageio-ffmpeg==0.6.0` to reproduce the Linux Python 3.10 job, which requires FFmpeg. The other test jobs install only runtime dependencies and may skip these checks if FFmpeg is absent. All four release builds install `imageio-ffmpeg`. The [CI workflow](.github/workflows/tests.yml) also checks installation and the console command on Windows, Linux and macOS.

## Measure extraction speed

Use the same machine, input, dependencies and output drive for both versions. A short test clip can be generated with an optional FFmpeg installation that includes libx264.

```sh
ffmpeg -f lavfi -i "testsrc2=size=1920x1080:rate=30:duration=10" -c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p -n sample.mp4
```

Run the [comparison script](benchmarks/compare.py) from the repository root. It writes temporary images in the current directory, so start with a short clip.

```sh
python -m benchmarks.compare sample.mp4 --runs 3 --workers 4
```

The script compares the original sequential `read` and `imwrite` loop with the current extractor. It tests intervals 10 and 1, expecting 30 and 300 matching JPEGs for the sample. Use `--interval 10` to skip the full export.

For additional checks, use the same video and vary one setting at a time.

```sh
python -m benchmarks.compare sample.mp4 --read-only --interval 1 10 60
python -m benchmarks.compare sample.mp4 --format png --interval 30
python -m benchmarks.compare sample.mp4 --scene-threshold 0.03 --interval 1
```

Read-only runs consume the Python iterator. Scene runs compare a single writer with the requested writer count and verify source indices in filenames. The report includes stream metadata, median seconds and the range of measured times. Export runs also check image bytes and report total output size.

For a memory check, generate a short 4K clip using `testsrc2=size=3840x2160:rate=30:duration=2` in the command above. Run `python -m vidtoframes sample.mp4 -i 1 -j 8 -o output-4k` in a fresh process. Compare peak working set or maximum RSS across versions on the same system. The 128 MiB estimate covers raw inputs held by writers, so decoder buffers and other allocations can take process memory above that figure. Unit tests exercise 8K scheduling with a strided view to keep CI memory usage low.

Each implementation gets a warm-up and a fresh directory for every run. The script alternates the execution order and reports median elapsed times. File verification and cleanup happen outside the timer. Include versions, video properties, worker count and any unusual variation with your results. Performance depends on the decoder, CPU, storage and system load.

### Check sparse seeks before comparing speed

```sh
python -m benchmarks.seek sample.mp4 15 120 285 --runs 3
```

The default compares sequential reads, building a fresh `FrameIndex` and reusing one after warm-up. It reports median times and counts verified jumps, fallbacks and sequential reads. Timing includes production verification and fallback. A separate check of order, count, shape, dtype and decoded pixel hashes runs outside the timer. A mismatch stops the benchmark before any speedup is reported.

Use `--mode direct` to diagnose unverified OpenCV frame seeks. Use `--mode packets` for a benchmark-only FFmpeg raw packet timeline with grouped seeks, predecessor checks and sequential fallback. This experiment stores timestamps for the whole video and buffers the targets. Try small groups near the start and end of both constant and variable frame rate videos. Packet counts and timestamps cannot establish decoded frame numbers, especially after edits or dropped frames. Only the benchmark has an independent sequential reference for a first read.

## Publish a release

1. Set `__version__` in `vidtoframes/__init__.py`. Setuptools and the bundled CLI read the same value. Move the release notes under a new `## X.Y.Z - YYYY-MM-DD` heading below Unreleased in `CHANGELOG.md`. Use the UTC release date and keep the notes readable on GitHub.
2. Push the changes to `master` and wait for Tests. Run the [Release workflow](.github/workflows/release.yml) manually on that commit to preview the release notes and inspect the build artifacts without publishing.
3. Once the preview passes, create an annotated tag with `git tag -a vX.Y.Z -m "VidToFrames vX.Y.Z"` on the tested commit and push it with `git push origin vX.Y.Z`. The workflow checks the tag against the installed wheel, CLI and changelog. GitHub Releases receives the wheel, source distribution, four executables and `SHA256SUMS.txt`.
4. The isolated `pypi` job publishes the same wheel and source archive via [Trusted Publishing](https://docs.pypi.org/trusted-publishers/) and compares both SHA-256 digests against PyPI. Check both jobs before announcing the release. Manual previews never publish.

### Configure PyPI once

Restrict the GitHub environment `pypi` to tags matching `v*.*.*`. For the first upload, add a [pending publisher](https://pypi.org/manage/account/publishing/) for project `vidtoframes`, owner `ame1973`, repository `VidToFrames`, workflow `release.yml`, environment `pypi`. For an existing project use its Publishing settings. No stored PyPI token is required.

If PyPI fails after the GitHub release, fix the authorization or network problem and rerun **only the failed jobs** on the original tag run while artifacts are retained (7 days). Existing filenames are skipped on retry and both hashes must still match. Never move a released tag or replace a published file. If a digest differs, investigate before publishing a new version.

### Build the Python package

Run these commands in a clean checkout with an activated virtual environment.

```sh
python -m pip install build twine
python -m build
python -m twine check --strict dist/*
```

The build creates a source archive and builds the wheel from it. In a fresh environment, run `python -m pip install <wheel-path>` with the actual path under `dist/`, then `python -m pip check`. From outside the checkout run `python -I -m unittest discover -s <absolute-path-to-tests> -v` using the tests from the same version. This also keeps the source tree off the import path of CLI subprocesses. Manual release previews for development versions use the Unreleased section.

### Build a single executable

In a clean checkout, activate a separate Python 3.12 virtual environment on the target platform. The build uses headless OpenCV, so keep it separate from the development environment.

```sh
python -m pip install --only-binary=:all: -r scripts/requirements-build.txt
python -m scripts.package
```

The [build script](scripts/package.py) uses PyInstaller `--onefile` and embeds the project and Python licenses and dependency metadata. It copies only the executable to an empty directory, checks its version, reads JSON metadata and decodes an H.264 MP4. It verifies resized JPEGs, timestamped PNGs, change filtering and that the executable leaves no files beside it. The tested file is in `artifacts/`. Set the executable bit with `chmod +x` after downloading it on macOS or Linux.

## Submit a change

Keep each pull request focused. Describe the issue, the behavior after the change and the checks you ran. Add a regression test when fixing a bug. Update both READMEs and the [changelog](CHANGELOG.md) for user-visible changes. Keep generated media, virtual environments and build artifacts out of the diff.
