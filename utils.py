"""Input validation and formatting."""
import re
import unicodedata
from urllib.parse import urlparse

EMAIL_RE = re.compile(
    r"[A-Za-z0-9](?:[A-Za-z0-9._%+-]{0,62}[A-Za-z0-9])?"
    r"@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}"
)
TIME_RE = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
WHOLE_NUMBER_RE = re.compile(r"-?([0-9]+|[0-9]{1,3}([.,][0-9]{3})+)")

# Characters that count as text but show up as nothing.
BLANKS = "\u200d\u115f\u1160\u2800\u3164\uffa0"

MIN_PASSWORD = 8
MAX_PASSWORD = 128  # hashing a huge password would keep the server busy


class ValidationError(ValueError):
    """The message is shown to the user."""


def clean_text(raw, limit: int, multiline: bool = False) -> str:
    """Trim and cut to `limit`. Control and invisible characters are removed, so a name made
    only of those comes back empty."""
    text = str(raw or "")
    if not multiline:
        text = " ".join(text.split())
    text = "".join(
        c for c in text if c in "\n\u200d" or unicodedata.category(c) not in ("Cc", "Cf")
    ).strip()
    if not text.strip(BLANKS + " \n"):
        return ""
    return text[:limit]


def email_error(value: str) -> str | None:
    if not value:
        return "Email is required."
    if len(value) > 180 or ".." in value or not EMAIL_RE.fullmatch(value):
        return (
            "That email format is not valid. "
            "Use an active address such as name@gmail.com or name@domain.com."
        )
    return None


def password_error(password: str) -> str | None:
    if len(password) < MIN_PASSWORD:
        return f"Password must be at least {MIN_PASSWORD} characters."
    if len(password) > MAX_PASSWORD:
        return "Password is too long."
    return None


def new_password_error(password: str, confirmation: str) -> str | None:
    error = password_error(password)
    if error is None and password != confirmation:
        error = "The passwords do not match."
    return error


def safe_next_url(target: str | None) -> str:
    """Return `target` if it is a path on this site, otherwise an empty string."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return ""
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc:
        return ""
    return target


def parse_int(raw, field: str, minimum: int, maximum: int) -> int:
    """Accepts 18000, 18,000 and 18.000. Refuses decimals such as 2.5."""
    text = str(raw if raw is not None else "").strip()
    if len(text) > 20 or not WHOLE_NUMBER_RE.fullmatch(text):
        raise ValidationError(f"{field} must be a whole number.")
    value = int(re.sub(r"[.,]", "", text))
    if not minimum <= value <= maximum:
        raise ValidationError(f"{field} must be between {minimum:,} and {maximum:,}.")
    return value


def parse_float(raw, field: str, minimum: float, maximum: float) -> float:
    try:
        value = float(str(raw).replace(",", "."))
    except ValueError:
        raise ValidationError(f"{field} must be a number.") from None
    if not minimum <= value <= maximum:  # also refuses NaN
        raise ValidationError(f"{field} must be between {minimum} and {maximum}.")
    return value


def parse_time(raw, field: str) -> str:
    value = str(raw or "").strip()
    if not TIME_RE.fullmatch(value):
        raise ValidationError(f"{field} must be a time such as 20:00.")
    return value


def rupiah(value) -> str:
    """18000 -> Rp 18,000"""
    try:
        return f"Rp {int(value):,}"
    except (TypeError, ValueError):
        return "Rp 0"
