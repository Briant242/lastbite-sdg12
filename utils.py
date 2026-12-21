import re
from urllib.parse import urlparse

_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9](?:[A-Za-z0-9._%+-]{0,62}[A-Za-z0-9])?@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}$"
)
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class ValidationError(ValueError):
    pass


def is_valid_email(value: str) -> bool:
    """Format email yang wajar: nama@domain.tld (mis. nama@gmail.com), tanpa spasi / titik ganda."""
    return bool(value) and len(value) <= 180 and ".." not in value and bool(_EMAIL_RE.match(value))


EMAIL_HINT = "Gunakan email aktif dengan format nama@gmail.com atau nama@domain.com."


def email_error(value: str) -> str | None:
    if not value:
        return "Email wajib diisi."
    return None if is_valid_email(value) else "Format email belum benar. " + EMAIL_HINT


def password_error(password: str, minimum: int = 8, maximum: int = 128) -> str | None:
    if len(password) < minimum:
        return f"Password minimal {minimum} karakter."
    if len(password) > maximum:
        return "Password terlalu panjang."
    return None


def safe_next_url(target: str) -> str:
    """Hanya izinkan path internal ("/xxx"). Tolak //evil.com, /\\evil.com, URL absolut."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return ""
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc:
        return ""
    return target


def parse_int(raw, field: str, minimum: int = 0, maximum: int = 10_000_000) -> int:
    """Parse bilangan bulat; titik/koma pemisah ribuan ("18.000") diabaikan."""
    text = re.sub(r"[.,\s]", "", str(raw if raw is not None else ""))
    if not re.fullmatch(r"-?\d+", text):
        raise ValidationError(f"{field} harus berupa angka.")
    value = int(text)
    if value < minimum or value > maximum:
        raise ValidationError(f"{field} harus antara {minimum} dan {maximum}.")
    return value


def parse_float(raw, field: str, minimum: float, maximum: float) -> float:
    try:
        value = float(str(raw).replace(",", "."))
    except (TypeError, ValueError):
        raise ValidationError(f"{field} harus berupa angka.")
    if not (minimum <= value <= maximum):
        raise ValidationError(f"{field} harus antara {minimum} dan {maximum}.")
    return value


def parse_time(raw, field: str) -> str:
    value = str(raw or "").strip()
    if not _TIME_RE.match(value):
        raise ValidationError(f"{field} harus berformat JJ:MM (mis. 20:00).")
    return value


def rupiah(value) -> str:
    """18000 -> 'Rp 18.000' (dipakai sebagai Jinja filter)."""
    try:
        return "Rp " + f"{int(value):,}".replace(",", ".")
    except (TypeError, ValueError):
        return "Rp 0"
