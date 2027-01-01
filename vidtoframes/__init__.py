"""Sample local videos or export numbered images with OpenCV."""

from .core import (
    VIDEO_EXTENSIONS,
    VideoInfo,
    VideoResult,
    extract_frames,
    iter_frames,
    iter_video_results,
    process_video_directory,
    video_info,
)

__version__ = "1.0.0"

__all__ = [
    "VIDEO_EXTENSIONS",
    "VideoInfo",
    "VideoResult",
    "__version__",
    "extract_frames",
    "iter_frames",
    "iter_video_results",
    "process_video_directory",
    "video_info",
]
