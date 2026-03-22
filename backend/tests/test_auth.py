import pytest
from httpx import AsyncClient

@pytest.mark.asyncio
async def test_register_user(client: AsyncClient):
    response = await client.post("/auth/register", json={
        "email": "test@example.com",
        "password": "securepassword123"
    })
    assert response.status_code == 201
    data = response.json()
    assert "token" in data
    assert data["user_email"] == "test@example.com"

@pytest.mark.asyncio
async def test_register_duplicate_user(client: AsyncClient):
    await client.post("/auth/register", json={
        "email": "duplicate@example.com",
        "password": "securepassword123"
    })
    
    response = await client.post("/auth/register", json={
        "email": "duplicate@example.com",
        "password": "securepassword123"
    })
    assert response.status_code == 400

@pytest.mark.asyncio
async def test_login_user(client: AsyncClient):
    await client.post("/auth/register", json={
        "email": "login@example.com",
        "password": "securepassword123"
    })
    
    response = await client.post("/auth/login", json={
        "email": "login@example.com",
        "password": "securepassword123"
    })
    assert response.status_code == 200
    data = response.json()
    assert "token" in data
    assert data["user_email"] == "login@example.com"

@pytest.mark.asyncio
async def test_login_invalid_password(client: AsyncClient):
    await client.post("/auth/register", json={
        "email": "wrongpass@example.com",
        "password": "securepassword123"
    })
    
    response = await client.post("/auth/login", json={
        "email": "wrongpass@example.com",
        "password": "wrongpassword"
    })
    assert response.status_code == 401
