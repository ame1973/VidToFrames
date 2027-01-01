"""Compatibility entry point for the original script and Python imports."""

from vidtoframes import VIDEO_EXTENSIONS, __version__, extract_frames, process_video_directory
from vidtoframes.cli import main

__all__ = ["VIDEO_EXTENSIONS", "__version__", "extract_frames", "main", "process_video_directory"]

if __name__ == "__main__":
    raise SystemExit(main())
