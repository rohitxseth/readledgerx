from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncConnection
from app.database import get_db
from app.services.auth_service import decode_token
from app.repositories import UserRepository
import uuid


security = HTTPBearer()


async def get_db_connection():
    async for conn in get_db():
        yield conn


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    conn: AsyncConnection = Depends(get_db_connection),
):
    token = credentials.credentials
    payload = decode_token(token)

    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
        )

    user_id_str = payload.get("sub")
    if not user_id_str:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload",
        )

    try:
        user_id = (
            uuid.UUID(user_id_str) if isinstance(user_id_str, str) else user_id_str
        )
    except (ValueError, AttributeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user ID format",
        )

    user_repo = UserRepository(conn)
    user = await user_repo.get_by_id(user_id)

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    return user
