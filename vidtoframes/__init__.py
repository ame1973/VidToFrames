"""Sample local videos or export numbered images with OpenCV."""

from .core import VIDEO_EXTENSIONS, extract_frames, iter_frames, process_video_directory

__version__ = "0.3.0.dev0"

__all__ = [
    "VIDEO_EXTENSIONS",
    "__version__",
    "extract_frames",
    "iter_frames",
    "process_video_directory",
]
