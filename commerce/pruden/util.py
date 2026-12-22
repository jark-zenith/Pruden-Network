import hashlib
import hmac
import re
import secrets

# No 0/O/1/I so codes are easy to read aloud and type.
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def normalize_phone(raw):
    """Return a Kenyan number as 2547XXXXXXXX / 2541XXXXXXXX, or None if invalid."""
    digits = re.sub(r"[\s\-()+]", "", raw or "")
    if not digits.isdigit():
        return None
    if digits.startswith("0") and len(digits) == 10:
        digits = "254" + digits[1:]
    elif len(digits) == 9 and digits[0] in "71":
        digits = "254" + digits
    if re.fullmatch(r"254[71]\d{8}", digits):
        return digits
    return None


def new_code(length=8):
    return "".join(secrets.choice(_ALPHABET) for _ in range(length))


def new_ref():
    return "PN" + new_code(8)


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000)
    return f"{salt}${digest.hex()}"


def check_password(password, stored):
    try:
        salt, _ = stored.split("$", 1)
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(hash_password(password, salt), stored)


def sign(secret, value):
    mac = hmac.new(secret.encode(), value.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{value}.{mac}"


def unsign(secret, token):
    value, _, mac = (token or "").rpartition(".")
    if value and hmac.compare_digest(sign(secret, value), token):
        return value
    return None


def fmt_amount(pkg):
    cat, n = pkg["category"], pkg["amount"]
    if cat == "data":
        return f"{n / 1024:g} GB" if n >= 1024 else f"{n} MB"
    if cat == "airtime":
        return f"KES {n}"
    return f"{n} SMS"


def fmt_validity(hours):
    if not hours:
        return "No expiry"
    if hours % (24 * 30) == 0:
        return f"{hours // (24 * 30)} month(s)"
    if hours % (24 * 7) == 0:
        return f"{hours // (24 * 7)} week(s)"
    if hours % 24 == 0:
        return f"{hours // 24} day(s)"
    return f"{hours} hour(s)"


def local_phone(phone):
    """2547XXXXXXXX -> 07XXXXXXXX (the format Safaricom menus expect)."""
    return "0" + phone[3:] if phone and phone.startswith("254") else phone
