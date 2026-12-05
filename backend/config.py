import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / ".env")


def _project_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT_DIR / path


DATABASE_PATH = _project_path(
    os.getenv("DATABASE_PATH", "backend/data/learnmate.sqlite3")
)

UPLOAD_DIR = _project_path(
    os.getenv("UPLOAD_DIR", "backend/data/uploads")
)

APP_ENV = os.getenv("APP_ENV", "development").strip().lower()

AI_PROVIDER = os.getenv("AI_PROVIDER", "openai").strip().lower()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()

MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "20")) * 1024 * 1024


_configured_origins = os.getenv("ALLOWED_ORIGINS")

if _configured_origins is not None:
    _origin_values = _configured_origins.split(",")
elif os.getenv("RENDER_EXTERNAL_URL"):
    _origin_values = [os.getenv("RENDER_EXTERNAL_URL", "")]
else:
    _origin_values = [
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "http://localhost:5500",
        "http://127.0.0.1:5500",
        "http://localhost:5501",
        "http://127.0.0.1:5501",
    ]

ALLOWED_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in _origin_values
    if origin.strip()
]