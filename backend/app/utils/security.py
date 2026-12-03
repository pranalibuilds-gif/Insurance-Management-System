import hashlib
import hmac
import secrets


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_password(password: str) -> str:
    from app.extensions import bcrypt

    return bcrypt.generate_password_hash(password).decode("utf-8")


def verify_password(password_hash: str, password: str) -> bool:
    from app.extensions import bcrypt

    return bcrypt.check_password_hash(password_hash, password)


def generate_activation_token() -> str:
    return secrets.token_urlsafe(24)


def hash_activation_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_activation_token(token: str, token_hash: str) -> bool:
    candidate_hash = hash_activation_token(token)
    return hmac.compare_digest(candidate_hash, token_hash)
