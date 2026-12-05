import json
import sqlite3
from io import BytesIO
from zipfile import ZipFile

from fastapi.testclient import TestClient
from pypdf import PdfWriter

from backend import ai, database, main, materials

app = main.app


def _register(client: TestClient, email: str, role: str, name: str) -> dict:
    res = client.post(
        "/api/auth/register",
        json={
            "name": name,
            "email": email,
            "password": "secure-learning-password",
            "role": role,
        },
    )
    assert res.status_code == 201
    return res.json()


def _make_docx_bytes(text: str) -> bytes:
    buf = BytesIO()
    with ZipFile(buf, "w") as zf:
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body>"
            "</w:document>"
        )
        zf.writestr("word/document.xml", xml)
    return buf.getvalue()


def _make_pdf_bytes(blank: bool = True) -> bytes:
    buf = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(buf)
    return buf.getvalue()


def test_teacher_classroom_lifecycle_invites_and_role_guards(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "learnmate.sqlite3")
    monkeypatch.setattr(materials, "UPLOAD_DIR", tmp_path / "uploads")

    with TestClient(app) as teacher, TestClient(app) as student:
        _register(teacher, "t1@example.test", "teacher", "Prof. Rivera")
        _register(student, "s1@example.test", "student", "Maya Lin")

        created = teacher.post(
            "/api/classrooms",
            json={"name": "Physics 101", "subject": "Physics", "description": "Mechanics"},
        )
        assert created.status_code == 201
        cls = created.json()
        cid = cls["id"]
        first_code = cls["invitation_code"]
        assert len(first_code) >= 6

        # Student cannot access teacher overview or edit classroom
        assert student.get("/api/teacher/overview").status_code == 403
        assert student.put(f"/api/classrooms/{cid}", json={"name": "Hacked"}).status_code == 403

        # Teacher updates classroom and rotates invitation code
        updated = teacher.put(
            f"/api/classrooms/{cid}",
            json={"name": "Physics 101 Hon", "subject": "Physics", "description": "Kinematics & Force"},
        )
        assert updated.status_code == 200
        assert updated.json()["name"] == "Physics 101 Hon"

        rotated = teacher.post(f"/api/classrooms/{cid}/invitations?rotate=true")
        assert rotated.status_code == 201
        new_code = rotated.json()["code"]
        assert new_code != first_code

        # Old code is revoked, new code works
        assert student.post("/api/classrooms/join", json={"code": first_code}).status_code == 404
        joined = student.post("/api/classrooms/join", json={"code": new_code})
        assert joined.status_code == 200

        students_res = teacher.get(f"/api/classrooms/{cid}/students")
        assert students_res.status_code == 200
        roster = students_res.json()
        assert len(roster) == 1
        assert roster[0]["name"] == "Maya Lin"
        assert roster[0]["joined_at"]

        stats_res = teacher.get(f"/api/classrooms/{cid}/stats")
        assert stats_res.status_code == 200
        assert stats_res.json()["student_count"] == 1

        # Archive classroom
        archived = teacher.delete(f"/api/classrooms/{cid}")
        assert archived.status_code == 204
        assert teacher.get("/api/classrooms").json() == []
        assert student.get(f"/api/classrooms/{cid}/resources").status_code == 404


def test_classroom_study_material_uploads_isolation_and_delete(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "learnmate.sqlite3")
    monkeypatch.setattr(materials, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(
        main,
        "extract_material_text",
        lambda _content, _mt: "Newton's second law states F = ma.",
    )

    with TestClient(app) as teacher_a, TestClient(app) as teacher_b, TestClient(app) as student:
        _register(teacher_a, "ta@example.test", "teacher", "Teacher A")
        _register(teacher_b, "tb@example.test", "teacher", "Teacher B")
        _register(student, "st@example.test", "student", "Student One")

        cls_a = teacher_a.post("/api/classrooms", json={"name": "Class A", "subject": "Physics"}).json()
        cls_b = teacher_b.post("/api/classrooms", json={"name": "Class B", "subject": "History"}).json()
        student.post("/api/classrooms/join", json={"code": cls_a["invitation_code"]})

        # DOCX upload
        docx_res = teacher_a.post(
            f"/api/classrooms/{cls_a['id']}/resources/upload",
            data={"title": "Force DOCX"},
            files={
                "file": (
                    "force.docx",
                    _make_docx_bytes("Force equals mass times acceleration (F = ma)."),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
        assert docx_res.status_code == 201
        docx_id = docx_res.json()["id"]
        assert "mass times acceleration" in docx_res.json()["content"]

        # Markdown upload
        md_res = teacher_a.post(
            f"/api/classrooms/{cls_a['id']}/resources/upload",
            files={"file": ("notes.md", b"# Kinematics\nVelocity is displacement over time.", "text/markdown")},
        )
        assert md_res.status_code == 201

        # Image upload without consent fails
        img_bytes = b"\x89PNG\r\n\x1a\nfake-png-content"
        no_consent = teacher_a.post(
            f"/api/classrooms/{cls_a['id']}/resources/upload",
            files={"file": ("diagram.png", img_bytes, "image/png")},
        )
        assert no_consent.status_code == 422

        # Image upload with consent succeeds
        with_consent = teacher_a.post(
            f"/api/classrooms/{cls_a['id']}/resources/upload",
            data={"ai_processing_consent": "true"},
            files={"file": ("diagram.png", img_bytes, "image/png")},
        )
        assert with_consent.status_code == 201
        assert with_consent.json()["content"] == "Newton's second law states F = ma."

        # Invalid file rejected
        bad_file = teacher_a.post(
            f"/api/classrooms/{cls_a['id']}/resources/upload",
            files={"file": ("malware.exe", b"mz", "application/octet-stream")},
        )
        assert bad_file.status_code == 415

        # Enrolled student can list and download Class A material
        listed = student.get(f"/api/classrooms/{cls_a['id']}/resources")
        assert listed.status_code == 200
        assert len(listed.json()) == 3
        dl = student.get(f"/api/classrooms/{cls_a['id']}/resources/{docx_id}/download")
        assert dl.status_code == 200

        # Cross-classroom and cross-teacher isolation
        assert teacher_b.get(f"/api/classrooms/{cls_a['id']}/resources").status_code == 404
        assert teacher_b.get(f"/api/classrooms/{cls_b['id']}/resources/{docx_id}/download").status_code == 404
        assert student.get(f"/api/classrooms/{cls_b['id']}/resources").status_code == 404

        # Teacher deletes material cleanly
        del_res = teacher_a.delete(f"/api/classrooms/{cls_a['id']}/resources/{docx_id}")
        assert del_res.status_code == 204
        assert len(teacher_a.get(f"/api/classrooms/{cls_a['id']}/resources").json()) == 2


def test_ai_quiz_generation_insufficient_material_and_draft_edit_publish(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "learnmate.sqlite3")
    monkeypatch.setattr(materials, "UPLOAD_DIR", tmp_path / "uploads")

    with TestClient(app) as teacher, TestClient(app) as student:
        _register(teacher, "tquiz@example.test", "teacher", "Prof. Quiz")
        _register(student, "squiz@example.test", "student", "Alex")

        cls = teacher.post("/api/classrooms", json={"name": "Biology 101", "subject": "Biology"}).json()
        cid = cls["id"]
        student.post("/api/classrooms/join", json={"code": cls["invitation_code"]})

        res = teacher.post(
            f"/api/classrooms/{cid}/resources/upload",
            files={
                "file": (
                    "photosynthesis.txt",
                    b"Photosynthesis converts light energy into chemical energy inside chloroplasts using chlorophyll.",
                    "text/plain",
                )
            },
        ).json()

        # Insufficient material case
        monkeypatch.setattr(
            main,
            "generate_json",
            lambda _inst, _pay: {
                "sufficient_information": False,
                "reason": "The uploaded notes only cover photosynthesis and do not contain information on quantum mechanics.",
                "questions": [],
            },
        )
        insufficient = teacher.post(
            "/api/teacher/quizzes/generate",
            json={
                "classroom_id": cid,
                "resource_ids": [res["id"]],
                "topic": "Quantum Mechanics",
                "num_questions": 2,
                "difficulty": "medium",
                "question_format": "mcq",
                "passing_mark": 1,
            },
        )
        assert insufficient.status_code == 422
        assert "quantum mechanics" in insufficient.json()["detail"].lower()

        # Grounded generation
        monkeypatch.setattr(
            main,
            "generate_json",
            lambda _inst, _pay: {
                "sufficient_information": True,
                "reason": "",
                "questions": [
                    {
                        "question_text": "Where does photosynthesis occur in plant cells?",
                        "question_type": "mcq",
                        "options": ["Chloroplasts", "Mitochondria", "Ribosomes", "Nucleus"],
                        "correct_answer": "Chloroplasts",
                        "explanation": "Photosynthesis takes place inside chloroplasts.",
                        "concept": "Chloroplast Function",
                        "source_material_title": "photosynthesis",
                    },
                    {
                        "question_text": "Which pigment absorbs light energy for photosynthesis?",
                        "question_type": "mcq",
                        "options": ["Chlorophyll", "Hemoglobin", "Melanin", "Keratin"],
                        "correct_answer": "Chlorophyll",
                        "explanation": "Chlorophyll captures light energy.",
                        "concept": "Light Absorption",
                        "source_material_title": "photosynthesis",
                    },
                ],
            },
        )
        draft = teacher.post(
            "/api/teacher/quizzes/generate",
            json={
                "classroom_id": cid,
                "resource_ids": [res["id"]],
                "topic": "Photosynthesis",
                "num_questions": 2,
                "difficulty": "medium",
                "question_format": "mcq",
                "passing_mark": 2,
            },
        )
        assert draft.status_code == 201
        quiz = draft.json()
        qid = quiz["id"]
        assert quiz["status"] == "draft"
        assert len(quiz["questions"]) == 2

        # Student must NOT see draft quiz
        assert student.get(f"/api/classrooms/{cid}/quizzes").json() == []
        assert student.get(f"/api/quizzes/{qid}").status_code == 404

        # Teacher edits question, adds a question, updates settings, deletes a question
        first_q = quiz["questions"][0]
        edited = teacher.put(
            f"/api/teacher/quizzes/{qid}/questions/{first_q['id']}",
            json={
                "question_text": "In which organelle does photosynthesis happen?",
                "question_type": "mcq",
                "options": ["Chloroplasts", "Mitochondria", "Golgi body", "Vacuole"],
                "correct_answer": "Chloroplasts",
                "explanation": "Chloroplasts house chlorophyll for photosynthesis.",
                "concept": "Chloroplast Function",
            },
        )
        assert edited.status_code == 200
        assert edited.json()["questions"][0]["question_text"] == "In which organelle does photosynthesis happen?"

        added = teacher.post(
            f"/api/teacher/quizzes/{qid}/questions",
            json={
                "question_text": "What energy conversion occurs in photosynthesis?",
                "question_type": "short_answer",
                "options": [],
                "correct_answer": "Light energy to chemical energy",
                "explanation": "Chloroplasts convert light into chemical energy.",
                "concept": "Energy Conversion",
            },
        )
        assert added.status_code == 201
        assert added.json()["total_questions"] == 3

        settings = teacher.put(
            f"/api/teacher/quizzes/{qid}",
            json={"title": "Photosynthesis Daily Check", "passing_mark": 2, "difficulty": "easy"},
        )
        assert settings.status_code == 200
        assert settings.json()["title"] == "Photosynthesis Daily Check"

        # Publish quiz
        pub = teacher.post(f"/api/teacher/quizzes/{qid}/publish")
        assert pub.status_code == 200
        assert pub.json()["status"] == "published"

        # Student sees published quiz WITHOUT answer keys or explanations
        student_quizzes = student.get(f"/api/classrooms/{cid}/quizzes").json()
        assert len(student_quizzes) == 1
        student_quiz = student.get(f"/api/quizzes/{qid}").json()
        for q in student_quiz["questions"]:
            assert "correct_answer" not in q
            assert "explanation" not in q

        # Close quiz -> student can no longer see or attempt it
        closed = teacher.post(f"/api/teacher/quizzes/{qid}/close")
        assert closed.status_code == 200
        assert student.get(f"/api/classrooms/{cid}/quizzes").json() == []


def test_end_to_end_quiz_remediation_reassessment_voluntary_improvement_analytics_and_alerts(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "learnmate.sqlite3")
    monkeypatch.setattr(materials, "UPLOAD_DIR", tmp_path / "uploads")

    with TestClient(app) as teacher, TestClient(app) as student_fail, TestClient(app) as student_pass:
        _register(teacher, "te2e@example.test", "teacher", "Dr. Nair")
        s_fail = _register(student_fail, "sfail@example.test", "student", "Rohan")
        s_pass = _register(student_pass, "spass@example.test", "student", "Priya")

        cls = teacher.post("/api/classrooms", json={"name": "Chem 101", "subject": "Chemistry"}).json()
        cid = cls["id"]
        student_fail.post("/api/classrooms/join", json={"code": cls["invitation_code"]})
        student_pass.post("/api/classrooms/join", json={"code": cls["invitation_code"]})

        mat = teacher.post(
            f"/api/classrooms/{cid}/resources/upload",
            files={
                "file": (
                    "atoms.txt",
                    b"Atoms consist of protons (positive), neutrons (neutral), and electrons (negative). Atomic number equals proton count.",
                    "text/plain",
                )
            },
        ).json()

        # AI mock router based on payload shape
        def smart_ai(instructions, payload):
            if "requested_count" in payload:
                return {
                    "sufficient_information": True,
                    "reason": "",
                    "questions": [
                        {
                            "question_text": "What is the charge of a proton?",
                            "question_type": "mcq",
                            "options": ["Positive", "Negative", "Neutral", "Variable"],
                            "correct_answer": "Positive",
                            "explanation": "Protons carry a positive charge.",
                            "concept": "Atomic Particles",
                            "source_material_title": "atoms",
                        },
                        {
                            "question_text": "What defines the atomic number of an element?",
                            "question_type": "mcq",
                            "options": ["Number of protons", "Number of neutrons", "Total mass", "Electron shells"],
                            "correct_answer": "Number of protons",
                            "explanation": "Atomic number equals proton count.",
                            "concept": "Atomic Number",
                            "source_material_title": "atoms",
                        },
                    ],
                }
            if "items" in payload and "quiz" in payload:
                # Batch quiz evaluation
                evals = []
                for item in payload["items"]:
                    correct = item["student_answer"] == item["expected_answer"]
                    evals.append(
                        {
                            "question_id": item["question_id"],
                            "is_correct": correct,
                            "score": 1.0 if correct else 0.0,
                            "reasoning_quality": "strong" if item["student_reasoning"] else "missing",
                            "feedback": "Well done." if correct else "Check the atomic structure notes.",
                            "simple_explanation": item["reference_explanation"],
                            "misconceptions": [] if correct else ["Confused subatomic particle properties"],
                        }
                    )
                return {"evaluations": evals}
            if "session_mode" in payload:
                # Remediation or voluntary improvement generation
                return {
                    "explanation_text": "Protons are positive in the nucleus; atomic number counts protons.",
                    "material_examples": ["From atoms.txt: Atomic number equals proton count."],
                    "practice_questions": [
                        {
                            "concept": payload["target_concepts"][0],
                            "question": "If an atom has 6 protons, what is its atomic number?",
                            "question_type": "short_answer",
                            "options": [],
                            "expected_answer": "6",
                            "explanation": "Atomic number equals the number of protons.",
                        }
                    ],
                }
            if "target_concepts" in payload and "study_materials" in payload:
                # Reassessment generation
                return {
                    "questions": [
                        {
                            "concept": payload["target_concepts"][0],
                            "question": "Which particle determines atomic number?",
                            "question_type": "mcq",
                            "options": ["Proton", "Neutron", "Photon", "Quark"],
                            "expected_answer": "Proton",
                            "explanation": "Protons define atomic number.",
                        }
                    ]
                }
            if "items" in payload:
                # Reassessment evaluation
                evals = []
                for item in payload["items"]:
                    correct = item["student_answer"] == item["expected_answer"]
                    evals.append(
                        {
                            "question_id": item["question_id"],
                            "is_correct": correct,
                            "score": 1.0 if correct else 0.0,
                            "feedback": "Good!" if correct else "Still needs review.",
                            "simple_explanation": "Protons determine atomic number.",
                        }
                    )
                return {"evaluations": evals}
            # Single remediation practice question evaluation
            correct = payload.get("student_answer", "").strip() == payload.get("expected_answer", "").strip()
            return {
                "is_correct": correct,
                "score": 1.0 if correct else 0.0,
                "reasoning_quality": "strong",
                "feedback": "Good practice work." if correct else "Review the example.",
                "simple_explanation": "Atomic number equals proton count.",
            }

        monkeypatch.setattr(main, "generate_json", smart_ai)

        quiz = teacher.post(
            "/api/teacher/quizzes/generate",
            json={
                "classroom_id": cid,
                "resource_ids": [mat["id"]],
                "topic": "Atomic Structure",
                "num_questions": 2,
                "difficulty": "medium",
                "question_format": "mcq",
                "passing_mark": 2,
            },
        ).json()
        qid = quiz["id"]
        teacher.post(f"/api/teacher/quizzes/{qid}/publish")

        q1, q2 = quiz["questions"][0]["id"], quiz["questions"][1]["id"]

        # 1. Rohan fails first attempt -> automatic remediation created
        fail1 = student_fail.post(
            f"/api/quizzes/{qid}/attempt",
            json={
                "answers": [
                    {"question_id": q1, "answer": "Negative", "reasoning": "Guessed negative"},
                    {"question_id": q2, "answer": "Total mass", "reasoning": "Thought mass"},
                ],
                "language": "English",
            },
        )
        assert fail1.status_code == 201
        fail1_data = fail1.json()
        assert fail1_data["passed"] is False
        assert fail1_data["remediation_required"] is True
        rem_session = fail1_data["remediation_session"]
        assert rem_session is not None
        assert rem_session["session_mode"] == "remediation"
        assert "Atomic Particles" in rem_session["weak_concepts"]

        # Rohan completes remediation practice, starts reassessment, and fails reassessment -> alert!
        pq_id = rem_session["practice_questions"][0]["id"]
        prac_res = student_fail.post(
            f"/api/remediation/{rem_session['id']}/practice/submit",
            json={"question_id": pq_id, "answer": "6", "reasoning": "6 protons means atomic number 6"},
        )
        assert prac_res.status_code == 200
        assert prac_res.json()["status"] == "practice_completed"

        reassess_start = student_fail.post(f"/api/remediation/{rem_session['id']}/reassessment/start")
        assert reassess_start.status_code == 200
        rq_id = reassess_start.json()["reassessment_questions"][0]["id"]

        reassess_fail = student_fail.post(
            f"/api/remediation/{rem_session['id']}/reassessment/submit",
            json={"answers": [{"question_id": rq_id, "answer": "Neutron", "reasoning": "Guessed neutron"}]},
        )
        assert reassess_fail.status_code == 200
        assert reassess_fail.json()["reassessment_passed"] is False

        # Rohan fails quiz a second time -> repeated_quiz_failure, persistent_concept_struggle, low_improvement alerts
        fail2 = student_fail.post(
            f"/api/quizzes/{qid}/attempt",
            json={
                "answers": [
                    {"question_id": q1, "answer": "Negative", "reasoning": "Still confused"},
                    {"question_id": q2, "answer": "Total mass", "reasoning": "Still mass"},
                ]
            },
        )
        assert fail2.status_code == 201

        # Fail a third time -> verify NO duplicate unresolved alerts for same issue!
        student_fail.post(
            f"/api/quizzes/{qid}/attempt",
            json={
                "answers": [
                    {"question_id": q1, "answer": "Negative", "reasoning": "Still confused"},
                    {"question_id": q2, "answer": "Total mass", "reasoning": "Still mass"},
                ]
            },
        )

        # 2. Priya passes -> clicks "I want to improve more"
        pass_res = student_pass.post(
            f"/api/quizzes/{qid}/attempt",
            json={
                "answers": [
                    {"question_id": q1, "answer": "Positive", "reasoning": "Protons are positive"},
                    {"question_id": q2, "answer": "Number of protons", "reasoning": "Atomic number = protons"},
                ]
            },
        )
        assert pass_res.status_code == 201
        pass_data = pass_res.json()
        assert pass_data["passed"] is True
        assert pass_data["can_improve_more"] is True

        vol = student_pass.post(f"/api/quizzes/{qid}/attempts/{pass_data['attempt_id']}/improve")
        assert vol.status_code == 201
        vol_data = vol.json()
        assert vol_data["session_mode"] == "voluntary_improvement"
        student_pass.post(
            f"/api/remediation/{vol_data['id']}/practice/submit",
            json={
                "question_id": vol_data["practice_questions"][0]["id"],
                "answer": "6",
                "reasoning": "Protons define atomic number",
            },
        )

        # 3. Teacher inspects Performance, Individual Detail, Analytics, and Alerts
        perf = teacher.get(f"/api/teacher/performance?classroom_id={cid}").json()
        by_id_map = {r["student_id"]: r for r in perf}
        assert by_id_map[s_fail["id"]]["quizzes_attempted"] == 1
        assert by_id_map[s_fail["id"]]["quizzes_passed"] == 0
        assert by_id_map[s_fail["id"]]["remediation_sessions"] == 3
        assert "Atomic Particles" in by_id_map[s_fail["id"]]["concepts_requiring_improvement"]

        assert by_id_map[s_pass["id"]]["quizzes_passed"] == 1
        assert by_id_map[s_pass["id"]]["voluntary_improvement_sessions"] == 1
        assert "Atomic Particles" in by_id_map[s_pass["id"]]["concepts_understood"]

        rohan_detail = teacher.get(f"/api/teacher/students/{s_fail['id']}/performance?classroom_id={cid}").json()
        assert len(rohan_detail["attempts"]) == 3
        assert len(rohan_detail["remediation_sessions"]) == 3

        analytics = teacher.get(f"/api/teacher/analytics?classroom_id={cid}").json()
        assert analytics["total_attempts"] == 4
        assert analytics["class_average"] == 25.0
        assert analytics["improvement_trends"]["voluntary_improvement_count"] == 1
        assert len(analytics["weak_concepts"]) >= 1
        assert len(analytics["frequently_misunderstood_concepts"]) >= 1

        alerts_res = teacher.get(f"/api/teacher/alerts?classroom_id={cid}").json()
        alerts = alerts_res["alerts"]
        alert_types = [a["alert_type"] for a in alerts]
        assert "reassessment_failure" in alert_types
        assert "repeated_quiz_failure" in alert_types
        assert "low_improvement" in alert_types
        assert "persistent_concept_struggle" in alert_types
        # Verify deduplication: only 1 open/ack alert per (alert_type, concept)
        keys = [(a["alert_type"], a["concept"].lower()) for a in alerts]
        assert len(keys) == len(set(keys))

        # Teacher acknowledges, adds notes, and resolves an alert
        first_alert_id = alerts[0]["id"]
        ack = teacher.post(
            f"/api/teacher/alerts/{first_alert_id}/acknowledge",
            json={"support_notes": "Scheduled 1-on-1 review"},
        )
        assert ack.status_code == 200
        assert ack.json()["status"] == "acknowledged"
        assert ack.json()["support_notes"] == "Scheduled 1-on-1 review"

        resolved = teacher.post(
            f"/api/teacher/alerts/{first_alert_id}/resolve",
            json={"support_notes": "Reviewed particle charges together"},
        )
        assert resolved.status_code == 200
        assert resolved.json()["status"] == "resolved"


def test_teacher_schema_migration_preserves_existing_classroom_data(tmp_path, monkeypatch):
    db_path = tmp_path / "legacy_teacher.sqlite3"
    monkeypatch.setattr(database, "DATABASE_PATH", db_path)
    with sqlite3.connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE users (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                role TEXT NOT NULL CHECK (role IN ('student', 'teacher')),
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE classrooms (
                id TEXT PRIMARY KEY,
                teacher_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                subject TEXT NOT NULL DEFAULT '',
                archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0,1)),
                created_at TEXT NOT NULL
            );
            CREATE TABLE classroom_resources (
                id TEXT PRIMARY KEY,
                classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                teacher_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            INSERT INTO users VALUES ('t1', 'Legacy Teacher', 'legacy_t@example.test', 'teacher', 'hash', '2026-12-01T00:00:00Z');
            INSERT INTO classrooms VALUES ('c1', 't1', 'Legacy Class', 'Desc', 'Math', 0, '2026-12-01T00:00:00Z');
            INSERT INTO classroom_resources VALUES ('r1', 'c1', 't1', 'Legacy Notes', 'Algebra basics', '2026-12-01T00:00:00Z');
            """
        )

    database.initialize_database()

    with database.connect() as conn:
        tables = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert {
            "classroom_quizzes",
            "classroom_quiz_questions",
            "classroom_quiz_attempts",
            "classroom_quiz_attempt_answers",
            "classroom_remediation_sessions",
            "teacher_alerts",
        }.issubset(tables)
        res_row = conn.execute("SELECT * FROM classroom_resources WHERE id = 'r1'").fetchone()
        assert res_row["title"] == "Legacy Notes"
        assert res_row["resource_type"] == "text"
