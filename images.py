"""Turns an uploaded photo into a small WebP file."""
import hashlib
import io

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_SIDE = 1280
WEBP_QUALITY = 88
MAX_PIXELS = 40_000_000
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}

Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class ImageError(ValueError):
    """The message is shown to the user."""


def process_upload(upload) -> tuple[bytes, str]:
    """Return the WebP bytes and their hash."""
    try:
        img = Image.open(upload.stream)
        if img.format not in ALLOWED_FORMATS:
            raise ImageError("The photo must be a JPG, PNG or WebP file.")
        if img.width * img.height > MAX_PIXELS:
            raise ImageError("The photo dimensions are too large.")
        if img.mode == "P":
            img = img.convert("RGBA")
        # Shrink first: a full-size copy of a 40 MP photo takes over 100 MB of memory.
        img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        img = ImageOps.exif_transpose(img)
    except ImageError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        raise ImageError("That file is not a valid image.") from None

    if img.mode in ("RGBA", "LA"):
        img = img.convert("RGBA")
        background = Image.new("RGB", img.size, "white")
        background.paste(img, mask=img.getchannel("A"))
        img = background

    out = io.BytesIO()
    img.convert("RGB").save(out, "WEBP", quality=WEBP_QUALITY, method=6)
    data = out.getvalue()
    return data, hashlib.md5(data).hexdigest()
