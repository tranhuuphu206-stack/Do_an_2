"""Băm mật khẩu (scrypt) và tạo/kiểm tra JWT."""
import base64
import hashlib
import hmac
import logging
import os
import secrets
import time

import jwt  # thư viện PyJWT: pip install pyjwt
from dotenv import load_dotenv

load_dotenv()

# ---- Băm mật khẩu: scrypt + muối ngẫu nhiên riêng cho từng người dùng ----
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_MAXMEM = 64 * 1024 * 1024


def _b64(raw):
    return base64.b64encode(raw).decode("ascii")


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
        maxmem=SCRYPT_MAXMEM, dklen=32,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(dk)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, dk_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(dk_b64)
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=base64.b64decode(salt_b64),
            n=int(n), r=int(r), p=int(p), maxmem=SCRYPT_MAXMEM, dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)  # so sánh thời gian cố định
    except (ValueError, TypeError):
        return False


# Băm mẫu để khi tên đăng nhập không tồn tại vẫn tốn thời gian như khi sai mật khẩu
DUMMY_HASH = hash_password(secrets.token_urlsafe(16))

# ---- JWT ----
ALGORITHM = "HS256"
TOKEN_TTL_SECONDS = 7 * 24 * 3600  # token sống 7 ngày


def _load_secret() -> str:
    secret = os.getenv("JWT_SECRET", "").strip()
    if len(secret) >= 32:
        return secret
    logging.warning(
        "JWT_SECRET trong .env chưa có hoặc ngắn hơn 32 ký tự -> dùng khóa tạm. "
        "Mỗi lần chạy lại server mọi người sẽ phải đăng nhập lại."
    )
    return secrets.token_urlsafe(48)


SECRET_KEY = _load_secret()


def create_token(user_id: int, token_version: int) -> str:
    now = int(time.time())
    payload = {"sub": str(user_id), "tv": token_version, "iat": now, "exp": now + TOKEN_TTL_SECONDS}
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_token(token: str):
    """Trả về nội dung token nếu hợp lệ và chưa hết hạn, ngược lại trả về None."""
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None
