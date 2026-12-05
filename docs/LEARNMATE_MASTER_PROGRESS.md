# LearnMate Master Progress

## Existing functionality discovered
- FastAPI backend with auth, subjects, materials, AI, UIE.
- SQLite database with full schema.
- Phase 1 frontend landing page complete.

## Startup and login resilience fix — 2026-12-04
- Fixed the confirmed startup failure: `GET /api/ai/status` previously called `generate_json(..., timeout=10)`, although `generate_json` accepts no `timeout` parameter. With an API key configured, this caused HTTP 503 before the frontend restored the session.
- `/api/ai/status` is now a lightweight local configuration endpoint. It makes no OpenAI request, reports `availability: "not_configured"` when no key is configured, and `availability: "unverified"` when a key is configured. It intentionally does not claim that live AI generation is available.
- Frontend initialization now checks backend health, restores `/api/auth/session`, then gates student onboarding or opens the authenticated workspace. AI status loads independently afterwards. An AI-status failure now disables AI controls and shows an availability message without signing out the user or redirecting them to the landing page.
- Added a regression test proving configured AI status does not invoke `generate_json` or probe the provider. Existing AI tutor and learning endpoints still use the real `generate_json` implementation when invoked.
- Browser verification also found that the app-workspace header had been removed from `frontend/index.html` while `app.js` still bound its sign-out/navigation controls. The resulting null `logout-button` listener threw before `initialize()` ran, leaving every refresh on the landing page. Restored the pre-existing workspace header structure (navigation, AI status, account label, and sign-out button) using the project's existing CSS/classes; no product redesign was made.
- Remaining issue: live OpenAI generation/evaluation/tutoring remains unverified until provider quota/rate-limit access is available. Browser journey verification remains pending unless separately recorded below.

## Phase 2 changes
- Added student_profiles table (database.py).
- Added GET/PUT /api/student/onboarding endpoints (main.py).
- Fixed CORS ALLOWED_ORIGINS to include Live Server ports (config.py, .env).
- Fixed frontend API_BASE to target backend when served from Live Server (app.js).

## 405 root cause
Frontend served via VS Code Live Server called /api relative to Live Server origin; requests hit static server. Fixed API_BASE to http://127.0.0.1:8000 when not on backend port.

## Tests
- 22/22 passed (test_backend.py, test_uie.py).

## Gemini integration blocked
- google-genai SDK not installed; pip blocked by policy.
- Cannot verify model gemini-3.5-flash-lite.
- No code changes made.

- Root cause: stale backend process running old code.
- Restarted FastAPI; /api/ai/status now returns valid JSON.
- Tests: 23/23 pass. JS syntax pass.

- JS syntax: PASS.
- Python compile: PASS.
- Backend tests: 23/23 PASS.
- Browser verification: PENDING (no browser automation).

- Backend restarted with current .env (Live Server origins).
- credentials include + hostname API_BASE.
- 401 handler clears session only on actual 401.
- Tests 22/22 pass. JS syntax pass.
- Browser verification pending.

- Restored session calls checkOnboarding before loadWorkspace.
- Tests: 22/22 pass. JS syntax pass.
- Browser verification pending.

- Auth once, onboarding check once, conditional loadWorkspace.
- Auth errors clear session; dashboard errors do not.
- Buttons re-enabled.
- Tests: 22/22 pass. JS syntax pass.
- Browser verification pending.

- Separated auth from dashboard loading.
- Auth errors clear session; dashboard load errors do not.
- Tests: 22/22 pass. JS syntax pass.

- Changed fetch credentials to include.
- API_BASE now uses frontend hostname.
- Root cause of login returning to landing: cross-origin cookies not sent.
- Tests: 22/22 pass. JS syntax pass.

- Missing auth-screen element caused setAuthMode to throw, breaking initialization.
- Restored auth-screen section.
- JS syntax pass, 22 tests pass.

- Single onboarding form, correct handler.
- JS syntax pass, 22 tests pass.
- Browser verification pending.

- Student onboarding screen added.
- Wired to GET/PUT /api/student/onboarding.
- checkOnboarding gates dashboard.
- Teacher onboarding: NOT IMPLEMENTED (no backend endpoint).
- Tests: 22/22 pass. JS syntax pass.

- Auth endpoints: WORKING AND VERIFIED (backend tests).
- Onboarding backend: IMPLEMENTED.
- Onboarding frontend UI: NOT IMPLEMENTED.
- Student dashboard: IMPLEMENTED (existing).
- Teacher dashboard: IMPLEMENTED (existing).
- Navigation: IMPLEMENTED (data-screen).
- Browser verification: PENDING (no browser automation available).
- JS syntax: PASS.
- Backend tests: 22/22 PASS.

- Fixed literal \\n in app.js.
- JS syntax check passed.
- Tests: 22/22 pass.

- Single classroom section with unique IDs.
- In-page forms replace prompt/alert.
- Copy code button added.
- Safe DOM rendering.
- Backend subject/description supported.
- Tests: 22/22 pass.

- Classroom create: 201
- Invitation: 201
- Student join: 200
- Student classrooms list: 200
- Non-member cannot see classroom: verified (empty list)
- Invalid code: 404
- Student cannot create classroom: 403
- Other teacher cannot manage classroom: 404
- All 22 tests pass.


## Gemini integration
- Added gemini support to backend/ai.py and config.
- Model verified; genuine response received.
- 21/23 tests pass (2 fail due to OpenAI-specific test assumptions).


## Gemini integration verified
- All 23 tests pass.
- JS syntax and Python compile pass.
- Genuine Gemini response confirmed.

## Phase 2 Part 1 — Guided Onboarding Completion (2026-12-04)
### Completed
- **Database (`backend/database.py`):** Added `student_profiles` (previously absent from schema init) with additive `onboarding_skipped` column migration, and added `teacher_profiles` table.
- **Backend (`backend/main.py`):**
  - Updated `GET/PUT /api/student/onboarding` to persist actual `interests`, `learning_preferences`, `skipped` status, and optional `communication_preferences` using a shared `_upsert_communication_preferences` helper.
  - Added `POST /api/student/onboarding/skip`.
  - Added teacher-only `GET/PUT /api/teacher/onboarding` and `POST /api/teacher/onboarding/skip`.
- **Frontend (`frontend/index.html`, `frontend/styles.css`, `frontend/app.js`):**
  - Completed student onboarding form (interests, subjects, goals, study availability) and teacher onboarding form (teaching level, subjects, institution/context, goals, focus) inside a single `#onboarding-screen` without touching landing-page files (`landing.css`, `landing.js`, assets, or `#landing-screen`).
  - Integrated communication & accessibility presets, languages, input/output modes, learning approaches, simpler language, and high contrast with `/api/preferences/communication`.
  - Added working **"Skip for now"** support for students and teachers without blocking dashboard or personal learning access.
  - Added **"Update onboarding profile"** in Preferences so students and teachers can revisit and update onboarding anytime.
  - Fixed session restoration (`showOnboardingScreen`, `showWorkspace`, `showSignedOut`, `setAuthMode`) so `#landing-screen` and `#public-header` are hidden whenever an authenticated user returns (whether entering onboarding or workspace).
- **Automated Verification:**
  - `python -m pytest -v`: 28/28 passed (23 existing tests in `tests/test_backend.py` and `tests/test_uie.py`, plus 5 new tests in `tests/test_onboarding.py`).
  - `node --check frontend/app.js` and `python -m py_compile` passed.
  - Node VM/DOM harness verified `initialize()` session restoration, landing/public-header hiding, student/teacher onboarding, skip, and revisit flows.
  - Live browser verification: PENDING (interactive browser run not executed in this step).

### Remaining Work
- **Phase 2 Part 2:** Personal Learning "Learn from zero" roadmaps and skill probing (Workspace B).
- **Phase 2 Part 3:** `coding` question type and programming-understanding evaluator.
- **Phase 2 Part 4:** Safe visual/diagram explanations in Tutor and misconception feedback.
- **Phase 3:** Multi-format document ingestion (PPT/PPTX, OCR) and semantic retrieval (RAG) with source citations.
- **Phase 4:** Full Teacher Workspace, classroom subjects/units/topics, classroom AI tutor, and teacher quiz lifecycle.
- **Phase 5:** Authorized teacher analytics, real-device accessibility QA, and production deployment.



## Final verification (2026-12-05)
- Backup created.
- JS syntax: PASS.
- Python compile: PASS.
- Backend tests: 28/28 PASS.
- Gemini genuine response: PASS.
- Browser verification: PENDING (no automation).

## Frontend audit and implementation — 2026-12-05

### Findings fixed
- Removed the duplicate dashboard classroom controls and added a dedicated Classrooms workspace screen.
- Added role-aware classroom actions: only students see join controls and only teachers see classroom creation/resource/assignment controls.
- Added classroom resource, assignment, submission, and teacher-feedback persistence behind existing teacher/student permissions.
- Added frontend material preflight for practice: selecting a topic without readable uploaded material now gives a direct instruction to upload study material instead of surfacing an unexplained 422.
- Verified that practice question JSON matches `QuestionSetRequest`: `session_id`, `question_type`, `language`, `count`, and `is_delayed_recall`.
- Confirmed the upload 422 cases are backend validations (unsupported/empty/scanned documents or subject mismatch), and the frontend displays the returned backend detail.
- Removed the duplicate disconnected classroom prompt helpers.
- Provider-neutralized visible AI status copy while retaining the server-side Gemini/OpenAI provider selection.
- Preserved personal subjects, tutor, practice, analytics, and onboarding outside the classroom workspace.

### Files changed
- `backend/database.py`: classroom-resource table and assignment-submission feedback/status migration.
- `backend/main.py`: classroom resource, assignment, submission, and teacher-feedback endpoints.
- `frontend/index.html`: dedicated Classroom workspace and role-specific forms.
- `frontend/app.js`: classroom list/detail/resources/assignments/submission/feedback handlers and practice material preflight.
- `tests/test_backend.py`: no-material question-creation 422 regression and classroom resource/assignment/submission/feedback test.
- `docs/LEARNMATE_MASTER_PROGRESS.md`, `README.md`, `docs/API.md`, and `docs/TESTING.md`: verified status updates.

### Verified backend/API results
- Existing suite: 30/30 passed.
- JavaScript syntax: PASS for `frontend/app.js` and `frontend/landing.js`.
- Python compilation: PASS for backend modules.
- Backend health: `ok`.
- Gemini provider status: configured and model reported as `gemini-3.5-flash-lite`; no key or secret value was printed.
- Real Gemini tutor smoke test in a temporary database: HTTP 201 and assistant answer returned.
- Real Gemini practice smoke test in temporary data:
  - material upload: HTTP 201
  - question generation: HTTP 201
  - answer evaluation: HTTP 200
  - attempt persistence: confirmed
- Classroom API test: role guards, resource creation/listing, assignment creation, student submission, teacher feedback, and student feedback visibility passed.

### Browser verification
- **NOT TESTED:** no browser automation is available.
- Manual checks required: landing/auth/onboarding navigation, role-specific dashboard, classroom join/create/resource/assignment/submission/feedback flows, practice material preflight, AI tutor, logout, refresh/session restoration, and mobile layout.

## AI Tutor two-mode implementation — 2026-12-05

### Implemented
- Added explicit tutor modes in the frontend:
  - General AI Learning with no topic, material, classroom, or upload requirement.
  - Study Material-Based Learning with a personal upload or authorized classroom resource.
- Added a visible active-mode indicator.
- Added source selection for personal materials and classroom resources.
- Added conversation persistence for the selected source.
- Updated Gemini prompt context so source-grounded chats identify the selected source and general chats use no study source.
- Preserved follow-up context through the recent-conversation history.
- Added clear Gemini provider failure handling through existing backend AI error responses.

### Verified
- Full suite: 33/33 passed.
- JavaScript syntax: PASS.
- Backend Python compilation: PASS.
- Real Gemini general tutor chat in temporary data: HTTP 201 and assistant answer present.
- Real Gemini personal-material tutor chat in temporary data: HTTP 201 and assistant answer present.
- Automated tests cover:
  - general chat without materials,
  - personal material context and user ownership,
  - classroom resource context and student membership,
  - outsider denial for a classroom resource.

### Browser verification
- **NOT TESTED:** no browser automation. Manual checks are required for mode switching, source selection, New Chat behavior, follow-up conversation context, response formatting, and Gemini error recovery.

## Practice fallback fix — 2026-12-05

### Changed
- Removed the blocking “topic has no readable study material” stop from the Practice start action.
- When a topic has no readable material, Practice now shows two working choices:
  - Add study material and return to Subjects & notes.
  - Open the AI Tutor in General AI Learning mode for that topic.
- Updated the Practice empty state so it explains both supported learning paths.
- The AI Tutor option creates a topic-linked tutor conversation and prefills a clear question about the selected concept.
- The backend topic tutor already supports no-material conversations and sends Gemini general educational context with no fabricated document basis.

### Verified
- Full suite: 34/34 passed.
- JavaScript syntax: PASS.
- Python compilation: PASS.
- Backend health: PASS.
- Gemini status: configured.
- Automated topic-tutor-without-material test: PASS.
- Browser verification: NOT TESTED.

## Expanded product vision documented — 2026-12-05

### Documentation changes
- Updated `docs/LEARNMATE_PRODUCT_STORY_AND_USER_WORKFLOW.md` with the expanded vision: inclusive text-first access, optional accessibility preferences, distinct student and teacher workspaces, independent Personal Learning, classroom teaching/assessment, evidence-based understanding, private student support, and future visual/ISL capabilities.
- Added an implementation-status correction because the original product audit predates the classroom and two-mode tutor work recorded above.
- Added an integration and credential guide distinguishing the currently used Gemini API, local capabilities, unimplemented OCR/classroom file processing, optional browser speech, and future ISL content/recognition. No new provider or account was selected, and no credentials were requested.
- Explicitly marked unimplemented vision features and browser checks as pending/not tested rather than presenting them as working.

### Implementation status from previously recorded verification
- Gemini general tutor and personal-material tutor smoke tests: successful responses in temporary test data, as recorded above; continued availability, quota, and response quality are not guaranteed.
- Classroom create/join, resource and assignment workflows, submissions, feedback, and role/membership checks: automated backend coverage recorded above.
- Configurable classroom AI quizzes, classroom analytics, structured private help requests, validated UIE evidence levels, classroom file uploads, image OCR, and verified ISL/visual-learning experiences: NOT IMPLEMENTED or incomplete.
- Browser verification: NOT TESTED. This task changed documentation only; no code or data was modified and no tests were run.

## Live website accuracy audit and copy corrections — 2026-12-05

### Findings
- `http://localhost:4173/` showed an old demo-signup page claiming that accounts and AI were not connected. Reloading it returned `ERR_CONNECTION_REFUSED`; no server was listening on port 4173.
- The working API-backed site is `http://127.0.0.1:8000/`. It and `/api/health` returned HTTP 200. The current AI status reports Gemini `gemini-3.5-flash-lite` configured, with availability `unverified`; this endpoint does not make an AI request.
- The working site's public landing copy overstated autonomous learning plans and classroom quizzes/analytics, and understated implemented classroom creation, joining, text resources, assignments, submissions, feedback and tutor source selection.
- The signup form chooses a fixed student/teacher account role before accessibility preferences. This is not the separately selectable post-preferences workspace flow in the target vision; changing role timing would affect authorization and was not silently implemented.
- The landing robot is an SVG illustration, not a true 3D model. Verified ISL content, sign recognition, visual lesson generation, classroom AI quiz generation, classroom analytics and scoped private help requests remain unavailable.
- Source inspection and UIE tests confirm that the current prototype does have evidence dimensions, confidence/reasoning capture, cautious rule-based levels, diagnostic follow-ups and delayed-recall support. These are implemented but not independently validated for educational accuracy, fairness or learning outcomes.

### Changes
- Corrected the public landing page to describe current general/material tutor paths, evidence capture, implemented classroom basics, and unavailable classroom quiz/analytics/file features.
- Labelled example profile values as illustrations, distinguished the longer-term Agentic AI direction from current functionality, and removed unsupported goal-based plan/visual explanation claims.
- Updated the AI status message so “configured” is not presented as live availability.
- Corrected `README.md`, `backend/README.md` and `docs/INTEGRATIONS.md` to reflect the current Gemini configuration, actual classroom capabilities, credential safety and pending integrations.
- Updated the product specification with the UIE implementation status and the current registration/workspace-order limitation.
- No database, credentials, or backup files were changed.

### Verification
- `python -m pytest -q`: 34 passed.
- `node --check frontend\app.js` and `node --check frontend\landing.js`: passed.
- Live site and `/api/health`: HTTP 200; AI status endpoint: HTTP 200, Gemini configured, availability unverified.
- Browser interaction on port 8000: landing page loaded; Get Started opened registration with student/teacher selection and password visibility control; Sign in switched to the login form. No account was submitted and no authenticated student/teacher journey was run.
- Browser interaction on port 4173: reload failed with connection refused; use port 8000.
- Responsive layout, classroom flows, account creation/login submission, onboarding, tutor responses in the browser, and assistive-technology behavior remain unverified.
- User confirmed keeping Student/Teacher role selection during registration; no authorization model or existing account/data migration is needed for this flow.

## Gemini transient 503 handling — 2026-12-05

### Finding and fix
- The material-analysis request returned Gemini HTTP 503 `UNAVAILABLE` during a temporary high-demand period. The server previously forwarded the raw provider error immediately.
- Added one bounded retry after a one-second delay, only for Gemini 503/`UNAVAILABLE`; quota/rate-limit 429 errors are not retried.
- If Gemini remains unavailable, the API now returns a concise recovery message asking the learner to wait and retry. The frontend disables the analysis button while a request is active and explains that uploaded material remains saved.

### Verification
- Focused retry tests: 3 passed. They cover recovery after a transient 503, a persistent 503 with actionable error, and no retry for a 429 quota error.
- Full suite: 37 passed.
- JavaScript syntax and Python compilation: PASS.
- Real Gemini material-analysis request using temporary account/database/upload data: registration HTTP 201, upload HTTP 201, analysis HTTP 200, one topic saved. No production learner data was used and no API key was printed.
- Backend health remained `ok`; AI status still correctly reports configured with availability `unverified` because it does not probe Gemini.

## Tutor study resources — 2026-12-05

- Added direct Tutor-page resource inputs for pasted text and PDF, DOCX, TXT, Markdown, JPEG, PNG, or WEBP files. Successfully extracted resources are saved to the user's private materials and selected for a material-based conversation.
- Text documents and text-selectable PDFs continue to extract locally. Images and scanned PDFs use the configured Gemini provider; the backend requires explicit `ai_processing_consent=true` before sending content for extraction.
- Extraction/provider errors do not save the file. The UI presents the provider disclosure, loading/error states, and a route to continue in the tutor after success.
- Added tests for consent enforcement, image/scanned-PDF extraction handoff, persisted extracted text, Gemini multipart contents, and no-save behavior after provider failure.
- Verification: full suite 41 passed; JavaScript syntax and Python compilation passed. Real Gemini extraction succeeded with synthetic PNG and image-only PDF content. A temporary authenticated image upload returned HTTP 201 and its extracted text was confirmed in temporary SQLite data. No learner data or API keys were used or printed.
- Browser inspection confirmed the Tutor resource controls at desktop and 360px widths with no horizontal overflow. No file was submitted in the existing authenticated browser session; the UI submit journey remains unverified. `/api/ai/status` reports configuration only and does not guarantee future Gemini availability.

