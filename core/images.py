import io
import logging
import threading

import config
from PIL import Image, ImageOps


logger = logging.getLogger(__name__)
FORMATS = ("JPEG", "PNG", "WEBP", "GIF")
MIME_TYPES = {
    "JPEG": "image/jpeg",
    "MPO": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
    "GIF": "image/gif",
}
_decode_lock = threading.Lock()


class ImageRefused(Exception):
    """An image cannot be used for a vision turn."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        self.message_key = "image_too_large" if reason == "too_large" else "image_unreadable"
        super().__init__(reason)


def log_refusal(reason: str, size: int, content_type: str | None, error: str = "-") -> None:
    """Log one image refusal without including its contents or filename."""
    logger.info("image refused: reason=%s bytes=%d content_type=%r error=%s", reason, size, content_type, error)


def prepare_image(data: bytes, content_type: str) -> tuple[bytes, str]:
    """Return supported image bytes, reducing them when their dimensions or size require it."""
    try:
        with _decode_lock:
            with Image.open(io.BytesIO(data), formats=FORMATS) as image:
                if image.width * image.height > Image.MAX_IMAGE_PIXELS:
                    log_refusal("decompression_bomb", len(data), content_type)
                    raise ImageRefused("decompression_bomb")
                before = image.size
                if max(before) <= config.IMAGE_MAX_SIDE and len(data) <= config.IMAGE_MAX_BYTES:
                    image.load()
                    return data, MIME_TYPES[image.format]
                image.thumbnail((config.IMAGE_MAX_SIDE, config.IMAGE_MAX_SIDE))
                image = ImageOps.exif_transpose(image)
                if image.has_transparency_data:
                    image = Image.alpha_composite(
                        Image.new("RGBA", image.size, "white"), image.convert("RGBA")
                    )
                output = io.BytesIO()
                image.convert("RGB").save(output, "JPEG", quality=config.IMAGE_JPEG_QUALITY)
                reduced = output.getvalue()
                after = image.size
                logger.info(
                    "image reduced: bytes=%d->%d size=%dx%d->%dx%d",
                    len(data), len(reduced), before[0], before[1], after[0], after[1],
                )
                if len(reduced) > config.IMAGE_MAX_BYTES:
                    log_refusal("too_large", len(data), content_type)
                    raise ImageRefused("too_large")
                return reduced, "image/jpeg"
    except ImageRefused:
        raise
    except Image.DecompressionBombError as exc:
        log_refusal("decompression_bomb", len(data), content_type, type(exc).__name__)
        raise ImageRefused("decompression_bomb") from exc
    except Exception as exc:
        log_refusal("unreadable", len(data), content_type, type(exc).__name__)
        raise ImageRefused("unreadable") from exc
