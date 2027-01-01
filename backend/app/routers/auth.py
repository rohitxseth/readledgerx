import logging
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field, StringConstraints, field_validator

from app.core.dependencies import (
    get_audit_repository,
    get_auth_service,
    get_demo_service,
    get_user_repository,
)
from app.core.usage_limits import charge_code, charge_demo, charge_signup
from app.interfaces.repository_interfaces import IAuditRepository, IUserRepository
from app.services.auth_service import AuthService
from app.services.demo_service import DEMO_SESSION, DemoService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]


class CodeRequest(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, email: str) -> str:
        return email.lower()


class CodeCheck(CodeRequest):
    code: str = Field(pattern="^[0-9]{6}$")
    name: Name | None = None


class AuthResponse(BaseModel):
    token: str
    user_id: str
    user_email: str
    user_name: str | None


class DemoRequest(BaseModel):
    browser_id: UUID | None = None


class DemoResponse(AuthResponse):
    browser_id: UUID


class NameNeeded(BaseModel):
    name_needed: bool = True


@router.post("/code", status_code=status.HTTP_204_NO_CONTENT)
async def send_code(
    request: CodeRequest,
    auth_service: AuthService = Depends(get_auth_service),
):
    if await auth_service.has_fresh_code(request.email):
        return
    await charge_code(request.email)
    await auth_service.send_code(request.email)


@router.post("/verify", response_model=AuthResponse | NameNeeded)
async def verify(
    request: CodeCheck,
    user_repo: IUserRepository = Depends(get_user_repository),
    audit: IAuditRepository = Depends(get_audit_repository),
    auth_service: AuthService = Depends(get_auth_service),
):
    if not await auth_service.check_code(request.email, request.code):
        logger.warning("Failed login for %s", request.email)
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={
                "detail": "That code is wrong or has expired. "
                "You can ask for a new one."
            },
        )

    user = await user_repo.get_by_email(request.email)
    name = (user and user.name) or request.name
    if not name:
        return NameNeeded()

    await auth_service.discard_code(request.email)
    if user:
        await user_repo.record_login(user.id, name)
        await audit.record(user.id, "user_logged_in", {"email": user.email})
    else:
        await charge_signup()
        user = await user_repo.create(request.email, name)
        await audit.record(user.id, "user_registered", {"email": user.email})

    token = auth_service.create_access_token(user.id)
    return AuthResponse(
        token=token, user_id=str(user.id), user_email=user.email, user_name=name
    )


@router.post("/demo", response_model=DemoResponse, status_code=status.HTTP_201_CREATED)
async def start_demo(
    request: DemoRequest = DemoRequest(),
    demo_service: DemoService = Depends(get_demo_service),
    auth_service: AuthService = Depends(get_auth_service),
):
    """Sign in as a new guest with sample books, without registering."""
    browser_id = request.browser_id or uuid4()
    await charge_demo(browser_id)
    user = await demo_service.create_guest(browser_id)
    token = auth_service.create_access_token(user.id, DEMO_SESSION)
    return DemoResponse(
        token=token,
        user_id=str(user.id),
        user_email=user.email,
        user_name=user.name,
        browser_id=browser_id,
    )
