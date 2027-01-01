"""Extract numbered images from local videos using OpenCV."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

import cv2

from . import __version__
from ._sampling import Sampling
from .core import (
    _Resize,
    _validate_options,
    _validate_template,
    process_video_directory,
    video_info,
)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"VidToFrames {__version__}")
    parser.add_argument(
        "--info", action="store_true", help="print one video's metadata as JSON and exit"
    )
    parser.add_argument(
        "input",
        nargs="?",
        type=Path,
        default=Path("video"),
        help="video file or directory (default: %(default)s)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("frames"),
        help="output root (default: %(default)s)",
    )
    sampling = parser.add_mutually_exclusive_group()
    sampling.add_argument(
        "-i",
        "--interval",
        type=int,
        help="save every Nth frame (default: 10), 1 saves all",
    )
    sampling.add_argument(
        "--interval-seconds", type=float, help="sample by elapsed seconds, e.g. 0.5"
    )
    sampling.add_argument("--frame-indices", type=int, nargs="+", help="increasing source indices")
    sampling.add_argument("--timestamps", type=float, nargs="+", help="increasing times in seconds")
    parser.add_argument("--start-seconds", type=float, help="inclusive start in seconds")
    parser.add_argument("--end-seconds", type=float, help="exclusive end in seconds")
    changes = parser.add_mutually_exclusive_group()
    changes.add_argument("--min-change", type=float, help="minimum change since last output (0, 1]")
    changes.add_argument(
        "--scene-threshold",
        type=float,
        help="change from previous candidate (0, 1], defaults to scanning every frame",
    )
    parser.add_argument(
        "--start-frame", type=int, default=0, help="first source frame (default: %(default)s)"
    )
    parser.add_argument("--max-frames", type=int, help="image limit per video (default: unlimited)")
    parser.add_argument(
        "--filename-template", help="name without extension, e.g. {video}_{frame:06d}"
    )
    parser.add_argument(
        "-f",
        "--format",
        choices=("jpg", "png"),
        default="jpg",
        help="image format (default: %(default)s)",
    )
    parser.add_argument(
        "--jpeg-quality", type=int, default=95, help="JPEG quality 0-100 (default: %(default)s)"
    )
    parser.add_argument("--width", type=int, help="output width in pixels")
    parser.add_argument("--height", type=int, help="output height in pixels")
    parser.add_argument(
        "--resize-mode",
        choices=("fit", "pad", "stretch"),
        default="fit",
        help="fit proportionally (default), pad with black or stretch to both dimensions",
    )
    parser.add_argument(
        "-j",
        "--workers",
        type=int,
        default=4,
        help="image writers (default: %(default)s), 1 for serial output",
    )
    parser.add_argument("-r", "--recursive", action="store_true", help="include subdirectories")
    parser.add_argument(
        "--progress",
        action=argparse.BooleanOptionalAction,
        default=sys.stderr.isatty(),
        help="show progress and ETA on stderr (default: terminals only)",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="replace matching images in existing directories",
    )
    args = parser.parse_args(argv)
    try:
        if args.info:
            print(json.dumps(asdict(video_info(args.input)), allow_nan=False))
            return 0
        selection = dict(
            frame_interval=args.interval,
            interval_seconds=args.interval_seconds,
            start_frame=args.start_frame,
            max_frames=args.max_frames,
            start_seconds=args.start_seconds,
            end_seconds=args.end_seconds,
            frame_indices=args.frame_indices,
            timestamps=args.timestamps,
            min_change=args.min_change,
            scene_threshold=args.scene_threshold,
        )
        Sampling(**selection)
        _validate_options(args.format, args.jpeg_quality, args.workers)
        if args.filename_template is not None:
            _validate_template(args.filename_template)
        _Resize(args.width, args.height, args.resize_mode)
        failed = process_video_directory(
            args.input,
            args.output,
            recursive=args.recursive,
            **selection,
            image_format=args.format,
            filename_template=args.filename_template,
            jpeg_quality=args.jpeg_quality,
            width=args.width,
            height=args.height,
            resize_mode=args.resize_mode,
            workers=args.workers,
            overwrite=args.overwrite,
            progress=args.progress,
        )
    except ValueError as exc:
        parser.error(str(exc))
    except (OSError, cv2.error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return int(failed > 0)
