import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from fastapi import HTTPException

from backend import materials, multilingual


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def require_teacher(user: dict[str, Any]) -> None:
    if user.get("role") != "teacher":
        raise HTTPException(status_code=403, detail="Teacher access only.")


def require_student(user: dict[str, Any]) -> None:
    if user.get("role") != "student":
        raise HTTPException(status_code=403, detail="Student access only.")


def require_owned_classroom(
    connection: sqlite3.Connection, classroom_id: str, teacher_id: str
) -> sqlite3.Row:
    row = connection.execute(
        "SELECT * FROM classrooms WHERE id = ? AND teacher_id = ? AND archived = 0",
        (classroom_id, teacher_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Classroom not found.")
    return row


def require_classroom_access(
    connection: sqlite3.Connection, classroom_id: str, user: dict[str, Any]
) -> sqlite3.Row:
    if user.get("role") == "teacher":
        return require_owned_classroom(connection, classroom_id, user["id"])
    row = connection.execute(
        """
        SELECT c.* FROM classrooms c
        JOIN classroom_memberships m ON m.classroom_id = c.id
        WHERE c.id = ? AND m.student_id = ? AND c.archived = 0
        """,
        (classroom_id, user["id"]),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404, detail="Classroom not found or access is not authorized."
        )
    return row


def generate_unique_invitation_code(connection: sqlite3.Connection) -> str:
    for _ in range(10):
        code = str(uuid.uuid4()).replace("-", "")[:8].upper()
        exists = connection.execute(
            "SELECT 1 FROM classroom_invitations WHERE code = ?", (code,)
        ).fetchone()
        if exists is None:
            return code
    return str(uuid.uuid4()).replace("-", "")[:10].upper()


def _classroom_summary_stats(
    connection: sqlite3.Connection, classroom_id: str
) -> dict[str, Any]:
    student_count = connection.execute(
        "SELECT COUNT(*) FROM classroom_memberships WHERE classroom_id = ?",
        (classroom_id,),
    ).fetchone()[0]
    material_count = connection.execute(
        "SELECT COUNT(*) FROM classroom_resources WHERE classroom_id = ?",
        (classroom_id,),
    ).fetchone()[0]
    quiz_rows = connection.execute(
        "SELECT status FROM classroom_quizzes WHERE classroom_id = ?",
        (classroom_id,),
    ).fetchall()
    draft_quiz_count = sum(1 for r in quiz_rows if r["status"] == "draft")
    published_quiz_count = sum(1 for r in quiz_rows if r["status"] == "published")
    closed_quiz_count = sum(1 for r in quiz_rows if r["status"] == "closed")

    attempt_stats = connection.execute(
        """
        SELECT COUNT(*) AS total_attempts,
               AVG(score_percentage) AS avg_score,
               SUM(passed) AS passed_count
        FROM classroom_quiz_attempts
        WHERE classroom_id = ?
        """,
        (classroom_id,),
    ).fetchone()
    total_attempts = attempt_stats["total_attempts"] or 0
    avg_score = (
        round(float(attempt_stats["avg_score"]), 1)
        if attempt_stats["avg_score"] is not None
        else None
    )
    pass_rate = (
        round((float(attempt_stats["passed_count"] or 0) / total_attempts) * 100, 1)
        if total_attempts > 0
        else None
    )
    remediation_count = connection.execute(
        """
        SELECT COUNT(*) FROM classroom_remediation_sessions
        WHERE classroom_id = ? AND session_mode = 'remediation'
        """,
        (classroom_id,),
    ).fetchone()[0]
    open_alerts_count = connection.execute(
        """
        SELECT COUNT(*) FROM teacher_alerts
        WHERE classroom_id = ? AND status IN ('open', 'acknowledged')
        """,
        (classroom_id,),
    ).fetchone()[0]
    active_invite = connection.execute(
        """
        SELECT code FROM classroom_invitations
        WHERE classroom_id = ? AND revoked = 0
        ORDER BY created_at DESC LIMIT 1
        """,
        (classroom_id,),
    ).fetchone()
    return {
        "student_count": student_count,
        "material_count": material_count,
        "quiz_count": len(quiz_rows),
        "draft_quiz_count": draft_quiz_count,
        "published_quiz_count": published_quiz_count,
        "closed_quiz_count": closed_quiz_count,
        "total_attempts": total_attempts,
        "class_average": avg_score,
        "pass_rate": pass_rate,
        "remediation_count": remediation_count,
        "open_alerts_count": open_alerts_count,
        "active_invitation_code": active_invite["code"] if active_invite else None,
    }


def get_teacher_overview(
    connection: sqlite3.Connection, teacher_id: str
) -> dict[str, Any]:
    classrooms = connection.execute(
        "SELECT * FROM classrooms WHERE teacher_id = ? AND archived = 0 ORDER BY created_at DESC",
        (teacher_id,),
    ).fetchall()
    classroom_cards = []
    classroom_ids = [c["id"] for c in classrooms]
    for c in classrooms:
        stats = _classroom_summary_stats(connection, c["id"])
        classroom_cards.append({**dict(c), **stats})

    if not classroom_ids:
        return {
            "summary": {
                "classrooms_count": 0,
                "enrolled_students_count": 0,
                "materials_count": 0,
                "quizzes_count": 0,
                "published_quizzes_count": 0,
                "quiz_attempts_count": 0,
                "class_average": None,
                "open_alerts_count": 0,
                "remediation_sessions_count": 0,
            },
            "classrooms": [],
            "recent_quizzes": [],
            "recent_alerts": [],
        }

    placeholders = ",".join("?" for _ in classroom_ids)
    unique_students = connection.execute(
        f"SELECT COUNT(DISTINCT student_id) FROM classroom_memberships WHERE classroom_id IN ({placeholders})",
        classroom_ids,
    ).fetchone()[0]
    total_materials = sum(c["material_count"] for c in classroom_cards)
    total_quizzes = sum(c["quiz_count"] for c in classroom_cards)
    published_quizzes = sum(c["published_quiz_count"] for c in classroom_cards)
    attempt_row = connection.execute(
        f"""
        SELECT COUNT(*) AS cnt, AVG(score_percentage) AS avg_score
        FROM classroom_quiz_attempts
        WHERE classroom_id IN ({placeholders})
        """,
        classroom_ids,
    ).fetchone()
    total_attempts = attempt_row["cnt"] or 0
    class_avg = (
        round(float(attempt_row["avg_score"]), 1)
        if attempt_row["avg_score"] is not None
        else None
    )
    remediation_sessions_count = connection.execute(
        f"""
        SELECT COUNT(*) FROM classroom_remediation_sessions
        WHERE classroom_id IN ({placeholders})
        """,
        classroom_ids,
    ).fetchone()[0]
    open_alerts_count = connection.execute(
        """
        SELECT COUNT(*) FROM teacher_alerts
        WHERE teacher_id = ? AND status IN ('open', 'acknowledged')
        """,
        (teacher_id,),
    ).fetchone()[0]

    recent_quizzes = [
        dict(r)
        for r in connection.execute(
            """
            SELECT q.id, q.classroom_id, c.name AS classroom_name, q.title, q.topic,
                   q.quiz_type, q.difficulty, q.total_questions, q.passing_mark,
                   q.status, q.created_at, q.published_at,
                   COUNT(a.id) AS attempts_count,
                   AVG(a.score_percentage) AS average_score
            FROM classroom_quizzes q
            JOIN classrooms c ON c.id = q.classroom_id
            LEFT JOIN classroom_quiz_attempts a ON a.quiz_id = q.id
            WHERE q.teacher_id = ? AND c.archived = 0
            GROUP BY q.id
            ORDER BY q.created_at DESC
            LIMIT 8
            """,
            (teacher_id,),
        ).fetchall()
    ]
    for q in recent_quizzes:
        q["average_score"] = (
            round(float(q["average_score"]), 1) if q["average_score"] is not None else None
        )

    recent_alerts = [
        dict(r)
        for r in connection.execute(
            """
            SELECT a.*, u.name AS student_name, c.name AS classroom_name
            FROM teacher_alerts a
            JOIN users u ON u.id = a.student_id
            JOIN classrooms c ON c.id = a.classroom_id
            WHERE a.teacher_id = ? AND c.archived = 0 AND a.status IN ('open', 'acknowledged')
            ORDER BY CASE a.severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,
                     a.created_at DESC
            LIMIT 6
            """,
            (teacher_id,),
        ).fetchall()
    ]

    return {
        "summary": {
            "classrooms_count": len(classrooms),
            "enrolled_students_count": unique_students,
            "materials_count": total_materials,
            "quizzes_count": total_quizzes,
            "published_quizzes_count": published_quizzes,
            "quiz_attempts_count": total_attempts,
            "class_average": class_avg,
            "open_alerts_count": open_alerts_count,
            "remediation_sessions_count": remediation_sessions_count,
        },
        "classrooms": classroom_cards,
        "recent_quizzes": recent_quizzes,
        "recent_alerts": recent_alerts,
    }


def list_classroom_students(
    connection: sqlite3.Connection, classroom_id: str, teacher_id: str
) -> list[dict[str, Any]]:
    require_owned_classroom(connection, classroom_id, teacher_id)
    rows = connection.execute(
        """
        SELECT u.id AS student_id, u.name, u.email, m.joined_at
        FROM classroom_memberships m
        JOIN users u ON u.id = m.student_id
        WHERE m.classroom_id = ?
        ORDER BY m.joined_at DESC
        """,
        (classroom_id,),
    ).fetchall()
    students = []
    for row in rows:
        sid = row["student_id"]
        att = connection.execute(
            """
            SELECT COUNT(DISTINCT quiz_id) AS quizzes_attempted,
                   COUNT(DISTINCT CASE WHEN passed = 1 THEN quiz_id END) AS quizzes_passed,
                   AVG(score_percentage) AS avg_score
            FROM classroom_quiz_attempts
            WHERE classroom_id = ? AND student_id = ?
            """,
            (classroom_id, sid),
        ).fetchone()
        rem_count = connection.execute(
            """
            SELECT COUNT(*) FROM classroom_remediation_sessions
            WHERE classroom_id = ? AND student_id = ? AND session_mode = 'remediation'
            """,
            (classroom_id, sid),
        ).fetchone()[0]
        open_alerts = connection.execute(
            """
            SELECT COUNT(*) FROM teacher_alerts
            WHERE classroom_id = ? AND student_id = ? AND status IN ('open', 'acknowledged')
            """,
            (classroom_id, sid),
        ).fetchone()[0]
        students.append(
            {
                "student_id": sid,
                "name": row["name"],
                "email": row["email"],
                "joined_at": row["joined_at"],
                "quizzes_attempted": att["quizzes_attempted"] or 0,
                "quizzes_passed": att["quizzes_passed"] or 0,
                "average_score": (
                    round(float(att["avg_score"]), 1)
                    if att["avg_score"] is not None
                    else None
                ),
                "remediation_sessions": rem_count,
                "open_alerts": open_alerts,
            }
        )
    return students


def serialize_quiz_question(
    row: sqlite3.Row, include_answer_key: bool = True
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": row["id"],
        "quiz_id": row["quiz_id"],
        "question_order": row["question_order"],
        "question_text": row["question_text"],
        "question_type": row["question_type"],
        "options": json.loads(row["options_json"] or "[]"),
        "concept": row["concept"],
        "source_material_title": row["source_material_title"],
        "created_at": row["created_at"],
    }
    if include_answer_key:
        item["correct_answer"] = row["correct_answer"]
        item["explanation"] = row["explanation"]
    return item


def serialize_quiz(
    connection: sqlite3.Connection,
    quiz_row: sqlite3.Row,
    include_questions: bool = True,
    include_answer_key: bool = True,
) -> dict[str, Any]:
    data = dict(quiz_row)
    data["resource_ids"] = json.loads(data.pop("resource_ids_json", "[]"))
    if include_questions:
        q_rows = connection.execute(
            """
            SELECT * FROM classroom_quiz_questions
            WHERE quiz_id = ?
            ORDER BY question_order ASC, created_at ASC
            """,
            (quiz_row["id"],),
        ).fetchall()
        data["questions"] = [
            serialize_quiz_question(q, include_answer_key=include_answer_key)
            for q in q_rows
        ]
    return data


def _normalize_mcq_answer(options: list[str], raw_answer: str) -> str | None:
    ans = raw_answer.strip()
    if not ans:
        return None
    for opt in options:
        if opt.strip().casefold() == ans.casefold():
            return opt
    # Handle letter answers like "A", "B", "C", "D" or "Option A"
    letter_map = {"a": 0, "b": 1, "c": 2, "d": 3}
    cleaned = ans.lower().replace("option", "").strip().rstrip(").:")
    if cleaned in letter_map and letter_map[cleaned] < len(options):
        return options[letter_map[cleaned]]
    return None


def generate_classroom_quiz(
    connection: sqlite3.Connection,
    *,
    teacher_id: str,
    classroom_id: str,
    resource_ids: list[str],
    topic: str,
    title: str | None,
    quiz_type: str,
    num_questions: int,
    difficulty: str,
    question_format: str,
    passing_mark: int,
    ai_caller: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    classroom = require_owned_classroom(connection, classroom_id, teacher_id)
    topic_clean = topic.strip()
    if not topic_clean:
        raise HTTPException(status_code=422, detail="Topic or chapter cannot be blank.")
    if passing_mark > num_questions:
        raise HTTPException(
            status_code=422,
            detail="Passing mark cannot exceed the total number of questions.",
        )

    unique_resource_ids = list(dict.fromkeys(r.strip() for r in resource_ids if r.strip()))
    if not unique_resource_ids:
        raise HTTPException(
            status_code=422, detail="Select at least one classroom study material."
        )
    placeholders = ",".join("?" for _ in unique_resource_ids)
    resources = connection.execute(
        f"""
        SELECT id, title, content, resource_type, original_filename
        FROM classroom_resources
        WHERE classroom_id = ? AND id IN ({placeholders})
        """,
        [classroom_id, *unique_resource_ids],
    ).fetchall()
    if len(resources) != len(unique_resource_ids):
        raise HTTPException(
            status_code=404,
            detail="One or more selected study materials do not belong to this classroom.",
        )

    material_payload = []
    combined_chars = 0
    per_doc_limit = max(4000, 40_000 // max(1, len(resources)))
    for res in resources:
        text = (res["content"] or "").strip()
        if text:
            combined_chars += len(text)
            material_payload.append(
                {
                    "id": res["id"],
                    "title": res["title"],
                    "text": text[:per_doc_limit],
                }
            )
    if combined_chars < 40:
        raise HTTPException(
            status_code=422,
            detail="The selected study materials do not contain enough readable text to generate a quiz.",
        )

    format_instruction = (
        "All questions must use question_type 'mcq' with exactly 4 distinct options."
        if question_format == "mcq"
        else (
            "Mix question_type across 'mcq', 'short_answer', and 'problem_solving' (or 'descriptive') as appropriate."
            if question_format == "mixed"
            else f"All questions must use question_type '{question_format}'."
        )
    )

    instructions = (
        "You are an academic assessment author. Generate a classroom quiz strictly grounded ONLY in the "
        "supplied teacher study materials for the specified topic/chapter. "
        "CRITICAL GROUNDING RULE: Do NOT generate unrelated questions, do NOT invent facts, and do NOT rely on "
        "outside trivia not supported by the selected study materials. "
        "If the selected materials do not contain enough information about the requested topic/chapter to "
        "create accurate, grounded questions, set 'sufficient_information' to false, provide a clear 'reason' "
        "explaining what is missing, and return an empty 'questions' array. "
        f"Difficulty: {difficulty}. Target count: {num_questions}. {format_instruction} "
        "Return JSON with: 'sufficient_information' (boolean), 'reason' (string), and 'questions' (array). "
        "Each item in 'questions' must have: 'question_text' (string), 'question_type' "
        "('mcq'|'short_answer'|'long_answer'|'descriptive'|'problem_solving'), 'options' (array of 4 strings for mcq, [] otherwise), "
        "'correct_answer' (string; for mcq, must exactly match one of the 4 options), 'explanation' (string grounded in the material), "
        "'concept' (concise 2-6 word concept label tested by this question), and 'source_material_title' (string)."
    )
    ai_result = ai_caller(
        instructions,
        {
            "classroom": {"name": classroom["name"], "subject": classroom["subject"]},
            "topic_or_chapter": topic_clean,
            "quiz_type": quiz_type,
            "difficulty": difficulty,
            "question_format": question_format,
            "requested_count": num_questions,
            "study_materials": material_payload,
        },
    )

    sufficient = ai_result.get("sufficient_information", True)
    raw_questions = ai_result.get("questions")
    ai_reason = str(ai_result.get("reason", "")).strip()

    if sufficient is False or not isinstance(raw_questions, list) or not raw_questions:
        detail = (
            ai_reason
            or f"The selected study materials do not contain enough information about '{topic_clean}' to generate a quiz."
        )
        raise HTTPException(status_code=422, detail=detail)

    valid_types = {"mcq", "short_answer", "long_answer", "descriptive", "problem_solving"}
    cleaned_questions: list[dict[str, Any]] = []
    seen_texts: set[str] = set()
    for item in raw_questions:
        if not isinstance(item, dict):
            continue
        q_text = str(item.get("question_text") or item.get("question") or "").strip()[:4000]
        q_type = str(item.get("question_type") or question_format).strip().lower()
        if q_type == "mixed" or q_type not in valid_types:
            q_type = "mcq" if question_format in {"mcq", "mixed"} else question_format
        raw_options = item.get("options") if isinstance(item.get("options"), list) else []
        options = [str(o).strip()[:1000] for o in raw_options if str(o).strip()][:4]
        raw_answer = str(item.get("correct_answer") or item.get("expected_answer") or "").strip()[:6000]
        explanation = str(item.get("explanation") or "").strip()[:6000]
        concept = str(item.get("concept") or topic_clean).strip()[:120] or topic_clean
        source_title = str(item.get("source_material_title") or material_payload[0]["title"]).strip()[:160]

        if not q_text or not raw_answer:
            continue
        norm_key = " ".join(q_text.casefold().split())
        if norm_key in seen_texts:
            continue
        if q_type == "mcq":
            if len(options) != 4:
                continue
            matched = _normalize_mcq_answer(options, raw_answer)
            if not matched:
                continue
            correct_answer = matched
        else:
            options = []
            correct_answer = raw_answer

        seen_texts.add(norm_key)
        cleaned_questions.append(
            {
                "id": str(uuid.uuid4()),
                "question_order": len(cleaned_questions) + 1,
                "question_text": q_text,
                "question_type": q_type,
                "options": options,
                "correct_answer": correct_answer,
                "explanation": explanation or f"Grounded in {source_title}.",
                "concept": concept,
                "source_material_title": source_title,
            }
        )
        if len(cleaned_questions) >= num_questions:
            break

    if not cleaned_questions:
        detail = (
            ai_reason
            or f"Could not extract valid grounded questions for '{topic_clean}' from the selected materials."
        )
        raise HTTPException(status_code=422, detail=detail)

    quiz_id = str(uuid.uuid4())
    now = iso_now()
    total_q = len(cleaned_questions)
    effective_passing_mark = min(passing_mark, total_q)
    quiz_title = (title or "").strip()[:160] or f"{topic_clean} ({quiz_type.title()} Quiz)"

    connection.execute(
        """
        INSERT INTO classroom_quizzes(
            id, classroom_id, teacher_id, title, topic, quiz_type, difficulty,
            question_format, total_questions, passing_mark, resource_ids_json,
            status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)
        """,
        (
            quiz_id,
            classroom_id,
            teacher_id,
            quiz_title,
            topic_clean,
            quiz_type,
            difficulty,
            question_format,
            total_q,
            effective_passing_mark,
            json.dumps(unique_resource_ids),
            now,
            now,
        ),
    )
    for q in cleaned_questions:
        connection.execute(
            """
            INSERT INTO classroom_quiz_questions(
                id, quiz_id, question_order, question_text, question_type,
                options_json, correct_answer, explanation, concept,
                source_material_title, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                q["id"],
                quiz_id,
                q["question_order"],
                q["question_text"],
                q["question_type"],
                json.dumps(q["options"], ensure_ascii=False),
                q["correct_answer"],
                q["explanation"],
                q["concept"],
                q["source_material_title"],
                now,
            ),
        )

    quiz_row = connection.execute(
        "SELECT * FROM classroom_quizzes WHERE id = ?", (quiz_id,)
    ).fetchone()
    serialized = serialize_quiz(connection, quiz_row, include_questions=True, include_answer_key=True)
    serialized["classroom_name"] = classroom["name"]
    if total_q < num_questions:
        serialized["generation_note"] = (
            ai_reason
            or f"Generated {total_q} of {num_questions} requested questions based on available material content."
        )
    else:
        serialized["generation_note"] = ""
    return serialized


def _require_owned_quiz(
    connection: sqlite3.Connection, quiz_id: str, teacher_id: str
) -> sqlite3.Row:
    row = connection.execute(
        """
        SELECT q.*, c.name AS classroom_name
        FROM classroom_quizzes q
        JOIN classrooms c ON c.id = q.classroom_id
        WHERE q.id = ? AND q.teacher_id = ? AND c.archived = 0
        """,
        (quiz_id, teacher_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Quiz not found.")
    return row


def reindex_quiz_questions(connection: sqlite3.Connection, quiz_id: str) -> int:
    rows = connection.execute(
        """
        SELECT id FROM classroom_quiz_questions
        WHERE quiz_id = ?
        ORDER BY question_order ASC, created_at ASC
        """,
        (quiz_id,),
    ).fetchall()
    for idx, row in enumerate(rows, start=1):
        connection.execute(
            "UPDATE classroom_quiz_questions SET question_order = ? WHERE id = ?",
            (idx, row["id"]),
        )
    count = len(rows)
    quiz = connection.execute(
        "SELECT passing_mark FROM classroom_quizzes WHERE id = ?", (quiz_id,)
    ).fetchone()
    new_passing = min(quiz["passing_mark"], count) if count > 0 else 0
    if count > 0 and new_passing == 0:
        new_passing = 1
    connection.execute(
        """
        UPDATE classroom_quizzes
        SET total_questions = ?, passing_mark = ?, updated_at = ?
        WHERE id = ?
        """,
        (count, new_passing, iso_now(), quiz_id),
    )
    return count


def list_teacher_quizzes(
    connection: sqlite3.Connection,
    teacher_id: str,
    classroom_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    params: list[Any] = [teacher_id]
    filters = ["q.teacher_id = ?", "c.archived = 0"]
    if classroom_id:
        filters.append("q.classroom_id = ?")
        params.append(classroom_id)
    if status and status in {"draft", "published", "closed"}:
        filters.append("q.status = ?")
        params.append(status)

    where_sql = " AND ".join(filters)
    rows = connection.execute(
        f"""
        SELECT q.*, c.name AS classroom_name,
               COUNT(a.id) AS attempts_count,
               SUM(CASE WHEN a.passed = 1 THEN 1 ELSE 0 END) AS passed_count,
               AVG(a.score_percentage) AS average_score
        FROM classroom_quizzes q
        JOIN classrooms c ON c.id = q.classroom_id
        LEFT JOIN classroom_quiz_attempts a ON a.quiz_id = q.id
        WHERE {where_sql}
        GROUP BY q.id
        ORDER BY q.created_at DESC
        """,
        params,
    ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["resource_ids"] = json.loads(item.pop("resource_ids_json", "[]"))
        item["passed_count"] = item["passed_count"] or 0
        item["average_score"] = (
            round(float(item["average_score"]), 1)
            if item["average_score"] is not None
            else None
        )
        result.append(item)
    return result


def list_student_classroom_quizzes(
    connection: sqlite3.Connection, classroom_id: str, student_id: str
) -> list[dict[str, Any]]:
    quizzes = connection.execute(
        """
        SELECT id, classroom_id, title, topic, quiz_type, difficulty, question_format,
               total_questions, passing_mark, status, published_at, created_at
        FROM classroom_quizzes
        WHERE classroom_id = ? AND status = 'published'
        ORDER BY COALESCE(published_at, created_at) DESC
        """,
        (classroom_id,),
    ).fetchall()
    result = []
    for q in quizzes:
        item = dict(q)
        attempts = connection.execute(
            """
            SELECT id, attempt_number, score_count, total_questions, score_percentage,
                   passed, remediation_required, submitted_at
            FROM classroom_quiz_attempts
            WHERE quiz_id = ? AND student_id = ?
            ORDER BY submitted_at DESC
            """,
            (q["id"], student_id),
        ).fetchall()
        latest_attempt = dict(attempts[0]) if attempts else None
        if latest_attempt:
            latest_attempt["passed"] = bool(latest_attempt["passed"])
            latest_attempt["remediation_required"] = bool(
                latest_attempt["remediation_required"]
            )
        active_rem = connection.execute(
            """
            SELECT id, session_mode, status, reassessment_passed, reassessment_score
            FROM classroom_remediation_sessions
            WHERE quiz_id = ? AND student_id = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (q["id"], student_id),
        ).fetchone()
        item["attempts_count"] = len(attempts)
        item["latest_attempt"] = latest_attempt
        item["active_remediation"] = dict(active_rem) if active_rem else None
        result.append(item)
    return result


def _upsert_alert(
    connection: sqlite3.Connection,
    *,
    teacher_id: str,
    classroom_id: str,
    student_id: str,
    alert_type: str,
    concept: str,
    reason: str,
    severity: str,
) -> None:
    severity_rank = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    now = iso_now()
    existing = connection.execute(
        """
        SELECT id, severity FROM teacher_alerts
        WHERE teacher_id = ? AND classroom_id = ? AND student_id = ?
          AND alert_type = ? AND lower(concept) = lower(?)
          AND status IN ('open', 'acknowledged')
        LIMIT 1
        """,
        (teacher_id, classroom_id, student_id, alert_type, concept),
    ).fetchone()
    if existing:
        chosen_severity = (
            severity
            if severity_rank.get(severity, 1) >= severity_rank.get(existing["severity"], 1)
            else existing["severity"]
        )
        connection.execute(
            """
            UPDATE teacher_alerts
            SET reason = ?, severity = ?, updated_at = ?
            WHERE id = ?
            """,
            (reason[:1000], chosen_severity, now, existing["id"]),
        )
        return

    connection.execute(
        """
        INSERT INTO teacher_alerts(
            id, teacher_id, classroom_id, student_id, alert_type, concept,
            reason, severity, status, support_notes, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', '', ?, ?)
        """,
        (
            str(uuid.uuid4()),
            teacher_id,
            classroom_id,
            student_id,
            alert_type,
            concept[:120],
            reason[:1000],
            severity,
            now,
            now,
        ),
    )


def evaluate_and_create_alerts(
    connection: sqlite3.Connection,
    *,
    teacher_id: str,
    classroom_id: str,
    student_id: str,
    missed_concepts: list[str],
) -> None:
    attempts = connection.execute(
        """
        SELECT id, score_percentage, passed, submitted_at
        FROM classroom_quiz_attempts
        WHERE classroom_id = ? AND student_id = ?
        ORDER BY submitted_at ASC
        """,
        (classroom_id, student_id),
    ).fetchall()
    failed_attempts = [a for a in attempts if not a["passed"]]

    if len(failed_attempts) >= 2:
        _upsert_alert(
            connection,
            teacher_id=teacher_id,
            classroom_id=classroom_id,
            student_id=student_id,
            alert_type="repeated_quiz_failure",
            concept="General classroom quizzes",
            reason=f"Student failed {len(failed_attempts)} classroom quiz attempts (latest: {round(attempts[-1]['score_percentage'], 1)}%).",
            severity="high" if len(failed_attempts) >= 3 else "medium",
        )

    if len(attempts) >= 2 and not attempts[-1]["passed"]:
        initial_pct = float(attempts[0]["score_percentage"])
        latest_pct = float(attempts[-1]["score_percentage"])
        improvement = latest_pct - initial_pct
        if improvement <= 5.0:
            _upsert_alert(
                connection,
                teacher_id=teacher_id,
                classroom_id=classroom_id,
                student_id=student_id,
                alert_type="low_improvement",
                concept="Overall quiz progress",
                reason=f"Minimal improvement across {len(attempts)} attempts ({round(initial_pct, 1)}% -> {round(latest_pct, 1)}%).",
                severity="medium",
            )

    for concept in set(c.strip() for c in missed_concepts if c.strip()):
        incorrect_count = connection.execute(
            """
            SELECT COUNT(*)
            FROM classroom_quiz_attempt_answers ans
            JOIN classroom_quiz_attempts att ON att.id = ans.attempt_id
            WHERE att.classroom_id = ? AND ans.student_id = ?
              AND lower(ans.concept) = lower(?) AND ans.is_correct = 0
            """,
            (classroom_id, student_id, concept),
        ).fetchone()[0]
        if incorrect_count >= 2:
            _upsert_alert(
                connection,
                teacher_id=teacher_id,
                classroom_id=classroom_id,
                student_id=student_id,
                alert_type="persistent_concept_struggle",
                concept=concept,
                reason=f"Student answered incorrectly on '{concept}' {incorrect_count} times across quizzes.",
                severity="high" if incorrect_count >= 3 else "medium",
            )


def _load_classroom_material_context(
    connection: sqlite3.Connection, classroom_id: str, resource_ids: list[str] | None = None
) -> list[dict[str, str]]:
    if resource_ids:
        placeholders = ",".join("?" for _ in resource_ids)
        rows = connection.execute(
            f"""
            SELECT title, content FROM classroom_resources
            WHERE classroom_id = ? AND id IN ({placeholders})
            """,
            [classroom_id, *resource_ids],
        ).fetchall()
    else:
        rows = connection.execute(
            """
            SELECT title, content FROM classroom_resources
            WHERE classroom_id = ?
            ORDER BY created_at DESC LIMIT 10
            """,
            (classroom_id,),
        ).fetchall()
    return [
        {"title": r["title"], "text": (r["content"] or "")[:15_000]}
        for r in rows
        if (r["content"] or "").strip()
    ]


def _serialize_remediation_session(
    row: sqlite3.Row, include_answer_keys: bool = False
) -> dict[str, Any]:
    practice = json.loads(row["practice_questions_json"] or "[]")
    reassessment = json.loads(row["reassessment_questions_json"] or "[]")
    row_keys = set(row.keys())
    lang_name = row["language"] if "language" in row_keys and row["language"] else "English"
    lang_spec = multilingual.resolve_language(lang_name)
    learning_gap_explanation = (
        row["learning_gap_explanation"] if "learning_gap_explanation" in row_keys else ""
    )
    concept_revision = (
        json.loads(row["concept_revision_json"] or "[]")
        if "concept_revision_json" in row_keys
        else []
    )
    reassessment_instructions = (
        row["reassessment_instructions"] if "reassessment_instructions" in row_keys else ""
    )
    if not include_answer_keys:
        sanitized_practice = []
        for q in practice:
            item = dict(q)
            if not item.get("student_answer"):
                item.pop("expected_answer", None)
                item.pop("explanation", None)
            sanitized_practice.append(item)
        practice = sanitized_practice

        sanitized_reassess = []
        for q in reassessment:
            item = dict(q)
            if row["status"] != "completed":
                item.pop("expected_answer", None)
                item.pop("explanation", None)
            sanitized_reassess.append(item)
        reassessment = sanitized_reassess

    return {
        "id": row["id"],
        "classroom_id": row["classroom_id"],
        "quiz_id": row["quiz_id"],
        "quiz_attempt_id": row["quiz_attempt_id"],
        "student_id": row["student_id"],
        "session_mode": row["session_mode"],
        "language": lang_spec.name,
        "language_tag": lang_spec.tag,
        "text_direction": lang_spec.direction,
        "weak_concepts": json.loads(row["weak_concepts_json"] or "[]"),
        "explanation_text": row["explanation_text"],
        "learning_gap_explanation": learning_gap_explanation,
        "concept_revision": concept_revision,
        "reassessment_instructions": reassessment_instructions,
        "material_examples": json.loads(row["material_examples_json"] or "[]"),
        "practice_questions": practice,
        "reassessment_questions": reassessment,
        "reassessment_score": row["reassessment_score"],
        "reassessment_passed": (
            bool(row["reassessment_passed"])
            if row["reassessment_passed"] is not None
            else None
        ),
        "status": row["status"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "completed_at": row["completed_at"],
    }


def _create_learning_support_session(
    connection: sqlite3.Connection,
    *,
    classroom_id: str,
    quiz: sqlite3.Row,
    attempt_id: str,
    student_id: str,
    session_mode: str,
    target_concepts: list[str],
    language: str | None,
    ai_caller: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    resource_ids = json.loads(quiz["resource_ids_json"] or "[]")
    materials_ctx = _load_classroom_material_context(
        connection, classroom_id, resource_ids or None
    )
    concepts = list(dict.fromkeys(c.strip() for c in target_concepts if c.strip()))
    if not concepts:
        concepts = [quiz["topic"]]
    lang_spec = multilingual.resolve_effective_language(connection, student_id, language)

    ai_res = multilingual.generate_remediation_content(
        quiz_title=quiz["title"],
        quiz_topic=quiz["topic"],
        target_concepts=concepts,
        session_mode=session_mode,
        materials_ctx=materials_ctx,
        target_language=lang_spec,
        ai_caller=ai_caller,
    )

    explanation_text = str(ai_res.get("explanation_text", "")).strip()
    if not explanation_text:
        raise HTTPException(
            status_code=502,
            detail="AI returned an incomplete remediation explanation.",
        )
    learning_gap_explanation = str(ai_res.get("learning_gap_explanation") or "").strip()[:4000]
    raw_revision = ai_res.get("concept_revision")
    concept_revision = (
        [str(item).strip()[:800] for item in raw_revision if str(item).strip()][:6]
        if isinstance(raw_revision, list)
        else []
    )
    reassessment_instructions = str(ai_res.get("reassessment_instructions") or "").strip()[:2000]
    raw_examples = ai_res.get("material_examples")
    examples = (
        [str(e).strip()[:1500] for e in raw_examples if str(e).strip()][:5]
        if isinstance(raw_examples, list)
        else []
    )
    raw_practice = ai_res.get("practice_questions")
    practice_questions: list[dict[str, Any]] = []
    if isinstance(raw_practice, list):
        for item in raw_practice[:4]:
            if not isinstance(item, dict):
                continue
            q_text = str(item.get("question") or item.get("question_text") or "").strip()[:3000]
            q_type = str(item.get("question_type") or "short_answer").strip().lower()
            if q_type not in {"mcq", "short_answer", "descriptive", "problem_solving"}:
                q_type = "short_answer"
            opts = (
                [str(o).strip()[:500] for o in item.get("options", []) if str(o).strip()][:4]
                if isinstance(item.get("options"), list)
                else []
            )
            if q_type == "mcq" and len(opts) != 4:
                q_type = "short_answer"
                opts = []
            expected = str(item.get("expected_answer") or item.get("correct_answer") or "").strip()[:4000]
            if not q_text or not expected:
                continue
            practice_questions.append(
                {
                    "id": str(uuid.uuid4()),
                    "concept": str(item.get("concept") or concepts[0]).strip()[:120],
                    "question": q_text,
                    "question_type": q_type,
                    "options": opts,
                    "hint": str(item.get("hint") or "").strip()[:1000],
                    "expected_answer": expected,
                    "explanation": str(item.get("explanation") or "").strip()[:4000],
                    "student_answer": None,
                    "student_reasoning": None,
                    "is_correct": None,
                    "score": None,
                    "feedback": None,
                    "simple_explanation": None,
                }
            )

    if not practice_questions:
        raise HTTPException(
            status_code=502,
            detail="AI did not generate valid practice questions for remediation.",
        )

    session_id = str(uuid.uuid4())
    now = iso_now()
    connection.execute(
        """
        INSERT INTO classroom_remediation_sessions(
            id, classroom_id, quiz_id, quiz_attempt_id, student_id, session_mode,
            language, weak_concepts_json, explanation_text, learning_gap_explanation,
            concept_revision_json, reassessment_instructions, material_examples_json,
            practice_questions_json, reassessment_questions_json, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', 'active', ?, ?)
        """,
        (
            session_id,
            classroom_id,
            quiz["id"],
            attempt_id,
            student_id,
            session_mode,
            lang_spec.name,
            json.dumps(concepts, ensure_ascii=False),
            explanation_text[:8000],
            learning_gap_explanation,
            json.dumps(concept_revision, ensure_ascii=False),
            reassessment_instructions,
            json.dumps(examples, ensure_ascii=False),
            json.dumps(practice_questions, ensure_ascii=False),
            now,
            now,
        ),
    )
    row = connection.execute(
        "SELECT * FROM classroom_remediation_sessions WHERE id = ?", (session_id,)
    ).fetchone()
    return _serialize_remediation_session(row, include_answer_keys=False)


def submit_quiz_attempt(
    connection: sqlite3.Connection,
    *,
    quiz_id: str,
    student: dict[str, Any],
    answers: list[dict[str, Any]],
    language: str | None,
    ai_caller: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    require_student(student)
    quiz = connection.execute(
        """
        SELECT q.*, c.teacher_id, c.name AS classroom_name
        FROM classroom_quizzes q
        JOIN classrooms c ON c.id = q.classroom_id
        JOIN classroom_memberships m ON m.classroom_id = c.id
        WHERE q.id = ? AND m.student_id = ? AND c.archived = 0
        """,
        (quiz_id, student["id"]),
    ).fetchone()
    if quiz is None:
        raise HTTPException(status_code=404, detail="Quiz not found or not authorized.")
    if quiz["status"] != "published":
        raise HTTPException(
            status_code=403, detail="This quiz is not currently accepting submissions."
        )

    q_rows = connection.execute(
        """
        SELECT * FROM classroom_quiz_questions
        WHERE quiz_id = ?
        ORDER BY question_order ASC
        """,
        (quiz_id,),
    ).fetchall()
    if not q_rows:
        raise HTTPException(status_code=422, detail="Quiz has no questions.")

    answer_by_qid: dict[str, dict[str, Any]] = {}
    for ans in answers:
        qid = str(ans.get("question_id", "")).strip()
        if not qid or qid in answer_by_qid:
            continue
        answer_by_qid[qid] = ans

    if len(answer_by_qid) != len(q_rows) or any(q["id"] not in answer_by_qid for q in q_rows):
        raise HTTPException(
            status_code=422, detail="Provide an answer for every question in the quiz."
        )

    lang_spec = multilingual.resolve_effective_language(connection, student["id"], language)
    resource_ids = json.loads(quiz["resource_ids_json"] or "[]")
    materials_ctx = _load_classroom_material_context(
        connection, quiz["classroom_id"], resource_ids or None
    )

    eval_items = []
    canonical_answers: dict[str, str] = {}
    for q in q_rows:
        sub = answer_by_qid[q["id"]]
        raw_ans_text = str(sub.get("answer", "")).strip()
        if not raw_ans_text:
            raise HTTPException(
                status_code=422, detail="Answers cannot be blank."
            )
        orig_options = json.loads(q["options_json"] or "[]")
        ans_text = (
            multilingual.resolve_localized_mcq_answer(
                connection,
                question_id=q["id"],
                original_options=orig_options,
                submitted_answer=raw_ans_text,
                language_name=lang_spec.name,
            )
            if q["question_type"] == "mcq"
            else raw_ans_text
        )
        canonical_answers[q["id"]] = ans_text
        eval_items.append(
            {
                "question_id": q["id"],
                "question_text": q["question_text"],
                "question_type": q["question_type"],
                "options": orig_options,
                "expected_answer": q["correct_answer"],
                "reference_explanation": q["explanation"],
                "concept": q["concept"] or quiz["topic"],
                "student_answer": ans_text,
                "student_answer_display": raw_ans_text,
                "student_reasoning": str(sub.get("reasoning", "")).strip(),
                "confidence": sub.get("confidence"),
            }
        )

    eval_by_qid, used_fallback = multilingual.evaluate_classroom_quiz_answers(
        quiz_meta={"title": quiz["title"], "topic": quiz["topic"], "difficulty": quiz["difficulty"]},
        materials_ctx=materials_ctx,
        eval_items=eval_items,
        target_language=lang_spec,
        ai_caller=ai_caller,
    )
    if not eval_by_qid:
        raise HTTPException(status_code=502, detail="AI returned an invalid quiz evaluation.")

    attempt_number = (
        connection.execute(
            "SELECT COUNT(*) FROM classroom_quiz_attempts WHERE quiz_id = ? AND student_id = ?",
            (quiz_id, student["id"]),
        ).fetchone()[0]
        + 1
    )
    attempt_id = str(uuid.uuid4())
    now = iso_now()

    evaluated_answers: list[dict[str, Any]] = []
    total_score = 0.0
    missed_concepts: list[str] = []

    for q in q_rows:
        qid = q["id"]
        sub = answer_by_qid[qid]
        ans_text = canonical_answers[qid]
        reasoning_text = str(sub.get("reasoning", "")).strip()
        confidence = sub.get("confidence")
        ev = eval_by_qid.get(qid)
        if ev is None:
            raise HTTPException(
                status_code=502,
                detail="AI evaluation did not cover every quiz question. Please retry.",
            )

        raw_score = ev.get("score")
        if isinstance(raw_score, bool) or not isinstance(raw_score, (int, float)):
            raw_score = 1.0 if ev.get("is_correct") else 0.0
        score = max(0.0, min(1.0, float(raw_score)))
        is_correct = bool(ev.get("is_correct"))

        if q["question_type"] == "mcq":
            exact_match = ans_text.casefold() == q["correct_answer"].strip().casefold()
            is_correct = exact_match
            score = 1.0 if exact_match else 0.0

        r_quality = str(ev.get("reasoning_quality", "partial")).strip().lower()
        if q["question_type"] == "mcq" and not reasoning_text:
            r_quality = "missing"
        elif r_quality not in {"missing", "incorrect", "weak", "partial", "strong"}:
            r_quality = "partial" if is_correct else "weak"

        feedback = str(ev.get("feedback", "")).strip() or (
            "Correct answer." if is_correct else "Review this concept and explanation."
        )
        simple_expl = str(ev.get("simple_explanation", "")).strip() or q["explanation"]
        reasoning_eval = str(ev.get("reasoning_evaluation", "")).strip()[:1000]
        example_text = str(ev.get("example", "")).strip()[:1500]
        misconceptions = [
            str(m).strip()[:400]
            for m in (ev.get("misconceptions") or [])
            if str(m).strip()
        ][:5]
        concept = q["concept"] or quiz["topic"]

        total_score += score
        if not is_correct or score < 0.7 or r_quality in {"incorrect", "weak"}:
            missed_concepts.append(concept)

        evaluated_answers.append(
            {
                "id": str(uuid.uuid4()),
                "question_id": qid,
                "question_text": q["question_text"],
                "question_type": q["question_type"],
                "concept": concept,
                "student_answer": ans_text,
                "student_reasoning": reasoning_text,
                "confidence_level": confidence,
                "correct_answer": q["correct_answer"],
                "explanation": q["explanation"],
                "is_correct": is_correct,
                "score": round(score, 3),
                "reasoning_quality": r_quality,
                "reasoning_evaluation": reasoning_eval,
                "feedback": feedback[:4000],
                "simple_explanation": simple_expl[:4000],
                "example": example_text,
                "misconceptions": misconceptions,
            }
        )

    score_count = round(total_score, 2)
    total_q = len(q_rows)
    score_pct = round((score_count / total_q) * 100, 1)
    passed = score_count >= quiz["passing_mark"]
    remediation_required = not passed

    connection.execute(
        """
        INSERT INTO classroom_quiz_attempts(
            id, quiz_id, classroom_id, student_id, attempt_number,
            score_count, total_questions, score_percentage, passed,
            remediation_required, language, submitted_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            attempt_id,
            quiz_id,
            quiz["classroom_id"],
            student["id"],
            attempt_number,
            score_count,
            total_q,
            score_pct,
            int(passed),
            int(remediation_required),
            lang_spec.name,
            now,
        ),
    )
    for item in evaluated_answers:
        connection.execute(
            """
            INSERT INTO classroom_quiz_attempt_answers(
                id, attempt_id, question_id, student_id, concept,
                student_answer, student_reasoning, confidence_level,
                is_correct, score, reasoning_quality, feedback,
                simple_explanation, misconceptions_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item["id"],
                attempt_id,
                item["question_id"],
                student["id"],
                item["concept"],
                item["student_answer"],
                item["student_reasoning"],
                item["confidence_level"],
                int(item["is_correct"]),
                item["score"],
                item["reasoning_quality"],
                item["feedback"],
                item["simple_explanation"],
                json.dumps(item["misconceptions"], ensure_ascii=False),
                now,
            ),
        )

    remediation_session = None
    if remediation_required:
        remediation_session = _create_learning_support_session(
            connection,
            classroom_id=quiz["classroom_id"],
            quiz=quiz,
            attempt_id=attempt_id,
            student_id=student["id"],
            session_mode="remediation",
            target_concepts=missed_concepts or [quiz["topic"]],
            language=lang_spec.name,
            ai_caller=ai_caller,
        )

    evaluate_and_create_alerts(
        connection,
        teacher_id=quiz["teacher_id"],
        classroom_id=quiz["classroom_id"],
        student_id=student["id"],
        missed_concepts=missed_concepts,
    )

    return {
        "attempt_id": attempt_id,
        "quiz_id": quiz_id,
        "attempt_number": attempt_number,
        "score_count": score_count,
        "total_questions": total_q,
        "passing_mark": quiz["passing_mark"],
        "score_percentage": score_pct,
        "passed": passed,
        "remediation_required": remediation_required,
        "can_improve_more": passed,
        "language": lang_spec.name,
        "language_tag": lang_spec.tag,
        "text_direction": lang_spec.direction,
        "ai_fallback": used_fallback,
        "answers": evaluated_answers,
        "remediation_session": remediation_session,
        "submitted_at": now,
    }


def start_voluntary_improvement(
    connection: sqlite3.Connection,
    *,
    quiz_id: str,
    attempt_id: str,
    student_id: str,
    language: str | None,
    ai_caller: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    attempt = connection.execute(
        """
        SELECT * FROM classroom_quiz_attempts
        WHERE id = ? AND quiz_id = ? AND student_id = ?
        """,
        (attempt_id, quiz_id, student_id),
    ).fetchone()
    if attempt is None:
        raise HTTPException(status_code=404, detail="Quiz attempt not found.")

    lang_spec = multilingual.resolve_effective_language(connection, student_id, language)
    existing = connection.execute(
        """
        SELECT * FROM classroom_remediation_sessions
        WHERE quiz_attempt_id = ? AND student_id = ? AND session_mode = 'voluntary_improvement'
        ORDER BY created_at DESC LIMIT 1
        """,
        (attempt_id, student_id),
    ).fetchone()
    if existing and existing["status"] != "completed":
        existing_lang = existing["language"] if "language" in existing.keys() else "English"
        if existing_lang == lang_spec.name:
            return _serialize_remediation_session(existing, include_answer_keys=False)

    quiz = connection.execute(
        "SELECT * FROM classroom_quizzes WHERE id = ?", (quiz_id,)
    ).fetchone()
    ans_rows = connection.execute(
        """
        SELECT concept, is_correct, reasoning_quality
        FROM classroom_quiz_attempt_answers
        WHERE attempt_id = ?
        """,
        (attempt_id,),
    ).fetchall()
    target_concepts = [
        r["concept"]
        for r in ans_rows
        if not r["is_correct"] or r["reasoning_quality"] in {"missing", "weak", "partial"}
    ] or [r["concept"] for r in ans_rows]

    return _create_learning_support_session(
        connection,
        classroom_id=quiz["classroom_id"],
        quiz=quiz,
        attempt_id=attempt_id,
        student_id=student_id,
        session_mode="voluntary_improvement",
        target_concepts=target_concepts,
        language=lang_spec.name,
        ai_caller=ai_caller,
    )


def submit_remediation_practice(
    connection: sqlite3.Connection,
    *,
    session_id: str,
    student_id: str,
    question_id: str,
    answer: str,
    reasoning: str,
    language: str | None,
    ai_caller: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    row = connection.execute(
        "SELECT * FROM classroom_remediation_sessions WHERE id = ? AND student_id = ?",
        (session_id, student_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Remediation session not found.")

    practice_questions = json.loads(row["practice_questions_json"] or "[]")
    target = next((q for q in practice_questions if q["id"] == question_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Practice question not found.")

    lang_spec = multilingual.resolve_effective_language(connection, student_id, language)
    materials_ctx = _load_classroom_material_context(connection, row["classroom_id"])
    ai_eval = multilingual.evaluate_remediation_practice(
        concept=target["concept"],
        question=target["question"],
        question_type=target["question_type"],
        expected_answer=target["expected_answer"],
        student_answer=answer.strip(),
        student_reasoning=reasoning.strip(),
        materials_ctx=materials_ctx,
        target_language=lang_spec,
        ai_caller=ai_caller,
    )

    raw_score = ai_eval.get("score")
    score = (
        max(0.0, min(1.0, float(raw_score)))
        if isinstance(raw_score, (int, float)) and not isinstance(raw_score, bool)
        else (1.0 if ai_eval.get("is_correct") else 0.0)
    )
    is_correct = bool(ai_eval.get("is_correct"))
    if target["question_type"] == "mcq":
        exact = answer.strip().casefold() == target["expected_answer"].strip().casefold()
        is_correct = exact
        score = 1.0 if exact else 0.0

    target["student_answer"] = answer.strip()
    target["student_reasoning"] = reasoning.strip()
    target["is_correct"] = is_correct
    target["score"] = round(score, 3)
    target["feedback"] = str(ai_eval.get("feedback", "")).strip() or "Evaluated."
    target["simple_explanation"] = (
        str(ai_eval.get("simple_explanation", "")).strip() or target.get("explanation", "")
    )

    all_answered = all(q.get("student_answer") for q in practice_questions)
    new_status = "practice_completed" if all_answered and row["status"] == "active" else row["status"]
    now = iso_now()
    connection.execute(
        """
        UPDATE classroom_remediation_sessions
        SET practice_questions_json = ?, status = ?, updated_at = ?
        WHERE id = ?
        """,
        (json.dumps(practice_questions, ensure_ascii=False), new_status, now, session_id),
    )
    updated = connection.execute(
        "SELECT * FROM classroom_remediation_sessions WHERE id = ?", (session_id,)
    ).fetchone()
    return _serialize_remediation_session(updated, include_answer_keys=False)


def start_reassessment(
    connection: sqlite3.Connection,
    *,
    session_id: str,
    student_id: str,
    language: str | None,
    ai_caller: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    row = connection.execute(
        "SELECT * FROM classroom_remediation_sessions WHERE id = ? AND student_id = ?",
        (session_id, student_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Remediation session not found.")

    lang_spec = multilingual.resolve_effective_language(connection, student_id, language)
    existing_reassess = json.loads(row["reassessment_questions_json"] or "[]")
    if existing_reassess and row["status"] == "reassessment_ready":
        return _serialize_remediation_session(row, include_answer_keys=False)

    weak_concepts = json.loads(row["weak_concepts_json"] or "[]")
    materials_ctx = _load_classroom_material_context(connection, row["classroom_id"])
    ai_res = multilingual.generate_reassessment_questions(
        weak_concepts=weak_concepts,
        materials_ctx=materials_ctx,
        target_language=lang_spec,
        ai_caller=ai_caller,
    )
    raw_qs = ai_res.get("questions")
    reassess_instructions = str(ai_res.get("reassessment_instructions") or "").strip()[:2000]
    reassess_qs: list[dict[str, Any]] = []
    if isinstance(raw_qs, list):
        for item in raw_qs[:3]:
            if not isinstance(item, dict):
                continue
            q_text = str(item.get("question") or item.get("question_text") or "").strip()[:3000]
            q_type = str(item.get("question_type") or "short_answer").strip().lower()
            if q_type not in {"mcq", "short_answer", "descriptive", "problem_solving"}:
                q_type = "short_answer"
            opts = (
                [str(o).strip()[:500] for o in item.get("options", []) if str(o).strip()][:4]
                if isinstance(item.get("options"), list)
                else []
            )
            if q_type == "mcq" and len(opts) != 4:
                q_type = "short_answer"
                opts = []
            expected = str(item.get("expected_answer") or item.get("correct_answer") or "").strip()[:4000]
            if not q_text or not expected:
                continue
            reassess_qs.append(
                {
                    "id": str(uuid.uuid4()),
                    "concept": str(item.get("concept") or (weak_concepts[0] if weak_concepts else "Core concept")).strip()[:120],
                    "question": q_text,
                    "question_type": q_type,
                    "options": opts,
                    "expected_answer": expected,
                    "explanation": str(item.get("explanation") or "").strip()[:4000],
                }
            )
    if not reassess_qs:
        raise HTTPException(
            status_code=502, detail="AI did not generate valid reassessment questions."
        )

    now = iso_now()
    connection.execute(
        """
        UPDATE classroom_remediation_sessions
        SET reassessment_questions_json = ?,
            reassessment_instructions = CASE WHEN ? != '' THEN ? ELSE reassessment_instructions END,
            status = 'reassessment_ready',
            updated_at = ?
        WHERE id = ?
        """,
        (
            json.dumps(reassess_qs, ensure_ascii=False),
            reassess_instructions,
            reassess_instructions,
            now,
            session_id,
        ),
    )
    updated = connection.execute(
        "SELECT * FROM classroom_remediation_sessions WHERE id = ?", (session_id,)
    ).fetchone()
    return _serialize_remediation_session(updated, include_answer_keys=False)


def submit_reassessment(
    connection: sqlite3.Connection,
    *,
    session_id: str,
    student_id: str,
    answers: list[dict[str, Any]],
    language: str | None,
    ai_caller: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    row = connection.execute(
        "SELECT * FROM classroom_remediation_sessions WHERE id = ? AND student_id = ?",
        (session_id, student_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Remediation session not found.")

    reassess_qs = json.loads(row["reassessment_questions_json"] or "[]")
    if not reassess_qs:
        raise HTTPException(status_code=422, detail="Start reassessment before submitting.")

    ans_map = {str(a.get("question_id")): a for a in answers if a.get("question_id")}
    if any(q["id"] not in ans_map for q in reassess_qs):
        raise HTTPException(status_code=422, detail="Answer every reassessment question.")

    lang_spec = multilingual.resolve_effective_language(connection, student_id, language)
    materials_ctx = _load_classroom_material_context(connection, row["classroom_id"])
    items = [
        {
            "question_id": q["id"],
            "concept": q["concept"],
            "question": q["question"],
            "question_type": q["question_type"],
            "expected_answer": q["expected_answer"],
            "student_answer": str(ans_map[q["id"]].get("answer", "")).strip(),
            "student_reasoning": str(ans_map[q["id"]].get("reasoning", "")).strip(),
        }
        for q in reassess_qs
    ]
    ai_eval = multilingual.evaluate_reassessment_answers(
        items=items,
        materials_ctx=materials_ctx,
        target_language=lang_spec,
        ai_caller=ai_caller,
    )
    raw_evals = ai_eval.get("evaluations")
    if not isinstance(raw_evals, list):
        raise HTTPException(status_code=502, detail="AI returned an invalid reassessment evaluation.")
    eval_map = {
        str(e.get("question_id")): e for e in raw_evals if isinstance(e, dict)
    }

    total_score = 0.0
    failed_concepts: list[str] = []
    for q in reassess_qs:
        ev = eval_map.get(q["id"])
        if ev is None:
            raise HTTPException(status_code=502, detail="Incomplete reassessment evaluation.")
        sub = ans_map[q["id"]]
        ans_text = str(sub.get("answer", "")).strip()
        raw_score = ev.get("score")
        score = (
            max(0.0, min(1.0, float(raw_score)))
            if isinstance(raw_score, (int, float)) and not isinstance(raw_score, bool)
            else (1.0 if ev.get("is_correct") else 0.0)
        )
        is_correct = bool(ev.get("is_correct"))
        if q["question_type"] == "mcq":
            exact = ans_text.casefold() == q["expected_answer"].strip().casefold()
            is_correct = exact
            score = 1.0 if exact else 0.0
        q["student_answer"] = ans_text
        q["student_reasoning"] = str(sub.get("reasoning", "")).strip()
        q["is_correct"] = is_correct
        q["score"] = round(score, 3)
        q["feedback"] = str(ev.get("feedback", "")).strip()
        q["simple_explanation"] = str(ev.get("simple_explanation", "")).strip() or q.get("explanation", "")
        total_score += score
        if not is_correct or score < 0.7:
            failed_concepts.append(q["concept"])

    quiz = connection.execute(
        "SELECT teacher_id, passing_mark, total_questions FROM classroom_quizzes WHERE id = ?",
        (row["quiz_id"],),
    ).fetchone()
    passing_ratio = (
        quiz["passing_mark"] / quiz["total_questions"]
        if quiz and quiz["total_questions"] > 0
        else 0.7
    )
    reassessment_score_pct = round((total_score / len(reassess_qs)) * 100, 1)
    reassessment_passed = (total_score / len(reassess_qs)) >= passing_ratio

    now = iso_now()
    connection.execute(
        """
        UPDATE classroom_remediation_sessions
        SET reassessment_questions_json = ?,
            reassessment_score = ?,
            reassessment_passed = ?,
            status = 'completed',
            updated_at = ?,
            completed_at = ?
        WHERE id = ?
        """,
        (
            json.dumps(reassess_qs, ensure_ascii=False),
            reassessment_score_pct,
            int(reassessment_passed),
            now,
            now,
            session_id,
        ),
    )

    if not reassessment_passed and row["session_mode"] == "remediation" and quiz:
        concept_label = ", ".join(dict.fromkeys(failed_concepts)) or "Remediation concepts"
        _upsert_alert(
            connection,
            teacher_id=quiz["teacher_id"],
            classroom_id=row["classroom_id"],
            student_id=student_id,
            alert_type="reassessment_failure",
            concept=concept_label[:120],
            reason=f"Student failed reassessment ({reassessment_score_pct}%) after completing remediation.",
            severity="high",
        )

    updated = connection.execute(
        "SELECT * FROM classroom_remediation_sessions WHERE id = ?", (session_id,)
    ).fetchone()
    return _serialize_remediation_session(updated, include_answer_keys=True)


def get_teacher_student_performance(
    connection: sqlite3.Connection,
    teacher_id: str,
    classroom_id: str | None = None,
) -> list[dict[str, Any]]:
    params: list[Any] = [teacher_id]
    cls_filter = ""
    if classroom_id:
        require_owned_classroom(connection, classroom_id, teacher_id)
        cls_filter = "AND c.id = ?"
        params.append(classroom_id)

    memberships = connection.execute(
        f"""
        SELECT m.classroom_id, m.student_id, m.joined_at,
               u.name AS student_name, u.email AS student_email,
               c.name AS classroom_name
        FROM classroom_memberships m
        JOIN classrooms c ON c.id = m.classroom_id
        JOIN users u ON u.id = m.student_id
        WHERE c.teacher_id = ? AND c.archived = 0 {cls_filter}
        ORDER BY u.name ASC, m.joined_at DESC
        """,
        params,
    ).fetchall()

    results = []
    for row in memberships:
        cid = row["classroom_id"]
        sid = row["student_id"]
        attempts = connection.execute(
            """
            SELECT a.*, q.title AS quiz_title, q.passing_mark
            FROM classroom_quiz_attempts a
            JOIN classroom_quizzes q ON q.id = a.quiz_id
            WHERE a.classroom_id = ? AND a.student_id = ?
            ORDER BY a.submitted_at ASC
            """,
            (cid, sid),
        ).fetchall()

        quizzes_attempted = len({a["quiz_id"] for a in attempts})
        quizzes_passed = len({a["quiz_id"] for a in attempts if a["passed"]})
        initial_attempt = attempts[0] if attempts else None
        latest_attempt = attempts[-1] if attempts else None

        initial_score = round(float(initial_attempt["score_percentage"]), 1) if initial_attempt else None
        latest_score = round(float(latest_attempt["score_percentage"]), 1) if latest_attempt else None
        average_score = (
            round(sum(float(a["score_percentage"]) for a in attempts) / len(attempts), 1)
            if attempts
            else None
        )
        improvement = (
            round(latest_score - initial_score, 1)
            if len(attempts) >= 2 and initial_score is not None and latest_score is not None
            else None
        )

        rem_rows = connection.execute(
            """
            SELECT session_mode, status, reassessment_score, reassessment_passed, weak_concepts_json
            FROM classroom_remediation_sessions
            WHERE classroom_id = ? AND student_id = ?
            """,
            (cid, sid),
        ).fetchall()
        remediation_sessions = sum(1 for r in rem_rows if r["session_mode"] == "remediation")
        voluntary_sessions = sum(1 for r in rem_rows if r["session_mode"] == "voluntary_improvement")

        concept_rows = connection.execute(
            """
            SELECT ans.concept,
                   AVG(ans.score) AS avg_score,
                   COUNT(*) AS obs_count
            FROM classroom_quiz_attempt_answers ans
            JOIN classroom_quiz_attempts att ON att.id = ans.attempt_id
            WHERE att.classroom_id = ? AND ans.student_id = ? AND ans.concept != ''
            GROUP BY lower(ans.concept)
            """,
            (cid, sid),
        ).fetchall()
        understood = []
        needs_improvement = []
        for c_row in concept_rows:
            if float(c_row["avg_score"]) >= 0.75:
                understood.append(c_row["concept"])
            else:
                needs_improvement.append(c_row["concept"])

        # Reassessed concepts that passed can move from needs_improvement to understood if no failed quiz answers remain
        for r in rem_rows:
            if r["reassessment_passed"]:
                for wc in json.loads(r["weak_concepts_json"] or "[]"):
                    if wc not in understood and wc not in needs_improvement:
                        understood.append(wc)

        results.append(
            {
                "student_id": sid,
                "student_name": row["student_name"],
                "email": row["student_email"],
                "classroom_id": cid,
                "classroom_name": row["classroom_name"],
                "joined_at": row["joined_at"],
                "quizzes_attempted": quizzes_attempted,
                "total_attempts": len(attempts),
                "quizzes_passed": quizzes_passed,
                "initial_score": initial_score,
                "initial_score_label": (
                    f"{initial_attempt['score_count']}/{initial_attempt['total_questions']} ({initial_score}%)"
                    if initial_attempt
                    else None
                ),
                "latest_score": latest_score,
                "latest_score_label": (
                    f"{latest_attempt['score_count']}/{latest_attempt['total_questions']} ({latest_score}%)"
                    if latest_attempt
                    else None
                ),
                "improvement": improvement,
                "average_score": average_score,
                "remediation_sessions": remediation_sessions,
                "voluntary_improvement_sessions": voluntary_sessions,
                "concepts_understood": understood,
                "concepts_requiring_improvement": needs_improvement,
            }
        )
    return results


def get_individual_student_detail(
    connection: sqlite3.Connection,
    teacher_id: str,
    student_id: str,
    classroom_id: str | None = None,
) -> dict[str, Any]:
    performance_rows = get_teacher_student_performance(
        connection, teacher_id, classroom_id=classroom_id
    )
    matching = [r for r in performance_rows if r["student_id"] == student_id]
    if not matching:
        raise HTTPException(
            status_code=404, detail="Student not found in your classrooms."
        )

    cids = [r["classroom_id"] for r in matching]
    placeholders = ",".join("?" for _ in cids)

    attempt_rows = connection.execute(
        f"""
        SELECT a.*, q.title AS quiz_title, q.topic, q.difficulty, q.passing_mark, c.name AS classroom_name
        FROM classroom_quiz_attempts a
        JOIN classroom_quizzes q ON q.id = a.quiz_id
        JOIN classrooms c ON c.id = a.classroom_id
        WHERE a.student_id = ? AND a.classroom_id IN ({placeholders})
        ORDER BY a.submitted_at DESC
        """,
        [student_id, *cids],
    ).fetchall()

    attempts = []
    for a in attempt_rows:
        item = dict(a)
        item["passed"] = bool(item["passed"])
        item["remediation_required"] = bool(item["remediation_required"])
        ans_rows = connection.execute(
            """
            SELECT ans.*, qq.question_text, qq.question_type, qq.correct_answer
            FROM classroom_quiz_attempt_answers ans
            JOIN classroom_quiz_questions qq ON qq.id = ans.question_id
            WHERE ans.attempt_id = ?
            ORDER BY qq.question_order ASC
            """,
            (a["id"],),
        ).fetchall()
        answers_list = []
        for ans in ans_rows:
            d = dict(ans)
            d["is_correct"] = bool(d["is_correct"])
            d["misconceptions"] = json.loads(d.pop("misconceptions_json", "[]"))
            answers_list.append(d)
        item["answers"] = answers_list
        attempts.append(item)

    remediations = [
        {
            **_serialize_remediation_session(r, include_answer_keys=True),
            "quiz_title": r["quiz_title"],
            "classroom_name": r["classroom_name"],
        }
        for r in connection.execute(
            f"""
            SELECT r.*, q.title AS quiz_title, c.name AS classroom_name
            FROM classroom_remediation_sessions r
            JOIN classroom_quizzes q ON q.id = r.quiz_id
            JOIN classrooms c ON c.id = r.classroom_id
            WHERE r.student_id = ? AND r.classroom_id IN ({placeholders})
            ORDER BY r.created_at DESC
            """,
            [student_id, *cids],
        ).fetchall()
    ]

    alerts = [
        dict(r)
        for r in connection.execute(
            f"""
            SELECT a.*, c.name AS classroom_name
            FROM teacher_alerts a
            JOIN classrooms c ON c.id = a.classroom_id
            WHERE a.teacher_id = ? AND a.student_id = ? AND a.classroom_id IN ({placeholders})
            ORDER BY a.created_at DESC
            """,
            [teacher_id, student_id, *cids],
        ).fetchall()
    ]

    return {
        "student": {
            "id": matching[0]["student_id"],
            "name": matching[0]["student_name"],
            "email": matching[0]["email"],
        },
        "classroom_summaries": matching,
        "attempts": attempts,
        "remediation_sessions": remediations,
        "alerts": alerts,
    }


def get_teacher_learning_analytics(
    connection: sqlite3.Connection,
    teacher_id: str,
    classroom_id: str | None = None,
) -> dict[str, Any]:
    params: list[Any] = [teacher_id]
    cls_filter = ""
    if classroom_id:
        require_owned_classroom(connection, classroom_id, teacher_id)
        cls_filter = "AND c.id = ?"
        params.append(classroom_id)

    classroom_rows = connection.execute(
        f"SELECT id, name FROM classrooms c WHERE c.teacher_id = ? AND c.archived = 0 {cls_filter}",
        params,
    ).fetchall()
    cids = [r["id"] for r in classroom_rows]
    if not cids:
        return {
            "class_average": None,
            "total_attempts": 0,
            "pass_rate": None,
            "strong_concepts": [],
            "weak_concepts": [],
            "frequently_misunderstood_concepts": [],
            "quiz_performance": [],
            "improvement_trends": {
                "initial_average": None,
                "latest_average": None,
                "reassessment_average": None,
                "voluntary_improvement_count": 0,
                "quiz_timeline": [],
            },
        }

    placeholders = ",".join("?" for _ in cids)
    overall = connection.execute(
        f"""
        SELECT COUNT(*) AS total_attempts,
               AVG(score_percentage) AS avg_score,
               SUM(passed) AS passed_count
        FROM classroom_quiz_attempts
        WHERE classroom_id IN ({placeholders})
        """,
        cids,
    ).fetchone()
    total_attempts = overall["total_attempts"] or 0
    class_avg = (
        round(float(overall["avg_score"]), 1)
        if overall["avg_score"] is not None
        else None
    )
    pass_rate = (
        round((float(overall["passed_count"] or 0) / total_attempts) * 100, 1)
        if total_attempts > 0
        else None
    )

    concept_rows = connection.execute(
        f"""
        SELECT ans.concept,
               ans.student_id,
               u.name AS student_name,
               ans.is_correct,
               ans.score,
               ans.misconceptions_json
        FROM classroom_quiz_attempt_answers ans
        JOIN classroom_quiz_attempts att ON att.id = ans.attempt_id
        JOIN users u ON u.id = ans.student_id
        WHERE att.classroom_id IN ({placeholders}) AND ans.concept != ''
        """,
        cids,
    ).fetchall()

    concept_map: dict[str, dict[str, Any]] = {}
    for row in concept_rows:
        key = row["concept"].strip().lower()
        entry = concept_map.setdefault(
            key,
            {
                "concept": row["concept"].strip(),
                "scores": [],
                "incorrect_count": 0,
                "students": set(),
                "struggling_students": {},
                "misconceptions": [],
            },
        )
        entry["scores"].append(float(row["score"]))
        entry["students"].add(row["student_id"])
        if not row["is_correct"] or float(row["score"]) < 0.7:
            entry["incorrect_count"] += 1
            s_info = entry["struggling_students"].setdefault(
                row["student_id"],
                {"student_id": row["student_id"], "student_name": row["student_name"], "misses": 0},
            )
            s_info["misses"] += 1
        for m in json.loads(row["misconceptions_json"] or "[]"):
            if m and m not in entry["misconceptions"]:
                entry["misconceptions"].append(m)

    strong_concepts = []
    weak_concepts = []
    frequently_misunderstood = []
    for entry in concept_map.values():
        avg_pct = round((sum(entry["scores"]) / len(entry["scores"])) * 100, 1)
        struggling_list = sorted(
            entry["struggling_students"].values(),
            key=lambda x: x["misses"],
            reverse=True,
        )
        summary = {
            "concept": entry["concept"],
            "accuracy": avg_pct,
            "attempts": len(entry["scores"]),
            "students_count": len(entry["students"]),
            "incorrect_count": entry["incorrect_count"],
            "struggling_students": struggling_list,
            "misconceptions": entry["misconceptions"][:4],
        }
        if avg_pct >= 75.0:
            strong_concepts.append(summary)
        else:
            weak_concepts.append(summary)
        if entry["incorrect_count"] > 0 or entry["misconceptions"]:
            frequently_misunderstood.append(summary)

    strong_concepts.sort(key=lambda x: x["accuracy"], reverse=True)
    weak_concepts.sort(key=lambda x: x["accuracy"])
    frequently_misunderstood.sort(
        key=lambda x: (x["incorrect_count"], len(x["misconceptions"])), reverse=True
    )

    quiz_perf_rows = connection.execute(
        f"""
        SELECT q.id AS quiz_id, q.title, q.topic, q.difficulty, q.quiz_type,
               q.total_questions, q.passing_mark, q.status,
               COALESCE(q.published_at, q.created_at) AS timeline_date,
               c.name AS classroom_name,
               COUNT(a.id) AS attempts_count,
               SUM(CASE WHEN a.passed = 1 THEN 1 ELSE 0 END) AS passed_count,
               AVG(a.score_percentage) AS average_score
        FROM classroom_quizzes q
        JOIN classrooms c ON c.id = q.classroom_id
        LEFT JOIN classroom_quiz_attempts a ON a.quiz_id = q.id
        WHERE q.classroom_id IN ({placeholders})
        GROUP BY q.id
        ORDER BY timeline_date ASC
        """,
        cids,
    ).fetchall()

    quiz_performance = []
    quiz_timeline = []
    for q in quiz_perf_rows:
        att_cnt = q["attempts_count"] or 0
        pass_cnt = q["passed_count"] or 0
        avg_s = round(float(q["average_score"]), 1) if q["average_score"] is not None else None
        p_rate = round((pass_cnt / att_cnt) * 100, 1) if att_cnt > 0 else None
        item = {
            "quiz_id": q["quiz_id"],
            "title": q["title"],
            "classroom_name": q["classroom_name"],
            "topic": q["topic"],
            "difficulty": q["difficulty"],
            "quiz_type": q["quiz_type"],
            "total_questions": q["total_questions"],
            "passing_mark": q["passing_mark"],
            "status": q["status"],
            "attempts_count": att_cnt,
            "pass_rate": p_rate,
            "average_score": avg_s,
        }
        quiz_performance.append(item)
        if att_cnt > 0:
            quiz_timeline.append(
                {
                    "quiz_id": q["quiz_id"],
                    "label": q["title"],
                    "date": q["timeline_date"],
                    "average_score": avg_s,
                    "pass_rate": p_rate,
                    "attempts_count": att_cnt,
                }
            )

    # Improvement trends across students
    student_attempts = connection.execute(
        f"""
        SELECT student_id, score_percentage, submitted_at
        FROM classroom_quiz_attempts
        WHERE classroom_id IN ({placeholders})
        ORDER BY submitted_at ASC
        """,
        cids,
    ).fetchall()
    by_student: dict[str, list[float]] = {}
    for sa in student_attempts:
        by_student.setdefault(sa["student_id"], []).append(float(sa["score_percentage"]))
    initial_scores = [vals[0] for vals in by_student.values() if vals]
    latest_scores = [vals[-1] for vals in by_student.values() if vals]

    reassess_row = connection.execute(
        f"""
        SELECT AVG(reassessment_score) AS avg_reassess
        FROM classroom_remediation_sessions
        WHERE classroom_id IN ({placeholders})
          AND reassessment_score IS NOT NULL
        """,
        cids,
    ).fetchone()
    voluntary_count = connection.execute(
        f"""
        SELECT COUNT(*) FROM classroom_remediation_sessions
        WHERE classroom_id IN ({placeholders})
          AND session_mode = 'voluntary_improvement'
        """,
        cids,
    ).fetchone()[0]

    return {
        "class_average": class_avg,
        "total_attempts": total_attempts,
        "pass_rate": pass_rate,
        "strong_concepts": strong_concepts,
        "weak_concepts": weak_concepts,
        "frequently_misunderstood_concepts": frequently_misunderstood[:10],
        "quiz_performance": quiz_performance,
        "improvement_trends": {
            "initial_average": (
                round(sum(initial_scores) / len(initial_scores), 1)
                if initial_scores
                else None
            ),
            "latest_average": (
                round(sum(latest_scores) / len(latest_scores), 1)
                if latest_scores
                else None
            ),
            "reassessment_average": (
                round(float(reassess_row["avg_reassess"]), 1)
                if reassess_row["avg_reassess"] is not None
                else None
            ),
            "voluntary_improvement_count": voluntary_count,
            "quiz_timeline": quiz_timeline,
        },
    }


def list_teacher_alerts(
    connection: sqlite3.Connection,
    teacher_id: str,
    classroom_id: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    params: list[Any] = [teacher_id]
    filters = ["a.teacher_id = ?", "c.archived = 0"]
    if classroom_id:
        require_owned_classroom(connection, classroom_id, teacher_id)
        filters.append("a.classroom_id = ?")
        params.append(classroom_id)
    if status and status in {"open", "acknowledged", "resolved"}:
        filters.append("a.status = ?")
        params.append(status)

    where_sql = " AND ".join(filters)
    rows = connection.execute(
        f"""
        SELECT a.*, u.name AS student_name, u.email AS student_email,
               c.name AS classroom_name
        FROM teacher_alerts a
        JOIN users u ON u.id = a.student_id
        JOIN classrooms c ON c.id = a.classroom_id
        WHERE {where_sql}
        ORDER BY
            CASE a.status WHEN 'open' THEN 0 WHEN 'acknowledged' THEN 1 ELSE 2 END,
            CASE a.severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,
            a.created_at DESC
        """,
        params,
    ).fetchall()

    counts = connection.execute(
        """
        SELECT
            SUM(CASE WHEN a.status = 'open' THEN 1 ELSE 0 END) AS open_count,
            SUM(CASE WHEN a.status = 'acknowledged' THEN 1 ELSE 0 END) AS acknowledged_count,
            SUM(CASE WHEN a.status = 'resolved' THEN 1 ELSE 0 END) AS resolved_count
        FROM teacher_alerts a
        JOIN classrooms c ON c.id = a.classroom_id
        WHERE a.teacher_id = ? AND c.archived = 0
        """,
        (teacher_id,),
    ).fetchone()

    return {
        "counts": {
            "open": counts["open_count"] or 0,
            "acknowledged": counts["acknowledged_count"] or 0,
            "resolved": counts["resolved_count"] or 0,
        },
        "alerts": [dict(r) for r in rows],
    }
