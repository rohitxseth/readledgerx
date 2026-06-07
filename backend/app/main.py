import logging
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from app.routers import auth_router, chat_router
from app.config.logging_config import setup_logging
from app.core.exceptions import DomainException, EntityNotFoundError, AuthenticationError, BusinessLogicError
from app.events.event_bus import event_bus
from app.events.user_events import UserRegisteredEvent, UserLoggedInEvent
from app.events.handlers import on_user_registered, on_user_logged_in

setup_logging(level=logging.INFO)

logger = logging.getLogger(__name__)

# Register event handlers
event_bus.subscribe(UserRegisteredEvent, on_user_registered)
event_bus.subscribe(UserLoggedInEvent, on_user_logged_in)

app = FastAPI(title="ReadLedger API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.exception_handler(EntityNotFoundError)
async def entity_not_found_handler(request: Request, exc: EntityNotFoundError):
    return JSONResponse(status_code=404, content={"detail": exc.message})

@app.exception_handler(AuthenticationError)
async def auth_error_handler(request: Request, exc: AuthenticationError):
    return JSONResponse(status_code=401, content={"detail": exc.message})

@app.exception_handler(BusinessLogicError)
async def business_logic_handler(request: Request, exc: BusinessLogicError):
    return JSONResponse(status_code=400, content={"detail": exc.message})

@app.exception_handler(DomainException)
async def domain_exception_handler(request: Request, exc: DomainException):
    return JSONResponse(status_code=400, content={"detail": exc.message})

app.include_router(auth_router)
app.include_router(chat_router)


@app.get("/health")
def health():
    return {"status": "ok"}
