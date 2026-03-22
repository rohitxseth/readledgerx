import uuid

from fastapi import Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncConnection

from app.database import get_db
from app.repositories.user_repository import UserRepository
from app.services.auth_service import decode_token
from app.core.exceptions import AuthenticationError, EntityNotFoundError

security = HTTPBearer()


async def get_db_connection():
    async for conn in get_db():
        yield conn


def get_user_repository(conn: AsyncConnection = Depends(get_db_connection)) -> UserRepository:
    return UserRepository(conn)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    user_repo: UserRepository = Depends(get_user_repository),
):
    token = credentials.credentials
    payload = decode_token(token)

    if not payload:
        raise AuthenticationError("Invalid authentication credentials")

    user_id_str = payload.get("sub")
    if not user_id_str:
        raise AuthenticationError("Invalid token payload")

    try:
        user_id = uuid.UUID(user_id_str) if isinstance(user_id_str, str) else user_id_str
    except (ValueError, AttributeError):
        raise AuthenticationError("Invalid user ID format")

    user = await user_repo.get_by_id(user_id)

    if not user:
        raise EntityNotFoundError("User not found")

    return user
