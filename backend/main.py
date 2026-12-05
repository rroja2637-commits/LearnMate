import hashlib
import json
import re
import sqlite3
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal, Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend import adaptive, database, multilingual, teacher_routes, teacher_service, uie
from backend.ai import AIServiceError, extract_material_text, generate_json
from backend.config import (
    ALLOWED_ORIGINS,
    APP_ENV,
    AI_PROVIDER,
    OPENAI_API_KEY,
    OPENAI_MODEL,
    GEMINI_API_KEY,
    GEMINI_MODEL,
)
from backend.materials import material_media_type, read_material, store_material
from backend.security import hash_password, new_session_token, token_digest, verify_password

@asynccontextmanager
async def lifespan(_: FastAPI):
    database.initialize_database()
    yield


app = FastAPI(title="LearnMate API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def check_mutation_origin(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method in {"POST", "PUT", "DELETE"} and origin:
        if origin.rstrip("/") not in ALLOWED_ORIGINS:
            return JSONResponse(
                status_code=403,
                content={"detail": "Request origin is not allowed."},
            )
    return await call_next(request)


SESSION_COOKIE = "learnmate_session"
SESSION_TTL = timedelta(days=14)
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utc_now().isoformat()


class RegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=128)
    role: str = Field(default="student", pattern="^(student|teacher)$")


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class SubjectRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)


class TopicRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)


class AnalyzeMaterialRequest(BaseModel):
    language: str = Field(default="English", min_length=2, max_length=50)


class LearningSessionRequest(BaseModel):
    topic_id: str


class QuestionSetRequest(BaseModel):
    session_id: str
    question_type: Literal[
        "mcq", "short_answer", "long_answer", "descriptive", "problem_solving"
    ] = "mcq"
    language: str | None = Field(default=None, min_length=2, max_length=60)
    count: int = Field(default=1, ge=1, le=3)
    is_delayed_recall: bool = False


class AnswerRequest(BaseModel):
    answer: str = Field(min_length=1, max_length=20_000)
    response_ms: int = Field(ge=0, le=3_600_000)
    language: str | None = Field(default=None, min_length=2, max_length=60)
    confidence: Literal["low", "medium", "high"] | None = None
    reasoning: str = Field(default="", max_length=20_000)
    is_delayed_recall: bool = False


class DiagnosticStepAnswerRequest(BaseModel):
    answer: str = Field(min_length=1, max_length=20_000)
    response_ms: int = Field(ge=0, le=3_600_000)
    language: str | None = Field(default=None, min_length=2, max_length=60)
    confidence: Literal["low", "medium", "high"] | None = None
    reasoning: str = Field(default="", max_length=20_000)


class ConversationRequest(BaseModel):
    topic_id: str | None = None
    material_id: str | None = None
    classroom_resource_id: str | None = None


InputMode = Literal["text", "voice"]
OutputMode = Literal["speech", "written", "captions"]
LearningStyle = Literal["step_by_step", "interactive"]
CommunicationProfile = Literal[
    "listen-type", "speak-read", "text-first", "voice-text", "custom"
]
LanguageTag = Literal[
    "en-IN", "kn-IN", "hi-IN", "ur-IN", "ta-IN", "te-IN", "ml-IN", "bn-IN",
    "gu-IN", "mr-IN", "pa-IN", "or-IN", "as-IN", "kok-IN", "tcy-IN", "kfa-IN",
    "byw-IN", "sa-IN", "es-ES", "fr-FR", "ar-SA",
]


class TutorMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8_000)
    language: str | None = Field(default=None, min_length=2, max_length=60)
    simple_language: bool = False
    learning_styles: list[LearningStyle] = Field(
        default_factory=lambda: ["step_by_step"], min_length=1, max_length=2
    )


class StudentLanguageRequest(BaseModel):
    language: str = Field(min_length=2, max_length=60)
    sync_input_language: bool = False


class CommunicationPreferencesRequest(BaseModel):
    communication_profile: CommunicationProfile = "custom"
    input_modes: list[InputMode] = Field(min_length=1, max_length=2)
    output_modes: list[OutputMode] = Field(min_length=1, max_length=3)
    learning_styles: list[LearningStyle] = Field(
        default_factory=lambda: ["step_by_step"], min_length=1, max_length=2
    )
    input_language: LanguageTag = "en-IN"
    output_language: LanguageTag = "en-IN"
    speech_rate: float = Field(default=1.0, ge=0.5, le=2.0)
    caption_size: Literal["small", "medium", "large"] = "medium"
    simple_language: bool = False
    high_contrast: bool = False


def request_ai_json(instructions: str, payload: dict) -> dict:
    try:
        return generate_json(instructions, payload)
    except AIServiceError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error


def owned_topic_materials(
    connection: sqlite3.Connection, topic_id: str, user_id: str
) -> tuple[sqlite3.Row, list[sqlite3.Row]]:
    topic = connection.execute(
        """
        SELECT t.id, t.name, t.description, t.subject_id
        FROM topics t
        WHERE t.id = ? AND t.user_id = ?
        """,
        (topic_id, user_id),
    ).fetchone()
    if topic is None:
        raise HTTPException(status_code=404, detail="Topic not found.")
    materials = connection.execute(
        """
        SELECT id, title, extracted_text FROM materials
        WHERE user_id = ? AND subject_id = ?
        ORDER BY created_at DESC LIMIT 20
        """,
        (user_id, topic["subject_id"]),
    ).fetchall()
    if not materials:
        raise HTTPException(
            status_code=422,
            detail="Upload study material to this subject before generating questions.",
        )
    return topic, materials


def issue_session(response: Response, user_id: str) -> None:
    token = new_session_token()
    expires_at = utc_now() + SESSION_TTL
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO sessions(token_hash, user_id, expires_at) VALUES (?, ?, ?)",
            (token_digest(token), user_id, expires_at.isoformat()),
        )
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_TTL.total_seconds()),
        httponly=True,
        secure=APP_ENV == "production",
        samesite="lax",
        path="/",
    )


def current_user(request: Request) -> dict:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status_code=401, detail="Please sign in to continue.")
    with database.connect() as connection:
        row = connection.execute(
            """
            SELECT users.id, users.name, users.email, users.role
            FROM sessions JOIN users ON users.id = sessions.user_id
            WHERE sessions.token_hash = ? AND sessions.expires_at > ?
            """,
            (token_digest(token), iso_now()),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="Your session expired. Please sign in again.")
    return dict(row)


User = Annotated[dict, Depends(current_user)]


def require_owned_subject(connection: sqlite3.Connection, subject_id: str, user_id: str) -> sqlite3.Row:
    row = connection.execute(
        "SELECT id FROM subjects WHERE id = ? AND user_id = ?", (subject_id, user_id)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Subject not found.")
    return row


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/ai/status")
def ai_status() -> dict:
    provider = (AI_PROVIDER or "openai").lower()
    if provider == "gemini":
        configured = bool(GEMINI_API_KEY)
        model = GEMINI_MODEL
        key_name = "GEMINI_API_KEY"
    else:
        configured = bool(OPENAI_API_KEY)
        model = OPENAI_MODEL
        key_name = "OPENAI_API_KEY"
    if not configured:
        return {
            "provider": provider,
            "model": model,
            "configured": False,
            "availability": "not_configured",
            "message": f"AI is not configured. Add {key_name} to the backend .env file.",
        }
    return {
        "provider": provider,
        "model": model,
        "configured": True,
        "availability": "unverified",
        "message": "AI is configured, but live provider availability is not checked by this status endpoint.",
    }


@app.post("/api/auth/register", status_code=201)
def register(payload: RegisterRequest, response: Response) -> dict:
    name = payload.name.strip()
    email = payload.email.strip().lower()
    if not name:
        raise HTTPException(status_code=422, detail="Name cannot be blank.")
    if not EMAIL_PATTERN.fullmatch(email):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    user_id = str(uuid.uuid4())
    try:
        with database.connect() as connection:
            connection.execute(
                """
                INSERT INTO users(id, name, email, role, password_hash, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, name, email, payload.role, hash_password(payload.password), iso_now()),
            )
    except sqlite3.IntegrityError as error:
        raise HTTPException(
            status_code=409, detail="An account with that email already exists."
        ) from error
    issue_session(response, user_id)
    return {"id": user_id, "name": name, "email": email, "role": payload.role}


@app.post("/api/auth/login")
def login(payload: LoginRequest, response: Response) -> dict:
    email = payload.email.strip().lower()
    with database.connect() as connection:
        user = connection.execute(
            "SELECT id, name, email, role, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()
    if user is None or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    issue_session(response, user["id"])
    return {key: user[key] for key in ("id", "name", "email", "role")}


@app.get("/api/auth/me")
def get_me(user: User) -> dict:
    return user


@app.get("/api/auth/session")
def auth_session(request: Request) -> dict:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return {"authenticated": False, "user": None}
    with database.connect() as connection:
        row = connection.execute(
            """
            SELECT users.id, users.name, users.email, users.role
            FROM sessions JOIN users ON users.id = sessions.user_id
            WHERE sessions.token_hash = ? AND sessions.expires_at > ?
            """,
            (token_digest(token), iso_now()),
        ).fetchone()
    if row is None:
        return {"authenticated": False, "user": None}
    return {"authenticated": True, "user": dict(row)}


def serialize_communication_preferences(row: sqlite3.Row | None) -> dict:
    if row is None:
        return {
            "communication_profile": "custom",
            "input_modes": ["text"],
            "output_modes": ["written", "captions"],
            "learning_styles": ["step_by_step"],
            "input_language": "en-IN",
            "output_language": "en-IN",
            "speech_rate": 1.0,
            "caption_size": "medium",
            "simple_language": False,
            "high_contrast": False,
        }
    return {
        "communication_profile": row["communication_profile"],
        "input_modes": json.loads(row["input_modes_json"]),
        "output_modes": json.loads(row["output_modes_json"]),
        "learning_styles": json.loads(row["learning_styles_json"]),
        "input_language": row["input_language"],
        "output_language": row["output_language"],
        "speech_rate": row["speech_rate"],
        "caption_size": row["caption_size"],
        "simple_language": bool(row["simple_language"]),
        "high_contrast": bool(row["high_contrast"]),
    }


@app.get("/api/preferences/communication")
def get_communication_preferences(user: User) -> dict:
    with database.connect() as connection:
        row = connection.execute(
            "SELECT * FROM communication_preferences WHERE user_id = ?",
            (user["id"],),
        ).fetchone()
    return serialize_communication_preferences(row)


def _upsert_communication_preferences(
    connection: sqlite3.Connection,
    user_id: str,
    payload: CommunicationPreferencesRequest,
) -> dict:
    values = payload.model_dump()
    connection.execute(
        """
        INSERT INTO communication_preferences(
            user_id, communication_profile, input_modes_json, output_modes_json,
            learning_styles_json, input_language, output_language, speech_rate, caption_size,
            simple_language, high_contrast, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            communication_profile = excluded.communication_profile,
            input_modes_json = excluded.input_modes_json,
            output_modes_json = excluded.output_modes_json,
            learning_styles_json = excluded.learning_styles_json,
            input_language = excluded.input_language,
            output_language = excluded.output_language,
            speech_rate = excluded.speech_rate,
            caption_size = excluded.caption_size,
            simple_language = excluded.simple_language,
            high_contrast = excluded.high_contrast,
            updated_at = excluded.updated_at
        """,
        (
            user_id,
            values["communication_profile"],
            json.dumps(values["input_modes"]),
            json.dumps(values["output_modes"]),
            json.dumps(values["learning_styles"]),
            values["input_language"],
            values["output_language"],
            values["speech_rate"],
            values["caption_size"],
            int(values["simple_language"]),
            int(values["high_contrast"]),
            iso_now(),
        ),
    )
    row = connection.execute(
        "SELECT * FROM communication_preferences WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    return serialize_communication_preferences(row)


@app.put("/api/preferences/communication")
def update_communication_preferences(
    payload: CommunicationPreferencesRequest, user: User
) -> dict:
    with database.connect() as connection:
        saved = _upsert_communication_preferences(connection, user["id"], payload)
        if user.get("role") == "student":
            lang_spec = multilingual.resolve_language(payload.output_language)
            connection.execute(
                """
                INSERT INTO student_profiles(
                    user_id, preferred_language, onboarding_completed, onboarding_skipped, updated_at
                ) VALUES (?, ?, 0, 0, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    preferred_language = excluded.preferred_language,
                    updated_at = excluded.updated_at
                """,
                (user["id"], lang_spec.name, iso_now()),
            )
        return saved


@app.get("/api/languages")
def get_supported_languages() -> list[dict[str, str]]:
    return multilingual.list_supported_languages()


@app.get("/api/student/language")
def get_student_language(user: User) -> dict[str, str]:
    with database.connect() as connection:
        spec = multilingual.get_user_preferred_language(connection, user["id"])
    return {
        "preferred_language": spec.name,
        "language_tag": spec.tag,
        "native_name": spec.native_name,
        "display_name": spec.display_name,
        "direction": spec.direction,
    }


@app.put("/api/student/language")
def update_student_language(payload: StudentLanguageRequest, user: User) -> dict[str, str]:
    try:
        with database.connect() as connection:
            spec = multilingual.save_user_preferred_language(
                connection,
                user["id"],
                payload.language,
                user_role=user.get("role", "student"),
                sync_input_language=payload.sync_input_language,
            )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {
        "preferred_language": spec.name,
        "language_tag": spec.tag,
        "native_name": spec.native_name,
        "display_name": spec.display_name,
        "direction": spec.direction,
    }


@app.post("/api/auth/logout")
def logout(request: Request, response: Response) -> dict:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with database.connect() as connection:
            connection.execute(
                "DELETE FROM sessions WHERE token_hash = ?", (token_digest(token),)
            )
    response.delete_cookie(
        SESSION_COOKIE, httponly=True, secure=APP_ENV == "production", samesite="lax", path="/"
    )
    return {"signed_out": True}


@app.get("/api/subjects")
def list_subjects(user: User) -> list[dict]:
    with database.connect() as connection:
        rows = connection.execute(
            """
            SELECT s.id, s.name, s.description, s.created_at,
                   COUNT(DISTINCT m.id) AS material_count,
                   COUNT(DISTINCT t.id) AS topic_count
            FROM subjects s
            LEFT JOIN materials m ON m.subject_id = s.id
            LEFT JOIN topics t ON t.subject_id = s.id
            WHERE s.user_id = ?
            GROUP BY s.id
            ORDER BY s.created_at DESC
            """,
            (user["id"],),
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/subjects", status_code=201)
def create_subject(payload: SubjectRequest, user: User) -> dict:
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Subject name cannot be blank.")
    subject_id = str(uuid.uuid4())
    try:
        with database.connect() as connection:
            connection.execute(
                """
                INSERT INTO subjects(id, user_id, name, description, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (subject_id, user["id"], name, payload.description.strip(), iso_now()),
            )
    except sqlite3.IntegrityError as error:
        raise HTTPException(
            status_code=409, detail="You already have a subject with that name."
        ) from error
    return {
        "id": subject_id,
        "name": name,
        "description": payload.description.strip(),
        "material_count": 0,
        "topic_count": 0,
    }


@app.delete("/api/subjects/{subject_id}", status_code=204)
def delete_subject(subject_id: str, user: User) -> Response:
    with database.connect() as connection:
        require_owned_subject(connection, subject_id, user["id"])
        material_paths = connection.execute(
            "SELECT stored_path FROM materials WHERE subject_id = ? AND user_id = ?",
            (subject_id, user["id"]),
        ).fetchall()
        connection.execute(
            "DELETE FROM subjects WHERE id = ? AND user_id = ?", (subject_id, user["id"])
        )
    for row in material_paths:
        Path(row["stored_path"]).unlink(missing_ok=True)
    return Response(status_code=204)


@app.get("/api/subjects/{subject_id}/topics")
def list_topics(subject_id: str, user: User) -> list[dict]:
    with database.connect() as connection:
        require_owned_subject(connection, subject_id, user["id"])
        rows = connection.execute(
            """
            SELECT id, subject_id, name, description, created_at
            FROM topics WHERE subject_id = ? AND user_id = ? ORDER BY created_at
            """,
            (subject_id, user["id"]),
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/subjects/{subject_id}/topics", status_code=201)
def create_topic(subject_id: str, payload: TopicRequest, user: User) -> dict:
    topic_id = str(uuid.uuid4())
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Topic name cannot be blank.")
    try:
        with database.connect() as connection:
            require_owned_subject(connection, subject_id, user["id"])
            connection.execute(
                """
                INSERT INTO topics(id, user_id, subject_id, name, description, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (topic_id, user["id"], subject_id, name, payload.description.strip(), iso_now()),
            )
    except sqlite3.IntegrityError as error:
        raise HTTPException(
            status_code=409, detail="That topic already exists in this subject."
        ) from error
    return {
        "id": topic_id,
        "subject_id": subject_id,
        "name": name,
        "description": payload.description.strip(),
    }


@app.post("/api/materials/{material_id}/analyze", status_code=200)
def analyze_material(
    material_id: str, payload: AnalyzeMaterialRequest, user: User
) -> dict:
    with database.connect() as connection:
        material = connection.execute(
            """
            SELECT id, subject_id, title, extracted_text
            FROM materials WHERE id = ? AND user_id = ?
            """,
            (material_id, user["id"]),
        ).fetchone()
        if material is None:
            raise HTTPException(status_code=404, detail="Study material not found.")
        if material["subject_id"] is None:
            raise HTTPException(
                status_code=422,
                detail="Assign this material to a subject before analyzing it.",
            )

    result = request_ai_json(
        "Analyze only the supplied study material. Identify distinct, teachable concepts. "
        "Do not invent content unsupported by the notes. Return JSON with a 'topics' array; "
        "each item must have 'name' and a concise 'description'. Use the requested language.",
        {
            "material_title": material["title"],
            "source_text": material["extracted_text"][:100_000],
            "language": payload.language,
        },
    )
    topics = result.get("topics")
    if not isinstance(topics, list) or not topics:
        raise HTTPException(
            status_code=502, detail="The AI did not return any topics for this material."
        )
    saved_topics = []
    with database.connect() as connection:
        require_owned_subject(connection, material["subject_id"], user["id"])
        for item in topics[:20]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()[:120]
            description = str(item.get("description", "")).strip()[:2000]
            if not name:
                continue
            connection.execute(
                """
                INSERT OR IGNORE INTO topics(id, user_id, subject_id, name, description, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    user["id"],
                    material["subject_id"],
                    name,
                    description,
                    iso_now(),
                ),
            )
            row = connection.execute(
                """
                SELECT id, subject_id, name, description, created_at
                FROM topics WHERE user_id = ? AND subject_id = ? AND name = ?
                """,
                (user["id"], material["subject_id"], name),
            ).fetchone()
            if row:
                saved_topics.append(dict(row))
    if not saved_topics:
        raise HTTPException(status_code=502, detail="The AI returned invalid topic data.")
    return {"material_id": material_id, "topics": saved_topics}


@app.get("/api/materials")
def list_materials(user: User) -> list[dict]:
    with database.connect() as connection:
        rows = connection.execute(
            """
            SELECT id, subject_id, title, original_name, media_type, size_bytes, created_at
            FROM materials WHERE user_id = ? ORDER BY created_at DESC
            """,
            (user["id"],),
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/materials", status_code=201)
async def upload_material(
    user: User,
    file: Annotated[UploadFile, File()],
    subject_id: Annotated[str | None, Form()] = None,
    title: Annotated[str | None, Form()] = None,
    ai_processing_consent: Annotated[bool, Form()] = False,
) -> dict:
    content, original_name, extracted_text = await read_material(file)
    if not extracted_text:
        if not ai_processing_consent:
            raise HTTPException(
                status_code=422,
                detail="Confirm that the file may be sent to Gemini for text extraction.",
            )
        media_type = material_media_type(original_name, file.content_type)
        try:
            extracted_text = extract_material_text(content, media_type)
        except AIServiceError as error:
            raise HTTPException(status_code=error.status_code, detail=str(error)) from error
        if not extracted_text:
            raise HTTPException(
                status_code=422,
                detail="No readable study text was detected. Try a clearer image or a text-selectable document.",
            )
    material_id = str(uuid.uuid4())
    if subject_id:
        with database.connect() as connection:
            require_owned_subject(connection, subject_id, user["id"])
    destination = store_material(user["id"], material_id, original_name, content)
    material_title = (title or "").strip() or Path(original_name).stem[:160]
    media_type = material_media_type(original_name, file.content_type)
    database_saved = False
    try:
        with database.connect() as connection:
            connection.execute(
                """
                INSERT INTO materials(
                    id, user_id, subject_id, title, original_name, stored_path,
                    media_type, size_bytes, extracted_text, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    material_id,
                    user["id"],
                    subject_id,
                    material_title,
                    original_name,
                    str(destination),
                    media_type,
                    len(content),
                    extracted_text,
                    iso_now(),
                ),
            )
        database_saved = True
    finally:
        if not database_saved:
            destination.unlink(missing_ok=True)
    return {
        "id": material_id,
        "subject_id": subject_id,
        "title": material_title,
        "original_name": original_name,
        "media_type": media_type,
        "size_bytes": len(content),
        "created_at": iso_now(),
    }


@app.delete("/api/materials/{material_id}", status_code=204)
def delete_material(material_id: str, user: User) -> Response:
    with database.connect() as connection:
        row = connection.execute(
            "SELECT stored_path FROM materials WHERE id = ? AND user_id = ?",
            (material_id, user["id"]),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Study material not found.")
        stored_path = Path(row["stored_path"])
        connection.execute(
            "DELETE FROM materials WHERE id = ? AND user_id = ?", (material_id, user["id"])
        )
    stored_path.unlink(missing_ok=True)
    return Response(status_code=204)


@app.get("/api/learning/overview")
def learning_overview(user: User) -> dict:
    with database.connect() as connection:
        subjects = connection.execute(
            "SELECT COUNT(*) FROM subjects WHERE user_id = ?", (user["id"],)
        ).fetchone()[0]
        materials = connection.execute(
            "SELECT COUNT(*) FROM materials WHERE user_id = ?", (user["id"],)
        ).fetchone()[0]
        topics = connection.execute(
            "SELECT COUNT(*) FROM topics WHERE user_id = ?", (user["id"],)
        ).fetchone()[0]
        sessions = connection.execute(
            "SELECT COUNT(*) FROM learning_sessions WHERE user_id = ?", (user["id"],)
        ).fetchone()[0]
        attempts = connection.execute(
            "SELECT COUNT(*) FROM attempts WHERE user_id = ?", (user["id"],)
        ).fetchone()[0]
    return {
        "subjects": subjects,
        "materials": materials,
        "topics": topics,
        "learning_sessions": sessions,
        "answer_attempts": attempts,
        "state": "ready" if subjects or materials else "empty",
    }


@app.post("/api/learning/sessions", status_code=201)
def start_learning_session(payload: LearningSessionRequest, user: User) -> dict:
    session_id = str(uuid.uuid4())
    with database.connect() as connection:
        topic = connection.execute(
            """
            SELECT id, subject_id FROM topics
            WHERE id = ? AND user_id = ?
            """,
            (payload.topic_id, user["id"]),
        ).fetchone()
        if topic is None:
            raise HTTPException(status_code=404, detail="Topic not found.")
        started_at = iso_now()
        connection.execute(
            """
            INSERT INTO learning_sessions(id, user_id, subject_id, topic_id, started_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session_id, user["id"], topic["subject_id"], topic["id"], started_at),
        )
    return {
        "id": session_id,
        "topic_id": payload.topic_id,
        "started_at": started_at,
        "ended_at": None,
    }


@app.post("/api/learning/sessions/{session_id}/finish")
def finish_learning_session(session_id: str, user: User) -> dict:
    with database.connect() as connection:
        row = connection.execute(
            """
            SELECT id, started_at, ended_at FROM learning_sessions
            WHERE id = ? AND user_id = ?
            """,
            (session_id, user["id"]),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Learning session not found.")
        ended_at = row["ended_at"] or iso_now()
        connection.execute(
            """
            UPDATE learning_sessions SET ended_at = ?
            WHERE id = ? AND user_id = ? AND ended_at IS NULL
            """,
            (ended_at, session_id, user["id"]),
        )
    duration_seconds = max(
        0,
        int(
            (
                datetime.fromisoformat(ended_at)
                - datetime.fromisoformat(row["started_at"])
            ).total_seconds()
        ),
    )
    return {"id": session_id, "ended_at": ended_at, "duration_seconds": duration_seconds}


@app.get("/api/learning/recommendations")
def learning_recommendations(user: User) -> list[dict]:
    with database.connect() as connection:
        return adaptive.recommendations(connection, user["id"])


@app.get("/api/learning/sessions")
def list_learning_sessions(user: User) -> list[dict]:
    with database.connect() as connection:
        rows = connection.execute(
            """
            SELECT l.id, l.topic_id, l.started_at, l.ended_at,
                   s.name AS subject, t.name AS topic,
                   COUNT(DISTINCT a.id) AS answer_attempts,
                   COALESCE(SUM(a.response_ms), 0) AS answer_time_ms
            FROM learning_sessions l
            JOIN subjects s ON s.id = l.subject_id AND s.user_id = l.user_id
            LEFT JOIN topics t ON t.id = l.topic_id AND t.user_id = l.user_id
            LEFT JOIN assessments q ON q.session_id = l.id AND q.user_id = l.user_id
            LEFT JOIN attempts a ON a.assessment_id = q.id AND a.user_id = l.user_id
            WHERE l.user_id = ?
            GROUP BY l.id
            ORDER BY l.started_at DESC LIMIT 100
            """,
            (user["id"],),
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        end_time = datetime.fromisoformat(item["ended_at"]) if item["ended_at"] else utc_now()
        start_time = datetime.fromisoformat(item["started_at"])
        item["duration_seconds"] = max(0, int((end_time - start_time).total_seconds()))
        result.append(item)
    return result


@app.get("/api/learning/attempts")
def list_assessment_attempts(
    user: User, limit: Annotated[int, Query(ge=1, le=100)] = 50
) -> list[dict]:
    with database.connect() as connection:
        rows = connection.execute(
            """
            SELECT a.id, a.score, a.is_correct, a.feedback, a.misconceptions_json,
                   a.response_ms, a.confidence_level, a.reasoning_text,
                   a.is_delayed_recall, a.created_at, q.question, q.question_type,
                   t.name AS topic, s.name AS subject
            FROM attempts a
            JOIN assessments q ON q.id = a.assessment_id
            JOIN topics t ON t.id = q.topic_id
            JOIN subjects s ON s.id = t.subject_id
            WHERE a.user_id = ? AND q.user_id = ? AND t.user_id = ? AND s.user_id = ?
            ORDER BY a.created_at DESC LIMIT ?
            """,
            (user["id"], user["id"], user["id"], user["id"], limit),
        ).fetchall()
    attempts = []
    for row in rows:
        item = dict(row)
        item["misconceptions"] = json.loads(item.pop("misconceptions_json"))
        item["is_correct"] = bool(item["is_correct"])
        item["is_delayed_recall"] = bool(item["is_delayed_recall"])
        attempts.append(item)
    return attempts


@app.post("/api/ai/conversations", status_code=201)
def create_conversation(payload: ConversationRequest, user: User) -> dict:
    conversation_id = str(uuid.uuid4())
    with database.connect() as connection:
        if payload.material_id and payload.classroom_resource_id:
            raise HTTPException(status_code=422, detail="Select one study source at a time.")

        source_type = "general"
        source_id = None
        source_title = ""
        if payload.material_id:
            material = connection.execute(
                """
                SELECT id, title, extracted_text FROM materials
                WHERE id = ? AND user_id = ?
                """,
                (payload.material_id, user["id"]),
            ).fetchone()
            if material is None:
                raise HTTPException(status_code=404, detail="Study material not found.")
            source_type = "personal_material"
            source_id = material["id"]
            source_title = material["title"]
        elif payload.classroom_resource_id:
            resource = connection.execute(
                """
                SELECT r.id, r.title
                FROM classroom_resources r
                JOIN classroom_memberships m ON m.classroom_id = r.classroom_id
                WHERE r.id = ? AND m.student_id = ? AND r.teacher_id IS NOT NULL
                """,
                (payload.classroom_resource_id, user["id"]),
            ).fetchone()
            if resource is None:
                raise HTTPException(status_code=404, detail="Classroom resource not found or not authorized.")
            source_type = "classroom_resource"
            source_id = resource["id"]
            source_title = resource["title"]

        if source_type != "general":
            created_at = iso_now()
            connection.execute(
                """
                INSERT INTO general_tutor_conversations(
                    id, user_id, title, source_type, source_id, source_title, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    conversation_id,
                    user["id"],
                    f"{source_title} learning",
                    source_type,
                    source_id,
                    source_title,
                    created_at,
                ),
            )
            return {
                "id": f"general:{conversation_id}",
                "topic_id": None,
                "material_id": payload.material_id,
                "classroom_resource_id": payload.classroom_resource_id,
                "source_type": source_type,
                "source_title": source_title,
                "title": f"{source_title} learning",
                "created_at": created_at,
            }

        if payload.topic_id is None:
            created_at = iso_now()
            connection.execute(
                """
                INSERT INTO general_tutor_conversations(
                    id, user_id, title, source_type, source_id, source_title, created_at
                ) VALUES (?, ?, ?, 'general', NULL, '', ?)
                """,
                (conversation_id, user["id"], "General learning", created_at),
            )
            return {
                "id": f"general:{conversation_id}",
                "topic_id": None,
                "material_id": None,
                "classroom_resource_id": None,
                "source_type": "general",
                "source_title": "",
                "title": "General learning",
                "created_at": created_at,
            }
        topic = connection.execute(
            "SELECT id, name FROM topics WHERE id = ? AND user_id = ?",
            (payload.topic_id, user["id"]),
        ).fetchone()
        if topic is None:
            raise HTTPException(status_code=404, detail="Topic not found.")
        created_at = iso_now()
        connection.execute(
            """
            INSERT INTO tutor_conversations(id, user_id, topic_id, title, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (conversation_id, user["id"], payload.topic_id, topic["name"], created_at),
        )
    return {
        "id": conversation_id,
        "topic_id": payload.topic_id,
        "title": topic["name"],
        "created_at": created_at,
    }


@app.get("/api/ai/conversations")
def list_conversations(user: User) -> list[dict]:
    with database.connect() as connection:
        rows = connection.execute(
            """
            SELECT c.id, c.topic_id, c.title, c.created_at, t.name AS topic,
                   'topic_material' AS source_type, NULL AS source_id, t.name AS source_title
            FROM tutor_conversations c JOIN topics t ON t.id = c.topic_id
            WHERE c.user_id = ?
            UNION ALL
            SELECT 'general:' || c.id AS id, NULL AS topic_id, c.title,
                   c.created_at,
                   CASE c.source_type
                       WHEN 'personal_material' THEN 'Personal material: ' || c.source_title
                       WHEN 'classroom_resource' THEN 'Classroom resource: ' || c.source_title
                       ELSE 'General learning'
                   END AS topic,
                   c.source_type AS source_type,
                   c.source_id AS source_id,
                   c.source_title AS source_title
            FROM general_tutor_conversations c
            WHERE c.user_id = ?
            ORDER BY created_at DESC
            """,
            (user["id"], user["id"]),
        ).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/ai/conversations/{conversation_id}/messages")
def list_conversation_messages(conversation_id: str, user: User) -> list[dict]:
    is_general = conversation_id.startswith("general:")
    stored_id = conversation_id[len("general:"):] if is_general else conversation_id
    with database.connect() as connection:
        conversation_table = (
            "general_tutor_conversations" if is_general else "tutor_conversations"
        )
        message_table = "general_tutor_messages" if is_general else "tutor_messages"
        conversation = connection.execute(
            f"SELECT id FROM {conversation_table} WHERE id = ? AND user_id = ?",
            (stored_id, user["id"]),
        ).fetchone()
        if conversation is None:
            raise HTTPException(status_code=404, detail="Study conversation not found.")
        rows = connection.execute(
            f"""
            SELECT id, role, content, created_at FROM {message_table}
            WHERE conversation_id = ? AND user_id = ? ORDER BY created_at
            """,
            (stored_id, user["id"]),
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/ai/conversations/{conversation_id}/messages", status_code=201)
def send_tutor_message(
    conversation_id: str, payload: TutorMessageRequest, user: User
) -> dict:
    is_general = conversation_id.startswith("general:")
    stored_id = conversation_id[len("general:"):] if is_general else conversation_id
    with database.connect() as connection:
        target_language = multilingual.resolve_effective_language(
            connection, user["id"], payload.language
        )
        if is_general:
            conversation = connection.execute(
                """
                SELECT id, title, source_type, source_id, source_title
                FROM general_tutor_conversations
                WHERE id = ? AND user_id = ?
                """,
                (stored_id, user["id"]),
            ).fetchone()
            if conversation is None:
                raise HTTPException(status_code=404, detail="Study conversation not found.")
            history = connection.execute(
                """
                SELECT role, content FROM general_tutor_messages
                WHERE conversation_id = ? AND user_id = ?
                ORDER BY created_at DESC LIMIT 12
                """,
                (stored_id, user["id"]),
            ).fetchall()
            materials = []
            tutor_context = {
                "subject_name": "General learning",
                "topic_name": conversation["title"],
                "topic_description": "",
            }
            if conversation["source_type"] == "personal_material":
                material = connection.execute(
                    """
                    SELECT title, extracted_text FROM materials
                    WHERE id = ? AND user_id = ?
                    """,
                    (conversation["source_id"], user["id"]),
                ).fetchone()
                if material:
                    materials = [material]
                    tutor_context["subject_name"] = "Personal study material"
                    tutor_context["topic_name"] = conversation["source_title"]
            elif conversation["source_type"] == "classroom_resource":
                resource = connection.execute(
                    """
                    SELECT r.title, r.content AS extracted_text
                    FROM classroom_resources r
                    JOIN classroom_memberships m ON m.classroom_id = r.classroom_id
                    WHERE r.id = ? AND m.student_id = ?
                    """,
                    (conversation["source_id"], user["id"]),
                ).fetchone()
                if resource:
                    materials = [resource]
                    tutor_context["subject_name"] = "Classroom resource"
                    tutor_context["topic_name"] = conversation["source_title"]
        else:
            conversation = connection.execute(
                """
                SELECT c.id, c.topic_id, t.name AS topic_name, t.description AS topic_description,
                       s.id AS subject_id, s.name AS subject_name
                FROM tutor_conversations c
                JOIN topics t ON t.id = c.topic_id
                JOIN subjects s ON s.id = t.subject_id
                WHERE c.id = ? AND c.user_id = ? AND t.user_id = ? AND s.user_id = ?
                """,
                (stored_id, user["id"], user["id"], user["id"]),
            ).fetchone()
            if conversation is None:
                raise HTTPException(status_code=404, detail="Study conversation not found.")
            materials = connection.execute(
                """
                SELECT title, extracted_text FROM materials
                WHERE user_id = ? AND subject_id = ?
                ORDER BY created_at DESC LIMIT 10
                """,
                (user["id"], conversation["subject_id"]),
            ).fetchall()
            history = connection.execute(
                """
                SELECT role, content FROM tutor_messages
                WHERE conversation_id = ? AND user_id = ?
                ORDER BY created_at DESC LIMIT 12
                """,
                (stored_id, user["id"]),
            ).fetchall()
            tutor_context = {
                "subject_name": conversation["subject_name"],
                "topic_name": conversation["topic_name"],
                "topic_description": conversation["topic_description"],
            }
    result = multilingual.generate_tutor_response(
        learning_mode="study_material" if materials else "general_ai_learning",
        subject_name=tutor_context["subject_name"],
        topic_name=tutor_context["topic_name"],
        topic_description=tutor_context["topic_description"],
        study_notes=[
            {"title": row["title"], "text": row["extracted_text"][:20_000]}
            for row in materials
        ],
        recent_conversation=[dict(row) for row in reversed(history)],
        student_message=payload.message.strip(),
        target_language=target_language,
        simple_language=payload.simple_language,
        learning_styles=payload.learning_styles,
        ai_caller=request_ai_json,
    )
    answer = result["answer"]
    follow_up = result["follow_up_question"]
    if not answer:
        raise HTTPException(status_code=502, detail="The AI returned an empty explanation.")
    now = iso_now()
    student_message_id = str(uuid.uuid4())
    assistant_message_id = str(uuid.uuid4())
    assistant_content = answer[:10_000]
    if follow_up:
        assistant_content = f"{assistant_content}\n\nFollow-up: {follow_up[:1900]}"
    with database.connect() as connection:
        message_table = (
            "general_tutor_messages" if is_general else "tutor_messages"
        )
        connection.executemany(
            f"""
            INSERT INTO {message_table}(id, conversation_id, user_id, role, content, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    student_message_id,
                    stored_id,
                    user["id"],
                    "student",
                    payload.message.strip(),
                    now,
                ),
                (
                    assistant_message_id,
                    stored_id,
                    user["id"],
                    "assistant",
                    assistant_content,
                    now,
                ),
            ],
        )
    return {
        "student_message": {
            "id": student_message_id,
            "role": "student",
            "content": payload.message.strip(),
            "created_at": now,
        },
        "assistant_message": {
            "id": assistant_message_id,
            "role": "assistant",
            "content": assistant_content,
            "created_at": now,
        },
        "follow_up_question": follow_up[:4000],
        "response_language": target_language.name,
        "language_tag": target_language.tag,
        "text_direction": target_language.direction,
        "detected_input_language": result["detected_input_language"],
    }


@app.post("/api/topics/{topic_id}/questions", status_code=201)
def generate_questions(
    topic_id: str, payload: QuestionSetRequest, user: User
) -> dict:
    with database.connect() as connection:
        target_language = multilingual.resolve_effective_language(
            connection, user["id"], payload.language
        ).name
        topic, materials = owned_topic_materials(connection, topic_id, user["id"])
        session = connection.execute(
            """
            SELECT id FROM learning_sessions
            WHERE id = ? AND user_id = ? AND topic_id = ? AND ended_at IS NULL
            """,
            (payload.session_id, user["id"], topic_id),
        ).fetchone()
        if session is None:
            raise HTTPException(
                status_code=404, detail="Active learning session for this topic not found."
            )
        performance = adaptive.topic_performance(connection, user["id"], topic_id)
        recent_attempts = connection.execute(
            """
            SELECT q.question, q.question_type, a.answer, a.score, a.feedback,
                   a.misconceptions_json
            FROM attempts a JOIN assessments q ON q.id = a.assessment_id
            WHERE a.user_id = ? AND q.topic_id = ?
            ORDER BY a.created_at DESC LIMIT 10
            """,
            (user["id"], topic_id),
        ).fetchall()
    material_context = [
        {"title": row["title"], "text": row["extracted_text"][:30_000]}
        for row in materials
    ]
    recall_hint = (
        " This is a delayed recall check: ask a fresh retrieval or transfer question to verify "
        "retained understanding without hinting the prior answer."
        if payload.is_delayed_recall
        else ""
    )
    result = request_ai_json(
        "Create original learning questions grounded only in the supplied materials. "
        "Follow the requested question type, language, and difficulty. Do not copy any "
        "question in the avoid list. Return JSON with a 'questions' array. Every item must "
        "include 'question', 'options' (an array; four choices for mcq and empty otherwise), "
        "'expected_answer', and 'explanation'. Expected answers and explanations must be "
        "supported by the supplied notes." + recall_hint,
        {
            "topic": {"name": topic["name"], "description": topic["description"]},
            "materials": material_context,
            "question_type": payload.question_type,
            "language": target_language,
            "difficulty": performance["next_difficulty"],
            "requested_count": payload.count,
            "is_delayed_recall": payload.is_delayed_recall,
            "avoid_questions": performance["recent_questions"],
            "recent_performance": [dict(row) for row in recent_attempts],
        },
    )
    generated = result.get("questions")
    if not isinstance(generated, list):
        raise HTTPException(status_code=502, detail="The AI returned an invalid question set.")

    questions = []
    seen = set(performance["existing_fingerprints"])
    for item in generated:
        if not isinstance(item, dict):
            continue
        question = str(item.get("question", "")).strip()
        expected_answer = str(item.get("expected_answer", "")).strip()
        explanation = str(item.get("explanation", "")).strip()
        options = item.get("options", [])
        if not question or not expected_answer or not isinstance(options, list):
            continue
        if payload.question_type == "mcq" and len(options) != 4:
            continue
        normalized_question = " ".join(question.casefold().split())
        fingerprint = hashlib.sha256(normalized_question.encode("utf-8")).hexdigest()
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        questions.append(
            {
                "id": str(uuid.uuid4()),
                "question": question[:4000],
                "question_type": payload.question_type,
                "difficulty": performance["next_difficulty"],
                "options": [str(option)[:1000] for option in options[:4]],
                "expected_answer": expected_answer[:6000],
                "explanation": explanation[:6000],
                "fingerprint": fingerprint,
            }
        )
        if len(questions) >= payload.count:
            break
    if not questions:
        raise HTTPException(
            status_code=502,
            detail="The AI did not return a valid new question. Try again or change the question type.",
        )

    now = iso_now()
    with database.connect() as connection:
        for question in questions:
            connection.execute(
                """
                INSERT INTO assessments(
                    id, user_id, session_id, topic_id, question, question_type,
                    difficulty, options_json, expected_answer, explanation,
                    source_material_id, fingerprint, is_delayed_recall, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    question["id"],
                    user["id"],
                    payload.session_id,
                    topic_id,
                    question["question"],
                    question["question_type"],
                    question["difficulty"],
                    json.dumps(question["options"], ensure_ascii=False),
                    question["expected_answer"],
                    question["explanation"],
                    materials[0]["id"],
                    question["fingerprint"],
                    int(payload.is_delayed_recall),
                    now,
                ),
            )
    public_questions = [
        {key: value for key, value in question.items() if key not in {"expected_answer", "explanation", "fingerprint"}}
        for question in questions
    ]
    return {
        "session_id": payload.session_id,
        "questions": public_questions,
        "requested_count": payload.count,
        "generated_count": len(public_questions),
        "difficulty": performance["next_difficulty"],
        "is_delayed_recall": payload.is_delayed_recall,
    }


VALID_FOLLOWUP_TYPES = {"mcq", "short_answer", "descriptive", "problem_solving"}
VALID_FOLLOWUP_PURPOSES = {
    "reasoning_probe",
    "misconception_check",
    "conceptual_explanation",
    "transfer_application",
    "delayed_recall",
}


def _serialize_diagnostic_step(row: sqlite3.Row, include_evaluation: bool = True) -> dict:
    item = {
        "id": row["id"],
        "sequence_id": row["sequence_id"],
        "topic_id": row["topic_id"],
        "step_order": row["step_order"],
        "step_purpose": row["step_purpose"],
        "question": row["question"],
        "question_type": row["question_type"],
        "options": json.loads(row["options_json"]),
        "evaluation_status": row["evaluation_status"],
        "student_answer": row["student_answer"],
        "student_reasoning": row["student_reasoning"],
        "confidence_level": row["confidence_level"],
        "created_at": row["created_at"],
    }
    if include_evaluation and row["evaluation_status"] == "evaluated":
        item["evaluation"] = json.loads(row["evaluation_json"] or "{}")
        item["score"] = row["score"]
        item["is_correct"] = bool(row["is_correct"]) if row["is_correct"] is not None else None
        item["reasoning_quality"] = row["reasoning_quality"]
        item["explanation_quality"] = row["explanation_quality"]
        item["transfer_quality"] = row["transfer_quality"]
    return item


def _normalize_followup_payload(
    raw_prompt: Any,
    raw_type: Any,
    raw_options: Any,
    raw_expected: Any,
    default_purpose: str,
) -> dict | None:
    prompt = str(raw_prompt or "").strip()[:4000]
    if not prompt:
        return None
    qtype = str(raw_type or "short_answer").strip().lower()
    if qtype not in VALID_FOLLOWUP_TYPES:
        qtype = "problem_solving" if default_purpose == "transfer_application" else "short_answer"
    options = [str(opt).strip()[:1000] for opt in raw_options[:4]] if isinstance(raw_options, list) else []
    options = [opt for opt in options if opt]
    if qtype == "mcq" and len(options) != 4:
        qtype = "short_answer"
        options = []
    if qtype != "mcq":
        options = []
    expected = str(raw_expected or "").strip()[:6000]
    return {
        "question": prompt,
        "question_type": qtype,
        "options": options,
        "expected_answer": expected,
    }


def _generate_diagnostic_step_via_ai(
    *,
    purpose: str,
    topic_name: str,
    topic_description: str,
    source_notes: str,
    prior_question: str,
    student_answer: str,
    student_reasoning: str,
    language: str,
) -> dict:
    preferred_type = "problem_solving" if purpose == "transfer_application" else "short_answer"
    generated = request_ai_json(
        "Generate one answerable diagnostic follow-up question grounded in the topic and notes. "
        "Do not generate a rhetorical hint; ask a concrete question the student can answer. "
        "Supported question_type values: 'mcq', 'short_answer', 'descriptive', 'problem_solving'. "
        "Return JSON with 'question_type', 'question', 'options' (4 choices if mcq else []), "
        "and 'expected_answer'. Use the requested language.",
        {
            "purpose": purpose,
            "preferred_question_type": preferred_type,
            "topic": {"name": topic_name, "description": topic_description},
            "source_notes": source_notes[:25_000],
            "prior_question": prior_question,
            "student_answer": student_answer,
            "student_reasoning": student_reasoning,
            "language": language,
        },
    )
    normalized = _normalize_followup_payload(
        generated.get("question"),
        generated.get("question_type"),
        generated.get("options"),
        generated.get("expected_answer"),
        purpose,
    )
    if normalized is None or not normalized["expected_answer"]:
        raise HTTPException(
            status_code=502, detail="The AI did not return a valid diagnostic follow-up question."
        )
    return normalized


def _validate_evidence_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip()[:600] for item in value[:8] if str(item).strip()]


def _evaluate_initial_submission(
    *,
    user: dict,
    assessment: sqlite3.Row,
    source_notes: str,
    answer: str,
    reasoning: str,
    confidence: str | None,
    response_ms: int,
    language: str,
    is_delayed_recall: bool,
) -> dict:
    answer_clean = answer.strip()
    reasoning_clean = reasoning.strip()
    now = iso_now()

    # Preserve submission before contacting AI so provider failures never lose student work
    pending_id = str(uuid.uuid4())
    with database.connect() as connection:
        connection.execute(
            """
            INSERT INTO pending_submissions(
                id, user_id, assessment_id, session_id, topic_id, answer,
                reasoning, confidence_level, response_ms, language,
                is_delayed_recall, last_error, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?)
            ON CONFLICT(user_id, assessment_id) DO UPDATE SET
                answer = excluded.answer,
                reasoning = excluded.reasoning,
                confidence_level = excluded.confidence_level,
                response_ms = excluded.response_ms,
                language = excluded.language,
                is_delayed_recall = excluded.is_delayed_recall,
                last_error = '',
                updated_at = excluded.updated_at
            """,
            (
                pending_id,
                user["id"],
                assessment["id"],
                assessment["session_id"],
                assessment["topic_id"],
                answer_clean,
                reasoning_clean,
                confidence,
                response_ms,
                language,
                int(is_delayed_recall),
                now,
                now,
            ),
        )

    try:
        evaluation = request_ai_json(
            "Evaluate the student's answer and reasoning against the expected answer and source notes. "
            "Consider correctness, reasoning quality, conceptual explanation, and transfer/application separately. "
            "Do not fabricate evidence that is not present in the student's response. Distinguish directly observed "
            "evidence from your inference. If reasoning is missing, weak, incorrect, or uncertain, set needs_followup=true "
            "and provide a concrete, answerable diagnostic follow-up question (not a static tip). "
            "Return JSON with: 'score' (0 to 1), 'reasoning_quality' ('missing'|'incorrect'|'weak'|'partial'|'strong'), "
            "'reasoning_score' (0 to 1), 'conceptual_explanation_quality' ('missing'|'weak'|'partial'|'strong'), "
            "'conceptual_explanation_score' (0 to 1), 'transfer_quality' ('not_applicable'|'missing'|'weak'|'partial'|'strong'), "
            "'transfer_score' (0 to 1 or null), 'observed_evidence' (array of strings), 'inferred_conclusions' (array of strings), "
            "'uncertainty_status' ('low'|'moderate'|'high'), 'uncertainty_reason' (string), 'feedback' (string), "
            "'simple_explanation' (string), 'misconceptions' (array of objects with 'description', 'evidence_basis', 'better_model'), "
            "'needs_followup' (boolean), 'followup_purpose' ('reasoning_probe'|'misconception_check'|'conceptual_explanation'|'transfer_application'|'none'), "
            "'followup_question_type' ('mcq'|'short_answer'|'descriptive'|'problem_solving'), "
            "'followup_prompt' (string), 'followup_options' (array of 4 strings if mcq else []), "
            "'followup_expected_answer' (string), 'recommended_next_action' (string). Use the requested language.",
            {
                "topic": {
                    "name": assessment["topic_name"],
                    "description": assessment["topic_description"],
                },
                "question": assessment["question"],
                "question_type": assessment["question_type"],
                "expected_answer": assessment["expected_answer"],
                "reference_explanation": assessment["explanation"],
                "source_notes": source_notes[:30_000],
                "student_answer": answer_clean,
                "student_reasoning": reasoning_clean,
                "student_confidence": confidence,
                "is_delayed_recall": is_delayed_recall,
                "language": language,
            },
        )
    except HTTPException as error:
        with database.connect() as connection:
            connection.execute(
                """
                UPDATE pending_submissions SET last_error = ?, updated_at = ?
                WHERE user_id = ? AND assessment_id = ?
                """,
                (str(error.detail)[:1000], iso_now(), user["id"], assessment["id"]),
            )
        raise

    score = evaluation.get("score")
    feedback = str(evaluation.get("feedback", "")).strip()
    simple_explanation = str(evaluation.get("simple_explanation", "")).strip()
    if (
        isinstance(score, bool)
        or not isinstance(score, (int, float))
        or not 0 <= score <= 1
        or not feedback
        or not simple_explanation
    ):
        with database.connect() as connection:
            connection.execute(
                """
                UPDATE pending_submissions SET last_error = ?, updated_at = ?
                WHERE user_id = ? AND assessment_id = ?
                """,
                ("The AI returned an invalid evaluation.", iso_now(), user["id"], assessment["id"]),
            )
        raise HTTPException(status_code=502, detail="The AI returned an invalid evaluation.")

    score = round(float(score), 3)
    is_correct = score >= 0.8

    # Guardrail: MCQ without student-provided reasoning cannot be credited with strong reasoning
    if assessment["question_type"] == "mcq" and not reasoning_clean:
        reasoning_quality, reasoning_score = "missing", 0.0
    else:
        reasoning_quality, reasoning_score = uie.normalize_quality(
            evaluation.get("reasoning_quality"),
            evaluation.get("reasoning_score"),
            default="missing" if not reasoning_clean and assessment["question_type"] == "mcq" else "weak",
        )

    if assessment["question_type"] == "mcq" and not reasoning_clean:
        explanation_quality, explanation_score = "missing", 0.0
    else:
        explanation_quality, explanation_score = uie.normalize_quality(
            evaluation.get("conceptual_explanation_quality"),
            evaluation.get("conceptual_explanation_score"),
            default="weak" if is_correct else "missing",
        )

    transfer_quality, transfer_score = uie.normalize_quality(
        evaluation.get("transfer_quality"),
        evaluation.get("transfer_score"),
        default="not_applicable",
    )
    if assessment["question_type"] == "problem_solving" and transfer_quality == "not_applicable":
        transfer_quality, transfer_score = reasoning_quality, reasoning_score

    misconceptions = uie.normalize_misconceptions(evaluation.get("misconceptions"))
    observed_evidence = _validate_evidence_list(evaluation.get("observed_evidence"))
    inferred_conclusions = _validate_evidence_list(evaluation.get("inferred_conclusions"))
    ai_uncertainty = str(evaluation.get("uncertainty_status", "moderate")).strip().lower()
    if ai_uncertainty not in {"low", "moderate", "high"}:
        ai_uncertainty = "moderate"
    uncertainty_reason = str(evaluation.get("uncertainty_reason", "")).strip()[:1000]
    ai_recommended_action = str(evaluation.get("recommended_next_action", "")).strip()[:1000]
    follow_up_text = str(evaluation.get("followup_prompt") or evaluation.get("follow_up_question") or "").strip()

    attempt_id = str(uuid.uuid4())
    evaluated_at = iso_now()
    evaluation_record = {
        "score": score,
        "is_correct": is_correct,
        "reasoning_quality": reasoning_quality,
        "reasoning_score": reasoning_score,
        "conceptual_explanation_quality": explanation_quality,
        "conceptual_explanation_score": explanation_score,
        "transfer_quality": transfer_quality,
        "transfer_score": transfer_score if transfer_quality != "not_applicable" else None,
        "observed_evidence": observed_evidence,
        "inferred_conclusions": inferred_conclusions,
        "uncertainty_status": ai_uncertainty,
        "uncertainty_reason": uncertainty_reason,
        "recommended_next_action": ai_recommended_action,
    }

    with database.connect() as connection:
        connection.execute(
            """
            INSERT INTO attempts(
                id, user_id, session_id, assessment_id, answer, is_correct,
                score, feedback, misconceptions_json, response_ms,
                reasoning_text, confidence_level, evaluation_json, is_delayed_recall,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                attempt_id,
                user["id"],
                assessment["session_id"],
                assessment["id"],
                answer_clean,
                int(is_correct),
                score,
                feedback[:6000],
                json.dumps([m["description"] for m in misconceptions], ensure_ascii=False),
                response_ms,
                reasoning_clean,
                confidence,
                json.dumps(evaluation_record, ensure_ascii=False),
                int(is_delayed_recall),
                evaluated_at,
            ),
        )
        connection.execute(
            "DELETE FROM pending_submissions WHERE user_id = ? AND assessment_id = ?",
            (user["id"], assessment["id"]),
        )

        # Store independent evidence dimensions
        uie.record_evidence(
            connection,
            user_id=user["id"],
            topic_id=assessment["topic_id"],
            dimension="correctness",
            value_numeric=score,
            value_label="correct" if is_correct else "incorrect",
            evidence_kind="observed",
            source="student_response",
            question_format=assessment["question_type"],
            rationale=f"Score {score} on {assessment['question_type']}.",
            session_id=assessment["session_id"],
            assessment_id=assessment["id"],
            attempt_id=attempt_id,
            is_delayed_recall=is_delayed_recall,
            created_at=evaluated_at,
        )
        calibration_label = uie.record_confidence(
            connection,
            user_id=user["id"],
            topic_id=assessment["topic_id"],
            confidence_level=confidence,
            is_correct=is_correct,
            reasoning_quality=reasoning_quality,
            attempt_id=attempt_id,
            created_at=evaluated_at,
        )
        uie.record_evidence(
            connection,
            user_id=user["id"],
            topic_id=assessment["topic_id"],
            dimension="reasoning",
            value_numeric=reasoning_score,
            value_label=reasoning_quality,
            evidence_kind="observed" if reasoning_quality == "missing" else "inferred",
            source="student_response" if reasoning_quality == "missing" else "ai_evaluator",
            question_format=assessment["question_type"],
            rationale="; ".join(observed_evidence[:2]) or f"Reasoning evaluated as {reasoning_quality}.",
            session_id=assessment["session_id"],
            assessment_id=assessment["id"],
            attempt_id=attempt_id,
            is_delayed_recall=is_delayed_recall,
            created_at=evaluated_at,
        )
        if explanation_quality != "missing":
            uie.record_evidence(
                connection,
                user_id=user["id"],
                topic_id=assessment["topic_id"],
                dimension="conceptual_explanation",
                value_numeric=explanation_score,
                value_label=explanation_quality,
                evidence_kind="inferred",
                source="ai_evaluator",
                question_format=assessment["question_type"],
                rationale=f"Conceptual explanation evaluated as {explanation_quality}.",
                session_id=assessment["session_id"],
                assessment_id=assessment["id"],
                attempt_id=attempt_id,
                is_delayed_recall=is_delayed_recall,
                created_at=evaluated_at,
            )
        if transfer_quality != "not_applicable":
            uie.record_evidence(
                connection,
                user_id=user["id"],
                topic_id=assessment["topic_id"],
                dimension="transfer_application",
                value_numeric=transfer_score,
                value_label=transfer_quality,
                evidence_kind="inferred",
                source="ai_evaluator",
                question_format=assessment["question_type"],
                rationale=f"Transfer/application evaluated as {transfer_quality}.",
                session_id=assessment["session_id"],
                assessment_id=assessment["id"],
                attempt_id=attempt_id,
                is_delayed_recall=is_delayed_recall,
                created_at=evaluated_at,
            )
        if is_delayed_recall:
            retained = is_correct and reasoning_quality in {"partial", "strong"}
            uie.record_evidence(
                connection,
                user_id=user["id"],
                topic_id=assessment["topic_id"],
                dimension="delayed_recall",
                value_numeric=score,
                value_label="retained" if retained else "weakened",
                evidence_kind="observed",
                source="delayed_recall_check",
                question_format=assessment["question_type"],
                rationale=f"Delayed recall check scored {score} with {reasoning_quality} reasoning.",
                session_id=assessment["session_id"],
                assessment_id=assessment["id"],
                attempt_id=attempt_id,
                is_delayed_recall=True,
                created_at=evaluated_at,
            )
            uie.complete_due_delayed_recall(
                connection,
                user_id=user["id"],
                topic_id=assessment["topic_id"],
                recall_score=score,
                retained=retained,
            )

        if misconceptions:
            uie.upsert_misconceptions(
                connection,
                user_id=user["id"],
                topic_id=assessment["topic_id"],
                misconceptions=misconceptions,
                assessment_id=assessment["id"],
                created_at=evaluated_at,
            )

        profile = uie.recompute_topic_profile(
            connection,
            user["id"],
            assessment["topic_id"],
            trigger_event="delayed_recall" if is_delayed_recall else "initial_attempt",
        )
        performance = adaptive.topic_performance(
            connection, user["id"], assessment["topic_id"]
        )

    # Determine if an interactive diagnostic follow-up step is needed
    required_purpose = uie.choose_followup_purpose(
        is_correct=is_correct,
        reasoning_quality=reasoning_quality,
        confidence_level=confidence,
        has_misconceptions=bool(misconceptions),
        profile=profile,
        question_type=assessment["question_type"],
    )
    ai_purpose = str(evaluation.get("followup_purpose", "")).strip().lower()
    if required_purpose is None and evaluation.get("needs_followup") and ai_purpose in VALID_FOLLOWUP_PURPOSES:
        required_purpose = ai_purpose

    diagnostic_sequence_payload = None
    if required_purpose:
        normalized_followup = _normalize_followup_payload(
            evaluation.get("followup_prompt") or evaluation.get("follow_up_question"),
            evaluation.get("followup_question_type"),
            evaluation.get("followup_options"),
            evaluation.get("followup_expected_answer"),
            required_purpose,
        )
        if normalized_followup is None:
            try:
                normalized_followup = _generate_diagnostic_step_via_ai(
                    purpose=required_purpose,
                    topic_name=assessment["topic_name"],
                    topic_description=assessment["topic_description"],
                    source_notes=source_notes,
                    prior_question=assessment["question"],
                    student_answer=answer_clean,
                    student_reasoning=reasoning_clean,
                    language=language,
                )
            except HTTPException:
                # Evaluation itself already succeeded and was saved; skip generating a step if follow-up call fails
                normalized_followup = None

        if normalized_followup is not None:
            sequence_id = str(uuid.uuid4())
            step_id = str(uuid.uuid4())
            seq_status = (
                "awaiting_application"
                if required_purpose == "transfer_application"
                else "awaiting_followup"
            )
            step_now = iso_now()
            with database.connect() as connection:
                connection.execute(
                    """
                    INSERT INTO diagnostic_sequences(
                        id, user_id, session_id, topic_id, initial_assessment_id,
                        initial_attempt_id, status, current_step_index,
                        uncertainty_reason, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                    """,
                    (
                        sequence_id,
                        user["id"],
                        assessment["session_id"],
                        assessment["topic_id"],
                        assessment["id"],
                        attempt_id,
                        seq_status,
                        uncertainty_reason or profile["next_action_reason"],
                        step_now,
                        step_now,
                    ),
                )
                connection.execute(
                    """
                    INSERT INTO diagnostic_steps(
                        id, sequence_id, user_id, topic_id, step_order,
                        step_purpose, question, question_type, options_json,
                        expected_answer, language, evaluation_status, created_at
                    ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, 'unanswered', ?)
                    """,
                    (
                        step_id,
                        sequence_id,
                        user["id"],
                        assessment["topic_id"],
                        required_purpose,
                        normalized_followup["question"],
                        normalized_followup["question_type"],
                        json.dumps(normalized_followup["options"], ensure_ascii=False),
                        normalized_followup["expected_answer"],
                        language,
                        step_now,
                    ),
                )
                step_row = connection.execute(
                    "SELECT * FROM diagnostic_steps WHERE id = ?", (step_id,)
                ).fetchone()
            diagnostic_sequence_payload = {
                "id": sequence_id,
                "status": seq_status,
                "uncertainty_reason": uncertainty_reason or profile["next_action_reason"],
                "active_step": _serialize_diagnostic_step(step_row, include_evaluation=False),
            }

    return {
        "attempt_id": attempt_id,
        "score": score,
        "is_correct": is_correct,
        "feedback": feedback[:6000],
        "misconceptions": [m["description"] for m in misconceptions],
        "misconception_details": misconceptions,
        "simple_explanation": simple_explanation[:6000],
        "follow_up_question": (
            diagnostic_sequence_payload["active_step"]["question"]
            if diagnostic_sequence_payload
            else follow_up_text[:4000]
        ),
        "confidence_level": confidence,
        "calibration_label": calibration_label,
        "reasoning_quality": reasoning_quality,
        "reasoning_score": reasoning_score,
        "conceptual_explanation_quality": explanation_quality,
        "transfer_quality": transfer_quality,
        "observed_evidence": observed_evidence,
        "inferred_conclusions": inferred_conclusions,
        "uncertainty_status": ai_uncertainty,
        "uncertainty_reason": uncertainty_reason,
        "recommended_next_action": ai_recommended_action or profile["next_action_label"],
        "understanding_profile": profile,
        "diagnostic_sequence": diagnostic_sequence_payload,
        "topic_performance": {
            key: performance[key]
            for key in (
                "attempts",
                "mastery",
                "accuracy",
                "response_time_ms",
                "next_difficulty",
            )
        },
    }


def _load_owned_assessment_and_source(
    assessment_id: str, user_id: str
) -> tuple[sqlite3.Row, str]:
    with database.connect() as connection:
        assessment = connection.execute(
            """
            SELECT q.id, q.session_id, q.topic_id, q.question, q.question_type,
                   q.expected_answer, q.explanation, q.source_material_id,
                   q.is_delayed_recall, s.ended_at, t.name AS topic_name,
                   t.description AS topic_description
            FROM assessments q
            JOIN learning_sessions s ON s.id = q.session_id
            JOIN topics t ON t.id = q.topic_id
            WHERE q.id = ? AND q.user_id = ? AND s.user_id = ? AND t.user_id = ?
            """,
            (assessment_id, user_id, user_id, user_id),
        ).fetchone()
        if assessment is None:
            raise HTTPException(status_code=404, detail="Assessment question not found.")
        if assessment["ended_at"] is not None:
            raise HTTPException(status_code=409, detail="This learning session has ended.")
        already_answered = connection.execute(
            "SELECT id FROM attempts WHERE assessment_id = ? AND user_id = ? LIMIT 1",
            (assessment_id, user_id),
        ).fetchone()
        if already_answered:
            raise HTTPException(
                status_code=409,
                detail="This question has already been answered. Generate a new question to continue.",
            )
        source_notes = ""
        if assessment["source_material_id"]:
            source = connection.execute(
                """
                SELECT extracted_text FROM materials
                WHERE id = ? AND user_id = ?
                """,
                (assessment["source_material_id"], user_id),
            ).fetchone()
            if source:
                source_notes = source["extracted_text"]
    return assessment, source_notes


@app.post("/api/assessments/{assessment_id}/answer")
def submit_answer(
    assessment_id: str, payload: AnswerRequest, user: User
) -> dict:
    assessment, source_notes = _load_owned_assessment_and_source(assessment_id, user["id"])
    with database.connect() as connection:
        target_language = multilingual.resolve_effective_language(
            connection, user["id"], payload.language
        ).name
    return _evaluate_initial_submission(
        user=user,
        assessment=assessment,
        source_notes=source_notes,
        answer=payload.answer,
        reasoning=payload.reasoning,
        confidence=payload.confidence,
        response_ms=payload.response_ms,
        language=target_language,
        is_delayed_recall=bool(payload.is_delayed_recall or assessment["is_delayed_recall"]),
    )


@app.post("/api/assessments/{assessment_id}/retry")
def retry_answer_evaluation(assessment_id: str, user: User) -> dict:
    assessment, source_notes = _load_owned_assessment_and_source(assessment_id, user["id"])
    with database.connect() as connection:
        pending = connection.execute(
            """
            SELECT * FROM pending_submissions
            WHERE user_id = ? AND assessment_id = ?
            """,
            (user["id"], assessment_id),
        ).fetchone()
    if pending is None:
        raise HTTPException(status_code=404, detail="No preserved submission waiting for retry.")
    return _evaluate_initial_submission(
        user=user,
        assessment=assessment,
        source_notes=source_notes,
        answer=pending["answer"],
        reasoning=pending["reasoning"],
        confidence=pending["confidence_level"],
        response_ms=pending["response_ms"],
        language=pending["language"],
        is_delayed_recall=bool(pending["is_delayed_recall"]),
    )


def _evaluate_diagnostic_step(
    *,
    user: dict,
    step: sqlite3.Row,
    sequence: sqlite3.Row,
    topic: sqlite3.Row,
    source_notes: str,
) -> dict:
    answer_clean = (step["student_answer"] or "").strip()
    reasoning_clean = (step["student_reasoning"] or "").strip()
    confidence = step["confidence_level"]
    language = step["language"] or "English"

    try:
        evaluation = request_ai_json(
            "Evaluate the student's diagnostic follow-up response. Examine explanation quality, "
            "reasoning, and transfer/application separately. Distinguish observed evidence from inference. "
            "If the student's reasoning is now clear but transfer/application to a new context has not been tested yet, "
            "set needs_application_step=true and provide a concrete problem-solving/application question. "
            "Return JSON with: 'score' (0 to 1), 'reasoning_quality' ('missing'|'incorrect'|'weak'|'partial'|'strong'), "
            "'reasoning_score' (0 to 1), 'conceptual_explanation_quality' ('missing'|'weak'|'partial'|'strong'), "
            "'conceptual_explanation_score' (0 to 1), 'transfer_quality' ('not_applicable'|'missing'|'weak'|'partial'|'strong'), "
            "'transfer_score' (0 to 1 or null), 'observed_evidence' (array of strings), 'inferred_conclusions' (array of strings), "
            "'uncertainty_status' ('low'|'moderate'|'high'), 'uncertainty_reason' (string), 'feedback' (string), "
            "'simple_explanation' (string), 'misconceptions' (array of objects with 'description', 'evidence_basis', 'better_model'), "
            "'misconception_resolved' (boolean), 'needs_application_step' (boolean), "
            "'application_question_type' ('problem_solving'|'short_answer'|'descriptive'|'mcq'), "
            "'application_prompt' (string), 'application_options' (array of 4 strings if mcq else []), "
            "'application_expected_answer' (string), 'recommended_next_action' (string). Use the requested language.",
            {
                "topic": {"name": topic["name"], "description": topic["description"]},
                "step_purpose": step["step_purpose"],
                "question": step["question"],
                "question_type": step["question_type"],
                "expected_answer": step["expected_answer"],
                "source_notes": source_notes[:25_000],
                "student_answer": answer_clean,
                "student_reasoning": reasoning_clean,
                "student_confidence": confidence,
                "language": language,
            },
        )
    except HTTPException:
        with database.connect() as connection:
            connection.execute(
                """
                UPDATE diagnostic_sequences SET status = 'pending_ai_retry', updated_at = ?
                WHERE id = ? AND user_id = ?
                """,
                (iso_now(), sequence["id"], user["id"]),
            )
        raise

    score = evaluation.get("score")
    feedback = str(evaluation.get("feedback", "")).strip()
    simple_explanation = str(evaluation.get("simple_explanation", "")).strip()
    if (
        isinstance(score, bool)
        or not isinstance(score, (int, float))
        or not 0 <= score <= 1
        or not feedback
        or not simple_explanation
    ):
        with database.connect() as connection:
            connection.execute(
                """
                UPDATE diagnostic_sequences SET status = 'pending_ai_retry', updated_at = ?
                WHERE id = ? AND user_id = ?
                """,
                (iso_now(), sequence["id"], user["id"]),
            )
        raise HTTPException(status_code=502, detail="The AI returned an invalid follow-up evaluation.")

    score = round(float(score), 3)
    is_correct = score >= 0.75

    if step["question_type"] == "mcq" and not reasoning_clean:
        reasoning_quality, reasoning_score = "missing", 0.0
    else:
        reasoning_quality, reasoning_score = uie.normalize_quality(
            evaluation.get("reasoning_quality"),
            evaluation.get("reasoning_score"),
            default="partial" if is_correct else "weak",
        )

    explanation_quality, explanation_score = uie.normalize_quality(
        evaluation.get("conceptual_explanation_quality"),
        evaluation.get("conceptual_explanation_score"),
        default=reasoning_quality if step["question_type"] != "mcq" else "missing",
    )

    transfer_quality, transfer_score = uie.normalize_quality(
        evaluation.get("transfer_quality"),
        evaluation.get("transfer_score"),
        default="not_applicable",
    )
    if (
        step["step_purpose"] == "transfer_application" or step["question_type"] == "problem_solving"
    ) and transfer_quality == "not_applicable":
        transfer_quality, transfer_score = reasoning_quality, reasoning_score

    misconceptions = uie.normalize_misconceptions(evaluation.get("misconceptions"))
    misconception_resolved = bool(evaluation.get("misconception_resolved"))
    observed_evidence = _validate_evidence_list(evaluation.get("observed_evidence"))
    inferred_conclusions = _validate_evidence_list(evaluation.get("inferred_conclusions"))
    ai_uncertainty = str(evaluation.get("uncertainty_status", "moderate")).strip().lower()
    if ai_uncertainty not in {"low", "moderate", "high"}:
        ai_uncertainty = "moderate"
    uncertainty_reason = str(evaluation.get("uncertainty_reason", "")).strip()[:1000]
    ai_recommended_action = str(evaluation.get("recommended_next_action", "")).strip()[:1000]

    evaluated_at = iso_now()
    eval_payload = {
        "score": score,
        "is_correct": is_correct,
        "feedback": feedback[:6000],
        "simple_explanation": simple_explanation[:6000],
        "reasoning_quality": reasoning_quality,
        "reasoning_score": reasoning_score,
        "conceptual_explanation_quality": explanation_quality,
        "conceptual_explanation_score": explanation_score,
        "transfer_quality": transfer_quality,
        "transfer_score": transfer_score if transfer_quality != "not_applicable" else None,
        "observed_evidence": observed_evidence,
        "inferred_conclusions": inferred_conclusions,
        "uncertainty_status": ai_uncertainty,
        "uncertainty_reason": uncertainty_reason,
        "misconceptions": misconceptions,
        "misconception_resolved": misconception_resolved,
        "recommended_next_action": ai_recommended_action,
    }

    with database.connect() as connection:
        connection.execute(
            """
            UPDATE diagnostic_steps
            SET evaluation_status = 'evaluated',
                evaluation_json = ?,
                score = ?,
                is_correct = ?,
                reasoning_quality = ?,
                explanation_quality = ?,
                transfer_quality = ?,
                evaluated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                json.dumps(eval_payload, ensure_ascii=False),
                score,
                int(is_correct),
                reasoning_quality,
                explanation_quality,
                transfer_quality,
                evaluated_at,
                step["id"],
                user["id"],
            ),
        )

        uie.record_evidence(
            connection,
            user_id=user["id"],
            topic_id=step["topic_id"],
            dimension="correctness",
            value_numeric=score,
            value_label="correct" if is_correct else "incorrect",
            evidence_kind="observed",
            source="student_response",
            question_format=step["question_type"],
            rationale=f"Diagnostic {step['step_purpose']} scored {score}.",
            session_id=sequence["session_id"],
            diagnostic_step_id=step["id"],
            created_at=evaluated_at,
        )
        calibration_label = uie.record_confidence(
            connection,
            user_id=user["id"],
            topic_id=step["topic_id"],
            confidence_level=confidence,
            is_correct=is_correct,
            reasoning_quality=reasoning_quality,
            diagnostic_step_id=step["id"],
            created_at=evaluated_at,
        )
        uie.record_evidence(
            connection,
            user_id=user["id"],
            topic_id=step["topic_id"],
            dimension="reasoning",
            value_numeric=reasoning_score,
            value_label=reasoning_quality,
            evidence_kind="observed" if reasoning_quality == "missing" else "inferred",
            source="student_response" if reasoning_quality == "missing" else "ai_evaluator",
            question_format=step["question_type"],
            rationale="; ".join(observed_evidence[:2]) or f"Follow-up reasoning: {reasoning_quality}.",
            session_id=sequence["session_id"],
            diagnostic_step_id=step["id"],
            created_at=evaluated_at,
        )
        if explanation_quality != "missing":
            uie.record_evidence(
                connection,
                user_id=user["id"],
                topic_id=step["topic_id"],
                dimension="conceptual_explanation",
                value_numeric=explanation_score,
                value_label=explanation_quality,
                evidence_kind="inferred",
                source="ai_evaluator",
                question_format=step["question_type"],
                rationale=f"Diagnostic conceptual explanation: {explanation_quality}.",
                session_id=sequence["session_id"],
                diagnostic_step_id=step["id"],
                created_at=evaluated_at,
            )
        if transfer_quality != "not_applicable":
            uie.record_evidence(
                connection,
                user_id=user["id"],
                topic_id=step["topic_id"],
                dimension="transfer_application",
                value_numeric=transfer_score,
                value_label=transfer_quality,
                evidence_kind="inferred",
                source="ai_evaluator",
                question_format=step["question_type"],
                rationale=f"Transfer/application evaluation: {transfer_quality}.",
                session_id=sequence["session_id"],
                diagnostic_step_id=step["id"],
                created_at=evaluated_at,
            )

        if misconceptions:
            uie.upsert_misconceptions(
                connection,
                user_id=user["id"],
                topic_id=step["topic_id"],
                misconceptions=misconceptions,
                diagnostic_step_id=step["id"],
                confirm_existing=(step["step_purpose"] == "misconception_check" and not is_correct),
                created_at=evaluated_at,
            )
        elif misconception_resolved or (
            step["step_purpose"] == "misconception_check"
            and is_correct
            and reasoning_quality in {"partial", "strong"}
        ):
            uie.resolve_topic_misconceptions(
                connection,
                user_id=user["id"],
                topic_id=step["topic_id"],
                updated_at=evaluated_at,
            )

        profile = uie.recompute_topic_profile(
            connection,
            user["id"],
            step["topic_id"],
            trigger_event="application_check" if step["step_purpose"] == "transfer_application" else "diagnostic_followup",
        )

    # Ask an application question next if step 1 just verified reasoning/explanation but transfer hasn't been tested
    next_step_payload = None
    needs_application = (
        step["step_order"] == 1
        and step["step_purpose"] != "transfer_application"
        and is_correct
        and reasoning_quality in {"partial", "strong"}
        and (
            bool(evaluation.get("needs_application_step"))
            or profile["evidence_dimensions"]["transfer_application"]["score"] is None
        )
    )
    if needs_application:
        normalized_app = _normalize_followup_payload(
            evaluation.get("application_prompt"),
            evaluation.get("application_question_type") or "problem_solving",
            evaluation.get("application_options"),
            evaluation.get("application_expected_answer"),
            "transfer_application",
        )
        if normalized_app is None:
            try:
                normalized_app = _generate_diagnostic_step_via_ai(
                    purpose="transfer_application",
                    topic_name=topic["name"],
                    topic_description=topic["description"],
                    source_notes=source_notes,
                    prior_question=step["question"],
                    student_answer=answer_clean,
                    student_reasoning=reasoning_clean,
                    language=language,
                )
            except HTTPException:
                normalized_app = None

        if normalized_app is not None:
            app_step_id = str(uuid.uuid4())
            app_now = iso_now()
            with database.connect() as connection:
                connection.execute(
                    """
                    INSERT INTO diagnostic_steps(
                        id, sequence_id, user_id, topic_id, step_order,
                        step_purpose, question, question_type, options_json,
                        expected_answer, language, evaluation_status, created_at
                    ) VALUES (?, ?, ?, ?, ?, 'transfer_application', ?, ?, ?, ?, ?, 'unanswered', ?)
                    """,
                    (
                        app_step_id,
                        sequence["id"],
                        user["id"],
                        step["topic_id"],
                        step["step_order"] + 1,
                        normalized_app["question"],
                        normalized_app["question_type"],
                        json.dumps(normalized_app["options"], ensure_ascii=False),
                        normalized_app["expected_answer"],
                        language,
                        app_now,
                    ),
                )
                connection.execute(
                    """
                    UPDATE diagnostic_sequences
                    SET status = 'awaiting_application', current_step_index = ?, updated_at = ?
                    WHERE id = ? AND user_id = ?
                    """,
                    (step["step_order"] + 1, app_now, sequence["id"], user["id"]),
                )
                app_row = connection.execute(
                    "SELECT * FROM diagnostic_steps WHERE id = ?", (app_step_id,)
                ).fetchone()
            next_step_payload = _serialize_diagnostic_step(app_row, include_evaluation=False)

    final_status = "awaiting_application" if next_step_payload else "completed"
    if final_status == "completed":
        with database.connect() as connection:
            connection.execute(
                """
                UPDATE diagnostic_sequences
                SET status = 'completed', updated_at = ?
                WHERE id = ? AND user_id = ?
                """,
                (iso_now(), sequence["id"], user["id"]),
            )

    return {
        "step_id": step["id"],
        "sequence_id": sequence["id"],
        "sequence_status": final_status,
        "score": score,
        "is_correct": is_correct,
        "feedback": feedback[:6000],
        "simple_explanation": simple_explanation[:6000],
        "reasoning_quality": reasoning_quality,
        "reasoning_score": reasoning_score,
        "conceptual_explanation_quality": explanation_quality,
        "transfer_quality": transfer_quality,
        "confidence_level": confidence,
        "calibration_label": calibration_label,
        "observed_evidence": observed_evidence,
        "inferred_conclusions": inferred_conclusions,
        "uncertainty_status": ai_uncertainty,
        "uncertainty_reason": uncertainty_reason,
        "misconceptions": [m["description"] for m in misconceptions],
        "misconception_details": misconceptions,
        "misconception_resolved": misconception_resolved,
        "recommended_next_action": ai_recommended_action or profile["next_action_label"],
        "understanding_profile": profile,
        "next_step": next_step_payload,
    }


def _load_owned_diagnostic_step(
    step_id: str, user_id: str
) -> tuple[sqlite3.Row, sqlite3.Row, sqlite3.Row, str]:
    with database.connect() as connection:
        step = connection.execute(
            "SELECT * FROM diagnostic_steps WHERE id = ? AND user_id = ?",
            (step_id, user_id),
        ).fetchone()
        if step is None:
            raise HTTPException(status_code=404, detail="Diagnostic question not found.")
        sequence = connection.execute(
            "SELECT * FROM diagnostic_sequences WHERE id = ? AND user_id = ?",
            (step["sequence_id"], user_id),
        ).fetchone()
        if sequence is None:
            raise HTTPException(status_code=404, detail="Diagnostic sequence not found.")
        topic = connection.execute(
            "SELECT id, subject_id, name, description FROM topics WHERE id = ? AND user_id = ?",
            (step["topic_id"], user_id),
        ).fetchone()
        if topic is None:
            raise HTTPException(status_code=404, detail="Topic not found.")
        materials = connection.execute(
            """
            SELECT extracted_text FROM materials
            WHERE user_id = ? AND subject_id = ?
            ORDER BY created_at DESC LIMIT 10
            """,
            (user_id, topic["subject_id"]),
        ).fetchall()
    source_notes = "\n\n".join(row["extracted_text"][:10_000] for row in materials)
    return step, sequence, topic, source_notes


@app.post("/api/diagnostic/steps/{step_id}/answer")
def submit_diagnostic_step_answer(
    step_id: str, payload: DiagnosticStepAnswerRequest, user: User
) -> dict:
    step, sequence, topic, source_notes = _load_owned_diagnostic_step(step_id, user["id"])
    if step["evaluation_status"] == "evaluated":
        raise HTTPException(
            status_code=409, detail="This follow-up question has already been evaluated."
        )
    now = iso_now()
    with database.connect() as connection:
        target_language = multilingual.resolve_effective_language(
            connection, user["id"], payload.language
        ).name
        connection.execute(
            """
            UPDATE diagnostic_steps
            SET student_answer = ?,
                student_reasoning = ?,
                confidence_level = ?,
                language = ?,
                response_ms = ?,
                answered_at = ?,
                evaluation_status = 'pending_ai_retry'
            WHERE id = ? AND user_id = ?
            """,
            (
                payload.answer.strip(),
                payload.reasoning.strip(),
                payload.confidence,
                target_language,
                payload.response_ms,
                now,
                step_id,
                user["id"],
            ),
        )
        updated_step = connection.execute(
            "SELECT * FROM diagnostic_steps WHERE id = ? AND user_id = ?",
            (step_id, user["id"]),
        ).fetchone()
    return _evaluate_diagnostic_step(
        user=user,
        step=updated_step,
        sequence=sequence,
        topic=topic,
        source_notes=source_notes,
    )


@app.post("/api/diagnostic/steps/{step_id}/retry")
def retry_diagnostic_step_evaluation(step_id: str, user: User) -> dict:
    step, sequence, topic, source_notes = _load_owned_diagnostic_step(step_id, user["id"])
    if step["evaluation_status"] != "pending_ai_retry" or not step["student_answer"]:
        raise HTTPException(
            status_code=404, detail="No preserved follow-up submission waiting for retry."
        )
    return _evaluate_diagnostic_step(
        user=user,
        step=step,
        sequence=sequence,
        topic=topic,
        source_notes=source_notes,
    )


@app.get("/api/learning/diagnostic/pending")
def get_pending_diagnostic_work(user: User) -> dict:
    with database.connect() as connection:
        pending_rows = connection.execute(
            """
            SELECT p.id, p.assessment_id, p.session_id, p.topic_id, p.answer,
                   p.reasoning, p.confidence_level, p.response_ms, p.language,
                   p.is_delayed_recall, p.last_error, p.updated_at,
                   q.question, q.question_type, q.difficulty, q.options_json,
                   t.name AS topic_name
            FROM pending_submissions p
            JOIN assessments q ON q.id = p.assessment_id
            JOIN topics t ON t.id = p.topic_id
            WHERE p.user_id = ?
            ORDER BY p.updated_at DESC
            """,
            (user["id"],),
        ).fetchall()
        seq_rows = connection.execute(
            """
            SELECT ds.*, t.name AS topic_name
            FROM diagnostic_sequences ds
            JOIN topics t ON t.id = ds.topic_id
            WHERE ds.user_id = ? AND ds.status != 'completed'
            ORDER BY ds.updated_at DESC
            """,
            (user["id"],),
        ).fetchall()
        sequences = []
        for seq in seq_rows:
            step = connection.execute(
                """
                SELECT * FROM diagnostic_steps
                WHERE sequence_id = ? AND user_id = ? AND evaluation_status != 'evaluated'
                ORDER BY step_order ASC LIMIT 1
                """,
                (seq["id"], user["id"]),
            ).fetchone()
            if step:
                sequences.append(
                    {
                        "id": seq["id"],
                        "session_id": seq["session_id"],
                        "topic_id": seq["topic_id"],
                        "topic_name": seq["topic_name"],
                        "status": seq["status"],
                        "uncertainty_reason": seq["uncertainty_reason"],
                        "active_step": _serialize_diagnostic_step(step, include_evaluation=False),
                    }
                )
    pending_submissions = []
    for row in pending_rows:
        item = dict(row)
        item["options"] = json.loads(item.pop("options_json"))
        item["is_delayed_recall"] = bool(item["is_delayed_recall"])
        pending_submissions.append(item)
    return {
        "pending_submissions": pending_submissions,
        "diagnostic_sequences": sequences,
    }


@app.get("/api/learning/understanding")
def get_learning_understanding(user: User) -> dict:
    with database.connect() as connection:
        topics = connection.execute(
            """
            SELECT t.id, t.name, t.description, s.name AS subject_name
            FROM topics t JOIN subjects s ON s.id = t.subject_id
            WHERE t.user_id = ? AND s.user_id = ?
            ORDER BY t.created_at
            """,
            (user["id"], user["id"]),
        ).fetchall()
        profiles = []
        for topic in topics:
            profile = uie.get_topic_profile(connection, user["id"], topic["id"])
            profile["topic"] = topic["name"]
            profile["subject"] = topic["subject_name"]
            profiles.append(profile)
        history = [
            dict(row)
            for row in connection.execute(
                """
                SELECT h.id, h.topic_id, t.name AS topic, h.understanding_level,
                       h.understanding_label, h.uncertainty_status, h.trigger_event,
                       h.next_action, h.created_at
                FROM understanding_history h
                JOIN topics t ON t.id = h.topic_id
                WHERE h.user_id = ?
                ORDER BY h.created_at DESC LIMIT 30
                """,
                (user["id"],),
            ).fetchall()
        ]
    return {"profiles": profiles, "history": history}


@app.get("/api/topics/{topic_id}/understanding")
def get_topic_understanding(topic_id: str, user: User) -> dict:
    with database.connect() as connection:
        topic = connection.execute(
            """
            SELECT t.id, t.name, t.description, s.name AS subject_name
            FROM topics t JOIN subjects s ON s.id = t.subject_id
            WHERE t.id = ? AND t.user_id = ? AND s.user_id = ?
            """,
            (topic_id, user["id"], user["id"]),
        ).fetchone()
        if topic is None:
            raise HTTPException(status_code=404, detail="Topic not found.")
        profile = uie.get_topic_profile(connection, user["id"], topic_id)
        profile["topic"] = topic["name"]
        profile["subject"] = topic["subject_name"]
        evidence = [
            dict(row)
            for row in connection.execute(
                """
                SELECT id, dimension, value_numeric, value_label, evidence_kind,
                       source, question_format, rationale, is_delayed_recall, created_at
                FROM evidence_records
                WHERE user_id = ? AND topic_id = ?
                ORDER BY created_at DESC LIMIT 40
                """,
                (user["id"], topic_id),
            ).fetchall()
        ]
        history = [
            dict(row)
            for row in connection.execute(
                """
                SELECT id, understanding_level, understanding_label,
                       uncertainty_status, trigger_event, next_action, created_at
                FROM understanding_history
                WHERE user_id = ? AND topic_id = ?
                ORDER BY created_at DESC LIMIT 20
                """,
                (user["id"], topic_id),
            ).fetchall()
        ]
        recalls = [
            dict(row)
            for row in connection.execute(
                """
                SELECT id, scheduled_for, interval_days, status,
                       triggered_by_level, completed_at, recall_score, created_at
                FROM delayed_recall_schedules
                WHERE user_id = ? AND topic_id = ?
                ORDER BY created_at DESC LIMIT 10
                """,
                (user["id"], topic_id),
            ).fetchall()
        ]
    return {
        "profile": profile,
        "evidence_records": evidence,
        "history": history,
        "delayed_recalls": recalls,
    }


@app.get("/api/learning/delayed-recall")
def list_delayed_recall(user: User) -> list[dict]:
    now_iso = iso_now()
    with database.connect() as connection:
        connection.execute(
            """
            UPDATE delayed_recall_schedules
            SET status = 'due'
            WHERE user_id = ? AND status = 'scheduled' AND scheduled_for <= ?
            """,
            (user["id"], now_iso),
        )
        rows = connection.execute(
            """
            SELECT d.id, d.topic_id, d.scheduled_for, d.interval_days, d.status,
                   d.triggered_by_level, d.completed_at, d.recall_score, d.created_at,
                   t.name AS topic, s.name AS subject
            FROM delayed_recall_schedules d
            JOIN topics t ON t.id = d.topic_id
            JOIN subjects s ON s.id = t.subject_id
            WHERE d.user_id = ? AND t.user_id = ? AND s.user_id = ?
            ORDER BY CASE d.status WHEN 'due' THEN 0 WHEN 'scheduled' THEN 1 ELSE 2 END,
                     d.scheduled_for ASC
            """,
            (user["id"], user["id"], user["id"]),
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/topics/{topic_id}/delayed-recall/start", status_code=201)
def start_delayed_recall_check(
    topic_id: str,
    user: User,
    language: str = Query(default="English", min_length=2, max_length=50),
) -> dict:
    with database.connect() as connection:
        topic, _ = owned_topic_materials(connection, topic_id, user["id"])
        session_id = str(uuid.uuid4())
        started_at = iso_now()
        connection.execute(
            """
            INSERT INTO learning_sessions(id, user_id, subject_id, topic_id, started_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session_id, user["id"], topic["subject_id"], topic["id"], started_at),
        )
    generated = generate_questions(
        topic_id=topic_id,
        payload=QuestionSetRequest(
            session_id=session_id,
            question_type="problem_solving",
            language=language,
            count=1,
            is_delayed_recall=True,
        ),
        user=user,
    )
    return generated


class OnboardingRequest(BaseModel):
    education_level: str = Field(default="", max_length=60)
    subjects: list[str] = Field(default_factory=list, max_length=20)
    interests: str = Field(default="", max_length=500)
    learning_goals: list[str] = Field(default_factory=list, max_length=20)
    preferred_language: str = Field(default="English", min_length=2, max_length=50)
    learning_preferences: list[str] = Field(default_factory=list, max_length=20)
    study_availability: str = Field(default="", max_length=60)
    communication_preferences: CommunicationPreferencesRequest | None = None


class TeacherOnboardingRequest(BaseModel):
    teaching_level: str = Field(default="", max_length=60)
    subjects: list[str] = Field(default_factory=list, max_length=20)
    institution_or_context: str = Field(default="", max_length=200)
    teaching_goals: list[str] = Field(default_factory=list, max_length=20)
    preferred_language: str = Field(default="English", min_length=2, max_length=50)
    teaching_focus: str = Field(default="", max_length=500)
    communication_preferences: CommunicationPreferencesRequest | None = None


def _clean_string_list(items: list[str], item_max: int = 80) -> list[str]:
    cleaned: list[str] = []
    for item in items:
        value = str(item).strip()
        if value and value[:item_max] not in cleaned:
            cleaned.append(value[:item_max])
    return cleaned


def _serialize_student_onboarding(row: sqlite3.Row | None) -> dict:
    if row is None:
        return {"completed": False, "skipped": False, "profile": None}
    return {
        "completed": bool(row["onboarding_completed"]),
        "skipped": bool(row["onboarding_skipped"]),
        "profile": {
            "education_level": row["education_level"],
            "subjects": json.loads(row["subjects_json"] or "[]"),
            "interests": row["interests"],
            "learning_goals": json.loads(row["learning_goals_json"] or "[]"),
            "preferred_language": row["preferred_language"],
            "learning_preferences": json.loads(row["learning_preferences_json"] or "[]"),
            "study_availability": row["study_availability"],
        },
    }


def _serialize_teacher_onboarding(row: sqlite3.Row | None) -> dict:
    if row is None:
        return {"completed": False, "skipped": False, "profile": None}
    return {
        "completed": bool(row["onboarding_completed"]),
        "skipped": bool(row["onboarding_skipped"]),
        "profile": {
            "teaching_level": row["teaching_level"],
            "subjects": json.loads(row["subjects_json"] or "[]"),
            "institution_or_context": row["institution_or_context"],
            "teaching_goals": json.loads(row["teaching_goals_json"] or "[]"),
            "preferred_language": row["preferred_language"],
            "teaching_focus": row["teaching_focus"],
        },
    }


@app.get("/api/student/onboarding")
def get_onboarding(user: User) -> dict:
    if user["role"] != "student":
        raise HTTPException(status_code=403, detail="Student access only.")
    with database.connect() as connection:
        row = connection.execute(
            "SELECT * FROM student_profiles WHERE user_id = ?", (user["id"],)
        ).fetchone()
    return _serialize_student_onboarding(row)


@app.put("/api/student/onboarding")
def save_onboarding(payload: OnboardingRequest, user: User) -> dict:
    if user["role"] != "student":
        raise HTTPException(status_code=403, detail="Student access only.")
    now = iso_now()
    subjects = _clean_string_list(payload.subjects)
    learning_goals = _clean_string_list(payload.learning_goals)
    learning_preferences = _clean_string_list(payload.learning_preferences)
    preferred_lang = multilingual.resolve_language(payload.preferred_language).name
    with database.connect() as connection:
        connection.execute(
            """
            INSERT INTO student_profiles(
                user_id, education_level, subjects_json, interests, learning_goals_json,
                preferred_language, learning_preferences_json, study_availability,
                onboarding_completed, onboarding_skipped, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 0, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                education_level=excluded.education_level,
                subjects_json=excluded.subjects_json,
                interests=excluded.interests,
                learning_goals_json=excluded.learning_goals_json,
                preferred_language=excluded.preferred_language,
                learning_preferences_json=excluded.learning_preferences_json,
                study_availability=excluded.study_availability,
                onboarding_completed=1,
                onboarding_skipped=0,
                updated_at=excluded.updated_at
            """,
            (
                user["id"],
                payload.education_level.strip(),
                json.dumps(subjects),
                payload.interests.strip(),
                json.dumps(learning_goals),
                preferred_lang,
                json.dumps(learning_preferences),
                payload.study_availability.strip(),
                now,
            ),
        )
        comm_prefs = (
            _upsert_communication_preferences(connection, user["id"], payload.communication_preferences)
            if payload.communication_preferences is not None
            else None
        )
        row = connection.execute(
            "SELECT * FROM student_profiles WHERE user_id = ?", (user["id"],)
        ).fetchone()
    result = _serialize_student_onboarding(row)
    if comm_prefs is not None:
        result["communication_preferences"] = comm_prefs
    return result


@app.post("/api/student/onboarding/skip")
def skip_student_onboarding(user: User) -> dict:
    if user["role"] != "student":
        raise HTTPException(status_code=403, detail="Student access only.")
    now = iso_now()
    with database.connect() as connection:
        connection.execute(
            """
            INSERT INTO student_profiles(
                user_id, onboarding_completed, onboarding_skipped, updated_at
            ) VALUES (?, 0, 1, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                onboarding_skipped=1,
                updated_at=excluded.updated_at
            """,
            (user["id"], now),
        )
        row = connection.execute(
            "SELECT * FROM student_profiles WHERE user_id = ?", (user["id"],)
        ).fetchone()
    return _serialize_student_onboarding(row)


@app.get("/api/teacher/onboarding")
def get_teacher_onboarding(user: User) -> dict:
    require_teacher(user)
    with database.connect() as connection:
        row = connection.execute(
            "SELECT * FROM teacher_profiles WHERE user_id = ?", (user["id"],)
        ).fetchone()
    return _serialize_teacher_onboarding(row)


@app.put("/api/teacher/onboarding")
def save_teacher_onboarding(payload: TeacherOnboardingRequest, user: User) -> dict:
    require_teacher(user)
    now = iso_now()
    subjects = _clean_string_list(payload.subjects)
    teaching_goals = _clean_string_list(payload.teaching_goals)
    with database.connect() as connection:
        connection.execute(
            """
            INSERT INTO teacher_profiles(
                user_id, teaching_level, subjects_json, institution_or_context, teaching_goals_json,
                preferred_language, teaching_focus, onboarding_completed, onboarding_skipped, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, 0, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                teaching_level=excluded.teaching_level,
                subjects_json=excluded.subjects_json,
                institution_or_context=excluded.institution_or_context,
                teaching_goals_json=excluded.teaching_goals_json,
                preferred_language=excluded.preferred_language,
                teaching_focus=excluded.teaching_focus,
                onboarding_completed=1,
                onboarding_skipped=0,
                updated_at=excluded.updated_at
            """,
            (
                user["id"],
                payload.teaching_level.strip(),
                json.dumps(subjects),
                payload.institution_or_context.strip(),
                json.dumps(teaching_goals),
                payload.preferred_language.strip(),
                payload.teaching_focus.strip(),
                now,
            ),
        )
        comm_prefs = (
            _upsert_communication_preferences(connection, user["id"], payload.communication_preferences)
            if payload.communication_preferences is not None
            else None
        )
        row = connection.execute(
            "SELECT * FROM teacher_profiles WHERE user_id = ?", (user["id"],)
        ).fetchone()
    result = _serialize_teacher_onboarding(row)
    if comm_prefs is not None:
        result["communication_preferences"] = comm_prefs
    return result


@app.post("/api/teacher/onboarding/skip")
def skip_teacher_onboarding(user: User) -> dict:
    require_teacher(user)
    now = iso_now()
    with database.connect() as connection:
        connection.execute(
            """
            INSERT INTO teacher_profiles(
                user_id, onboarding_completed, onboarding_skipped, updated_at
            ) VALUES (?, 0, 1, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                onboarding_skipped=1,
                updated_at=excluded.updated_at
            """,
            (user["id"], now),
        )
        row = connection.execute(
            "SELECT * FROM teacher_profiles WHERE user_id = ?", (user["id"],)
        ).fetchone()
    return _serialize_teacher_onboarding(row)


class ClassroomRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    subject: str = Field(default="", max_length=120)


class ClassroomResourceRequest(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=1, max_length=50_000)


class AssignmentRequest(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=10_000)
    due_at: str | None = Field(default=None, max_length=40)


class AssignmentSubmissionRequest(BaseModel):
    content: str = Field(min_length=1, max_length=50_000)


class AssignmentFeedbackRequest(BaseModel):
    feedback: str = Field(min_length=1, max_length=10_000)


def require_teacher(user: User) -> None:
    if user["role"] != "teacher":
        raise HTTPException(status_code=403, detail="Teacher access only.")


@app.post("/api/classrooms", status_code=201)
def create_classroom(payload: ClassroomRequest, user: User) -> dict:
    require_teacher(user)
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Classroom name cannot be blank.")
    cid = str(uuid.uuid4())
    now = iso_now()
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO classrooms(id, teacher_id, name, description, subject, created_at) VALUES (?,?,?,?,?,?)",
            (cid, user["id"], name, payload.description.strip(), payload.subject.strip(), now),
        )
        code = teacher_service.generate_unique_invitation_code(connection)
        connection.execute(
            "INSERT INTO classroom_invitations(id, classroom_id, code, created_by, created_at) VALUES (?,?,?,?,?)",
            (str(uuid.uuid4()), cid, code, user["id"], now),
        )
    return {
        "id": cid,
        "name": name,
        "subject": payload.subject.strip(),
        "description": payload.description.strip(),
        "invitation_code": code,
        "created_at": now,
    }


@app.get("/api/classrooms")
def list_classrooms(user: User) -> list[dict]:
    with database.connect() as connection:
        if user["role"] == "teacher":
            rows = connection.execute(
                "SELECT * FROM classrooms WHERE teacher_id = ? AND archived = 0 ORDER BY created_at DESC",
                (user["id"],),
            ).fetchall()
            return [
                {**dict(r), **teacher_service._classroom_summary_stats(connection, r["id"])}
                for r in rows
            ]
        else:
            rows = connection.execute(
                """SELECT c.* FROM classrooms c JOIN classroom_memberships m ON m.classroom_id=c.id
                   WHERE m.student_id = ? AND c.archived = 0 ORDER BY c.created_at DESC""",
                (user["id"],),
            ).fetchall()
            return [dict(r) for r in rows]


@app.post("/api/classrooms/{classroom_id}/invitations", status_code=201)
def create_invitation(classroom_id: str, user: User, rotate: bool = Query(default=False)) -> dict:
    require_teacher(user)
    with database.connect() as connection:
        c = connection.execute(
            "SELECT id FROM classrooms WHERE id = ? AND teacher_id = ? AND archived = 0",
            (classroom_id, user["id"]),
        ).fetchone()
        if not c:
            raise HTTPException(status_code=404, detail="Classroom not found.")
        if rotate:
            connection.execute(
                "UPDATE classroom_invitations SET revoked = 1 WHERE classroom_id = ?",
                (classroom_id,),
            )
        code = teacher_service.generate_unique_invitation_code(connection)
        iid = str(uuid.uuid4())
        now = iso_now()
        connection.execute(
            "INSERT INTO classroom_invitations(id, classroom_id, code, created_by, created_at) VALUES (?,?,?,?,?)",
            (iid, classroom_id, code, user["id"], now),
        )
    return {"id": iid, "code": code}


@app.post("/api/classrooms/join")
def join_classroom(payload: dict, user: User) -> dict:
    if user["role"] != "student":
        raise HTTPException(status_code=403, detail="Student access only.")
    code = (payload.get("code") or "").strip().upper()
    with database.connect() as connection:
        inv = connection.execute(
            "SELECT * FROM classroom_invitations WHERE code = ? AND revoked = 0", (code,)
        ).fetchone()
        if not inv:
            raise HTTPException(status_code=404, detail="Invalid or revoked invitation.")
        classroom_id = inv["classroom_id"]
        existing = connection.execute(
            "SELECT id FROM classroom_memberships WHERE classroom_id = ? AND student_id = ?",
            (classroom_id, user["id"]),
        ).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="Already a member.")
        mid = str(uuid.uuid4())
        connection.execute(
            "INSERT INTO classroom_memberships(id, classroom_id, student_id, joined_at) VALUES (?,?,?,?)",
            (mid, classroom_id, user["id"], iso_now()),
        )
    return {"classroom_id": classroom_id, "joined": True}


def require_classroom_member(connection: sqlite3.Connection, classroom_id: str, user: User) -> sqlite3.Row:
    if user["role"] == "teacher":
        classroom = connection.execute(
            "SELECT * FROM classrooms WHERE id = ? AND teacher_id = ? AND archived = 0",
            (classroom_id, user["id"]),
        ).fetchone()
    else:
        classroom = connection.execute(
            """
            SELECT c.* FROM classrooms c
            JOIN classroom_memberships m ON m.classroom_id = c.id
            WHERE c.id = ? AND m.student_id = ? AND c.archived = 0
            """,
            (classroom_id, user["id"]),
        ).fetchone()
    if classroom is None:
        raise HTTPException(status_code=404, detail="Classroom not found or access is not authorized.")
    return classroom


@app.get("/api/classrooms/{classroom_id}/resources")
def list_classroom_resources(classroom_id: str, user: User) -> list[dict]:
    with database.connect() as connection:
        require_classroom_member(connection, classroom_id, user)
        rows = connection.execute(
            """
            SELECT id, classroom_id, title, content, resource_type,
                   original_filename, media_type, size_bytes, created_at
            FROM classroom_resources WHERE classroom_id = ?
            ORDER BY created_at DESC
            """,
            (classroom_id,),
        ).fetchall()
    result: list[dict] = []
    is_student = user.get("role") != "teacher"
    for row in rows:
        item = dict(row)
        media_type = (item.get("media_type") or "").lower()
        filename = (item.get("original_filename") or "").lower()
        is_pdf = "pdf" in media_type or filename.endswith(".pdf")
        item["is_pdf"] = is_pdf
        if item.get("resource_type") == "file":
            base_url = f"/api/classrooms/{classroom_id}/resources/{item['id']}/download"
            item["preview_url"] = f"{base_url}?preview=true"
            item["download_url"] = base_url
        if is_student and is_pdf:
            # Never expose raw extracted PDF text in student resource listing;
            # keep extracted text stored internally for AI quiz, explanation, and tutor features.
            item["content"] = ""
        result.append(item)
    return result


@app.post("/api/classrooms/{classroom_id}/resources", status_code=201)
def create_classroom_resource(classroom_id: str, payload: ClassroomResourceRequest, user: User) -> dict:
    require_teacher(user)
    with database.connect() as connection:
        require_classroom_member(connection, classroom_id, user)
        resource_id = str(uuid.uuid4())
        connection.execute(
            """
            INSERT INTO classroom_resources(id, classroom_id, teacher_id, title, content, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (resource_id, classroom_id, user["id"], payload.title.strip(), payload.content.strip(), iso_now()),
        )
    return {"id": resource_id, "classroom_id": classroom_id, "title": payload.title.strip()}


@app.get("/api/classrooms/{classroom_id}/assignments")
def list_classroom_assignments(classroom_id: str, user: User) -> list[dict]:
    with database.connect() as connection:
        require_classroom_member(connection, classroom_id, user)
        rows = connection.execute(
            """
            SELECT a.id, a.classroom_id, a.title, a.description, a.due_at, a.created_at,
                   s.id AS submission_id, s.content AS submission_content,
                   s.feedback AS submission_feedback, s.status AS submission_status,
                   s.submitted_at AS submission_at
            FROM assignments a
            LEFT JOIN assignment_submissions s
              ON s.assignment_id = a.id AND s.student_id = ?
            WHERE a.classroom_id = ?
            ORDER BY a.created_at DESC
            """,
            (user["id"] if user["role"] == "student" else "", classroom_id),
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/classrooms/{classroom_id}/assignments", status_code=201)
def create_classroom_assignment(classroom_id: str, payload: AssignmentRequest, user: User) -> dict:
    require_teacher(user)
    with database.connect() as connection:
        require_classroom_member(connection, classroom_id, user)
        assignment_id = str(uuid.uuid4())
        connection.execute(
            """
            INSERT INTO assignments(id, classroom_id, teacher_id, title, description, due_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                assignment_id,
                classroom_id,
                user["id"],
                payload.title.strip(),
                payload.description.strip(),
                payload.due_at,
                iso_now(),
            ),
        )
    return {
        "id": assignment_id,
        "classroom_id": classroom_id,
        "title": payload.title.strip(),
    }


@app.post("/api/assignments/{assignment_id}/submissions", status_code=201)
def submit_assignment(assignment_id: str, payload: AssignmentSubmissionRequest, user: User) -> dict:
    if user["role"] != "student":
        raise HTTPException(status_code=403, detail="Student access only.")
    with database.connect() as connection:
        assignment = connection.execute(
            """
            SELECT a.id, a.classroom_id
            FROM assignments a
            JOIN classroom_memberships m ON m.classroom_id = a.classroom_id
            WHERE a.id = ? AND m.student_id = ?
            """,
            (assignment_id, user["id"]),
        ).fetchone()
        if assignment is None:
            raise HTTPException(status_code=404, detail="Assignment not found or you are not a classroom member.")
        submission_id = str(uuid.uuid4())
        connection.execute(
            """
            INSERT INTO assignment_submissions(id, assignment_id, student_id, content, feedback, status, submitted_at)
            VALUES (?, ?, ?, ?, '', 'submitted', ?)
            ON CONFLICT(assignment_id, student_id) DO UPDATE SET
              content = excluded.content,
              status = 'submitted',
              submitted_at = excluded.submitted_at
            """,
            (submission_id, assignment_id, user["id"], payload.content.strip(), iso_now()),
        )
        row = connection.execute(
            """
            SELECT id, assignment_id, student_id, content, feedback, status, submitted_at
            FROM assignment_submissions
            WHERE assignment_id = ? AND student_id = ?
            """,
            (assignment_id, user["id"]),
        ).fetchone()
    return dict(row)


@app.get("/api/assignments/{assignment_id}/submissions")
def list_assignment_submissions(assignment_id: str, user: User) -> list[dict]:
    with database.connect() as connection:
        assignment = connection.execute(
            """
            SELECT a.id, a.classroom_id, c.teacher_id
            FROM assignments a JOIN classrooms c ON c.id = a.classroom_id
            WHERE a.id = ?
            """,
            (assignment_id,),
        ).fetchone()
        if assignment is None:
            raise HTTPException(status_code=404, detail="Assignment not found.")
        if user["role"] == "teacher":
            if assignment["teacher_id"] != user["id"]:
                raise HTTPException(status_code=404, detail="Assignment not found.")
            rows = connection.execute(
                """
                SELECT s.id, s.assignment_id, s.student_id, u.name AS student_name,
                       s.content, s.feedback, s.status, s.submitted_at
                FROM assignment_submissions s JOIN users u ON u.id = s.student_id
                WHERE s.assignment_id = ?
                ORDER BY s.submitted_at DESC
                """,
                (assignment_id,),
            ).fetchall()
        else:
            member = connection.execute(
                "SELECT id FROM classroom_memberships WHERE classroom_id = ? AND student_id = ?",
                (assignment["classroom_id"], user["id"]),
            ).fetchone()
            if member is None:
                raise HTTPException(status_code=404, detail="Assignment not found.")
            rows = connection.execute(
                """
                SELECT id, assignment_id, student_id, content, feedback, status, submitted_at
                FROM assignment_submissions
                WHERE assignment_id = ? AND student_id = ?
                """,
                (assignment_id, user["id"]),
            ).fetchall()
    return [dict(row) for row in rows]


@app.put("/api/assignment-submissions/{submission_id}/feedback")
def review_assignment_submission(submission_id: str, payload: AssignmentFeedbackRequest, user: User) -> dict:
    require_teacher(user)
    with database.connect() as connection:
        submission = connection.execute(
            """
            SELECT s.id, s.assignment_id, a.classroom_id, c.teacher_id
            FROM assignment_submissions s
            JOIN assignments a ON a.id = s.assignment_id
            JOIN classrooms c ON c.id = a.classroom_id
            WHERE s.id = ? AND c.teacher_id = ?
            """,
            (submission_id, user["id"]),
        ).fetchone()
        if submission is None:
            raise HTTPException(status_code=404, detail="Submission not found.")
        connection.execute(
            "UPDATE assignment_submissions SET feedback = ?, status = 'reviewed' WHERE id = ?",
            (payload.feedback.strip(), submission_id),
        )
        row = connection.execute(
            "SELECT id, assignment_id, student_id, content, feedback, status, submitted_at "
            "FROM assignment_submissions WHERE id = ?",
            (submission_id,),
        ).fetchone()
    return dict(row)


app.include_router(teacher_routes.router)

app.mount(
    "/",
    StaticFiles(directory=Path(__file__).resolve().parents[1] / "frontend", html=True),
    name="frontend",
)
