"""Local file storage with a path layout that can later move to S3.

Files are never addressed by a client-supplied path. Images are resized and a
thumbnail is generated. Video is stored as uploaded and is not transcoded.
"""

import hashlib
import re
import uuid
from io import BytesIO
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from app.core.config import get_settings
from app.core.errors import AppError

_KEY = re.compile(r"^(public|private|thumbs)/[a-f0-9]{32}\.(jpg|mp4|webm)$")
_IMAGE_MIME = {"image/jpeg", "image/png", "image/webp"}
_VIDEO_MIME = {"video/mp4": "mp4", "video/webm": "webm"}


class StorageService:
    def __init__(self, root: str | None = None) -> None:
        self.root = Path(root or get_settings().storage_path).resolve()
        for folder in ("public", "private", "thumbs"):
            (self.root / folder).mkdir(parents=True, exist_ok=True)

    def path_for(self, key: str) -> Path:
        if not key or not _KEY.match(key):
            raise AppError("bad_path", "Некорректный путь файла", 400)
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):
            raise AppError("bad_path", "Некорректный путь файла", 400)
        return path

    def save(self, data: bytes, mime: str, original_name: str, visibility: str) -> dict:
        settings = get_settings()
        mime = (mime or "").split(";")[0].strip().lower()
        if mime in _IMAGE_MIME:
            if len(data) > settings.max_image_bytes:
                raise AppError("file_too_large", "Изображение больше допустимого размера", 413)
            return self._save_image(data, original_name, visibility)
        if mime in _VIDEO_MIME:
            if len(data) > settings.max_video_bytes:
                raise AppError("file_too_large", "Видео больше допустимого размера", 413)
            self._assert_video_magic(data, mime)
            return self._write_bytes(data, _VIDEO_MIME[mime], "video/mp4" if mime == "video/mp4" else "video/webm", original_name, visibility, None, None)
        raise AppError("file_type", "Можно загрузить JPEG, PNG, WEBP, MP4 или WEBM", 415)

    def delete(self, key: str | None) -> None:
        if not key:
            return
        path = self.path_for(key)
        if path.exists():
            path.unlink()

    def _save_image(self, data: bytes, original_name: str, visibility: str) -> dict:
        try:
            image = Image.open(BytesIO(data))
            image.load()
        except (UnidentifiedImageError, OSError) as exc:
            raise AppError("file_type", "Файл не является изображением", 415) from exc
        if image.mode not in ("RGB",):
            image = image.convert("RGB")
        image.thumbnail((2400, 2400))
        width, height = image.size
        buffer = BytesIO()
        image.save(buffer, format="JPEG", quality=85, optimize=True)
        payload = buffer.getvalue()
        thumb = image.copy()
        thumb.thumbnail((720, 720))
        thumb_buffer = BytesIO()
        thumb.save(thumb_buffer, format="JPEG", quality=75, optimize=True)
        stored = self._write_bytes(payload, "jpg", "image/jpeg", original_name, visibility, width, height)
        thumb_key = f"thumbs/{uuid.uuid4().hex}.jpg"
        self.path_for(thumb_key).write_bytes(thumb_buffer.getvalue())
        stored["thumb_key"] = thumb_key
        return stored

    def _write_bytes(
        self,
        payload: bytes,
        ext: str,
        mime: str,
        original_name: str,
        visibility: str,
        width: int | None,
        height: int | None,
    ) -> dict:
        folder = "public" if visibility == "public" else "private"
        key = f"{folder}/{uuid.uuid4().hex}.{ext}"
        self.path_for(key).write_bytes(payload)
        return {
            "storage_key": key,
            "thumb_key": None,
            "original_name": (original_name or "file")[:255],
            "mime_type": mime,
            "size_bytes": len(payload),
            "width": width,
            "height": height,
            "visibility": visibility,
            "sha256": hashlib.sha256(payload).hexdigest(),
        }

    @staticmethod
    def _assert_video_magic(data: bytes, mime: str) -> None:
        if mime == "video/webm" and not data.startswith(b"\x1a\x45\xdf\xa3"):
            raise AppError("file_type", "Файл не похож на WEBM", 415)
        if mime == "video/mp4" and b"ftyp" not in data[:32]:
            raise AppError("file_type", "Файл не похож на MP4", 415)
