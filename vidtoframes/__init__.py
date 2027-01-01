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

__version__ = "0.5.0.dev0"

__all__ = [
    "VIDEO_EXTENSIONS",
    "VideoInfo",
    "VideoResult",
    "iter_video_results",
    "video_info",
    "__version__",
    "extract_frames",
    "iter_frames",
    "process_video_directory",
]
