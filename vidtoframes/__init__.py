"""Sample local videos or export numbered images with OpenCV."""

from .core import (
    VIDEO_EXTENSIONS,
    VideoInfo,
    extract_frames,
    iter_frames,
    process_video_directory,
    video_info,
)

__version__ = "0.4.0.dev0"

__all__ = [
    "VIDEO_EXTENSIONS",
    "VideoInfo",
    "video_info",
    "__version__",
    "extract_frames",
    "iter_frames",
    "process_video_directory",
]
