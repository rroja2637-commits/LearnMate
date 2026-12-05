import sqlite3
from contextlib import contextmanager
from typing import Iterator

from backend.config import DATABASE_PATH


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database() -> None:
    with connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                role TEXT NOT NULL CHECK (role IN ('student', 'teacher')),
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS sessions_user_idx ON sessions(user_id);
            CREATE TABLE IF NOT EXISTS subjects (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                UNIQUE(user_id, name)
            );
            CREATE TABLE IF NOT EXISTS materials (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                subject_id TEXT REFERENCES subjects(id) ON DELETE SET NULL,
                title TEXT NOT NULL,
                original_name TEXT NOT NULL,
                stored_path TEXT NOT NULL,
                media_type TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                extracted_text TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS materials_user_idx ON materials(user_id);
            CREATE TABLE IF NOT EXISTS topics (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                subject_id TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                UNIQUE(user_id, subject_id, name)
            );
            CREATE TABLE IF NOT EXISTS learning_sessions (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                subject_id TEXT NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
                topic_id TEXT REFERENCES topics(id) ON DELETE SET NULL,
                started_at TEXT NOT NULL,
                ended_at TEXT
            );
            CREATE TABLE IF NOT EXISTS assessments (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                session_id TEXT NOT NULL REFERENCES learning_sessions(id) ON DELETE CASCADE,
                topic_id TEXT NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
                question TEXT NOT NULL,
                question_type TEXT NOT NULL,
                difficulty INTEGER NOT NULL CHECK (difficulty BETWEEN 1 AND 5),
                options_json TEXT NOT NULL DEFAULT '[]',
                expected_answer TEXT NOT NULL,
                explanation TEXT NOT NULL DEFAULT '',
                source_material_id TEXT REFERENCES materials(id) ON DELETE SET NULL,
                fingerprint TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(user_id, topic_id, fingerprint)
            );
            CREATE TABLE IF NOT EXISTS attempts (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                session_id TEXT NOT NULL REFERENCES learning_sessions(id) ON DELETE CASCADE,
                assessment_id TEXT NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
                answer TEXT NOT NULL,
                is_correct INTEGER NOT NULL CHECK (is_correct IN (0, 1)),
                score REAL NOT NULL CHECK (score BETWEEN 0 AND 1),
                feedback TEXT NOT NULL,
                misconceptions_json TEXT NOT NULL DEFAULT '[]',
                response_ms INTEGER NOT NULL CHECK (response_ms >= 0),
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS attempts_topic_time_idx
                ON attempts(user_id, assessment_id, created_at);
            CREATE TABLE IF NOT EXISTS tutor_conversations (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                topic_id TEXT NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tutor_messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL REFERENCES tutor_conversations(id) ON DELETE CASCADE,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('student', 'assistant')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS tutor_messages_conversation_idx
                ON tutor_messages(conversation_id, created_at);
            CREATE TABLE IF NOT EXISTS general_tutor_conversations (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                source_type TEXT NOT NULL DEFAULT 'general',
                source_id TEXT,
                source_title TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS general_tutor_conversations_user_idx
                ON general_tutor_conversations(user_id, created_at);
            CREATE TABLE IF NOT EXISTS general_tutor_messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL
                    REFERENCES general_tutor_conversations(id) ON DELETE CASCADE,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('student', 'assistant')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS general_tutor_messages_conversation_idx
                ON general_tutor_messages(conversation_id, created_at);
            CREATE TABLE IF NOT EXISTS communication_preferences (
                user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                communication_profile TEXT NOT NULL DEFAULT 'custom',
                input_modes_json TEXT NOT NULL DEFAULT '["text"]',
                output_modes_json TEXT NOT NULL DEFAULT '["written","captions"]',
                learning_styles_json TEXT NOT NULL DEFAULT '["step_by_step"]',
                input_language TEXT NOT NULL DEFAULT 'en-IN',
                output_language TEXT NOT NULL DEFAULT 'en-IN',
                speech_rate REAL NOT NULL DEFAULT 1.0,
                caption_size TEXT NOT NULL DEFAULT 'medium',
                simple_language INTEGER NOT NULL DEFAULT 0 CHECK (simple_language IN (0, 1)),
                high_contrast INTEGER NOT NULL DEFAULT 0 CHECK (high_contrast IN (0, 1)),
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS understanding_profiles (
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                topic_id TEXT NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
                understanding_level INTEGER CHECK (understanding_level BETWEEN 0 AND 4 OR understanding_level IS NULL),
                understanding_label TEXT NOT NULL DEFAULT 'Not yet assessed',
                uncertainty_status TEXT NOT NULL DEFAULT 'insufficient_evidence',
                correctness_rate REAL,
                correct_count INTEGER NOT NULL DEFAULT 0,
                attempt_count INTEGER NOT NULL DEFAULT 0,
                confidence_avg REAL,
                calibration_status TEXT NOT NULL DEFAULT 'insufficient_data',
                calibration_gap REAL,
                reasoning_score REAL,
                conceptual_explanation_score REAL,
                transfer_application_score REAL,
                consistency_score REAL,
                formats_observed_json TEXT NOT NULL DEFAULT '[]',
                retention_status TEXT NOT NULL DEFAULT 'not_tested',
                retention_score REAL,
                next_action TEXT NOT NULL DEFAULT 'gather_baseline',
                next_action_reason TEXT NOT NULL DEFAULT '',
                evidence_summary_json TEXT NOT NULL DEFAULT '{}',
                updated_at TEXT NOT NULL,
                PRIMARY KEY (user_id, topic_id)
            );
            CREATE TABLE IF NOT EXISTS evidence_records (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                topic_id TEXT NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
                session_id TEXT REFERENCES learning_sessions(id) ON DELETE SET NULL,
                assessment_id TEXT REFERENCES assessments(id) ON DELETE SET NULL,
                attempt_id TEXT REFERENCES attempts(id) ON DELETE SET NULL,
                diagnostic_step_id TEXT,
                dimension TEXT NOT NULL CHECK (
                    dimension IN (
                        'correctness', 'confidence', 'reasoning',
                        'conceptual_explanation', 'transfer_application',
                        'consistency', 'delayed_recall'
                    )
                ),
                value_numeric REAL,
                value_label TEXT NOT NULL,
                evidence_kind TEXT NOT NULL CHECK (
                    evidence_kind IN ('observed', 'self_reported', 'inferred')
                ),
                source TEXT NOT NULL,
                question_format TEXT NOT NULL DEFAULT '',
                rationale TEXT NOT NULL DEFAULT '',
                is_delayed_recall INTEGER NOT NULL DEFAULT 0 CHECK (is_delayed_recall IN (0, 1)),
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS evidence_user_topic_dim_idx
                ON evidence_records(user_id, topic_id, dimension, created_at);
            CREATE TABLE IF NOT EXISTS confidence_responses (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                topic_id TEXT NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
                attempt_id TEXT REFERENCES attempts(id) ON DELETE CASCADE,
                diagnostic_step_id TEXT,
                confidence_level TEXT NOT NULL CHECK (confidence_level IN ('low', 'medium', 'high')),
                confidence_numeric REAL NOT NULL CHECK (confidence_numeric BETWEEN 0 AND 1),
                is_correct INTEGER CHECK (is_correct IN (0, 1) OR is_correct IS NULL),
                calibration_label TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS confidence_user_topic_idx
                ON confidence_responses(user_id, topic_id, created_at);
            CREATE TABLE IF NOT EXISTS diagnostic_sequences (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                session_id TEXT NOT NULL REFERENCES learning_sessions(id) ON DELETE CASCADE,
                topic_id TEXT NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
                initial_assessment_id TEXT NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
                initial_attempt_id TEXT REFERENCES attempts(id) ON DELETE SET NULL,
                status TEXT NOT NULL CHECK (
                    status IN ('awaiting_followup', 'awaiting_application', 'completed', 'pending_ai_retry')
                ),
                current_step_index INTEGER NOT NULL DEFAULT 1,
                uncertainty_reason TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS diagnostic_sequences_user_topic_idx
                ON diagnostic_sequences(user_id, topic_id, status);
            CREATE TABLE IF NOT EXISTS diagnostic_steps (
                id TEXT PRIMARY KEY,
                sequence_id TEXT NOT NULL REFERENCES diagnostic_sequences(id) ON DELETE CASCADE,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                topic_id TEXT NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
                step_order INTEGER NOT NULL,
                step_purpose TEXT NOT NULL CHECK (
                    step_purpose IN (
                        'reasoning_probe', 'misconception_check',
                        'conceptual_explanation', 'transfer_application',
                        'delayed_recall'
                    )
                ),
                question TEXT NOT NULL,
                question_type TEXT NOT NULL CHECK (
                    question_type IN ('mcq', 'short_answer', 'descriptive', 'problem_solving')
                ),
                options_json TEXT NOT NULL DEFAULT '[]',
                expected_answer TEXT NOT NULL DEFAULT '',
                student_answer TEXT,
                student_reasoning TEXT,
                confidence_level TEXT CHECK (confidence_level IN ('low', 'medium', 'high') OR confidence_level IS NULL),
                language TEXT NOT NULL DEFAULT 'English',
                evaluation_status TEXT NOT NULL DEFAULT 'unanswered' CHECK (
                    evaluation_status IN ('unanswered', 'pending_ai_retry', 'evaluated')
                ),
                evaluation_json TEXT NOT NULL DEFAULT '{}',
                score REAL,
                is_correct INTEGER CHECK (is_correct IN (0, 1) OR is_correct IS NULL),
                reasoning_quality TEXT,
                explanation_quality TEXT,
                transfer_quality TEXT,
                response_ms INTEGER,
                answered_at TEXT,
                evaluated_at TEXT,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS diagnostic_steps_seq_idx
                ON diagnostic_steps(sequence_id, step_order);
            CREATE TABLE IF NOT EXISTS pending_submissions (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                assessment_id TEXT NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
                session_id TEXT NOT NULL REFERENCES learning_sessions(id) ON DELETE CASCADE,
                topic_id TEXT NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
                answer TEXT NOT NULL,
                reasoning TEXT NOT NULL DEFAULT '',
                confidence_level TEXT CHECK (confidence_level IN ('low', 'medium', 'high') OR confidence_level IS NULL),
                response_ms INTEGER NOT NULL CHECK (response_ms >= 0),
                language TEXT NOT NULL DEFAULT 'English',
                is_delayed_recall INTEGER NOT NULL DEFAULT 0 CHECK (is_delayed_recall IN (0, 1)),
                last_error TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(user_id, assessment_id)
            );
            CREATE TABLE IF NOT EXISTS misconception_records (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                topic_id TEXT NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
                assessment_id TEXT REFERENCES assessments(id) ON DELETE SET NULL,
                diagnostic_step_id TEXT REFERENCES diagnostic_steps(id) ON DELETE SET NULL,
                description TEXT NOT NULL,
                evidence_basis TEXT NOT NULL DEFAULT '',
                better_model TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'suspected' CHECK (
                    status IN ('suspected', 'confirmed', 'resolved')
                ),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS misconceptions_user_topic_idx
                ON misconception_records(user_id, topic_id, status);
            CREATE TABLE IF NOT EXISTS delayed_recall_schedules (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                topic_id TEXT NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
                scheduled_for TEXT NOT NULL,
                interval_days INTEGER NOT NULL DEFAULT 3,
                status TEXT NOT NULL DEFAULT 'scheduled' CHECK (
                    status IN ('scheduled', 'due', 'completed', 'weakened', 'cancelled')
                ),
                triggered_by_level INTEGER NOT NULL DEFAULT 3,
                completed_at TEXT,
                recall_score REAL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS delayed_recall_user_topic_idx
                ON delayed_recall_schedules(user_id, topic_id, status);
            CREATE TABLE IF NOT EXISTS understanding_history (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                topic_id TEXT NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
                understanding_level INTEGER CHECK (understanding_level BETWEEN 0 AND 4 OR understanding_level IS NULL),
                understanding_label TEXT NOT NULL,
                uncertainty_status TEXT NOT NULL,
                trigger_event TEXT NOT NULL,
                evidence_snapshot_json TEXT NOT NULL,
                next_action TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS understanding_history_user_topic_idx
                ON understanding_history(user_id, topic_id, created_at);
            """
        )
        preference_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(communication_preferences)")
        }
        if "learning_styles_json" not in preference_columns:
            connection.execute(
                """
                ALTER TABLE communication_preferences
                ADD COLUMN learning_styles_json TEXT NOT NULL
                DEFAULT '["step_by_step"]'
                """
            )
        general_conversation_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(general_tutor_conversations)")
        }
        if "source_type" not in general_conversation_columns:
            connection.execute(
                "ALTER TABLE general_tutor_conversations "
                "ADD COLUMN source_type TEXT NOT NULL DEFAULT 'general'"
            )
        if "source_id" not in general_conversation_columns:
            connection.execute(
                "ALTER TABLE general_tutor_conversations "
                "ADD COLUMN source_id TEXT"
            )
        if "source_title" not in general_conversation_columns:
            connection.execute(
                "ALTER TABLE general_tutor_conversations "
                "ADD COLUMN source_title TEXT NOT NULL DEFAULT ''"
            )
        attempt_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(attempts)")
        }
        if "reasoning_text" not in attempt_columns:
            connection.execute(
                "ALTER TABLE attempts ADD COLUMN reasoning_text TEXT NOT NULL DEFAULT ''"
            )
        if "confidence_level" not in attempt_columns:
            connection.execute(
                "ALTER TABLE attempts ADD COLUMN confidence_level TEXT"
            )
        if "evaluation_json" not in attempt_columns:
            connection.execute(
                "ALTER TABLE attempts ADD COLUMN evaluation_json TEXT NOT NULL DEFAULT '{}'"
            )
        if "is_delayed_recall" not in attempt_columns:
            connection.execute(
                "ALTER TABLE attempts ADD COLUMN is_delayed_recall INTEGER NOT NULL DEFAULT 0"
            )
        assessment_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(assessments)")
        }
        if "is_delayed_recall" not in assessment_columns:
            connection.execute(
                "ALTER TABLE assessments ADD COLUMN is_delayed_recall INTEGER NOT NULL DEFAULT 0"
            )
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS classrooms (
                id TEXT PRIMARY KEY,
                teacher_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                subject TEXT NOT NULL DEFAULT '',
                archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0,1)),
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS classroom_invitations (
                id TEXT PRIMARY KEY,
                classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                code TEXT NOT NULL UNIQUE,
                created_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                revoked INTEGER NOT NULL DEFAULT 0 CHECK (revoked IN (0,1)),
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS classroom_memberships (
                id TEXT PRIMARY KEY,
                classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                student_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                joined_at TEXT NOT NULL,
                UNIQUE(classroom_id, student_id)
            );
            CREATE TABLE IF NOT EXISTS assignments (
                id TEXT PRIMARY KEY,
                classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                teacher_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                due_at TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS assignment_submissions (
                id TEXT PRIMARY KEY,
                assignment_id TEXT NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
                student_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                content TEXT NOT NULL DEFAULT '',
                feedback TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'submitted',
                submitted_at TEXT NOT NULL,
                UNIQUE(assignment_id, student_id)
            );
            CREATE TABLE IF NOT EXISTS classroom_resources (
                id TEXT PRIMARY KEY,
                classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                teacher_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS student_profiles (
                user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                education_level TEXT NOT NULL DEFAULT '',
                subjects_json TEXT NOT NULL DEFAULT '[]',
                interests TEXT NOT NULL DEFAULT '',
                learning_goals_json TEXT NOT NULL DEFAULT '[]',
                preferred_language TEXT NOT NULL DEFAULT 'English',
                learning_preferences_json TEXT NOT NULL DEFAULT '[]',
                study_availability TEXT NOT NULL DEFAULT '',
                onboarding_completed INTEGER NOT NULL DEFAULT 0 CHECK (onboarding_completed IN (0, 1)),
                onboarding_skipped INTEGER NOT NULL DEFAULT 0 CHECK (onboarding_skipped IN (0, 1)),
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS teacher_profiles (
                user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                teaching_level TEXT NOT NULL DEFAULT '',
                subjects_json TEXT NOT NULL DEFAULT '[]',
                institution_or_context TEXT NOT NULL DEFAULT '',
                teaching_goals_json TEXT NOT NULL DEFAULT '[]',
                preferred_language TEXT NOT NULL DEFAULT 'English',
                teaching_focus TEXT NOT NULL DEFAULT '',
                onboarding_completed INTEGER NOT NULL DEFAULT 0 CHECK (onboarding_completed IN (0, 1)),
                onboarding_skipped INTEGER NOT NULL DEFAULT 0 CHECK (onboarding_skipped IN (0, 1)),
                updated_at TEXT NOT NULL
            );
            """
        )
        student_profile_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(student_profiles)")
        }
        if "onboarding_skipped" not in student_profile_columns:
            connection.execute(
                """
                ALTER TABLE student_profiles
                ADD COLUMN onboarding_skipped INTEGER NOT NULL DEFAULT 0
                CHECK (onboarding_skipped IN (0, 1))
                """
            )
        if "preferred_language" not in student_profile_columns:
            connection.execute(
                """
                ALTER TABLE student_profiles
                ADD COLUMN preferred_language TEXT NOT NULL DEFAULT 'English'
                """
            )
        submission_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(assignment_submissions)")
        }
        if "feedback" not in submission_columns:
            connection.execute(
                "ALTER TABLE assignment_submissions ADD COLUMN feedback TEXT NOT NULL DEFAULT ''"
            )
        if "status" not in submission_columns:
            connection.execute(
                "ALTER TABLE assignment_submissions "
                "ADD COLUMN status TEXT NOT NULL DEFAULT 'submitted'"
            )

        classroom_resource_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(classroom_resources)")
        }
        classroom_resource_migrations = {
            "resource_type": "TEXT NOT NULL DEFAULT 'text'",
            "original_filename": "TEXT",
            "stored_path": "TEXT",
            "media_type": "TEXT",
            "size_bytes": "INTEGER NOT NULL DEFAULT 0",
        }
        for column, definition in classroom_resource_migrations.items():
            if column not in classroom_resource_columns:
                connection.execute(
                    f"ALTER TABLE classroom_resources ADD COLUMN {column} {definition}"
                )

        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS classroom_quizzes (
                id TEXT PRIMARY KEY,
                classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                teacher_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                topic TEXT NOT NULL,
                quiz_type TEXT NOT NULL DEFAULT 'daily'
                    CHECK (quiz_type IN ('daily', 'weekly', 'chapter', 'custom')),
                difficulty TEXT NOT NULL DEFAULT 'medium'
                    CHECK (difficulty IN ('easy', 'medium', 'hard')),
                question_format TEXT NOT NULL DEFAULT 'mcq'
                    CHECK (question_format IN (
                        'mcq', 'short_answer', 'long_answer', 'descriptive', 'problem_solving', 'mixed'
                    )),
                total_questions INTEGER NOT NULL CHECK (total_questions >= 0),
                passing_mark INTEGER NOT NULL CHECK (passing_mark >= 0),
                resource_ids_json TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'published', 'closed')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                published_at TEXT,
                closed_at TEXT
            );
            CREATE INDEX IF NOT EXISTS classroom_quizzes_classroom_idx
                ON classroom_quizzes(classroom_id, status, created_at);

            CREATE TABLE IF NOT EXISTS classroom_quiz_questions (
                id TEXT PRIMARY KEY,
                quiz_id TEXT NOT NULL REFERENCES classroom_quizzes(id) ON DELETE CASCADE,
                question_order INTEGER NOT NULL,
                question_text TEXT NOT NULL,
                question_type TEXT NOT NULL DEFAULT 'mcq'
                    CHECK (question_type IN (
                        'mcq', 'short_answer', 'long_answer', 'descriptive', 'problem_solving'
                    )),
                options_json TEXT NOT NULL DEFAULT '[]',
                correct_answer TEXT NOT NULL,
                explanation TEXT NOT NULL DEFAULT '',
                concept TEXT NOT NULL DEFAULT '',
                source_material_title TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS classroom_quiz_questions_quiz_idx
                ON classroom_quiz_questions(quiz_id, question_order);

            CREATE TABLE IF NOT EXISTS classroom_quiz_attempts (
                id TEXT PRIMARY KEY,
                quiz_id TEXT NOT NULL REFERENCES classroom_quizzes(id) ON DELETE CASCADE,
                classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                student_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                attempt_number INTEGER NOT NULL DEFAULT 1,
                score_count REAL NOT NULL,
                total_questions INTEGER NOT NULL,
                score_percentage REAL NOT NULL,
                passed INTEGER NOT NULL CHECK (passed IN (0, 1)),
                remediation_required INTEGER NOT NULL DEFAULT 0 CHECK (remediation_required IN (0, 1)),
                submitted_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS classroom_quiz_attempts_student_idx
                ON classroom_quiz_attempts(classroom_id, student_id, submitted_at);
            CREATE INDEX IF NOT EXISTS classroom_quiz_attempts_quiz_idx
                ON classroom_quiz_attempts(quiz_id, student_id);

            CREATE TABLE IF NOT EXISTS classroom_quiz_attempt_answers (
                id TEXT PRIMARY KEY,
                attempt_id TEXT NOT NULL REFERENCES classroom_quiz_attempts(id) ON DELETE CASCADE,
                question_id TEXT NOT NULL REFERENCES classroom_quiz_questions(id) ON DELETE CASCADE,
                student_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                concept TEXT NOT NULL DEFAULT '',
                student_answer TEXT NOT NULL,
                student_reasoning TEXT NOT NULL DEFAULT '',
                confidence_level TEXT,
                is_correct INTEGER NOT NULL CHECK (is_correct IN (0, 1)),
                score REAL NOT NULL CHECK (score BETWEEN 0 AND 1),
                reasoning_quality TEXT NOT NULL DEFAULT 'partial',
                feedback TEXT NOT NULL DEFAULT '',
                simple_explanation TEXT NOT NULL DEFAULT '',
                misconceptions_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS classroom_quiz_attempt_answers_attempt_idx
                ON classroom_quiz_attempt_answers(attempt_id);

            CREATE TABLE IF NOT EXISTS classroom_remediation_sessions (
                id TEXT PRIMARY KEY,
                classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                quiz_id TEXT NOT NULL REFERENCES classroom_quizzes(id) ON DELETE CASCADE,
                quiz_attempt_id TEXT NOT NULL REFERENCES classroom_quiz_attempts(id) ON DELETE CASCADE,
                student_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                session_mode TEXT NOT NULL DEFAULT 'remediation'
                    CHECK (session_mode IN ('remediation', 'voluntary_improvement')),
                weak_concepts_json TEXT NOT NULL DEFAULT '[]',
                explanation_text TEXT NOT NULL DEFAULT '',
                material_examples_json TEXT NOT NULL DEFAULT '[]',
                practice_questions_json TEXT NOT NULL DEFAULT '[]',
                reassessment_questions_json TEXT NOT NULL DEFAULT '[]',
                reassessment_score REAL,
                reassessment_passed INTEGER CHECK (reassessment_passed IN (0, 1) OR reassessment_passed IS NULL),
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'practice_completed', 'reassessment_ready', 'completed')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT
            );
            CREATE INDEX IF NOT EXISTS classroom_remediation_student_idx
                ON classroom_remediation_sessions(classroom_id, student_id, created_at);

            CREATE TABLE IF NOT EXISTS teacher_alerts (
                id TEXT PRIMARY KEY,
                teacher_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                classroom_id TEXT NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                student_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                alert_type TEXT NOT NULL CHECK (
                    alert_type IN (
                        'repeated_quiz_failure',
                        'persistent_concept_struggle',
                        'reassessment_failure',
                        'low_improvement'
                    )
                ),
                concept TEXT NOT NULL DEFAULT '',
                reason TEXT NOT NULL,
                severity TEXT NOT NULL DEFAULT 'medium'
                    CHECK (severity IN ('low', 'medium', 'high', 'critical')),
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'acknowledged', 'resolved')),
                support_notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                acknowledged_at TEXT,
                resolved_at TEXT
            );
            CREATE INDEX IF NOT EXISTS teacher_alerts_teacher_idx
                ON teacher_alerts(teacher_id, status, classroom_id);

            CREATE TABLE IF NOT EXISTS quiz_question_localizations (
                question_id TEXT NOT NULL REFERENCES classroom_quiz_questions(id) ON DELETE CASCADE,
                language TEXT NOT NULL,
                source_hash TEXT NOT NULL,
                localized_question TEXT NOT NULL,
                localized_options_json TEXT NOT NULL DEFAULT '[]',
                localized_concept TEXT NOT NULL DEFAULT '',
                localized_quiz_title TEXT NOT NULL DEFAULT '',
                localized_quiz_topic TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                PRIMARY KEY (question_id, language)
            );
            """
        )
        quiz_attempt_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(classroom_quiz_attempts)")
        }
        if "language" not in quiz_attempt_columns:
            connection.execute(
                "ALTER TABLE classroom_quiz_attempts ADD COLUMN language TEXT NOT NULL DEFAULT 'English'"
            )

        remediation_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(classroom_remediation_sessions)")
        }
        remediation_migrations = {
            "language": "TEXT NOT NULL DEFAULT 'English'",
            "learning_gap_explanation": "TEXT NOT NULL DEFAULT ''",
            "concept_revision_json": "TEXT NOT NULL DEFAULT '[]'",
            "reassessment_instructions": "TEXT NOT NULL DEFAULT ''",
        }
        for column, definition in remediation_migrations.items():
            if column not in remediation_columns:
                connection.execute(
                    f"ALTER TABLE classroom_remediation_sessions ADD COLUMN {column} {definition}"
                )
