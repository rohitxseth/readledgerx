import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routers import chat, auth
from app.config.logging_config import setup_logging

setup_logging(level=logging.INFO)

logger = logging.getLogger(__name__)

app = FastAPI(title="ReadLedger API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat.router)
app.include_router(auth.router)


@app.get("/health")
def read_health():
    return {"status": "ok"}
