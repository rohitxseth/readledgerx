"""
Authentication router with JWT-based authentication.

Provides:
- Email/password registration
- Email/password login with JWT token generation
- JWT validation dependency for protected routes

OAuth (Google, etc.) is planned for Phase 2.
"""

import logging
import uuid
from fastapi import APIRouter, HTTPException, Depends, status
from fastapi.security import HTTPBearer
from fastapi.security.http import HTTPAuthorizationCredentials
from pydantic import BaseModel, EmailStr
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from app.database import get_db
from app.models import User
from app.services import auth_service, user_repo

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/auth",
    tags=["auth"],
)

security = HTTPBearer()


# Request/Response Models


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str


class AuthResponse(BaseModel):
    token: str
    user_id: str
    user_email: str


# Dependency: Extract current user from JWT token


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    Dependency that extracts and validates the current user from JWT token.

    Use this on any protected endpoint:
        @router.get("/protected")
        async def protected_route(current_user: User = Depends(get_current_user)):
            # user_id is derived from JWT, never from client
            pass

    Args:
        credentials: HTTP Bearer token from Authorization header
        db: Database session

    Returns:
        Authenticated User object

    Raises:
        HTTPException 401: If token is invalid, expired, or user not found
    """
    token = credentials.credentials

    # Decode and validate JWT
    payload = auth_service.decode_jwt_token(token)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token"
        )

    # Extract user_id from token payload
    user_id_str = payload.get("sub")
    if not user_id_str:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload"
        )

    try:
        user_id = uuid.UUID(user_id_str)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid user ID in token"
        )

    # Fetch user from database
    user = await user_repo.get_user_by_id(db, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found"
        )

    # Check if user is active
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is deactivated",
        )

    return user


# Authentication Endpoints


@router.post(
    "/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED
)
async def register(request: RegisterRequest, db: AsyncSession = Depends(get_db)):
    """
    Register a new user with email and password.

    - Validates email uniqueness
    - Hashes password with bcrypt
    - Creates user in database
    - Returns JWT token for immediate login
    """
    logger.info(f"Registration attempt for email: {request.email}")

    # Check if user already exists
    existing_user = await user_repo.get_user_by_email(db, request.email)
    if existing_user:
        logger.warning(f"Registration failed - email already exists: {request.email}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered"
        )

    # Hash password
    password_hash = auth_service.hash_password(request.password)

    # Create user
    try:
        user = await user_repo.create_user(
            db=db,
            email=request.email,
            password_hash=password_hash,
            auth_provider="local",
        )
    except IntegrityError:
        logger.error(f"Database integrity error during registration: {request.email}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered"
        )

    # Generate JWT token
    token = auth_service.create_jwt_token(
        user_id=str(user.id), email=user.email, auth_provider=user.auth_provider
    )

    logger.info(f"User registered successfully: {request.email}")

    return AuthResponse(token=token, user_id=str(user.id), user_email=user.email)


@router.post("/login", response_model=AuthResponse)
async def login(request: LoginRequest, db: AsyncSession = Depends(get_db)):
    """
    Login with email and password.

    - Validates credentials
    - Returns JWT token with 1-hour expiry
    - Updates last_login_at timestamp
    """
    logger.info(f"Login attempt for email: {request.email}")

    # Get user by email
    user = await user_repo.get_user_by_email(db, request.email)
    if user is None:
        logger.warning(f"Login failed - user not found: {request.email}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password"
        )

    # Check if user is active
    if not user.is_active:
        logger.warning(f"Login failed - user is deactivated: {request.email}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is deactivated"
        )

    # Verify password
    if not user.password_hash or not auth_service.verify_password(
        request.password, user.password_hash
    ):
        logger.warning(f"Login failed - invalid password: {request.email}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password"
        )

    # Update last login timestamp
    await user_repo.update_last_login(db, user.id)

    # Generate JWT token
    token = auth_service.create_jwt_token(
        user_id=str(user.id), email=user.email, auth_provider=user.auth_provider
    )

    logger.info(f"Login successful for email: {request.email}")

    return AuthResponse(token=token, user_id=str(user.id), user_email=user.email)


# OAuth endpoints planned for Phase 2
# Future: POST /auth/google/callback
# Future: POST /auth/google/login
