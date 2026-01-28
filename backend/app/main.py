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

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(chat_router)


@app.get("/health")
def health():
    return {"status": "ok"}
