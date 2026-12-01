import os
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageOps
from werkzeug.utils import secure_filename

SUPPORTED_FORMATS = {
    "JPEG": (".jpg", "image/jpeg"),
    "PNG": (".png", "image/png"),
    "WEBP": (".webp", "image/webp"),
}
MAX_IMAGE_PIXELS = 40_000_000


class ImageValidationError(ValueError):
    pass


def inspect_image_upload(upload, max_size):
    if upload is None or not upload.filename:
        raise ImageValidationError("Choose an image file.")

    try:
        upload.stream.seek(0, os.SEEK_END)
        size = upload.stream.tell()
        upload.stream.seek(0)
    except (OSError, ValueError) as error:
        raise ImageValidationError("The uploaded file could not be read.") from error

    if size <= 0:
        raise ImageValidationError("The image file is empty.")
    if size > max_size:
        raise ImageValidationError("Image exceeds the 10 MB per-photo limit.")

    try:
        with Image.open(upload.stream) as image:
            image_format = image.format
            width, height = image.size
            if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                raise ImageValidationError("Image dimensions exceed the supported limit.")
            image.verify()
    except ImageValidationError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise ImageValidationError("Image dimensions exceed the supported limit.") from error
    except (OSError, ValueError) as error:
        raise ImageValidationError("File contents are not a supported image.") from error
    finally:
        upload.stream.seek(0)

    if image_format not in SUPPORTED_FORMATS:
        raise ImageValidationError("Only JPEG, PNG, and WebP images are supported.")

    filename = secure_filename(upload.filename)[:255] or f"photo{SUPPORTED_FORMATS[image_format][0]}"
    return {
        "filename": filename,
        "extension": SUPPORTED_FORMATS[image_format][0],
        "content_type": SUPPORTED_FORMATS[image_format][1],
        "size": size,
    }


class LocalImageStorage:
    def __init__(self, root):
        self.root = Path(root).resolve()

    def resolve(self, key):
        relative = Path(key)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Invalid storage key.")
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("Invalid storage key.")
        return path

    def save_original(self, upload, event_id, extension):
        key = Path("originals") / str(event_id) / f"{uuid4().hex}{extension}"
        path = self.resolve(key.as_posix())
        path.parent.mkdir(parents=True, exist_ok=True)
        upload.stream.seek(0)
        upload.save(path)
        return key.as_posix()

    def create_thumbnail(self, original_key, event_id, photo_id):
        original_path = self.resolve(original_key)
        thumbnail_key = Path("thumbnails") / str(event_id) / f"{photo_id}.jpg"
        thumbnail_path = self.resolve(thumbnail_key.as_posix())
        thumbnail_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = thumbnail_path.with_name(
            f".{thumbnail_path.stem}.{uuid4().hex}.tmp"
        )

        try:
            with Image.open(original_path) as source:
                image = ImageOps.exif_transpose(source)
                image.thumbnail((640, 640), Image.Resampling.LANCZOS)
                if "A" in image.getbands():
                    rgba = image.convert("RGBA")
                    rgb = Image.new("RGB", rgba.size, "white")
                    rgb.paste(rgba, mask=rgba.getchannel("A"))
                else:
                    rgb = image.convert("RGB")
                rgb.save(temporary_path, format="JPEG", quality=86, optimize=True)
            os.replace(temporary_path, thumbnail_path)
        finally:
            temporary_path.unlink(missing_ok=True)

        return thumbnail_key.as_posix()

    def stage_deletions(self, keys):
        staged = []
        trash_root = self.resolve(".trash")
        trash_root.mkdir(parents=True, exist_ok=True)
        try:
            for key in keys:
                if not key:
                    continue
                source = self.resolve(key)
                if source.exists():
                    trash_path = trash_root / uuid4().hex
                    os.replace(source, trash_path)
                    staged.append((source, trash_path))
        except OSError:
            self.restore_deletions(staged)
            raise
        return staged

    def restore_deletions(self, staged):
        for source, trash_path in reversed(staged):
            if trash_path.exists():
                source.parent.mkdir(parents=True, exist_ok=True)
                os.replace(trash_path, source)

    def discard_deletions(self, staged):
        for _, trash_path in staged:
            trash_path.unlink(missing_ok=True)

    def delete_file(self, key):
        if key:
            self.resolve(key).unlink(missing_ok=True)
