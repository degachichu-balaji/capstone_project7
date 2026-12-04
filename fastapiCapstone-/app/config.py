import os
from pathlib import Path

from dotenv import load_dotenv


load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "")
if len(JWT_SECRET_KEY) < 32 or JWT_SECRET_KEY.startswith("replace-"):
	raise RuntimeError("Set JWT_SECRET_KEY to a strong secret of at least 32 characters")

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30
CORS_ORIGINS = [
	origin.strip()
	for origin in os.getenv(
		"CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
	).split(",")
	if origin.strip()
]
if "*" in CORS_ORIGINS:
	raise RuntimeError("CORS_ORIGINS must contain explicit origins, not '*'")
