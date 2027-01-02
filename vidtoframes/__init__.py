"""Sample local videos or export numbered images with OpenCV."""

from ._seek import FrameIndex
from .core import (
    VIDEO_EXTENSIONS,
    FrameSample,
    VideoInfo,
    VideoResult,
    extract_frames,
    iter_frame_samples,
    iter_frames,
    iter_video_results,
    process_video_directory,
    video_info,
)

__version__ = "1.1.1"

__all__ = [
    "VIDEO_EXTENSIONS",
    "FrameIndex",
    "FrameSample",
    "VideoInfo",
    "VideoResult",
    "__version__",
    "extract_frames",
    "iter_frame_samples",
    "iter_frames",
    "iter_video_results",
    "process_video_directory",
    "video_info",
]
