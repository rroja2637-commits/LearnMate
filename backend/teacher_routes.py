import json
import uuid
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from backend import database, materials, multilingual, teacher_service
from backend.ai import AIServiceError

router = APIRouter(prefix="/api", tags=["teacher"])


def _call_ai_json(instructions: str, payload: dict[str, Any]) -> dict[str, Any]:
    from backend import main

    return main.request_ai_json(instructions, payload)


def _call_extract_material_text(content: bytes, media_type: str) -> str:
    from backend import main

    return main.extract_material_text(content, media_type)


def current_user_dep(request: Request) -> dict[str, Any]:
    from backend import main

    return main.current_user(request)


UserDep = Annotated[dict[str, Any], Depends(current_user_dep)]


class ClassroomUpdateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    subject: str = Field(default="", max_length=120)


class GenerateQuizRequest(BaseModel):
    classroom_id: str
    resource_ids: list[str] = Field(min_length=1, max_length=30)
    topic: str = Field(min_length=1, max_length=160)
    title: str | None = Field(default=None, max_length=160)
    quiz_type: Literal["daily", "weekly", "chapter", "custom"] = "daily"
    num_questions: int = Field(default=5, ge=1, le=25)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    question_format: Literal[
        "mcq", "short_answer", "long_answer", "descriptive", "problem_solving", "mixed"
    ] = "mcq"
    passing_mark: int = Field(default=3, ge=1, le=25)


class QuizUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    topic: str | None = Field(default=None, min_length=1, max_length=160)
    quiz_type: Literal["daily", "weekly", "chapter", "custom"] | None = None
    difficulty: Literal["easy", "medium", "hard"] | None = None
    passing_mark: int | None = Field(default=None, ge=1, le=50)


class QuizQuestionInput(BaseModel):
    question_text: str = Field(min_length=1, max_length=4000)
    question_type: Literal[
        "mcq", "short_answer", "long_answer", "descriptive", "problem_solving"
    ] = "mcq"
    options: list[str] = Field(default_factory=list, max_length=4)
    correct_answer: str = Field(min_length=1, max_length=6000)
    explanation: str = Field(default="", max_length=6000)
    concept: str = Field(default="", max_length=120)


class QuizAttemptAnswerInput(BaseModel):
    question_id: str
    answer: str = Field(min_length=1, max_length=20_000)
    reasoning: str = Field(default="", max_length=20_000)
    confidence: Literal["low", "medium", "high"] | None = None


class QuizAttemptSubmitRequest(BaseModel):
    answers: list[QuizAttemptAnswerInput] = Field(min_length=1)
    language: str | None = Field(default=None, min_length=2, max_length=60)


class RemediationPracticeSubmitRequest(BaseModel):
    question_id: str
    answer: str = Field(min_length=1, max_length=20_000)
    reasoning: str = Field(default="", max_length=20_000)
    language: str | None = Field(default=None, min_length=2, max_length=60)


class ReassessmentSubmitRequest(BaseModel):
    answers: list[QuizAttemptAnswerInput] = Field(min_length=1)
    language: str | None = Field(default=None, min_length=2, max_length=60)


class AlertActionRequest(BaseModel):
    support_notes: str = Field(default="", max_length=4000)


class ImproveMoreRequest(BaseModel):
    language: str | None = Field(default=None, min_length=2, max_length=60)


class ExplainResourceRequest(BaseModel):
    language: str | None = Field(default=None, min_length=2, max_length=60)
    question: str | None = Field(default=None, max_length=2000)


# ==================== TEACHER OVERVIEW & CLASSROOMS ====================


@router.get("/teacher/overview")
def teacher_overview(user: UserDep) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        return teacher_service.get_teacher_overview(connection, user["id"])


@router.put("/classrooms/{classroom_id}")
def update_classroom(
    classroom_id: str, payload: ClassroomUpdateRequest, user: UserDep
) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Classroom name cannot be blank.")
    with database.connect() as connection:
        teacher_service.require_owned_classroom(connection, classroom_id, user["id"])
        connection.execute(
            """
            UPDATE classrooms
            SET name = ?, description = ?, subject = ?
            WHERE id = ? AND teacher_id = ?
            """,
            (name, payload.description.strip(), payload.subject.strip(), classroom_id, user["id"]),
        )
        row = connection.execute(
            "SELECT * FROM classrooms WHERE id = ?", (classroom_id,)
        ).fetchone()
        stats = teacher_service._classroom_summary_stats(connection, classroom_id)
    return {**dict(row), **stats}


@router.delete("/classrooms/{classroom_id}", status_code=204)
def delete_classroom(classroom_id: str, user: UserDep) -> Response:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        teacher_service.require_owned_classroom(connection, classroom_id, user["id"])
        connection.execute(
            "UPDATE classrooms SET archived = 1 WHERE id = ? AND teacher_id = ?",
            (classroom_id, user["id"]),
        )
        connection.execute(
            "UPDATE classroom_invitations SET revoked = 1 WHERE classroom_id = ?",
            (classroom_id,),
        )
    return Response(status_code=204)


@router.get("/classrooms/{classroom_id}/students")
def list_classroom_students(classroom_id: str, user: UserDep) -> list[dict[str, Any]]:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        return teacher_service.list_classroom_students(connection, classroom_id, user["id"])


@router.get("/classrooms/{classroom_id}/stats")
def get_classroom_stats(classroom_id: str, user: UserDep) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        classroom = teacher_service.require_owned_classroom(
            connection, classroom_id, user["id"]
        )
        stats = teacher_service._classroom_summary_stats(connection, classroom_id)
    return {"classroom": dict(classroom), **stats}


# ==================== CLASSROOM STUDY MATERIALS ====================


@router.post("/classrooms/{classroom_id}/resources/upload", status_code=201)
async def upload_classroom_resource(
    classroom_id: str,
    user: UserDep,
    file: Annotated[UploadFile, File()],
    title: Annotated[str | None, Form()] = None,
    ai_processing_consent: Annotated[bool, Form()] = False,
) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        teacher_service.require_owned_classroom(connection, classroom_id, user["id"])

    content, original_name, extracted_text = await materials.read_material(file)
    media_type = materials.material_media_type(original_name, file.content_type)
    if not extracted_text:
        if not ai_processing_consent:
            raise HTTPException(
                status_code=422,
                detail="Confirm that the image or scanned PDF may be sent to Gemini for text extraction.",
            )
        try:
            extracted_text = _call_extract_material_text(content, media_type)
        except AIServiceError as error:
            raise HTTPException(status_code=error.status_code, detail=str(error)) from error
        if not extracted_text:
            raise HTTPException(
                status_code=422,
                detail="No readable study text was detected. Try a clearer image or a text-selectable document.",
            )

    resource_id = str(uuid.uuid4())
    destination = materials.store_classroom_material(
        classroom_id, resource_id, original_name, content
    )
    resource_title = (title or "").strip()[:160] or Path(original_name).stem[:160]
    created_at = teacher_service.iso_now()
    saved = False
    try:
        with database.connect() as connection:
            teacher_service.require_owned_classroom(connection, classroom_id, user["id"])
            connection.execute(
                """
                INSERT INTO classroom_resources(
                    id, classroom_id, teacher_id, title, content, resource_type,
                    original_filename, stored_path, media_type, size_bytes, created_at
                ) VALUES (?, ?, ?, ?, ?, 'file', ?, ?, ?, ?, ?)
                """,
                (
                    resource_id,
                    classroom_id,
                    user["id"],
                    resource_title,
                    extracted_text,
                    original_name,
                    str(destination),
                    media_type,
                    len(content),
                    created_at,
                ),
            )
        saved = True
    finally:
        if not saved:
            destination.unlink(missing_ok=True)

    return {
        "id": resource_id,
        "classroom_id": classroom_id,
        "title": resource_title,
        "content": extracted_text,
        "resource_type": "file",
        "original_filename": original_name,
        "media_type": media_type,
        "size_bytes": len(content),
        "created_at": created_at,
    }


@router.get("/classrooms/{classroom_id}/resources/{resource_id}/download")
def download_classroom_resource(
    classroom_id: str,
    resource_id: str,
    user: UserDep,
    preview: bool = Query(default=False),
):
    with database.connect() as connection:
        teacher_service.require_classroom_access(connection, classroom_id, user)
        row = connection.execute(
            """
            SELECT id, classroom_id, title, content, resource_type,
                   original_filename, stored_path, media_type
            FROM classroom_resources
            WHERE id = ? AND classroom_id = ?
            """,
            (resource_id, classroom_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Classroom study material not found.")

    if row["stored_path"]:
        file_path = Path(row["stored_path"])
        if file_path.exists():
            disposition = "inline" if preview else "attachment"
            filename = row["original_filename"] or f"{row['title']}{file_path.suffix}"
            media_type = materials.material_media_type(filename, row["media_type"])
            return FileResponse(
                path=file_path,
                media_type=media_type,
                filename=filename,
                content_disposition_type=disposition,
            )

    is_pdf = "pdf" in (row["media_type"] or "").lower() or (row["original_filename"] or "").lower().endswith(".pdf")
    if is_pdf:
        raise HTTPException(status_code=404, detail="Original PDF file is not available.")

    safe_name = (row["original_filename"] or f"{row['title']}.txt").replace('"', "")
    disposition = "inline" if preview else f'attachment; filename="{safe_name}"'
    return PlainTextResponse(
        content=row["content"] or "",
        headers={"Content-Disposition": disposition},
    )


@router.post("/classrooms/{classroom_id}/resources/{resource_id}/explain")
def explain_classroom_resource_endpoint(
    classroom_id: str,
    resource_id: str,
    user: UserDep,
    payload: ExplainResourceRequest = Body(default_factory=ExplainResourceRequest),
) -> dict[str, Any]:
    with database.connect() as connection:
        teacher_service.require_classroom_access(connection, classroom_id, user)
        row = connection.execute(
            """
            SELECT id, title, content, resource_type, original_filename, media_type
            FROM classroom_resources
            WHERE id = ? AND classroom_id = ?
            """,
            (resource_id, classroom_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Classroom study material not found.")
        target_language = multilingual.resolve_effective_language(
            connection, user["id"], payload.language
        )
    return multilingual.explain_classroom_resource(
        title=row["title"],
        extracted_text=row["content"] or "",
        question=payload.question,
        target_language=target_language,
        ai_caller=_call_ai_json,
    )


@router.delete("/classrooms/{classroom_id}/resources/{resource_id}", status_code=204)
def delete_classroom_resource(
    classroom_id: str, resource_id: str, user: UserDep
) -> Response:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        teacher_service.require_owned_classroom(connection, classroom_id, user["id"])
        row = connection.execute(
            """
            SELECT id, stored_path FROM classroom_resources
            WHERE id = ? AND classroom_id = ? AND teacher_id = ?
            """,
            (resource_id, classroom_id, user["id"]),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Classroom study material not found.")
        stored_path = Path(row["stored_path"]) if row["stored_path"] else None
        connection.execute(
            "DELETE FROM classroom_resources WHERE id = ? AND classroom_id = ?",
            (resource_id, classroom_id),
        )
    if stored_path is not None:
        stored_path.unlink(missing_ok=True)
    return Response(status_code=204)


# ==================== AI DAILY QUIZ GENERATION & REVIEW ====================


@router.post("/teacher/quizzes/generate", status_code=201)
def generate_quiz(payload: GenerateQuizRequest, user: UserDep) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        return teacher_service.generate_classroom_quiz(
            connection,
            teacher_id=user["id"],
            classroom_id=payload.classroom_id,
            resource_ids=payload.resource_ids,
            topic=payload.topic,
            title=payload.title,
            quiz_type=payload.quiz_type,
            num_questions=payload.num_questions,
            difficulty=payload.difficulty,
            question_format=payload.question_format,
            passing_mark=payload.passing_mark,
            ai_caller=_call_ai_json,
        )


@router.get("/teacher/quizzes")
def list_teacher_quizzes(
    user: UserDep,
    classroom_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        if classroom_id:
            teacher_service.require_owned_classroom(connection, classroom_id, user["id"])
        return teacher_service.list_teacher_quizzes(
            connection, user["id"], classroom_id=classroom_id, status=status
        )


@router.get("/teacher/quizzes/{quiz_id}")
def get_teacher_quiz(quiz_id: str, user: UserDep) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        quiz = teacher_service._require_owned_quiz(connection, quiz_id, user["id"])
        data = teacher_service.serialize_quiz(
            connection, quiz, include_questions=True, include_answer_key=True
        )
        attempts = connection.execute(
            """
            SELECT a.id, a.student_id, u.name AS student_name, a.attempt_number,
                   a.score_count, a.total_questions, a.score_percentage,
                   a.passed, a.remediation_required, a.submitted_at
            FROM classroom_quiz_attempts a
            JOIN users u ON u.id = a.student_id
            WHERE a.quiz_id = ?
            ORDER BY a.submitted_at DESC
            """,
            (quiz_id,),
        ).fetchall()
        data["attempts"] = [
            {
                **dict(a),
                "passed": bool(a["passed"]),
                "remediation_required": bool(a["remediation_required"]),
            }
            for a in attempts
        ]
        return data


@router.put("/teacher/quizzes/{quiz_id}")
def update_teacher_quiz(
    quiz_id: str, payload: QuizUpdateRequest, user: UserDep
) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        quiz = teacher_service._require_owned_quiz(connection, quiz_id, user["id"])
        title = payload.title.strip() if payload.title is not None else quiz["title"]
        topic = payload.topic.strip() if payload.topic is not None else quiz["topic"]
        quiz_type = payload.quiz_type or quiz["quiz_type"]
        difficulty = payload.difficulty or quiz["difficulty"]
        passing_mark = (
            payload.passing_mark
            if payload.passing_mark is not None
            else quiz["passing_mark"]
        )
        if not title or not topic:
            raise HTTPException(status_code=422, detail="Title and topic cannot be blank.")
        if quiz["total_questions"] > 0 and passing_mark > quiz["total_questions"]:
            raise HTTPException(
                status_code=422,
                detail=f"Passing mark ({passing_mark}) cannot exceed total questions ({quiz['total_questions']}).",
            )
        connection.execute(
            """
            UPDATE classroom_quizzes
            SET title = ?, topic = ?, quiz_type = ?, difficulty = ?, passing_mark = ?, updated_at = ?
            WHERE id = ? AND teacher_id = ?
            """,
            (
                title,
                topic,
                quiz_type,
                difficulty,
                passing_mark,
                teacher_service.iso_now(),
                quiz_id,
                user["id"],
            ),
        )
        updated = teacher_service._require_owned_quiz(connection, quiz_id, user["id"])
        return teacher_service.serialize_quiz(
            connection, updated, include_questions=True, include_answer_key=True
        )


@router.post("/teacher/quizzes/{quiz_id}/questions", status_code=201)
def add_quiz_question(
    quiz_id: str, payload: QuizQuestionInput, user: UserDep
) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    options = [o.strip() for o in payload.options if o.strip()]
    correct = payload.correct_answer.strip()
    if payload.question_type == "mcq":
        if len(options) != 4:
            raise HTTPException(
                status_code=422, detail="Multiple-choice questions require 4 options."
            )
        matched = teacher_service._normalize_mcq_answer(options, correct)
        if not matched:
            raise HTTPException(
                status_code=422,
                detail="The answer key must match one of the 4 MCQ options.",
            )
        correct = matched
    else:
        options = []

    with database.connect() as connection:
        quiz = teacher_service._require_owned_quiz(connection, quiz_id, user["id"])
        qid = str(uuid.uuid4())
        next_order = (
            connection.execute(
                "SELECT COALESCE(MAX(question_order), 0) FROM classroom_quiz_questions WHERE quiz_id = ?",
                (quiz_id,),
            ).fetchone()[0]
            + 1
        )
        connection.execute(
            """
            INSERT INTO classroom_quiz_questions(
                id, quiz_id, question_order, question_text, question_type,
                options_json, correct_answer, explanation, concept,
                source_material_title, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?)
            """,
            (
                qid,
                quiz_id,
                next_order,
                payload.question_text.strip(),
                payload.question_type,
                json.dumps(options, ensure_ascii=False),
                correct,
                payload.explanation.strip(),
                payload.concept.strip() or quiz["topic"],
                teacher_service.iso_now(),
            ),
        )
        teacher_service.reindex_quiz_questions(connection, quiz_id)
        updated = teacher_service._require_owned_quiz(connection, quiz_id, user["id"])
        return teacher_service.serialize_quiz(
            connection, updated, include_questions=True, include_answer_key=True
        )


@router.put("/teacher/quizzes/{quiz_id}/questions/{question_id}")
def update_quiz_question(
    quiz_id: str, question_id: str, payload: QuizQuestionInput, user: UserDep
) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    options = [o.strip() for o in payload.options if o.strip()]
    correct = payload.correct_answer.strip()
    if payload.question_type == "mcq":
        if len(options) != 4:
            raise HTTPException(
                status_code=422, detail="Multiple-choice questions require 4 options."
            )
        matched = teacher_service._normalize_mcq_answer(options, correct)
        if not matched:
            raise HTTPException(
                status_code=422,
                detail="The answer key must match one of the 4 MCQ options.",
            )
        correct = matched
    else:
        options = []

    with database.connect() as connection:
        quiz = teacher_service._require_owned_quiz(connection, quiz_id, user["id"])
        existing = connection.execute(
            "SELECT id FROM classroom_quiz_questions WHERE id = ? AND quiz_id = ?",
            (question_id, quiz_id),
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Quiz question not found.")
        connection.execute(
            """
            UPDATE classroom_quiz_questions
            SET question_text = ?, question_type = ?, options_json = ?,
                correct_answer = ?, explanation = ?, concept = ?
            WHERE id = ? AND quiz_id = ?
            """,
            (
                payload.question_text.strip(),
                payload.question_type,
                json.dumps(options, ensure_ascii=False),
                correct,
                payload.explanation.strip(),
                payload.concept.strip() or quiz["topic"],
                question_id,
                quiz_id,
            ),
        )
        connection.execute(
            "UPDATE classroom_quizzes SET updated_at = ? WHERE id = ?",
            (teacher_service.iso_now(), quiz_id),
        )
        updated = teacher_service._require_owned_quiz(connection, quiz_id, user["id"])
        return teacher_service.serialize_quiz(
            connection, updated, include_questions=True, include_answer_key=True
        )


@router.delete("/teacher/quizzes/{quiz_id}/questions/{question_id}")
def delete_quiz_question(
    quiz_id: str, question_id: str, user: UserDep
) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        teacher_service._require_owned_quiz(connection, quiz_id, user["id"])
        count = connection.execute(
            "SELECT COUNT(*) FROM classroom_quiz_questions WHERE quiz_id = ?",
            (quiz_id,),
        ).fetchone()[0]
        if count <= 1:
            raise HTTPException(
                status_code=422, detail="A quiz must have at least one question."
            )
        deleted = connection.execute(
            "DELETE FROM classroom_quiz_questions WHERE id = ? AND quiz_id = ?",
            (question_id, quiz_id),
        )
        if deleted.rowcount == 0:
            raise HTTPException(status_code=404, detail="Quiz question not found.")
        teacher_service.reindex_quiz_questions(connection, quiz_id)
        updated = teacher_service._require_owned_quiz(connection, quiz_id, user["id"])
        return teacher_service.serialize_quiz(
            connection, updated, include_questions=True, include_answer_key=True
        )


@router.post("/teacher/quizzes/{quiz_id}/publish")
def publish_quiz(quiz_id: str, user: UserDep) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        quiz = teacher_service._require_owned_quiz(connection, quiz_id, user["id"])
        q_count = connection.execute(
            "SELECT COUNT(*) FROM classroom_quiz_questions WHERE quiz_id = ?",
            (quiz_id,),
        ).fetchone()[0]
        if q_count == 0:
            raise HTTPException(
                status_code=422, detail="Add at least one question before publishing."
            )
        now = teacher_service.iso_now()
        connection.execute(
            """
            UPDATE classroom_quizzes
            SET status = 'published',
                published_at = COALESCE(published_at, ?),
                updated_at = ?
            WHERE id = ? AND teacher_id = ?
            """,
            (now, now, quiz_id, user["id"]),
        )
        updated = teacher_service._require_owned_quiz(connection, quiz_id, user["id"])
        return teacher_service.serialize_quiz(
            connection, updated, include_questions=True, include_answer_key=True
        )


@router.post("/teacher/quizzes/{quiz_id}/close")
def close_quiz(quiz_id: str, user: UserDep) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        teacher_service._require_owned_quiz(connection, quiz_id, user["id"])
        now = teacher_service.iso_now()
        connection.execute(
            """
            UPDATE classroom_quizzes
            SET status = 'closed', closed_at = ?, updated_at = ?
            WHERE id = ? AND teacher_id = ?
            """,
            (now, now, quiz_id, user["id"]),
        )
        updated = teacher_service._require_owned_quiz(connection, quiz_id, user["id"])
        return teacher_service.serialize_quiz(
            connection, updated, include_questions=True, include_answer_key=True
        )


@router.delete("/teacher/quizzes/{quiz_id}", status_code=204)
def delete_quiz(quiz_id: str, user: UserDep) -> Response:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        teacher_service._require_owned_quiz(connection, quiz_id, user["id"])
        connection.execute(
            "DELETE FROM classroom_quizzes WHERE id = ? AND teacher_id = ?",
            (quiz_id, user["id"]),
        )
    return Response(status_code=204)


# ==================== STUDENT QUIZ & REMEDIATION WORKFLOW ====================


@router.get("/classrooms/{classroom_id}/quizzes")
def list_classroom_quizzes(classroom_id: str, user: UserDep) -> list[dict[str, Any]]:
    with database.connect() as connection:
        teacher_service.require_classroom_access(connection, classroom_id, user)
        if user["role"] == "teacher":
            return teacher_service.list_teacher_quizzes(
                connection, user["id"], classroom_id=classroom_id
            )
        return teacher_service.list_student_classroom_quizzes(
            connection, classroom_id, user["id"]
        )


@router.get("/quizzes/{quiz_id}")
def get_quiz_for_member(
    quiz_id: str,
    user: UserDep,
    language: str | None = Query(default=None),
) -> dict[str, Any]:
    with database.connect() as connection:
        quiz = connection.execute(
            "SELECT * FROM classroom_quizzes WHERE id = ?", (quiz_id,)
        ).fetchone()
        if quiz is None:
            raise HTTPException(status_code=404, detail="Quiz not found.")
        teacher_service.require_classroom_access(connection, quiz["classroom_id"], user)
        if user["role"] == "teacher":
            return teacher_service.serialize_quiz(
                connection, quiz, include_questions=True, include_answer_key=True
            )
        if quiz["status"] != "published":
            raise HTTPException(status_code=404, detail="Quiz not found.")
        payload = teacher_service.serialize_quiz(
            connection, quiz, include_questions=True, include_answer_key=False
        )
        target_language = multilingual.resolve_effective_language(
            connection, user["id"], language
        )
        payload = multilingual.localize_classroom_quiz(
            connection,
            payload,
            target_language,
            ai_caller=_call_ai_json,
        )
        attempts = connection.execute(
            """
            SELECT id, attempt_number, score_count, total_questions, score_percentage,
                   passed, remediation_required, submitted_at
            FROM classroom_quiz_attempts
            WHERE quiz_id = ? AND student_id = ?
            ORDER BY submitted_at DESC
            """,
            (quiz_id, user["id"]),
        ).fetchall()
        payload["attempts"] = [
            {
                **dict(a),
                "passed": bool(a["passed"]),
                "remediation_required": bool(a["remediation_required"]),
            }
            for a in attempts
        ]
        rem_row = connection.execute(
            """
            SELECT * FROM classroom_remediation_sessions
            WHERE quiz_id = ? AND student_id = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (quiz_id, user["id"]),
        ).fetchone()
        payload["active_remediation"] = (
            teacher_service._serialize_remediation_session(
                rem_row, include_answer_keys=False
            )
            if rem_row
            else None
        )
        return payload


@router.post("/quizzes/{quiz_id}/attempt", status_code=201)
def attempt_classroom_quiz(
    quiz_id: str, payload: QuizAttemptSubmitRequest, user: UserDep
) -> dict[str, Any]:
    with database.connect() as connection:
        return teacher_service.submit_quiz_attempt(
            connection,
            quiz_id=quiz_id,
            student=user,
            answers=[a.model_dump() for a in payload.answers],
            language=payload.language,
            ai_caller=_call_ai_json,
        )


@router.post("/quizzes/{quiz_id}/attempts/{attempt_id}/improve", status_code=201)
def start_voluntary_improvement(
    quiz_id: str,
    attempt_id: str,
    user: UserDep,
    payload: ImproveMoreRequest = Body(default_factory=ImproveMoreRequest),
) -> dict[str, Any]:
    teacher_service.require_student(user)
    with database.connect() as connection:
        return teacher_service.start_voluntary_improvement(
            connection,
            quiz_id=quiz_id,
            attempt_id=attempt_id,
            student_id=user["id"],
            language=payload.language,
            ai_caller=_call_ai_json,
        )


@router.get("/remediation/{session_id}")
def get_remediation_session(session_id: str, user: UserDep) -> dict[str, Any]:
    teacher_service.require_student(user)
    with database.connect() as connection:
        row = connection.execute(
            "SELECT * FROM classroom_remediation_sessions WHERE id = ? AND student_id = ?",
            (session_id, user["id"]),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Remediation session not found.")
        return teacher_service._serialize_remediation_session(
            row, include_answer_keys=False
        )


@router.post("/remediation/{session_id}/practice/submit")
def submit_remediation_practice(
    session_id: str, payload: RemediationPracticeSubmitRequest, user: UserDep
) -> dict[str, Any]:
    teacher_service.require_student(user)
    with database.connect() as connection:
        return teacher_service.submit_remediation_practice(
            connection,
            session_id=session_id,
            student_id=user["id"],
            question_id=payload.question_id,
            answer=payload.answer,
            reasoning=payload.reasoning,
            language=payload.language,
            ai_caller=_call_ai_json,
        )


@router.post("/remediation/{session_id}/reassessment/start")
def start_remediation_reassessment(
    session_id: str,
    user: UserDep,
    payload: ImproveMoreRequest = Body(default_factory=ImproveMoreRequest),
) -> dict[str, Any]:
    teacher_service.require_student(user)
    with database.connect() as connection:
        return teacher_service.start_reassessment(
            connection,
            session_id=session_id,
            student_id=user["id"],
            language=payload.language,
            ai_caller=_call_ai_json,
        )


@router.post("/remediation/{session_id}/reassessment/submit")
def submit_remediation_reassessment(
    session_id: str, payload: ReassessmentSubmitRequest, user: UserDep
) -> dict[str, Any]:
    teacher_service.require_student(user)
    with database.connect() as connection:
        return teacher_service.submit_reassessment(
            connection,
            session_id=session_id,
            student_id=user["id"],
            answers=[a.model_dump() for a in payload.answers],
            language=payload.language,
            ai_caller=_call_ai_json,
        )


# ==================== TEACHER PERFORMANCE, ANALYTICS & ALERTS ====================


@router.get("/teacher/performance")
def teacher_performance(
    user: UserDep, classroom_id: str | None = Query(default=None)
) -> list[dict[str, Any]]:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        return teacher_service.get_teacher_student_performance(
            connection, user["id"], classroom_id=classroom_id
        )


@router.get("/teacher/students/{student_id}/performance")
def teacher_student_detail(
    student_id: str, user: UserDep, classroom_id: str | None = Query(default=None)
) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        return teacher_service.get_individual_student_detail(
            connection, user["id"], student_id, classroom_id=classroom_id
        )


@router.get("/teacher/analytics")
def teacher_analytics(
    user: UserDep, classroom_id: str | None = Query(default=None)
) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        return teacher_service.get_teacher_learning_analytics(
            connection, user["id"], classroom_id=classroom_id
        )


@router.get("/teacher/alerts")
def get_teacher_alerts(
    user: UserDep,
    classroom_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    with database.connect() as connection:
        return teacher_service.list_teacher_alerts(
            connection, user["id"], classroom_id=classroom_id, status=status
        )


@router.post("/teacher/alerts/{alert_id}/acknowledge")
def acknowledge_teacher_alert(
    alert_id: str,
    user: UserDep,
    payload: AlertActionRequest = Body(default_factory=AlertActionRequest),
) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    now = teacher_service.iso_now()
    with database.connect() as connection:
        alert = connection.execute(
            "SELECT * FROM teacher_alerts WHERE id = ? AND teacher_id = ?",
            (alert_id, user["id"]),
        ).fetchone()
        if alert is None:
            raise HTTPException(status_code=404, detail="Alert not found.")
        notes = payload.support_notes.strip() or alert["support_notes"]
        connection.execute(
            """
            UPDATE teacher_alerts
            SET status = 'acknowledged',
                support_notes = ?,
                acknowledged_at = COALESCE(acknowledged_at, ?),
                updated_at = ?
            WHERE id = ? AND teacher_id = ?
            """,
            (notes, now, now, alert_id, user["id"]),
        )
        updated = connection.execute(
            """
            SELECT a.*, u.name AS student_name, c.name AS classroom_name
            FROM teacher_alerts a
            JOIN users u ON u.id = a.student_id
            JOIN classrooms c ON c.id = a.classroom_id
            WHERE a.id = ?
            """,
            (alert_id,),
        ).fetchone()
    return dict(updated)


@router.put("/teacher/alerts/{alert_id}/notes")
def update_teacher_alert_notes(
    alert_id: str, payload: AlertActionRequest, user: UserDep
) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    now = teacher_service.iso_now()
    with database.connect() as connection:
        alert = connection.execute(
            "SELECT * FROM teacher_alerts WHERE id = ? AND teacher_id = ?",
            (alert_id, user["id"]),
        ).fetchone()
        if alert is None:
            raise HTTPException(status_code=404, detail="Alert not found.")
        connection.execute(
            """
            UPDATE teacher_alerts
            SET support_notes = ?, updated_at = ?
            WHERE id = ? AND teacher_id = ?
            """,
            (payload.support_notes.strip(), now, alert_id, user["id"]),
        )
        updated = connection.execute(
            """
            SELECT a.*, u.name AS student_name, c.name AS classroom_name
            FROM teacher_alerts a
            JOIN users u ON u.id = a.student_id
            JOIN classrooms c ON c.id = a.classroom_id
            WHERE a.id = ?
            """,
            (alert_id,),
        ).fetchone()
    return dict(updated)


@router.post("/teacher/alerts/{alert_id}/resolve")
def resolve_teacher_alert(
    alert_id: str,
    user: UserDep,
    payload: AlertActionRequest = Body(default_factory=AlertActionRequest),
) -> dict[str, Any]:
    teacher_service.require_teacher(user)
    now = teacher_service.iso_now()
    with database.connect() as connection:
        alert = connection.execute(
            "SELECT * FROM teacher_alerts WHERE id = ? AND teacher_id = ?",
            (alert_id, user["id"]),
        ).fetchone()
        if alert is None:
            raise HTTPException(status_code=404, detail="Alert not found.")
        notes = payload.support_notes.strip() or alert["support_notes"]
        connection.execute(
            """
            UPDATE teacher_alerts
            SET status = 'resolved',
                support_notes = ?,
                acknowledged_at = COALESCE(acknowledged_at, ?),
                resolved_at = ?,
                updated_at = ?
            WHERE id = ? AND teacher_id = ?
            """,
            (notes, now, now, now, alert_id, user["id"]),
        )
        updated = connection.execute(
            """
            SELECT a.*, u.name AS student_name, c.name AS classroom_name
            FROM teacher_alerts a
            JOIN users u ON u.id = a.student_id
            JOIN classrooms c ON c.id = a.classroom_id
            WHERE a.id = ?
            """,
            (alert_id,),
        ).fetchone()
    return dict(updated)
