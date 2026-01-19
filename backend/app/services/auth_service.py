"""
Authentication service for JWT token generation/validation and password hashing.

This module provides core authentication utilities:
- JWT creation with 1-hour expiry (stateless)
- JWT validation and payload extraction
- Password hashing with bcrypt
- Password verification

OAuth support (Google, etc.) is planned for Phase 2 but not implemented yet.
"""

from datetime import datetime, timedelta
from typing import Optional
from jose import JWTError, jwt
from passlib.context import CryptContext
from app.database import JWT_SECRET_KEY, JWT_ALGORITHM, JWT_EXPIRATION_SECONDS

# Password hashing context using bcrypt
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    """
    Hash a plain text password using bcrypt.

    Args:
        password: Plain text password

    Returns:
        Hashed password string
    """
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verify a plain text password against a hashed password.

    Args:
        plain_password: Plain text password to verify
        hashed_password: Hashed password from database

    Returns:
        True if password matches, False otherwise
    """
    return pwd_context.verify(plain_password, hashed_password)


def create_jwt_token(user_id: str, email: str, auth_provider: str = "local") -> str:
    """
    Create a JWT token for authenticated user.

    Token payload contains minimal user identity:
    - sub: user_id (UUID as string)
    - email: user email address
    - auth_provider: authentication method (local, google, etc.)
    - iat: issued at timestamp
    - exp: expiration timestamp (1 hour from now)

    Args:
        user_id: User UUID as string
        email: User email address
        auth_provider: Authentication provider (default: "local")

    Returns:
        Encoded JWT token string
    """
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
    """
    Decode and validate a JWT token.

    Args:
        token: JWT token string

    Returns:
        Decoded payload dict if valid, None if invalid/expired
    """
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        return payload
    except JWTError:
        return None


def extract_user_id_from_token(token: str) -> Optional[str]:
    """
    Extract user_id from JWT token.

    Args:
        token: JWT token string

    Returns:
        User UUID as string if valid, None otherwise
    """
    payload = decode_jwt_token(token)
    if payload is None:
        return None
    return payload.get("sub")
