"""Upload processing: validate the file content, fix orientation, downscale, save as WebP."""
import hashlib
import io

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_SIDE = 1280         # px, longest side
WEBP_QUALITY = 88
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
Image.MAX_IMAGE_PIXELS = 40_000_000  # reject decompression bombs


class ImageError(ValueError):
    pass


def process_upload(file_storage) -> tuple[bytes, str]:
    """Return (webp_bytes, md5). Raise ImageError if the file is not a valid image."""
    try:
        img = Image.open(file_storage.stream)
        if img.format not in ALLOWED_FORMATS:
            raise ImageError("The photo must be a JPG, PNG or WebP file.")
        if img.width * img.height > Image.MAX_IMAGE_PIXELS or img.width < 1 or img.height < 1:
            raise ImageError("The photo dimensions are too large.")
        img = ImageOps.exif_transpose(img)
        img.load()
    except ImageError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError):
        raise ImageError("That file is not a valid image.")

    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.getchannel("A"))
        img = bg
    else:
        img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=WEBP_QUALITY, method=6)
    data = buf.getvalue()
    return data, hashlib.md5(data).hexdigest()
