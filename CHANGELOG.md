# Changelog

## Unreleased

### Added

- Time-based sampling with `--interval-seconds`, including fractional intervals and an FPS fallback.
- Image resizing by width or height, with fit, centered padding and stretch modes.
- Per-video progress, processing speed and remaining time with controls for terminals and logs.
- Installable `vidtoframes` command with single-file input, recursive directory scans, start index, interval and per-video limits.
- PNG output, JPEG quality control and configurable image writer threads.
- WebM and M4V directory discovery, batch summaries and exit codes.
- Automated extraction tests and a Windows, Linux and macOS CI workflow.

### Changed

- The project now uses the repository name VidToFrames. The `video_to_frames.py` script and the original positional Python arguments remain available.
- Extraction retrieves only sampled frames and uses a bounded queue for parallel image encoding and writing.
- Installation uses Python 3.10+ and resolves compatible OpenCV 4.x dependencies through `pyproject.toml`.

### Migration notes

- Existing per-video output directories are protected by default. Use a new output root or `--overwrite` to replace matching files. Old unmatched images remain.
- Unreadable videos, failed writes and conflicting output names are reported as failures. Batch processing continues with other videos. Check the exit code in scripts.
- `extract_frames` raises an exception on failure. `process_video_directory` returns the number of failed videos.
