import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routers import chat, books, auth, tracker
from app.config.logging_config import setup_logging

# Configure colorful logging
setup_logging(level=logging.INFO)

logger = logging.getLogger(__name__)

app = FastAPI(title="ReadLedger API")

# Configure CORS
origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # For dev only, restrict in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat.router)
app.include_router(books.router)
app.include_router(auth.router)
app.include_router(tracker.router)

logger.info("ReadLedger API application started")

@app.get("/health")
def read_health():
    logger.info("Health check endpoint called")
    return {"status": "ok"}
