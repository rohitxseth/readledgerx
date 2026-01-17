from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, EmailStr
from typing import Optional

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
    # Mock login logic
    if request.email == "fail@test.com":
         raise HTTPException(status_code=401, detail="Invalid credentials")
    
    return {
        "token": "mock-jwt-token-123456",
        "user_id": 1,
        "user_email": request.email,
        "user_role": "user"
    }

@router.post("/register")
async def register(request: RegisterRequest):
    # Mock registration logic
    return {"message": "User registered successfully"}
