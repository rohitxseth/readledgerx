import pytest
from httpx import AsyncClient
from unittest.mock import AsyncMock
import app.routers.chat
import app.chat.session_manager
from app.schemas.domain import User
import uuid

@pytest.fixture
def mock_chat_services(monkeypatch):
    mock_process = AsyncMock(return_value={
        "session_id": "session-123",
        "message_id": "msg-123",
        "response": {"type": "composite", "elements": [{"type": "text", "content": "Hello"}]},
        "session_updates": {},
        "suggestions": ["Search books"]
    })
    
    mock_sessions = AsyncMock(return_value=[
        {"id": "session-123", "name": "Test Session"}
    ])
    
    monkeypatch.setattr(app.routers.chat, "process_message", mock_process)
    monkeypatch.setattr(app.routers.chat, "get_user_sessions", mock_sessions)
    return mock_process, mock_sessions

@pytest.mark.asyncio
async def test_chat_message_endpoint(client_auth: AsyncClient, mock_chat_services):
    response = await client_auth.post("/chat/message", json={
        "message": "Hello AI",
        "message_type": "text"
    })
    assert response.status_code == 200
    data = response.json()
    assert data["session_id"] == "session-123"
    assert "response" in data

@pytest.mark.asyncio
async def test_get_sessions_endpoint(client_auth: AsyncClient, mock_chat_services):
    response = await client_auth.get("/chat/sessions")
    assert response.status_code == 200
    data = response.json()
    assert "sessions" in data
    assert len(data["sessions"]) == 1
    assert data["sessions"][0]["id"] == "session-123"
