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
python -m pip install -e . ruff
python -m unittest discover -s tests -v
ruff check video_to_frames.py tests benchmarks scripts
ruff format --check video_to_frames.py tests benchmarks scripts
```

The tests generate tiny MJPEG videos in temporary directories. They exercise real OpenCV reads and writes, compare serial and parallel output, and simulate failures. No sample footage is needed. The [CI workflow](.github/workflows/tests.yml) also checks installation and the console command on Windows, Linux and macOS.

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

Each implementation gets a warm-up and a fresh directory for every run. The script alternates the execution order and reports median elapsed times. File verification and cleanup happen outside the timer. Include versions, video properties, worker count and any unusual variation with your results. Performance depends on the decoder, CPU, storage and system load.

## Publish a release

1. Set `__version__` in `video_to_frames.py`. Setuptools and the bundled CLI read the same value. Move the release notes under a new `## X.Y.Z - YYYY-MM-DD` heading below Unreleased in `CHANGELOG.md`. Use the UTC release date and keep the notes readable on GitHub.
2. Push the changes to `master` and wait for Tests. Run the [Release workflow](.github/workflows/release.yml) manually on that commit to preview the release notes and download the bundles without publishing.
3. Once the preview passes, create an annotated tag with `git tag -a vX.Y.Z -m "VidToFrames vX.Y.Z"` on the tested commit and push it with `git push origin vX.Y.Z`. The workflow rebuilds and checks all four archives, verifies the tag against the CLI and changelog, and publishes the files and SHA-256 checksums on GitHub.

The packaging jobs use isolated Python 3.12 environments with headless OpenCV. To reproduce a build, use a clean checkout and the build steps in the workflow for your platform. The smoke test unpacks the archive outside the checkout and verifies the version, MP4 decoding, resizing and JPEG/PNG output.

## Submit a change

Keep each pull request focused. Describe the issue, the behavior after the change and the checks you ran. Add a regression test when fixing a bug. Update both READMEs and the [changelog](CHANGELOG.md) for user-visible changes. Keep generated media, virtual environments and build artifacts out of the diff.
