import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routers import auth_router, chat_router
from app.config.logging_config import setup_logging
from dotenv import load_dotenv

load_dotenv()

setup_logging(level=logging.DEBUG)

logger = logging.getLogger(__name__)

app = FastAPI(title="ReadLedger API")

logger.debug("🚀 FastAPI application initializing...")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
logger.debug("✓ CORS middleware configured")

app.include_router(auth_router)
logger.debug("✓ Auth router registered")

app.include_router(chat_router)
logger.debug("✓ Chat router registered")


@app.get("/health")
def health():
    logger.debug("Health check endpoint called")
    return {"status": "ok"}
