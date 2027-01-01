"""Build and test a single-file download for the current platform."""

import json
import os
import platform
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import imageio_ffmpeg
import numpy as np

from vidtoframes import __version__


def smoke_test(binary):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        # Copy only the executable, away from the build tree and any sidecars.
        bin_dir = root / "download"
        bin_dir.mkdir()
        exe = bin_dir / binary.name
        shutil.copyfile(binary, exe)
        if os.name != "nt":
            exe.chmod(0o755)
        version = subprocess.check_output([exe, "--version"], cwd=root, text=True)
        if version.strip() != f"VidToFrames {__version__}":
            raise RuntimeError(f"Unexpected executable version: {version}")

        clip = root / "sample clip.mp4"
        # The extractor only needs to decode video. OpenCV's available
        # encoders differ between platforms, so create the fixture independently.
        writer = imageio_ffmpeg.write_frames(
            str(clip), (64, 48), fps=25, codec="libx264", pix_fmt_in="rgb24"
        )
        try:
            next(writer)
            for i in range(10):
                writer.send(np.full((48, 64, 3), i * 20, dtype=np.uint8).tobytes())
        finally:
            writer.close()

        info = json.loads(subprocess.check_output([exe, clip, "--info"], cwd=root))
        if (info["width"], info["height"], info["frame_count"]) != (64, 48, 10):
            raise RuntimeError(f"Unexpected video metadata: {info}")

        for fmt in ("jpg", "png"):
            selection = (
                ["-i", "5"]
                if fmt == "jpg"
                else [
                    "--timestamps",
                    "0",
                    "0.2",
                    "--min-change",
                    "0.1",
                    "--filename-template",
                    "{frame}_{time_ms}",
                ]
            )
            subprocess.run(
                [exe, clip, "-o", fmt, "-f", fmt, *selection, "--width", "32"],
                cwd=root,
                check=True,
            )
            images = sorted((root / fmt / clip.stem).iterdir())
            if len(images) != 2:
                raise RuntimeError(f"Expected two {fmt} images, got {images}")
            if fmt == "png" and [path.name for path in images] != ["0_0.png", "5_200.png"]:
                raise RuntimeError(f"Unexpected frame labels: {images}")
            for index, path in enumerate(images):
                image = cv2.imread(str(path))
                if (
                    image is None
                    or image.shape != (24, 32, 3)
                    or abs(image.mean() - index * 100) > 10
                ):
                    raise RuntimeError(f"Unexpected frame: {path}")

        if list(bin_dir.iterdir()) != [exe]:
            raise RuntimeError("Unexpected files beside the executable")


def python_license():
    for base in (Path(sys.base_prefix), Path(sysconfig.get_path("stdlib"))):
        path = base / "LICENSE.txt"
        if path.is_file():
            return path
    raise RuntimeError("Missing Python license")


def main():
    tag = f"v{__version__}"
    if os.getenv("GITHUB_REF_TYPE") == "tag" and os.environ["GITHUB_REF_NAME"] != tag:
        raise SystemExit(f"Release tag must be {tag}")

    arch = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64"}[platform.machine().lower()]
    system = {"win32": "windows", "darwin": "macos", "linux": "linux"}[sys.platform]
    name = f"vidtoframes-{tag}-{system}-{arch}"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--onefile",
            "--noupx",
            "--name",
            name,
            "--specpath",
            "build",
            "--distpath",
            "artifacts",
            "--add-data",
            f"{Path('LICENSE').resolve()}:licenses/vidtoframes",
            "--add-data",
            f"{python_license()}:licenses/python",
            "--copy-metadata",
            "numpy",
            "--copy-metadata",
            "opencv-python-headless",
            "video_to_frames.py",
        ],
        check=True,
    )
    binary = Path("artifacts") / (f"{name}.exe" if os.name == "nt" else name)
    smoke_test(binary)
    print(f"Verified {binary}")


if __name__ == "__main__":
    main()
