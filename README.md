# LearnMate

LearnMate is an AI-assisted learning prototype with account-owned data, independent personal learning and optional teacher-led classrooms. Its landing page and workspace describe implemented features separately from planned features. AI responses depend on the configured server-side provider and its live availability.

## Run locally

Requirements: Python 3.10 or later. This project has been checked with Python 3.15.

1. In PowerShell, from the project directory, install the backend packages:

   ```powershell
   python -m pip install -r backend\requirements.txt
   ```

2. Copy `.env.example` to `.env` if `.env` does not already exist. Review it before changing it. The local database and upload paths work without external credentials.
3. Start the API in a terminal:

   ```powershell
   python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
   ```

   API status: `http://localhost:8000/api/health`  
   Interactive API docs: `http://localhost:8000/docs`

4. Open the website and API docs:

   Website: `http://127.0.0.1:8000`  
   API status: `http://127.0.0.1:8000/api/health`  
   Interactive API docs: `http://127.0.0.1:8000/docs`

FastAPI serves the frontend and API on one origin, so the browser uses same-origin HttpOnly session cookies. The API uses `backend/data/learnmate.sqlite3`; uploaded files are stored under `backend/data/uploads`. Both are local persistent data and should be backed up. Do not put real student records in an unprotected development environment.

## Current capability status

- Working without third-party credentials: backend health/status, real student/teacher account registration and login, secure session cookies, subject/topic management, private DOCX/TXT/Markdown and text-selectable PDF upload/extraction, persistent database records, and data-backed overview counts.
- Working without third-party credentials: student onboarding and teacher onboarding, personal communication preferences, role-safe classroom creation/joining, classroom text resources, assignments, student submissions, and teacher feedback.
- Working without third-party credentials: saved accessibility/communication preferences, contrast and transcript-size controls, and text-first use of the app.
- The current local server reports Gemini as configured. Real Gemini smoke tests succeeded for general tutoring, personal-material tutoring, practice, topic analysis, and synthetic image/scanned-PDF extraction; a temporary authenticated image upload also persisted extracted text. The AI status endpoint does not test live availability; provider quota, errors, quality, and future requests are not guaranteed.
- The AI Tutor supports general educational questions without uploaded notes and a selected-source mode for owned personal materials or authorized classroom text resources. Students can paste notes or upload PDF, DOCX, TXT, Markdown, JPEG, PNG, or WEBP resources directly from the Tutor page. Text documents are extracted locally; images and scanned PDFs require explicit consent and Gemini multimodal extraction. Extraction failures are shown and the resource is not saved. Source selection and permissions are enforced by the backend.
- Practice records answers, reasoning and optional confidence. The UIE derives cautious evidence levels and may request diagnostic or delayed-recall checks. These are experimental learning signals, not diagnoses or guaranteed measures of mastery.
- Classroom basics include teacher-owned classrooms and joining codes, text resources, assignments, student submissions and teacher feedback. AI quiz generation, classroom-wide analytics, private help-request workflows, and classroom file uploads are not implemented.
- Optional browser speech input/output depends on browser/device support and may involve vendor processing. Typed interaction remains available. Verified ISL content, sign recognition, and generated visual lessons are not implemented.
- Not yet deployed: production hosting, managed database, TLS/domain configuration, production secret management, backups, and email verification/password recovery.

The current frontend uses real backend APIs and contains no seeded sample student progress. Unavailable AI requests report errors rather than displaying fabricated answers. The public landing page contains explicitly labelled illustrations, not live learner data.

## AI provider setup (needed only for AI features)

The backend supports a server-side Gemini or OpenAI provider. The running local server currently reports Gemini (`gemini-3.5-flash-lite`) as configured, but `/api/ai/status` reports configuration only and does not probe the live provider. API pricing, free quotas and limits depend on the provider and can change; check its current official billing and model documentation before use. A chat-product subscription does not necessarily include API usage.

1. Select the provider you intend to use and review its current pricing, quota, data-handling and model availability.
2. Create an account/project with that provider only when you are ready to make live AI requests. Generate a server-side API key and configure the matching `AI_PROVIDER`, key and model values in the ignored root `.env` file.
3. Keep the key out of chat, frontend files, browser-visible responses and public documentation. Do not overwrite an existing `.env`; inspect it first.
4. Restart the backend. A configured status is not proof of working AI; verify each real tutor, practice and material-analysis workflow and handle provider errors.

Study notes submitted for AI processing leave the local machine and are sent to the configured provider. Disclose this before use, obtain any required permission, and review that provider's current data controls and retention terms.

## Tests

Install the requirements, then run:

```powershell
python -m pytest
```

See [testing guide](docs/TESTING.md), [API reference](docs/API.md), [architecture](docs/ARCHITECTURE.md), [integration checklist](docs/INTEGRATIONS.md), and [development log](docs/DEVELOPMENT_LOG.md).

## Deployment

The app is not deployed yet. Production deployment requires a hosted Python ASGI service, PostgreSQL or another managed database, durable private object storage for uploads, HTTPS, environment-based secrets, and production CORS origins. See [deployment notes](docs/DEPLOYMENT.md). No public deployment URL exists yet.
