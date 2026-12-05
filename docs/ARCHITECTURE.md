# Architecture

## Current development architecture

- **Frontend:** static HTML, CSS, and browser JavaScript in `frontend/`. It calls the backend using same-origin cookies and JSON/multipart HTTP APIs.
- **Backend:** FastAPI ASGI application in `backend/main.py`; request schemas and ownership checks are enforced at the API boundary.
- **Authentication:** passwords are salted and hashed with PBKDF2-HMAC-SHA256. Sessions use cryptographically random opaque tokens; only SHA-256 token digests are stored in the database. The browser cookie is HttpOnly, SameSite=Lax, and Secure in production mode.
- **Database:** SQLite for local development at `backend/data/learnmate.sqlite3`, with foreign keys and per-user ownership columns. No sample student data is seeded.
- **Communication preferences:** An account-owned SQLite record stores independent preferred input/output methods, language choices, learning approach, speech rate, caption size, simple-language preference, and contrast preference. Defaults are returned without creating profile data until the user saves changes; an additive schema check preserves existing preference rows.
- **Uploads:** private local files in `backend/data/uploads/<user-id>/`; metadata and extracted text are stored in SQLite. Names on disk are generated UUIDs rather than user-supplied paths.
- **AI provider:** OpenAI Responses API using `gpt-6-luna` is the current provider integration. The API key is loaded only by backend configuration; the browser receives only whether the provider is configured and the selected model name. Requests set `store=false`; live feature calls have returned HTTP 429 and remain unverified. Tutor questions can use uploaded notes when available or general educational knowledge when no notes are present; the model is instructed to distinguish those sources.
- **Independent tutor:** General-learning conversations are persisted in account-scoped tables without a topic, subject, classroom, or upload requirement. Topic conversations use separate existing tables and may include the user's own subject notes.
- **Voice accessibility:** Optional speech input uses the browser's Web Speech `SpeechRecognition` implementation when present; some browsers use server-based recognition, so the UI discloses this and requires an explicit user click. Text-to-speech uses browser/device voices on explicit playback. LearnMate does not store raw audio. Browser and language support vary; sign-language recognition, generated visual lessons, and avatar/video are not implemented.
- **Authentication and ownership:** PBKDF2-HMAC-SHA256 password hashes and hashed opaque session tokens. Subject, topic, material, assessment, learning-session, and tutor-conversation lookups are scoped to the current user.
- **Adaptive logic:** mastery is a recency-weighted score from saved answer evaluations. Difficulty rises after repeated high-scoring answers and falls after repeated low-scoring answers; prior question text is sent as an exclusion set to avoid reusing recent questions.

## Planned learning loop

1. A user uploads notes and chooses a subject.
2. The AI extracts concepts and generates assessment items grounded in the user's uploaded content.
3. The backend stores questions, expected answers, evaluations, attempts, and elapsed response times.
4. A deterministic adaptive service calculates topic-level mastery from actual attempts, avoids recently repeated question fingerprints, adjusts the next difficulty, and recommends the weakest due topic.
5. AI explanations and evaluations are shown only after a successful provider response; provider failures are returned as errors and are not replaced with fabricated answers.

Communication controls remain optional. Text interaction and the written transcript work without microphone permission or audio output. Browser voice capabilities are not treated as verified until exercised on the user's actual browser/device.

The learning loop is partially implemented, not complete: it still needs a successful live provider test, frontend review of all generated/evaluated states, historical analytics validation, and additional reliability/privacy controls.

## Production constraints

SQLite/local disk are development defaults, not multi-instance production storage. Before deployment, move to a managed PostgreSQL database and durable private object storage, configure HTTPS and secrets, restrict CORS to the deployed frontend origin, and add backups, retention policy, monitoring, rate limits, email verification, and account-recovery flows.
