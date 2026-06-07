import logging
from fastapi import APIRouter, HTTPException, Depends, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.exc import IntegrityError
from app.core.dependencies import get_user_repository
from app.repositories import UserRepository
from app.services.auth_service import (
    hash_password,
    verify_password,
    create_access_token,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=72)


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=72)


class AuthResponse(BaseModel):
    token: str
    user_id: str
    user_email: str


@router.post(
    "/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED
)
async def register(
    request: RegisterRequest, user_repo: UserRepository = Depends(get_user_repository)
):
    logger.info(f"Registration attempt for: {request.email}")

    existing_user = await user_repo.get_by_email(request.email)
    if existing_user:
        logger.warning(f"Registration failed - email already exists: {request.email}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered",
        )

    hashed = hash_password(request.password)

    try:
        user = await user_repo.create(request.email, hashed)
        logger.info(f"User registered successfully: {user.email}")
    except IntegrityError:
        logger.error(f"Registration failed - integrity error: {request.email}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered",
        )

    token = create_access_token({"sub": str(user.id)})
    return AuthResponse(token=token, user_id=str(user.id), user_email=user.email)


@router.post("/login", response_model=AuthResponse)
async def login(
    request: LoginRequest, user_repo: UserRepository = Depends(get_user_repository)
):
    logger.info(f"Login attempt for: {request.email}")

    user = await user_repo.get_by_email(request.email)
    if not user:
        logger.warning(f"Login failed - user not found: {request.email}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not user.hashed_password or not verify_password(
        request.password, user.hashed_password
    ):
        logger.warning(f"Login failed - invalid password: {request.email}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    await user_repo.update_last_login(user.id)
    logger.info(f"Login successful: {user.email}")
    token = create_access_token({"sub": str(user.id)})
    return AuthResponse(token=token, user_id=str(user.id), user_email=user.email)
