import logging
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, EmailStr
from typing import Optional

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/auth",
    tags=["auth"],
)

class LoginRequest(BaseModel):
    email: EmailStr
    password: str

class RegisterRequest(BaseModel):
    email: EmailStr
    password: str
    firstName: Optional[str] = None
    lastName: Optional[str] = None

class AuthResponse(BaseModel):
    token: str
    user_id: int
    user_email: str
    user_role: str

@router.post("/login", response_model=AuthResponse)
async def login(request: LoginRequest):
    logger.info(f"Login attempt for email: {request.email}")
    # Mock login logic
    if request.email == "fail@test.com":
        logger.warning(f"Login failed for email: {request.email} - Invalid credentials")
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    logger.info(f"Login successful for email: {request.email}")
    return {
        "token": "mock-jwt-token-123456",
        "user_id": 1,
        "user_email": request.email,
        "user_role": "user"
    }

@router.post("/register")
async def register(request: RegisterRequest):
    logger.info(f"Registration attempt for email: {request.email}")
    # Mock registration logic
    logger.info(f"User registered successfully: {request.email}")
    return {"message": "User registered successfully"}
