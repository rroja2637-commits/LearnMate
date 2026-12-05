"""Reusable multilingual language & AI service for LearnMate.

Supports 8 languages with full Unicode and RTL metadata:
1. English
2. Kannada (ಕನ್ನಡ)
3. Hindi (हिन्दी)
4. Tamil (தமிழ்)
5. Telugu (తెలుగు)
6. Malayalam (മലയാളം)
7. Marathi (मराठी)
8. Urdu (اردو)
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from fastapi import HTTPException

from backend.ai import AIServiceError


@dataclass(frozen=True)
class LanguageSpec:
    name: str
    native_name: str
    display_name: str
    tag: str
    short_code: str
    direction: str  # "ltr" or "rtl"

    def to_dict(self) -> dict[str, str]:
        return {
            "name": self.name,
            "native_name": self.native_name,
            "display_name": self.display_name,
            "tag": self.tag,
            "short_code": self.short_code,
            "direction": self.direction,
        }


SUPPORTED_LANGUAGES: tuple[LanguageSpec, ...] = (
    LanguageSpec("English", "English", "English", "en-IN", "en", "ltr"),
    LanguageSpec("Kannada", "ಕನ್ನಡ", "Kannada (ಕನ್ನಡ)", "kn-IN", "kn", "ltr"),
    LanguageSpec("Hindi", "हिन्दी", "Hindi (हिन्दी)", "hi-IN", "hi", "ltr"),
    LanguageSpec("Tamil", "தமிழ்", "Tamil (தமிழ்)", "ta-IN", "ta", "ltr"),
    LanguageSpec("Telugu", "తెలుగు", "Telugu (తెలుగు)", "te-IN", "te", "ltr"),
    LanguageSpec("Malayalam", "മലയാളം", "Malayalam (മലയാളം)", "ml-IN", "ml", "ltr"),
    LanguageSpec("Marathi", "मराठी", "Marathi (मराठी)", "mr-IN", "mr", "ltr"),
    LanguageSpec("Urdu", "اردو", "Urdu (اردو)", "ur-IN", "ur", "rtl"),
)

DEFAULT_LANGUAGE = SUPPORTED_LANGUAGES[0]

_LANGUAGE_LOOKUP: dict[str, LanguageSpec] = {}
for _spec in SUPPORTED_LANGUAGES:
    for _alias in (
        _spec.name,
        _spec.native_name,
        _spec.display_name,
        _spec.tag,
        _spec.short_code,
    ):
        _LANGUAGE_LOOKUP[_alias.casefold()] = _spec
_LANGUAGE_LOOKUP["en-us"] = DEFAULT_LANGUAGE
_LANGUAGE_LOOKUP["en-gb"] = DEFAULT_LANGUAGE
_LANGUAGE_LOOKUP["ur-pk"] = _LANGUAGE_LOOKUP["urdu"]
_LANGUAGE_LOOKUP["हिंदी"] = _LANGUAGE_LOOKUP["hindi"]


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def list_supported_languages() -> list[dict[str, str]]:
    return [spec.to_dict() for spec in SUPPORTED_LANGUAGES]


def resolve_language(value: str | None, *, strict: bool = False) -> LanguageSpec:
    raw = (value or "").strip()
    if not raw:
        if strict:
            raise ValueError("Language cannot be blank.")
        return DEFAULT_LANGUAGE
    matched = _LANGUAGE_LOOKUP.get(raw.casefold())
    if matched is not None:
        return matched
    # Handle "Kannada (ಕನ್ನಡ)" or "Urdu - اردو" variants
    prefix = re.split(r"[\s(\[]+", raw, maxsplit=1)[0].strip().casefold()
    matched = _LANGUAGE_LOOKUP.get(prefix)
    if matched is not None:
        return matched
    if strict:
        allowed = ", ".join(spec.name for spec in SUPPORTED_LANGUAGES)
        raise ValueError(f"Unsupported language '{raw}'. Supported languages: {allowed}.")
    return DEFAULT_LANGUAGE


def detect_language(text: str | None, preferred_hint: str | None = None) -> str:
    """Identify the primary script/language of input text among the 8 supported languages."""
    sample = (text or "").strip()
    if not sample:
        return resolve_language(preferred_hint).name

    counts = {
        "Kannada": 0,
        "Tamil": 0,
        "Telugu": 0,
        "Malayalam": 0,
        "Urdu": 0,
        "Devanagari": 0,
        "Latin": 0,
    }
    for ch in sample:
        code = ord(ch)
        if 0x0C80 <= code <= 0x0CFF:
            counts["Kannada"] += 1
        elif 0x0B80 <= code <= 0x0BFF:
            counts["Tamil"] += 1
        elif 0x0C00 <= code <= 0x0C7F:
            counts["Telugu"] += 1
        elif 0x0D00 <= code <= 0x0D7F:
            counts["Malayalam"] += 1
        elif (
            0x0600 <= code <= 0x06FF
            or 0x0750 <= code <= 0x077F
            or 0xFB50 <= code <= 0xFDFF
            or 0xFE70 <= code <= 0xFEFF
        ):
            counts["Urdu"] += 1
        elif 0x0900 <= code <= 0x097F:
            counts["Devanagari"] += 1
        elif (0x0041 <= code <= 0x005A) or (0x0061 <= code <= 0x007A):
            counts["Latin"] += 1

    best_script = max(counts, key=lambda key: counts[key])
    if counts[best_script] == 0:
        return resolve_language(preferred_hint).name

    if best_script in {"Kannada", "Tamil", "Telugu", "Malayalam", "Urdu"}:
        return best_script

    if best_script == "Devanagari":
        # Distinguish Marathi vs Hindi using Marathi-specific character 'ळ' or common lexical markers
        marathi_markers = ("ळ", "आहे", "आहेत", "नाही", "काय", "कसे", "माझे", "तुम्ही", "आणि", "मध्ये", "मराठी")
        hindi_markers = ("है", "हैं", "नहीं", "क्या", "कैसे", "मेरा", "आप", "और", "में", "हिन्दी", "हिंदी")
        marathi_hits = sum(1 for marker in marathi_markers if marker in sample)
        hindi_hits = sum(1 for marker in hindi_markers if marker in sample)
        if marathi_hits > hindi_hits:
            return "Marathi"
        if hindi_hits > marathi_hits:
            return "Hindi"
        hint_spec = resolve_language(preferred_hint)
        if hint_spec.name in {"Marathi", "Hindi"}:
            return hint_spec.name
        return "Hindi"

    return "English"


def get_user_preferred_language(
    connection: sqlite3.Connection, user_id: str
) -> LanguageSpec:
    profile_row = connection.execute(
        "SELECT preferred_language FROM student_profiles WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    if profile_row and (profile_row["preferred_language"] or "").strip():
        resolved = resolve_language(profile_row["preferred_language"])
        if resolved.name != "English" or profile_row["preferred_language"].strip().casefold() == "english":
            # Also check communication_preferences if student_profiles only has default 'English'
            if resolved.name != "English":
                return resolved

    comm_row = connection.execute(
        "SELECT output_language FROM communication_preferences WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    if comm_row and (comm_row["output_language"] or "").strip():
        return resolve_language(comm_row["output_language"])

    if profile_row and (profile_row["preferred_language"] or "").strip():
        return resolve_language(profile_row["preferred_language"])
    return DEFAULT_LANGUAGE


def save_user_preferred_language(
    connection: sqlite3.Connection,
    user_id: str,
    language_value: str,
    *,
    user_role: str = "student",
    sync_input_language: bool = False,
) -> LanguageSpec:
    spec = resolve_language(language_value, strict=True)
    now = _iso_now()

    if user_role == "student":
        connection.execute(
            """
            INSERT INTO student_profiles(
                user_id, preferred_language, onboarding_completed, onboarding_skipped, updated_at
            ) VALUES (?, ?, 0, 0, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                preferred_language = excluded.preferred_language,
                updated_at = excluded.updated_at
            """,
            (user_id, spec.name, now),
        )
    elif user_role == "teacher":
        connection.execute(
            """
            INSERT INTO teacher_profiles(
                user_id, preferred_language, onboarding_completed, onboarding_skipped, updated_at
            ) VALUES (?, ?, 0, 0, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                preferred_language = excluded.preferred_language,
                updated_at = excluded.updated_at
            """,
            (user_id, spec.name, now),
        )

    existing_comm = connection.execute(
        "SELECT input_language FROM communication_preferences WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    input_lang = (
        spec.tag
        if sync_input_language or existing_comm is None
        else existing_comm["input_language"]
    )
    connection.execute(
        """
        INSERT INTO communication_preferences(
            user_id, communication_profile, input_modes_json, output_modes_json,
            learning_styles_json, input_language, output_language, speech_rate,
            caption_size, simple_language, high_contrast, updated_at
        ) VALUES (?, 'custom', '["text"]', '["written","captions"]', '["step_by_step"]', ?, ?, 1.0, 'medium', 0, 0, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            output_language = excluded.output_language,
            input_language = excluded.input_language,
            updated_at = excluded.updated_at
        """,
        (user_id, input_lang, spec.tag, now),
    )
    return spec


def resolve_effective_language(
    connection: sqlite3.Connection,
    user_id: str,
    requested_language: str | None = None,
) -> LanguageSpec:
    if requested_language is not None and requested_language.strip():
        return resolve_language(requested_language)
    return get_user_preferred_language(connection, user_id)


def _language_directive(spec: LanguageSpec) -> str:
    if spec.name == "English":
        return "Write all student-facing text in clear, natural English."
    return (
        f"Write all student-facing text in natural, accurate {spec.display_name} using proper Unicode script "
        f"({spec.native_name}). Preserve mathematical formulas, numbers, symbols, units, and keep essential "
        "technical terms recognizable (for example, by keeping the standard technical term in parentheses if helpful). "
        "Do not fabricate facts and remain grounded in the provided educational material."
    )


def _quiz_question_source_hash(question: dict[str, Any], title: str, topic: str) -> str:
    payload = json.dumps(
        {
            "title": title,
            "topic": topic,
            "question_text": question.get("question_text", ""),
            "options": question.get("options", []),
            "concept": question.get("concept", ""),
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def localize_classroom_quiz(
    connection: sqlite3.Connection,
    quiz_payload: dict[str, Any],
    target_language: LanguageSpec,
    ai_caller: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    """Localize quiz questions and options into the student's preferred language.

    Preserves canonical `option_values` for MCQ so underlying grading logic stays untouched.
    Falls back cleanly to original text if AI localization is unavailable or invalid.
    """
    questions = list(quiz_payload.get("questions") or [])
    orig_title = str(quiz_payload.get("title") or "")
    orig_topic = str(quiz_payload.get("topic") or "")

    quiz_payload["original_title"] = orig_title
    quiz_payload["original_topic"] = orig_topic
    quiz_payload["language"] = target_language.name
    quiz_payload["language_tag"] = target_language.tag
    quiz_payload["text_direction"] = target_language.direction
    quiz_payload["localization_fallback"] = False

    if not questions or target_language.name == "English":
        for q in questions:
            q["original_question_text"] = q.get("question_text", "")
            q["original_concept"] = q.get("concept", "")
            q["option_values"] = list(q.get("options") or [])
        return quiz_payload

    cached_by_qid: dict[str, dict[str, Any]] = {}
    missing_items: list[dict[str, Any]] = []
    hashes_by_qid: dict[str, str] = {}

    for q in questions:
        qid = q["id"]
        src_hash = _quiz_question_source_hash(q, orig_title, orig_topic)
        hashes_by_qid[qid] = src_hash
        row = connection.execute(
            """
            SELECT * FROM quiz_question_localizations
            WHERE question_id = ? AND language = ? AND source_hash = ?
            """,
            (qid, target_language.name, src_hash),
        ).fetchone()
        if row is not None:
            cached_opts = json.loads(row["localized_options_json"] or "[]")
            orig_opts = list(q.get("options") or [])
            if q.get("question_type") != "mcq" or len(cached_opts) == len(orig_opts):
                cached_by_qid[qid] = {
                    "question_text": row["localized_question"],
                    "options": cached_opts,
                    "concept": row["localized_concept"] or q.get("concept", ""),
                    "quiz_title": row["localized_quiz_title"] or orig_title,
                    "quiz_topic": row["localized_quiz_topic"] or orig_topic,
                }
                continue
        missing_items.append(
            {
                "question_id": qid,
                "question_text": q.get("question_text", ""),
                "question_type": q.get("question_type", "mcq"),
                "options": list(q.get("options") or []),
                "concept": q.get("concept", ""),
            }
        )

    fallback_used = False
    if missing_items:
        instructions = (
            f"Translate the following classroom quiz title, topic, questions, concepts, and MCQ options into "
            f"{target_language.display_name} ({target_language.native_name}). "
            "RULES: "
            "1. Preserve the exact educational meaning and difficulty of every question. "
            "2. For MCQ questions, translate every option accurately in the EXACT same order (same array length) so each option corresponds 1-to-1 with its original option. "
            "3. Keep mathematical expressions, formulas, symbols, units, and numbers unchanged and accurate. "
            "4. Keep essential technical terms recognizable (you may include the original English technical term in parentheses after the translated term when helpful). "
            "5. Return JSON with 'quiz_title' (string), 'quiz_topic' (string), and 'questions' (array of objects with "
            "'question_id', 'question_text', 'options' (array of strings matching original option count), and 'concept')."
        )
        try:
            ai_res = ai_caller(
                instructions,
                {
                    "task": "localize_quiz",
                    "target_language": target_language.name,
                    "target_language_native": target_language.native_name,
                    "quiz_title": orig_title,
                    "quiz_topic": orig_topic,
                    "questions": missing_items,
                },
            )
            loc_title = str(ai_res.get("quiz_title") or orig_title).strip() or orig_title
            loc_topic = str(ai_res.get("quiz_topic") or orig_topic).strip() or orig_topic
            raw_qs = ai_res.get("questions") if isinstance(ai_res, dict) else None
            loc_map = {
                str(item.get("question_id")): item
                for item in (raw_qs or [])
                if isinstance(item, dict) and item.get("question_id")
            }
            now = _iso_now()
            for item in missing_items:
                qid = item["question_id"]
                loc = loc_map.get(qid)
                orig_opts = item["options"]
                if not loc:
                    fallback_used = True
                    continue
                loc_q_text = str(loc.get("question_text") or "").strip()
                loc_concept = str(loc.get("concept") or item["concept"]).strip() or item["concept"]
                raw_opts = loc.get("options") if isinstance(loc.get("options"), list) else []
                loc_opts = [str(o).strip() for o in raw_opts if str(o).strip()]
                if not loc_q_text or (item["question_type"] == "mcq" and len(loc_opts) != len(orig_opts)):
                    fallback_used = True
                    continue
                if item["question_type"] != "mcq":
                    loc_opts = []
                cached_by_qid[qid] = {
                    "question_text": loc_q_text,
                    "options": loc_opts,
                    "concept": loc_concept,
                    "quiz_title": loc_title,
                    "quiz_topic": loc_topic,
                }
                connection.execute(
                    """
                    INSERT INTO quiz_question_localizations(
                        question_id, language, source_hash, localized_question,
                        localized_options_json, localized_concept,
                        localized_quiz_title, localized_quiz_topic, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(question_id, language) DO UPDATE SET
                        source_hash = excluded.source_hash,
                        localized_question = excluded.localized_question,
                        localized_options_json = excluded.localized_options_json,
                        localized_concept = excluded.localized_concept,
                        localized_quiz_title = excluded.localized_quiz_title,
                        localized_quiz_topic = excluded.localized_quiz_topic,
                        created_at = excluded.created_at
                    """,
                    (
                        qid,
                        target_language.name,
                        hashes_by_qid[qid],
                        loc_q_text,
                        json.dumps(loc_opts, ensure_ascii=False),
                        loc_concept,
                        loc_title,
                        loc_topic,
                        now,
                    ),
                )
        except Exception:
            fallback_used = True

    localized_title = orig_title
    localized_topic = orig_topic
    for q in questions:
        orig_opts = list(q.get("options") or [])
        q["original_question_text"] = q.get("question_text", "")
        q["original_concept"] = q.get("concept", "")
        q["option_values"] = orig_opts
        loc = cached_by_qid.get(q["id"])
        if loc:
            q["question_text"] = loc["question_text"]
            q["options"] = loc["options"] if q.get("question_type") == "mcq" else []
            q["concept"] = loc["concept"]
            localized_title = loc.get("quiz_title") or localized_title
            localized_topic = loc.get("quiz_topic") or localized_topic
        else:
            fallback_used = True

    quiz_payload["title"] = localized_title
    quiz_payload["topic"] = localized_topic
    quiz_payload["localization_fallback"] = fallback_used
    return quiz_payload


def resolve_localized_mcq_answer(
    connection: sqlite3.Connection,
    *,
    question_id: str,
    original_options: list[str],
    submitted_answer: str,
    language_name: str,
) -> str:
    """Map a localized MCQ answer (or letter A/B/C/D) back to the canonical option."""
    ans = submitted_answer.strip()
    if not ans:
        return ans
    for opt in original_options:
        if opt.strip().casefold() == ans.casefold():
            return opt

    rows = connection.execute(
        """
        SELECT localized_options_json FROM quiz_question_localizations
        WHERE question_id = ? AND (language = ? OR 1=1)
        ORDER BY CASE WHEN language = ? THEN 0 ELSE 1 END
        """,
        (question_id, language_name, language_name),
    ).fetchall()
    for row in rows:
        loc_opts = json.loads(row["localized_options_json"] or "[]")
        if len(loc_opts) == len(original_options):
            for idx, loc_opt in enumerate(loc_opts):
                if str(loc_opt).strip().casefold() == ans.casefold():
                    return original_options[idx]

    letter_map = {"a": 0, "b": 1, "c": 2, "d": 3}
    cleaned = ans.lower().replace("option", "").strip().rstrip(").:")
    if cleaned in letter_map and letter_map[cleaned] < len(original_options):
        return original_options[letter_map[cleaned]]
    return ans


def evaluate_classroom_quiz_answers(
    *,
    quiz_meta: dict[str, Any],
    materials_ctx: list[dict[str, str]],
    eval_items: list[dict[str, Any]],
    target_language: LanguageSpec,
    ai_caller: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], bool]:
    """Evaluate student quiz answers and generate rich educational explanations in target_language."""
    instructions = (
        "Evaluate each student quiz answer and reasoning against the expected answer and classroom study materials. "
        "The student may have answered or reasoned in the target language or English; understand their meaning accurately. "
        f"{_language_directive(target_language)} "
        "Do NOT merely output generic translated phrases — generate meaningful educational explanations in the target language: "
        "(1) state clearly whether the answer is correct or incorrect, "
        "(2) explain WHY the correct answer is right, "
        "(3) if incorrect or partially correct, explain WHY the student's answer is wrong, "
        "(4) evaluate the student's reasoning, "
        "(5) identify any misconceptions clearly, and "
        "(6) give a simple, understandable explanation and concrete example grounded in the study materials where useful. "
        "Return JSON with an 'evaluations' array containing one object per question_id with: "
        "'question_id' (string), 'is_correct' (boolean), 'score' (number 0 to 1), "
        "'reasoning_quality' ('missing'|'incorrect'|'weak'|'partial'|'strong'), "
        "'feedback' (string), 'simple_explanation' (string), 'reasoning_evaluation' (string), "
        "'example' (string), and 'misconceptions' (array of strings)."
    )
    try:
        ai_eval = ai_caller(
            instructions,
            {
                "quiz": quiz_meta,
                "study_materials": materials_ctx,
                "items": eval_items,
                "language": target_language.name,
                "language_native": target_language.native_name,
            },
        )
        raw_evals = ai_eval.get("evaluations") if isinstance(ai_eval, dict) else None
        if isinstance(raw_evals, list) and raw_evals:
            eval_by_qid = {
                str(e.get("question_id")): e
                for e in raw_evals
                if isinstance(e, dict) and e.get("question_id")
            }
            if all(item["question_id"] in eval_by_qid for item in eval_items):
                return eval_by_qid, False
    except (AIServiceError, HTTPException):
        # Allow deterministic fallback if all questions are MCQs
        if not all(item.get("question_type") == "mcq" for item in eval_items):
            raise

    if not all(item.get("question_type") == "mcq" for item in eval_items):
        # Caller handles invalid AI evaluation for non-MCQ when AI didn't cover every question
        return {}, True

    fallback_evals: dict[str, dict[str, Any]] = {}
    for item in eval_items:
        ans = str(item.get("student_answer", "")).strip()
        exp = str(item.get("expected_answer", "")).strip()
        is_correct = ans.casefold() == exp.casefold()
        ref_expl = str(item.get("reference_explanation", "")).strip()
        fallback_evals[item["question_id"]] = {
            "question_id": item["question_id"],
            "is_correct": is_correct,
            "score": 1.0 if is_correct else 0.0,
            "reasoning_quality": "partial" if item.get("student_reasoning") else "missing",
            "feedback": (
                f"Correct ({exp})."
                if is_correct
                else f"Incorrect. Expected answer: {exp}."
            ),
            "simple_explanation": ref_expl or f"Correct answer: {exp}.",
            "reasoning_evaluation": (
                "Reasoning recorded." if item.get("student_reasoning") else "No reasoning provided."
            ),
            "example": "",
            "misconceptions": [] if is_correct else [f"Review {item.get('concept', 'this concept')}"],
        }
    return fallback_evals, True


def generate_remediation_content(
    *,
    quiz_title: str,
    quiz_topic: str,
    target_concepts: list[str],
    session_mode: str,
    materials_ctx: list[dict[str, str]],
    target_language: LanguageSpec,
    ai_caller: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    """Generate personalized remediation/enrichment content in target_language."""
    mode_prompt = (
        "The student scored below the passing mark on a classroom quiz. Provide personalized remediation: "
        "explain the learning gaps clearly, explain the difficult concepts in simple language, include a structured "
        "concept revision summary, concrete examples grounded in the classroom study materials, reassessment instructions, "
        "and create 2 targeted practice questions each with a helpful hint."
        if session_mode == "remediation"
        else "The student passed the quiz and clicked 'I want to improve more'. Provide deeper enrichment: "
        "clarify subtle connections in simple language, provide concept revision highlights, share rich examples from "
        "the classroom study materials, reassessment instructions, and create 2 stretch application practice questions each with a hint."
    )
    instructions = (
        f"{mode_prompt} {_language_directive(target_language)} "
        "Return JSON with: "
        "'explanation_text' (string: clear remediation explanation), "
        "'learning_gap_explanation' (string: why these concepts matter and what gaps to address), "
        "'concept_revision' (array of 2-4 concise revision takeaways), "
        "'reassessment_instructions' (string: encouraging instructions for completing practice and reassessment), "
        "'material_examples' (array of 2-3 concrete examples grounded in the study materials), "
        "and 'practice_questions' (array of 2 objects with 'concept', 'question', 'question_type' "
        "('mcq'|'short_answer'|'problem_solving'), 'options' (4 choices if mcq else []), 'hint' (string), "
        "'expected_answer', 'explanation')."
    )
    return ai_caller(
        instructions,
        {
            "quiz_title": quiz_title,
            "topic": quiz_topic,
            "target_concepts": target_concepts,
            "session_mode": session_mode,
            "study_materials": materials_ctx,
            "language": target_language.name,
            "language_native": target_language.native_name,
        },
    )


def evaluate_remediation_practice(
    *,
    concept: str,
    question: str,
    question_type: str,
    expected_answer: str,
    student_answer: str,
    student_reasoning: str,
    materials_ctx: list[dict[str, str]],
    target_language: LanguageSpec,
    ai_caller: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    instructions = (
        "Evaluate the student's remediation practice answer and reasoning against the expected answer and "
        "classroom study materials. "
        f"{_language_directive(target_language)} "
        "Explain clearly whether the answer is correct or incorrect, why it is right or wrong, evaluate the student's "
        "reasoning, identify any misconceptions, and provide a simple explanation with an example where useful. "
        "Return JSON with: 'is_correct' (boolean), 'score' (0 to 1), "
        "'reasoning_quality' ('missing'|'incorrect'|'weak'|'partial'|'strong'), "
        "'feedback' (string), and 'simple_explanation' (string)."
    )
    return ai_caller(
        instructions,
        {
            "concept": concept,
            "question": question,
            "question_type": question_type,
            "expected_answer": expected_answer,
            "student_answer": student_answer,
            "student_reasoning": student_reasoning,
            "study_materials": materials_ctx,
            "language": target_language.name,
            "language_native": target_language.native_name,
        },
    )


def generate_reassessment_questions(
    *,
    weak_concepts: list[str],
    materials_ctx: list[dict[str, str]],
    target_language: LanguageSpec,
    ai_caller: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    instructions = (
        "Generate 2 fresh reassessment questions grounded in the classroom study materials to verify whether "
        "the student now understands the target concepts. "
        f"{_language_directive(target_language)} "
        "Return JSON with 'reassessment_instructions' (string) and 'questions' array; each item has "
        "'concept', 'question', 'question_type' ('mcq'|'short_answer'|'problem_solving'), "
        "'options' (4 options if mcq else []), 'expected_answer', and 'explanation'."
    )
    return ai_caller(
        instructions,
        {
            "target_concepts": weak_concepts,
            "study_materials": materials_ctx,
            "language": target_language.name,
            "language_native": target_language.native_name,
        },
    )


def evaluate_reassessment_answers(
    *,
    items: list[dict[str, Any]],
    materials_ctx: list[dict[str, str]],
    target_language: LanguageSpec,
    ai_caller: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    instructions = (
        "Evaluate the student's reassessment answers and reasoning against the expected answers and classroom "
        "study materials. "
        f"{_language_directive(target_language)} "
        "Explain why each answer is correct or incorrect, evaluate reasoning, and give a simple explanation. "
        "Return JSON with 'evaluations': array of {question_id, is_correct, score (0 to 1), "
        "feedback, simple_explanation}."
    )
    return ai_caller(
        instructions,
        {
            "items": items,
            "study_materials": materials_ctx,
            "language": target_language.name,
            "language_native": target_language.native_name,
        },
    )


def generate_tutor_response(
    *,
    learning_mode: str,
    subject_name: str,
    topic_name: str,
    topic_description: str,
    study_notes: list[dict[str, str]],
    recent_conversation: list[dict[str, Any]],
    student_message: str,
    target_language: LanguageSpec,
    simple_language: bool,
    learning_styles: list[str],
    ai_caller: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    detected_input_lang = detect_language(student_message, preferred_hint=target_language.name)
    tutor_instructions = (
        "You are a patient learning companion. Explain concepts in simple language, ask "
        "guiding questions, and adapt explanations to the learner's prior answers. Use the "
        "provided notes when relevant. If notes are absent or do not answer the question, "
        "you may use general educational knowledge, but clearly say when the explanation "
        "is based on general knowledge rather than the uploaded material. Never invent "
        "document citations. "
        f"Reply in {target_language.display_name} ({target_language.native_name}). "
        f"The student's message appears to be written in {detected_input_lang}; understand their question fully, "
        "explain difficult technical concepts using simple language with relevant examples, preserve technical and "
        "mathematical accuracy, and provide a natural follow-up question in the same target language. "
        "Return JSON with 'answer' and 'follow_up_question'."
    )
    if simple_language:
        tutor_instructions += " Prefer short sentences and define technical terms."
    if "step_by_step" in learning_styles:
        tutor_instructions += " Explain reasoning as clear, ordered steps."
    if "interactive" in learning_styles:
        tutor_instructions += " Ask one focused check-for-understanding question when appropriate."

    result = ai_caller(
        tutor_instructions,
        {
            "learning_mode": learning_mode,
            "subject": subject_name,
            "topic": {
                "name": topic_name,
                "description": topic_description,
            },
            "study_notes": study_notes,
            "recent_conversation": recent_conversation,
            "student_message": student_message,
            "detected_input_language": detected_input_lang,
            "language": target_language.name,
            "language_native": target_language.native_name,
        },
    )
    return {
        "answer": str(result.get("answer", "")).strip(),
        "follow_up_question": str(result.get("follow_up_question", "")).strip(),
        "detected_input_language": detected_input_lang,
        "response_language": target_language.name,
    }


def explain_classroom_resource(
    *,
    title: str,
    extracted_text: str,
    question: str | None,
    target_language: LanguageSpec,
    ai_caller: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    """Generate a clear explanation in target_language grounded in a classroom PDF/resource."""
    clean_text = (extracted_text or "").strip()
    if not clean_text:
        return {
            "title": title,
            "language": target_language.name,
            "language_tag": target_language.tag,
            "text_direction": target_language.direction,
            "explanation": f"No readable text was extracted from '{title}' for AI explanation.",
            "key_concepts": [],
            "examples": [],
            "fallback": True,
        }

    instructions = (
        "You are an educational tutor explaining a classroom study resource (such as a teacher-uploaded PDF) "
        f"in {target_language.display_name} ({target_language.native_name}). "
        "Ground your explanation strictly in the supplied resource text. Do not invent facts outside the document. "
        "Explain difficult concepts simply, preserve formulas and technical terms accurately, and include relevant examples "
        "from the document. "
        "Return JSON with: 'explanation' (string), 'key_concepts' (array of 3-5 strings), and 'examples' (array of 1-3 strings)."
    )
    try:
        res = ai_caller(
            instructions,
            {
                "task": "explain_resource",
                "resource_title": title,
                "resource_text": clean_text[:30_000],
                "student_question": (question or "").strip(),
                "language": target_language.name,
                "language_native": target_language.native_name,
            },
        )
        explanation = str(res.get("explanation") or "").strip()
        if explanation:
            key_concepts = [
                str(item).strip()
                for item in (res.get("key_concepts") or [])
                if str(item).strip()
            ][:6]
            examples = [
                str(item).strip()
                for item in (res.get("examples") or [])
                if str(item).strip()
            ][:4]
            return {
                "title": title,
                "language": target_language.name,
                "language_tag": target_language.tag,
                "text_direction": target_language.direction,
                "explanation": explanation,
                "key_concepts": key_concepts,
                "examples": examples,
                "fallback": False,
            }
    except (AIServiceError, HTTPException):
        pass

    # Graceful fallback if AI is unavailable
    excerpt = clean_text[:800] + ("..." if len(clean_text) > 800 else "")
    return {
        "title": title,
        "language": target_language.name,
        "language_tag": target_language.tag,
        "text_direction": target_language.direction,
        "explanation": excerpt,
        "key_concepts": [],
        "examples": [],
        "fallback": True,
    }
