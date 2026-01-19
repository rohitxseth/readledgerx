import logging
import uuid
from fastapi import APIRouter, HTTPException, Depends, status
from fastapi.security import HTTPBearer
from fastapi.security.http import HTTPAuthorizationCredentials
from pydantic import BaseModel, EmailStr
from sqlalchemy.ext.asyncio import AsyncConnection
from sqlalchemy.exc import IntegrityError

from app.database import get_db
from app.services import auth_service, user_repo

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])
security = HTTPBearer()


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


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    conn: AsyncConnection = Depends(get_db),
) -> dict:
    """Dependency to extract and validate user from JWT. Returns user dict."""
    token = credentials.credentials
    payload = auth_service.decode_jwt_token(token)

    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token"
        )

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

    user = await user_repo.get_user_by_id(conn, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found"
        )

    if not user["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is deactivated",
        )

    return user


@router.post(
    "/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED
)
async def register(request: RegisterRequest, conn: AsyncConnection = Depends(get_db)):
    """Register a new user with email/password."""
    existing_user = await user_repo.get_user_by_email(conn, request.email)
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered"
        )

    password_hash = auth_service.hash_password(request.password)

    try:
        user = await user_repo.create_user(
            conn=conn,
            email=request.email,
            password_hash=password_hash,
            auth_provider="local",
        )
    except IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered"
        )

    token = auth_service.create_jwt_token(
        user_id=str(user["id"]),
        email=user["email"],
        auth_provider=user["auth_provider"],
    )

    return AuthResponse(token=token, user_id=str(user["id"]), user_email=user["email"])


@router.post("/login", response_model=AuthResponse)
async def login(request: LoginRequest, conn: AsyncConnection = Depends(get_db)):
    """Authenticate user and return JWT token."""
    user = await user_repo.get_user_by_email(conn, request.email)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password"
        )

    if not user["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is deactivated"
        )

    if not user["password_hash"] or not auth_service.verify_password(
        request.password, user["password_hash"]
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password"
        )

    await user_repo.update_last_login(conn, user["id"])

    token = auth_service.create_jwt_token(
        user_id=str(user["id"]),
        email=user["email"],
        auth_provider=user["auth_provider"],
    )

    return AuthResponse(token=token, user_id=str(user["id"]), user_email=user["email"])
