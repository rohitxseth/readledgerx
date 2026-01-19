from datetime import datetime, timedelta
from typing import Optional
from jose import JWTError, jwt
from passlib.context import CryptContext
from app.config.auth_config import JWT_SECRET_KEY, JWT_ALGORITHM, JWT_EXPIRATION_SECONDS

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_jwt_token(user_id: str, email: str, auth_provider: str = "local") -> str:
    now = datetime.utcnow()
    expiration = now + timedelta(seconds=JWT_EXPIRATION_SECONDS)

    payload = {
        "sub": user_id,
        "email": email,
        "auth_provider": auth_provider,
        "iat": now,
        "exp": expiration,
    }

    token = jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
    return token


def decode_jwt_token(token: str) -> Optional[dict]:
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        return payload
    except JWTError:
        return None


def extract_user_id_from_token(token: str) -> Optional[str]:
    payload = decode_jwt_token(token)
    if payload is None:
        return None
    return payload.get("sub")
