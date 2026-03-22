import os
import pytest
import uuid
from datetime import datetime
from httpx import AsyncClient, ASGITransport

os.environ["DATABASE_URL"] = "postgresql+asyncpg://test:test@localhost:5432/test"

from app.main import app
from app.core import get_user_repository, get_current_user, get_db_connection
from unittest.mock import AsyncMock
from app.schemas.domain import User
from sqlalchemy.exc import IntegrityError

class FakeUserRepository:
    def __init__(self):
        self.users = []
    
    async def get_by_email(self, email):
        for u in self.users:
            if u.email == email:
                return u
        return None

    async def create(self, email, hashed_password):
        if await self.get_by_email(email):
            raise IntegrityError(None, None, BaseException())
        user = User(
            id=uuid.uuid4(),
            email=email,
            hashed_password=hashed_password,
            auth_provider="local",
            is_active=True,
            created_at=datetime.utcnow()
        )
        self.users.append(user)
        return user
        
    async def update_last_login(self, user_id):
        pass
        
    async def get_by_id(self, user_id):
        for u in self.users:
            if str(u.id) == str(user_id):
                return u
        return None

@pytest.fixture
def fake_user_repo():
    return FakeUserRepository()

@pytest.fixture
async def client(fake_user_repo):
    app.dependency_overrides[get_user_repository] = lambda: fake_user_repo
    app.dependency_overrides[get_db_connection] = lambda: AsyncMock()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac
    app.dependency_overrides.clear()

@pytest.fixture
async def client_auth(client, fake_user_repo):
    user = await fake_user_repo.create("auth@example.com", "secure123")
    app.dependency_overrides[get_current_user] = lambda: user
    yield client
    app.dependency_overrides.pop(get_current_user, None)
