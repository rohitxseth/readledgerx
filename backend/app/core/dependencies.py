from uuid import UUID

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from langchain_core.language_models import BaseChatModel
from sqlalchemy.ext.asyncio import AsyncConnection

from app.config.llm_config import get_langchain_llm
from app.core.exceptions import AuthenticationError, EntityNotFoundError
from app.database import get_db
from app.integrations.google_books import GoogleBooksClient
from app.integrations.resend import ResendClient
from app.interfaces.repository_interfaces import IUserRepository
from app.repositories.audit_repository import AuditRepository
from app.repositories.book_repository import BookRepository
from app.repositories.login_code_repository import LoginCodeRepository
from app.repositories.reading_repository import ReadingRepository
from app.repositories.user_repository import UserRepository
from app.schemas.models import User
from app.services.auth_service import AuthService
from app.services.book_intelligence import BookIntelligenceService
from app.services.book_service import BookService
from app.services.demo_service import DemoService
from app.services.reading_service import ReadingService
from app.services.token_service import TokenService

security = HTTPBearer()
db_connection = Depends(get_db, scope="function")


def get_llm() -> BaseChatModel | None:
    return get_langchain_llm()


def get_auth_service(conn: AsyncConnection = db_connection) -> AuthService:
    return AuthService(
        codes=LoginCodeRepository(conn),
        email_client=ResendClient(),
        token_service=TokenService(),
    )


def get_user_repository(conn: AsyncConnection = db_connection) -> UserRepository:
    return UserRepository(conn)


def get_audit_repository(conn: AsyncConnection = db_connection) -> AuditRepository:
    return AuditRepository(conn)


def get_book_service(conn: AsyncConnection = db_connection) -> BookService:
    return BookService(
        repo=BookRepository(conn),
        search_client=GoogleBooksClient(),
        intelligence=BookIntelligenceService(get_llm()),
    )


def get_reading_service(conn: AsyncConnection = db_connection) -> ReadingService:
    return ReadingService(
        reading_repo=ReadingRepository(conn),
        book_repo=BookRepository(conn),
    )


def get_demo_service(conn: AsyncConnection = db_connection) -> DemoService:
    return DemoService(
        user_repo=UserRepository(conn),
        book_repo=BookRepository(conn),
        reading_repo=ReadingRepository(conn),
        search_client=GoogleBooksClient(),
    )


async def authenticate(token: str, user_repo: IUserRepository) -> User:
    payload = TokenService().decode_token(token)
    if not payload:
        raise AuthenticationError("Invalid authentication credentials")

    subject = payload.get("sub")
    if not subject:
        raise AuthenticationError("Invalid token payload")

    try:
        user_id = UUID(subject)
    except ValueError:
        raise AuthenticationError("Invalid user ID format") from None

    user = await user_repo.get_by_id(user_id)
    if not user:
        raise EntityNotFoundError("User not found")
    return user


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    user_repo: UserRepository = Depends(get_user_repository),
) -> User:
    return await authenticate(credentials.credentials, user_repo)
