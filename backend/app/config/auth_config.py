import os
from dotenv import load_dotenv

load_dotenv()

JWT_SECRET_KEY = os.getenv(
    "JWT_SECRET_KEY",
    "***REMOVED***",
)
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_SECONDS = 3600
