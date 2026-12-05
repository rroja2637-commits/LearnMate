# Testing

Run the backend tests from the project root:

```powershell
python -m pytest
```

Tests use a temporary SQLite database and temporary upload directory. They cover account registration/login, session revocation, per-user ownership boundaries, material text extraction/storage and validation, persistent records, communication-preference validation/persistence/isolation, a persisted general tutor conversation created without a subject or upload, and application of saved step-by-step/interactive/simple-language preferences to tutor instructions. They also cover learning-session creation/finish/history, assessment-history empty states, adaptive calculations, and clear AI-not-configured errors. They do not call OpenAI.

Automated tests use temporary data and mocked AI responses; they do not call an external provider. Historical OpenAI checks returned HTTP 429, but the current local provider is Gemini and the successful live checks are recorded below. The Gemini key is never printed. The latest full backend suite passed 41 tests; the adapter's JSON-mode input requirement, provider errors, and Tutor resource extraction behavior are covered. Browser inspection confirmed the Tutor resource controls render in the live app, but no upload was submitted in an existing authenticated session. Actual microphone capture and generated AI speech output were not exercised.

Browser voice verification must be done on the target device with explicit user permission. `SpeechRecognition` has limited browser availability and may use a server-based recognition provider; microphone denial should leave text input usable. Speech synthesis depends on installed browser/device voices and language coverage. No microphone or speaker data is stored by LearnMate.

## 2026-12-05 frontend and workflow verification

- Latest suite: `30 passed`.
- Added regressions for practice question creation when a topic has no readable material and for classroom resources, assignments, student submissions, and teacher feedback.
- JavaScript syntax: PASS for `frontend/app.js` and `frontend/landing.js`.
- Python compilation: PASS for backend modules.
- Backend health: PASS at `http://127.0.0.1:8000/api/health`.
- Gemini configuration status: PASS; configured provider/model returned without exposing a key.
- Real Gemini tutor smoke test in a temporary database: PASS at HTTP 201 with an assistant response.
- Real Gemini practice smoke test in temporary data: upload HTTP 201, question generation HTTP 201, answer evaluation HTTP 200, attempt saved confirmed.
- Browser verification: **NOT TESTED**. No browser automation tool is available. Manual browser checks remain required for landing, auth, onboarding, classroom, practice, tutor, logout, refresh, and responsive flows.

## 2026-12-05 AI Tutor two-mode verification

- Full suite: 33 passed.
- General tutor chat without uploaded or classroom material: PASS with mocked provider tests and real Gemini smoke verification.
- Personal-material tutor chat: PASS with owned-material context tests and real Gemini smoke verification.
- Classroom-resource tutor chat: PASS for authorized student membership; outsider resource conversation creation returned 404.
- Real Gemini general mode: HTTP 201, assistant response present.
- Real Gemini personal-material mode: HTTP 201, assistant response present.
- Browser verification: NOT TESTED.

## Tutor study-resource upload update

- Latest backend suite after the Tutor resource changes: 41 passed.
- Covered pasted-text-compatible `/api/materials` persistence, image and scanned-PDF extraction handoff, supported MIME types, Gemini request-part construction, and no-save behavior when extraction fails.
- Real Gemini smoke checks on synthetic content extracted the expected text from a PNG and an image-only PDF. A temporary authenticated `POST /api/materials` image upload returned HTTP 201 and the expected extracted text was confirmed in temporary SQLite data.
- Browser verification: Tutor resource controls and visual layout were inspected in the running app at desktop and 360px viewport widths. No horizontal overflow was present; the two desktop resource forms fit within the panel. No upload was submitted in the existing authenticated browser session, so the end-to-end UI submit flow remains unverified.
- JavaScript syntax, Python compilation, and API health (`/api/health` returned `{"status":"ok"}`) passed after the server restart.
