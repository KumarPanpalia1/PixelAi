import argparse
import hashlib
import os
import sys
import tempfile
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

OPENCV_ZOO_REVISION = "48b10fa505aeb51fbd127fc60a5c660040e823b7"
OPENCV_ZOO_BASE_URL = (
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/"
    f"{OPENCV_ZOO_REVISION}/models"
)
RAW_GITHUB_BASE_URL = (
    "https://raw.githubusercontent.com/opencv/opencv_zoo/"
    f"{OPENCV_ZOO_REVISION}/models"
)

MODEL_ASSETS = (
    (
        "face_detection_yunet_2023mar.onnx",
        "face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
        232589,
    ),
    (
        "face_recognition_sface_2021dec.onnx",
        "face_recognition_sface/face_recognition_sface_2021dec.onnx",
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
        38696353,
    ),
)
LICENSE_ASSETS = (
    (
        "YUNET-LICENSE.txt",
        "face_detection_yunet/LICENSE",
        b"MIT License",
    ),
    (
        "SFACE-LICENSE.txt",
        "face_recognition_sface/LICENSE",
        b"Apache License",
    ),
)


def _download(url, destination, expected_sha256=None, expected_size=None):
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    digest = hashlib.sha256()
    size = 0

    try:
        request = Request(url, headers={"User-Agent": "PixelAi model setup"})
        with urlopen(request, timeout=60) as response:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix=f".{destination.name}.",
                suffix=".tmp",
                dir=destination.parent,
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    temporary_file.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)

        if expected_size is not None and size != expected_size:
            raise ValueError(
                f"Downloaded {destination.name} has an unexpected size ({size})."
            )
        if expected_sha256 is not None and digest.hexdigest() != expected_sha256:
            raise ValueError(
                f"Downloaded {destination.name} failed its SHA-256 check."
            )
        os.replace(temporary_path, destination)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def download_assets(model_directory):
    model_directory = Path(model_directory).expanduser().resolve()
    for filename, relative_url, digest, size in MODEL_ASSETS:
        destination = model_directory / filename
        if destination.is_file():
            existing_digest = hashlib.sha256(destination.read_bytes()).hexdigest()
            if (
                destination.stat().st_size == size
                and existing_digest == digest
            ):
                print(f"Verified existing model: {destination}")
                continue
        _download(
            f"{OPENCV_ZOO_BASE_URL}/{relative_url}",
            destination,
            expected_sha256=digest,
            expected_size=size,
        )
        print(f"Downloaded and verified model: {destination}")

    license_directory = model_directory / "licenses"
    for filename, relative_url, expected_marker in LICENSE_ASSETS:
        destination = license_directory / filename
        if destination.is_file() and expected_marker in destination.read_bytes():
            print(f"Verified existing license: {destination}")
            continue
        _download(
            f"{RAW_GITHUB_BASE_URL}/{relative_url}",
            destination,
        )
        if expected_marker not in destination.read_bytes():
            destination.unlink(missing_ok=True)
            raise ValueError(f"Downloaded license {filename} was not recognized.")
        print(f"Downloaded license: {destination}")


def main():
    parser = argparse.ArgumentParser(
        description="Download pinned, license-identified OpenCV Zoo face models."
    )
    parser.add_argument(
        "--directory",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "models",
        help="Directory to store model files (default: backend/models).",
    )
    args = parser.parse_args()

    try:
        download_assets(args.directory)
    except (OSError, URLError, ValueError) as error:
        print(f"Face model setup failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
