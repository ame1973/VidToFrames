"""Archive a PyInstaller directory and test the exact download in isolation."""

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

from video_to_frames import __version__


def smoke_test(archive, folder):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        if archive.suffix == ".zip":
            shutil.unpack_archive(archive, root)
        else:
            shutil.unpack_archive(archive, root, filter="data")
        exe = root / folder / ("vidtoframes.exe" if os.name == "nt" else "vidtoframes")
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

        for fmt in ("jpg", "png"):
            subprocess.run(
                [exe, clip, "-o", fmt, "-f", fmt, "-i", "5", "--width", "32"],
                cwd=root,
                check=True,
            )
            images = sorted((root / fmt / clip.stem).iterdir())
            if len(images) != 2:
                raise RuntimeError(f"Expected two {fmt} images, got {images}")
            for index, path in enumerate(images):
                image = cv2.imread(str(path))
                if (
                    image is None
                    or image.shape != (24, 32, 3)
                    or abs(image.mean() - index * 100) > 10
                ):
                    raise RuntimeError(f"Unexpected frame: {path}")


def main():
    tag = f"v{__version__}"
    if os.getenv("GITHUB_REF_TYPE") == "tag" and os.environ["GITHUB_REF_NAME"] != tag:
        raise SystemExit(f"Release tag must be {tag}")

    arch = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64"}[platform.machine().lower()]
    system = {"win32": "windows", "darwin": "macos", "linux": "linux"}[sys.platform]
    folder = f"vidtoframes-{tag}-{system}-{arch}"
    bundle = Path("dist") / folder
    Path("dist/vidtoframes").rename(bundle)
    for name in ("LICENSE", "README.md", "README_CN.md", "CHANGELOG.md", "CONTRIBUTING.md"):
        shutil.copy2(name, bundle)
    for base in (Path(sys.base_prefix), Path(sysconfig.get_path("stdlib"))):
        if (base / "LICENSE.txt").is_file():
            shutil.copy2(base / "LICENSE.txt", bundle / "PYTHON-LICENSE.txt")
            break
    else:
        raise RuntimeError("Missing Python license")

    archive = shutil.make_archive(
        f"artifacts/{folder}", "zip" if os.name == "nt" else "gztar", "dist", folder
    )
    smoke_test(Path(archive), folder)
    print(f"Verified {archive}")


if __name__ == "__main__":
    main()
