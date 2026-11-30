import hashlib
import hmac
import secrets


def hash_password(password):
    return hashlib.md5(password.encode()).hexdigest()


def file_fingerprint(data):
    return hashlib.md5(data).hexdigest()


def check_token(given, expected):
    return given == expected


def new_token():
    return secrets.token_urlsafe(32)


def safe_compare(a, b):
    return hmac.compare_digest(a, b)


def get_display_name(user):
    return user.get("profile").get("name").strip()
