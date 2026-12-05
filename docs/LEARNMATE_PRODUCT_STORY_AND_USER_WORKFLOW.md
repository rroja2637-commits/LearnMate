# LearnMate Product Story and User Workflow

**Product planning document — originally 4 December 2026; vision and implementation status addendum 5 December 2026**

This document records the intended LearnMate product behavior and compares it with the current workspace implementation. The dated addendum at the end incorporates the expanded product vision and corrects implementation observations using the verified work recorded in the master progress document. It is an analysis/specification only: no feature implementation is authorized by this document.

## 1. Product identity

LearnMate is an AI-powered adaptive learning platform whose purpose is to help a student understand and apply concepts, not merely to supply answers or count correct responses.

> **Product principle:** “LearnMate does not just measure how many questions a student answers correctly. It investigates whether the student actually understands what they are learning.”

The platform should use a learner’s responses as evidence, identify what remains uncertain, and choose a helpful next learning step. Its conclusions must be cautious and explainable. A score, a single correct multiple-choice response, a confident tone, or an AI-generated label is not sufficient proof of understanding.

Students must be able to learn independently. They may study from their own materials or ask the tutor about general educational topics. Teachers and classrooms can add an optional, separately governed learning context, but must never be prerequisites for a student account or the personal learning journey.

### Product boundaries

- Personal and classroom learning are distinct workspaces with distinct ownership and access rules.
- AI output is assistance, not an unquestionable authority. Important explanations should be grounded in known sources or clearly identified as general knowledge.
- Learning-state labels describe the available evidence about a concept, not a student’s intelligence, character, or potential.
- Missing evidence is a valid state. LearnMate must not turn it into a fabricated score or mastery claim.
- Accessibility and communication choices are optional learner preferences, not diagnoses.

## 2. User types, personas, and use cases

### Student persona: independent learner

**Needs:** a private place to organize study, an approachable tutor, practice that responds to real attempts, useful explanations, accessible ways to interact, and a clear next step.

**Primary use cases**

1. Learn a concept using general educational knowledge without a teacher, class, or uploaded material.
2. Upload personal notes and ask the tutor to explain or organize the material.
3. Practise a concept using different question formats and receive feedback on reasoning.
4. Review evidence about understanding, uncertainty, misconceptions, and retention.
5. Choose input, language, reading, and output preferences, including text-first interaction.
6. Voluntarily join a classroom to access teacher-provided materials or assignments without giving the teacher access to unrelated personal learning.

### Teacher persona: optional classroom facilitator

**Needs:** a way to organize teaching resources, create assignments and assessments, invite learners, and review only the academic evidence authorized for their classroom.

**Primary use cases**

1. Create a teacher account and one or more classrooms.
2. Share a joining code with students who choose to join.
3. Organize classroom resources by subject/topic.
4. Create assignments and assessments with due dates and clear expectations.
5. Review classroom submissions and authorized progress indicators to identify where instruction may need adjustment.
6. Never access a student's private tutor conversations, personal materials, or personal-space analytics by default.

Teacher registration is optional. An independent student should be able to discover, register, learn, assess, and track personal progress without teacher involvement.

## 3. Two student workspaces and access boundaries

### Personal Learning Space

- Owned by the student account.
- Holds personal subjects, topics, uploads, AI conversations, self-generated practice, assessment history, learning evidence, recommendations, and accessibility preferences.
- Available whether or not the student belongs to a classroom.
- Private to the student and authorized application services.
- Must not be visible to a teacher simply because the student has a teacher or joins a class.

### Classroom Learning Space

- Created and administered by a teacher.
- Holds classroom membership, teacher-provided resources, assignments, classroom assessments, submissions, and permitted classroom-level progress.
- A student joins voluntarily using a code or another explicit invitation flow.
- Membership and sharing scope must be visible to the student and revocable under a documented policy.
- A teacher can see only learners, records, and submissions belonging to a classroom they are authorized to administer, and only the fields needed for that educational purpose.

### Separation requirements

Personal and classroom records should be logically distinct in the data model and API authorization rules. A classroom assignment may create a classroom submission; it must not silently copy a personal conversation or personal upload into the classroom. If a student chooses to submit personal work, the UI must identify exactly what is being shared and with whom.

## 4. End-to-end student journey

| Stage | Student experience | Intended backend behavior | Current workspace observation |
|---|---|---|---|
| Discover website | Understand that LearnMate supports independent learning, personal materials, adaptive practice, and optional teacher tools. See realistic capability and AI-availability disclosures. | Serve the public landing page and report service/provider availability without exposing secrets. | Landing page and AI configuration status exist. Provider configuration is not the same as a successful AI request. |
| Register | Choose student account, provide name/email/password, and understand account/privacy basics. | Validate input, hash the password, create the account, establish a secure session, and create no fake learning history. | Student and teacher account roles, validation, password hashing, and session cookie are implemented. Email verification and recovery are absent. |
| Login | Return to the personal workspace with saved data. See a clear failure if credentials are invalid. | Validate credentials, check session expiry/revocation, and scope subsequent reads/writes to the authenticated user. | Login/session persistence and logout are implemented. |
| Personalized onboarding | Set preferred language, explanation style, accessibility controls, optional interests/level, and privacy choices. Skip or change choices later. | Save only necessary preferences; do not infer diagnoses or ability. Ask for explicit consent before optional data use. | Communication/accessibility preferences are saved. A guided first-run onboarding flow and learning-goal profile are absent. |
| Student dashboard | See a genuine empty state at first, then current learning activity, next steps, and clearly qualified evidence. | Aggregate only persisted, account-owned data. Avoid seeded/demo progress or unverified mastery. | Dashboard shows saved subject/material/topic/attempt counts and performance-based recommendations. |
| Select learning subject | Choose or create a subject/topic, or enter general tutor mode without a subject. | Validate ownership for personal subjects/topics. General tutor conversation can be created without topic association. | Personal subjects/topics and general tutor conversations exist. Topic-based practice requires a topic. |
| Upload resources or use general knowledge | Paste text or upload a supported personal resource in the Tutor; ask general questions without uploading. See when resource content is processed by an external AI provider. | Validate file type/size, require consent before remote extraction, store under the owner, and use only authorized material. For general tutor mode, send no personal notes. | PDF, DOCX, TXT, Markdown, JPEG, PNG, and WEBP are accepted. Text documents extract locally; images and scanned PDFs use Gemini. The Tutor resource UI saves resources to the personal library and selects them for a material-based conversation. Automated tests pass; synthetic Gemini image/PDF extraction and temporary API image-upload persistence were live-tested. |
| AI explanation | Ask in a supported language; receive a clear explanation, source-basis disclosure, and an optional check-for-understanding question. | Build a request from the current conversation and permitted notes; distinguish cited/grounded material from general knowledge; surface provider and validation errors. | Tutor endpoint and persisted conversations are implemented. Gemini general and personal-material smoke tests succeeded with temporary data; ongoing availability and response quality are not guaranteed. |
| Practice | Select a topic, question format, and language. Answer with a written response or MCQ. | Create a persistent session, generate a new question, save its expected answer privately, record the response and elapsed time, and avoid recent duplicates. | Five question types and session/attempt persistence are implemented behind AI availability. No confidence-capture step exists. |
| Assessment | Receive feedback on correctness, reasoning, and possible misconceptions, with an explanation and diagnostic follow-up when useful. | Evaluate the response against the expected answer and source notes; validate output; save it only after successful evaluation. | AI evaluation saves score, correctness threshold, feedback, misconception strings, and response time. Follow-up is returned/displayed, but is not a structured diagnostic-answer cycle. |
| Understanding verification | Be asked a different, appropriately targeted question when evidence is ambiguous. A single correct MCQ must not establish mastery. | Combine multiple evidence types and track uncertainty. Use delayed recall/application where appropriate. | Current adaptive service calculates a recency-weighted score and difficulty from attempts. It does not implement the specified evidence levels or retention checks. |
| Recommendations | See what to review, why it is recommended, and what evidence supports the recommendation. | Use actual saved attempts and transparent rules; do not claim mastery when evidence is absent or insufficient. | Topic recommendations use actual answer records; topics with no attempts are unscored. Recommendation logic is a simple score threshold, not a full understanding engine. |
| Progress tracking | Review accuracy, evidence level, gaps, change over time, calibration, and retention without conflating them. | Query owned history and calculate each metric from its required evidence. Preserve provenance and timestamps. | Attempts, response time, sessions, misconception strings, accuracy, and the current score are displayed. Confidence calibration, retention, and evidence-level history are absent. |
| Continued learning | Choose a next practice step, return later, and see whether prior understanding remains. | Schedule or trigger a delayed reassessment and compare evidence over time. | Saved sessions and recommendations persist. Delayed recall scheduling and retained-understanding assessment are absent. |

### Student onboarding principles

Onboarding should be brief, optional where possible, and revisitable. It should ask only for information that changes the learning experience. Do not require classroom membership, institutional notes, a teacher, a disability disclosure, or an external provider account to begin personal learning. Explain that AI personalization depends on configured AI service availability and that AI-generated feedback can be mistaken.

## 5. End-to-end teacher journey

| Stage | Intended teacher experience | Intended backend behavior | Current workspace observation |
|---|---|---|---|
| Teacher registration | Select the optional teacher role and understand that class functions are not available until implemented. | Create a teacher identity with the same secure authentication baseline and role authorization. | Role selection and teacher account creation exist. |
| Login | Open the teacher workspace, not a student-owned personal account. | Authenticate and enforce teacher-specific permissions on every classroom route. | Teacher login works, but the UI primarily reuses personal learning screens. |
| Dashboard | See owned classrooms, pending work, and aggregate classroom indicators. | Return only classrooms owned/administered by the teacher and authorized data. | No classroom dashboard or classroom records exist. A notice explains that classes/sharing are not connected. |
| Classroom creation | Name and configure a class, subject, and membership policy. | Create a teacher-owned classroom with validated settings and auditable access rules. | Not implemented. |
| Joining-code generation | Generate, expire, rotate, or revoke a code. Share it through a deliberate teacher action. | Store a non-guessable, revocable code; prevent unauthorized enumeration and replay. | Not implemented. |
| Resource upload | Add teaching resources, organize them by subject/topic, and understand processing status. | Store classroom resources separately from personal materials and authorize only classroom members. | Personal account-owned uploads exist; classroom-scoped resources do not. |
| Subject organization | Organize classroom content and map it to curriculum concepts. | Persist class-subject-topic relationships without exposing personal subject data. | Personal subject/topic management exists; class organization does not. |
| Assignment creation | Define instructions, resources, question/assessment structure, availability, due date, and scoring/evidence expectations. | Persist assignment versions and ownership; make assignment visibility depend on membership and schedule. | Not implemented. |
| Student joining | A student chooses a class, reviews what will be shared, and joins with the code. | Validate code and policy; record consent/membership; support safe removal/leave and revocation. | Not implemented. |
| Assessment management | Publish, revise, close, and review classroom assessments. | Separate assignment attempts from personal attempts and protect answer keys. | Personal AI-generated practice exists; classroom assessment management does not. |
| Authorized progress analytics | See relevant submissions, completion, aggregate trends, and evidence-backed learning needs. | Enforce classroom ownership and per-student membership on each query; log access; suppress unsupported mastery claims. | Not implemented. No teacher-to-student access relationship exists. |

Teacher participation remains optional throughout the student journey. A teacher must never receive automatic access to personal tutor conversations, personal uploads, or personal analytics.

## 6. Understanding Intelligence Engine specification

The Understanding Intelligence Engine (UIE) is the evidence-management and instructional decision layer. It should not be treated as a single AI score or a claim that the system can directly know a learner's mental state.

### 6.1 Evidence dimensions

For each concept, collect evidence only when suitable and explain how it was obtained:

1. **Answer correctness:** whether the response satisfies the question's concept-specific criteria.
2. **Confidence:** the learner's own stated confidence, collected separately from correctness. Confidence alone is never proof of knowledge.
3. **Own-words explanation:** whether the learner can express the concept without merely repeating a supplied phrase.
4. **Reasoning quality:** whether the explanation or solution uses relevant steps and valid connections.
5. **Transfer/application:** whether the learner can apply the concept to a new example or context.
6. **Consistency:** whether understanding is shown across varied questions, formats, and time, rather than one lucky response.
7. **Delayed recall:** whether relevant knowledge is available after a meaningful interval.

Evidence must include the prompt/question, response, format, source/material context, timestamp, evaluation method/model version when applicable, feedback, and confidence only if the learner supplied it. Preserve raw evidence separately from derived state so later rule changes do not erase what happened.

### 6.2 Evidence-based understanding levels

These are concept-level states, not person-level grades or descriptions of intelligence:

| Level | Label | Evidence meaning | Guardrail |
|---|---|---|---|
| 0 | Not demonstrated | No valid evidence has yet demonstrated the target concept, or available responses do not demonstrate it. | Do not imply inability. Distinguish “not assessed” from an observed incorrect response. |
| 1 | Guessing or uncertain | Multiple observations show mixed evidence or explicit uncertainty; for example, correct selections paired with repeated low self-reported confidence, or repeatedly inconsistent rationale when the prompts asked for one. | A single unexplained answer is insufficient to label a learner as guessing. Ask another suitable question first. |
| 2 | Partial understanding | Some relevant knowledge is present, but a specific component, connection, or application is missing or inconsistent. | Identify the observed gap and its evidence; avoid global labels. |
| 3 | Understanding demonstrated | Multiple appropriate responses show correctness and sound reasoning, with evidence beyond a single selection. | State the number/type/recency of observations; do not imply long-term retention unless tested. |
| 4 | Strong and retained understanding | Consistent reasoning and transfer are demonstrated, including a delayed recall or later reassessment. | Do not award this state from a short same-session quiz alone. |

The UIE should support an explicit **insufficient evidence / not assessed** state alongside the levels. It may show a provisional state and a confidence/coverage indicator only when the evidence basis is visible. A model's own confidence score must not be presented as student confidence or calibrated certainty unless independently validated.

### 6.3 Evidence handling and classification

- A correct MCQ is one correctness observation. It can be a lucky guess and must not automatically mark a concept as mastered.
- A wrong answer is evidence about that response, not proof of a stable misconception.
- A missing explanation is missing evidence, not proof that the learner was guessing.
- A misconception should be recorded as a hypothesis tied to observed wording/steps and checked with a discriminating follow-up question.
- Confidence should be asked in a lightweight, optional way and recorded as self-report (for example, low/medium/high) before showing correctness feedback when suitable.
- Do not infer confidence, motivation, disability, or intelligence from response time, grammar, language proficiency, or speech behavior.
- If an AI evaluator fails, returns invalid output, or lacks enough reference context, preserve the answer as unevaluated/pending and report the failure. Do not generate a success-shaped fallback.
- Every derived label should be explainable in learner-facing language and challengeable through another attempt or correction.

### 6.4 Adaptive behavior by learning state

| State/evidence | Appropriate next behavior |
|---|---|
| Strong, repeated understanding | Offer a harder question, transfer/application task, or next prerequisite-aware topic. Revisit later to verify retention. |
| Possible guess / uncertain evidence | Ask for a short rationale and confidence, then use a different question testing the same concept. Treat the result as unresolved until evidence is sufficient. |
| Partial understanding | Identify the specific missing connection, explain it using a different representation or example, and offer guided practice that targets that component. |
| Suspected misconception | Describe the specific observed misconception without blaming the learner; contrast the incorrect model with a correct example, then ask a diagnostic question that distinguishes them. |
| Not enough evidence | Say that the system does not know yet and gather one or more appropriate observations. Do not invent a mastery status or recommendation rationale. |
| Repeated difficulty | Reduce task complexity, break the concept into prerequisites, use worked examples or hints, and let the learner choose another explanation style. Avoid repeating near-identical questions. |
| Delayed recall weakened | Offer a short refresher and a new retrieval question; record that earlier evidence was not retained at this later check rather than erasing it. |

## 7. AI decision-making workflow

1. **Establish context and authorization.** Resolve the authenticated user, workspace (personal or classroom), concept, selected language, and allowed source materials. Reject any material or classroom record the user is not authorized to use.
2. **Select the learning objective.** Identify the concept and prerequisite links. If the concept is unclear or no evidence/material exists, ask a clarifying question or use explicitly labeled general educational knowledge where the user chose that mode.
3. **Inspect evidence coverage.** Gather relevant answers, question types, confidence reports, reasoning, application responses, timestamps, and previous follow-ups. Distinguish “no evidence” from “evidence of an incorrect response.”
4. **Choose a diagnostic action.** Select an explanation, a new question, a transfer task, a confidence prompt, a misconception check, or delayed recall based on what is unknown. Avoid redundant question fingerprints and excessive repetition.
5. **Generate with provenance.** Ground note-based questions and feedback in authorized extracted content. Identify when an answer is based on general knowledge rather than the learner's source. Do not invent citations, source support, or student evidence.
6. **Evaluate response dimensions.** Score correctness, relevant reasoning, and application separately where appropriate. Store confidence as student self-report. Do not allow a single aggregate mark to obscure which dimensions were observed.
7. **Validate output and uncertainty.** Check required fields, score bounds, concept references, and source alignment. If the provider fails, output is malformed, or evidence is insufficient, disclose that and refrain from assigning a confirmed understanding state.
8. **Update evidence and provisional state.** Persist the question, answer, elapsed time, optional confidence, evaluation, source, timestamp, and evaluator details. Derive a concept-level state from evidence rules, not from a standalone model assertion.
9. **Explain the decision.** Show the learner what was observed, what remains uncertain, and why this next activity was selected. Offer a correction route.
10. **Reassess and recommend.** Use a different question or later retrieval task to verify improvement/retention; recommend the next topic only when its prerequisites and evidence justify it.

### Current implementation contrast

Current assessment evaluation asks the AI for a 0–1 score, feedback, misconception strings, a simple explanation, and a follow-up question. A score of at least 0.8 is stored as correct. The adaptive module calculates a recency-weighted topic score from up to five recent attempt scores, uses overall accuracy, changes difficulty after repeated high/low scores, and avoids previously used question fingerprints. This is a useful first feedback loop but does not implement the UIE levels or all evidence dimensions above. The UI currently calls the score “measured mastery”; in the target design, this should be replaced or qualified until the evidence-based model exists.

## 8. Progress analytics requirements

The student dashboard should separate observable measures from derived interpretations:

- **Accuracy:** correct responses divided by evaluated responses, with question count and format.
- **Demonstrated understanding:** evidence level per concept, with the evidence basis and recency.
- **Topic mastery:** only if the defined multi-evidence and retention criteria are met; otherwise show a provisional state or “not enough evidence.”
- **Confidence calibration:** compare self-reported confidence with observed correctness over enough observations; show sample size and avoid shaming.
- **Knowledge gaps:** concept-specific missing links grounded in the learner's responses.
- **Misconceptions:** tentative, evidence-linked patterns that the learner can review or correct.
- **Improvement:** compare like-for-like evidence over time; show dates and question types.
- **Retention:** report delayed recall evidence separately from same-session performance.
- **Revision recommendations:** give a concrete next action and explain the evidence behind it.
- **Time:** show recorded session and response time as context, not as a proxy for ability or attention.

Use neutral language. Never display unverified understanding as confirmed mastery. Keep empty states honest; no demo counts, seeded progress, or fabricated recommendations.

## 9. Data and privacy requirements

### Authorization

- Students own and control their personal learning data.
- Every personal-data route is authenticated and scoped to the current account.
- Teachers access only classrooms they own/administer and only data for current authorized members.
- A teacher has no default access to personal tutor conversations, personal uploads, or personal-space analytics.
- Classroom joining is voluntary and its sharing scope must be shown before the student confirms.
- Access should be revocable and auditable; leaving a classroom must not silently delete personal work.
- Teacher and student roles must be enforced server-side, not only hidden in the frontend.

### Data minimization and lifecycle

- Collect only information needed for learning or explicit preferences.
- Treat answers, confidence, inferred gaps, and learning profiles as sensitive educational data.
- Explain retention and deletion behavior for accounts, uploads, conversations, derived analytics, and classroom submissions.
- Support export and account deletion under a documented policy before production use.
- Keep personal and classroom records logically separated; preserve provenance for derived AI feedback.
- Do not log passwords, API keys, raw uploaded material, or unnecessary answer content.

### External processing and accessibility

- OpenAI API requests are server-side; never expose keys in frontend code or browser responses.
- Note text sent to an external AI provider leaves the local machine. Disclose this before use and obtain required institutional/guardian permission.
- Browser speech recognition may process audio through a browser/vendor service. Dictation is optional, requires explicit learner action, and text input must remain available.
- Do not store raw audio unless a separately reviewed, consented feature requires it.
- Accessibility preferences are optional user settings, not medical diagnoses. Do not infer a disability from those settings.
- Apply transport security, secure cookies, secrets management, rate limits, audit controls, backups, retention, and incident response before real-world deployment.

## 10. Existing project feature mapping

### Status definitions

- **Implemented:** code and/or tests establish that the core behavior exists locally.
- **Partial:** some behavior exists but does not satisfy the full product requirement.
- **Missing:** no corresponding workflow/data feature was found in the inspected project.
- **Unverified:** integration or behavior is implemented/configured but has not passed the necessary real-service/device test.

The mapping describes the inspected workspace as of 4 December 2026. A configured API key is not evidence that a provider feature works; previous real OpenAI note-analysis, question-generation, and answer-evaluation requests returned HTTP 429.

| Requirement | Existing implementation | Status | Missing functionality | Related files/components | Backend requirements | Frontend requirements | External API dependencies | Testing requirements |
|---|---|---|---|---|---|---|---|---|
| Public product discovery | Landing page describes personal learning, notes, practice, and optional teacher participation; AI configuration status is disclosed. | Partial | Explain evidence-based understanding levels, workspace privacy boundary, AI data processing, and precise supported capability per feature. | `frontend/index.html`, `frontend/app.js`, `frontend/styles.css` | Health and AI status endpoints exist. | Public capability/privacy explanation and accessible disclosures. | None for landing; OpenAI status is informational. | Landing copy and links; signed-out status and unconfigured-provider behavior. |
| Student and teacher registration/login | Student/teacher role selection, account creation/login, password hashing, opaque session token, HttpOnly cookie, logout. | Partial | Email verification, recovery, rate limiting, account lifecycle, and security review. | `backend/main.py`, `backend/security.py`, `backend/database.py`, `frontend/index.html`, `frontend/app.js` | Authenticated identity and ownership checks exist. | Auth forms and error states exist; role-specific full workspaces do not. | No external identity provider. | Registration/login/logout, invalid credentials, expiry, duplicate account, security tests. |
| Personalized onboarding | Saved communication preferences with language, modality, learning approach, reading size, contrast, and simple wording. | Partial | First-run guided setup, revisitable learning goals, appropriate skip behavior, and no inferred ability/diagnosis. | `backend/main.py`, `backend/database.py`, `frontend/index.html`, `frontend/app.js` | Preferences are account-owned and validated. | Settings page exists; onboarding flow does not. | Browser voice APIs optional. | Persistence, validation, isolation, keyboard/accessibility, first-run/skip flows. |
| Personal Learning Space | User-owned subjects, topics, materials, sessions, assessments, attempts, tutor histories, and preferences. | Partial | Explicit UI model of a personal workspace and data export/deletion/lifecycle controls. | `backend/database.py`, `backend/main.py`, `frontend/index.html`, `frontend/app.js` | Account-scoped tables and route ownership checks exist. | A personal dashboard/library exists. | None for local persistence. | Cross-user authorization, persistence, deletion, and data lifecycle tests. |
| Classroom Learning Space and strict separation | No classroom, membership, or teacher-student relationship tables/routes found. | Missing | Classroom-specific resources, assignments, assessment submissions, permissions, revocation, and auditable access. | Current teacher notice in `frontend/index.html`; no classroom components. | Add separate classroom entities and authorization model only after approval. | Distinct workspace navigation and membership/share confirmation. | Hosting/storage may be needed later; no classroom API provider required. | Teacher isolation, student consent, membership revocation, cross-class access denial. |
| Teacher registration and workspace | Teacher account role and a teacher label/dashboard title; notice states class sharing is not connected. Teacher can manage their own content. | Partial | Teacher-only dashboard, classroom creation, roster, assignments, assessment management, and authorized analytics. | `backend/main.py`, `backend/database.py`, `frontend/index.html`, `frontend/app.js` | Enforce teacher-only permissions on future classroom APIs. | Current screens largely reuse personal workspace; notice describes limitation. | None for the current personal teacher account. | Role boundary tests; teacher cannot read another user's personal data. |
| Personal subject/topic management | Create/list/delete own subjects and create/list topics; uniqueness and ownership checks. | Implemented | Subject/topic prerequisite relationships and richer learning-objective metadata. | `backend/main.py`, `backend/database.py`, `frontend/index.html`, `frontend/app.js` | Personal CRUD and ownership checks exist. | Library with empty states, forms, and selected subject view. | None. | CRUD, duplicate names, cross-account IDs, cascade behavior. |
| Personal learning material upload | PDF, DOCX, TXT, Markdown, JPEG, PNG, and WEBP validation and extraction; private file and extracted text saved per user. | Partial | Malware scanning, durable private object storage, retention policy, chunking, and citation/provenance metadata. | `backend/materials.py`, `backend/main.py`, `backend/config.py`, `backend/database.py`, `frontend/index.html`, `frontend/app.js` | Upload validation/ownership and text storage exist. | Tutor page accepts pasted text and supported files; images/scanned PDFs require explicit Gemini processing consent. Automated and live synthetic multimodal checks passed. | Gemini account/key for multimodal extraction; no separate OCR provider. | File types/size, consent, extraction, ownership, deletion, storage failures, live model availability. |
| AI analysis of notes | Endpoint requests concept/topic extraction from material and saves topics. | Unverified | Live provider success; topic-to-source provenance; chunk-aware long-document processing; validation/review UX; protect against unsupported extraction. | `backend/main.py`, `backend/ai.py`, `backend/materials.py`, `frontend/app.js` | OpenAI adapter and authenticated material ownership are present. | “Analyze topics” action exists and reports API failures. | OpenAI Responses API; configured key, but previous call returned HTTP 429. | Real valid/invalid provider responses, source-grounding, large notes, failure and retry handling. |
| Independent general AI tutor | Persisted general conversation with no topic/subject/material; topic tutor can include owned subject notes and uses preference settings. | Unverified | Successful live AI response; reliable source-basis/provenance; evidence-linked diagnostic dialogue and stronger context retrieval. | `backend/main.py`, `backend/database.py`, `backend/ai.py`, `frontend/index.html`, `frontend/app.js` | Account-scoped general and topic conversations; AI calls are server-side. | Tutor panel, conversation selector, language and accessibility controls. | OpenAI required for responses; previous live AI calls were rate-limited. | Auth/isolation, general vs topic prompt context, provider failure, successful live request, multilingual output. |
| AI question generation | Supports MCQ, short, long, descriptive, and problem-solving question types; stores answer key privately and avoids existing question fingerprints. | Unverified | Successful live generation; question quality and source citations; no-note/general practice mode; concept-level objective and prerequisite tagging. | `backend/main.py`, `backend/ai.py`, `backend/adaptive.py`, `backend/database.py`, `frontend/index.html`, `frontend/app.js` | Topic/session validation, duplicate tracking, question persistence. | Practice setup and answer form exist. | OpenAI required; previous generation request returned HTTP 429. | Real generation per type, answer-key correctness, source grounding, invalid outputs, duplicates, provider outage. |
| AI answer evaluation and feedback | Saves answer, 0–1 score, threshold correctness, feedback, misconception strings, and response time; returns simple explanation/follow-up. | Unverified | Confidence capture; separate reasoning/application dimensions; follow-up response loop; evaluator calibration; provenance and review/correction path. | `backend/main.py`, `backend/ai.py`, `backend/database.py`, `frontend/app.js` | Assessment ownership/session validation and attempt persistence exist. | Answer form, loading/error states, result and follow-up display exist. | OpenAI required; previous live evaluation returned HTTP 429. | Real provider evaluation; partial answers, MCQ lucky guesses, unsupported claims, output validation, error/pending state. |
| Understanding Intelligence Engine | Score, correctness, feedback, misconception strings, recent attempts, response time, and recency-weighted topic value. | Partial | Evidence levels 0–4; confidence calibration; rationale, transfer, consistency and delayed recall; uncertainty; explainable evidence aggregation; misconception verification. | `backend/adaptive.py`, `backend/main.py`, `backend/database.py`, `frontend/app.js` | New evidence data model and derivation rules would be needed. | Show evidence type, count, recency, uncertainty, and learner-facing explanations. | AI evaluator may assist, but model output alone must not determine a level. | Rule/unit tests, expert-reviewed scenarios, single-MCQ non-mastery case, calibration, retention, fairness and language-quality evaluation. |
| Adaptive difficulty and question variety | Difficulty changes after repeated high/low scores; recent questions and fingerprints are used to avoid repeat questions. | Partial | Adapt by understanding state, question type, confidence, misconception and prerequisite gap; prevent excessive repetition; add transfer and delayed recall. | `backend/adaptive.py`, `backend/main.py`, `backend/database.py` | Persist richer evidence and track concept/question relationships. | Explain why the next question is selected and allow learner choice. | OpenAI required for question generation. | Deterministic adaptation tests and AI-generated variety/quality tests; repeat-loop edge cases. |
| Learning sessions and time | Start/finish topic session; save timestamps and answer response milliseconds; show session history. | Partial | Reliable interruption/recovery behavior, concept-level active time, idle handling, and privacy-safe time interpretation. | `backend/main.py`, `backend/database.py`, `frontend/app.js` | Persist timing with session ownership. | Session controls and history exist. | None. | Clock/time edge cases, duplicate finish, refresh/interruption, multiple sessions, no ability inference from time. |
| Progress analytics and recommendations | Shows attempt count, score-based recommendation, accuracy, response time, feedback, and misconception strings. Unassessed topics remain unscored. | Partial | Demonstrated understanding, calibration, evidence-linked gaps, misconceptions as hypotheses, comparable improvement, retention, and qualified mastery. | `backend/adaptive.py`, `backend/main.py`, `frontend/index.html`, `frontend/app.js` | Metrics need auditable definitions and evidence history. | Analytics and dashboard sections exist; current UI uses a score as “measured mastery.” | OpenAI supplies evaluation, but calculations can be local. | Empty/unassessed states, metric formula tests, historical comparisons, no unsupported mastery claims. |
| Accessibility and multilingual use | Saved settings; high contrast and caption sizing; optional browser dictation and speech synthesis; tutor/question language selectors. | Partial | Verify actual browser/device speech, broader localization, complete keyboard/screen-reader review, and visual/sign-language modes if separately approved. | `backend/main.py`, `backend/database.py`, `frontend/index.html`, `frontend/app.js`, `frontend/styles.css` | Preferences API exists; no raw audio endpoint. | Text-first interaction, preferences and browser voice controls exist. | Browser Web Speech APIs; external processing may occur for dictation. AI translation/explanation requires OpenAI. | Target-device permission/audio tests; language coverage; keyboard, contrast, screen-reader, and failure fallback tests. |
| AI provider operations and transparency | Server-side OpenAI adapter, status route, no-secret status payload, `store=false`, explicit rate-limit errors. | Unverified | Resolve quota/rate limits; verify every live workflow; provider timeout/cost controls, monitoring, privacy retention review, and model/version governance. | `backend/ai.py`, `backend/config.py`, `backend/main.py`, `.env.example`, `docs/INTEGRATIONS.md` | Secret configuration and error handling exist. | AI status and disabled/unavailable messaging exist. | OpenAI API is required for current AI features; usage is metered. | Secret non-disclosure, no API key in browser/logs, live smoke tests, quota/outage handling, budget limits. |
| Production readiness | Local FastAPI, SQLite, local upload disk, CORS configuration and deployment guidance. | Partial | Managed DB/object storage, migrations, TLS, backups/restore, production CORS, secrets manager, account recovery, monitoring, retention, abuse/security controls, deployment. | `backend/config.py`, `backend/main.py`, `docs/DEPLOYMENT.md`, `docs/ARCHITECTURE.md` | Production storage and operational safeguards required. | Production origins and deployment configuration required. | Hosting, managed database, private object storage; email provider if verification/recovery selected. | Staging deployment, restore drills, security review, CORS/cookie checks, load and failure tests. |

### Inspected implementation references

- [Backend routes and validation](../backend/main.py)
- [Database schema and additive preference migration](../backend/database.py)
- [Current adaptive calculations](../backend/adaptive.py)
- [OpenAI request/error adapter](../backend/ai.py)
- [Upload parsing and local storage](../backend/materials.py)
- [Frontend screens](../frontend/index.html)
- [Frontend workflows and rendering](../frontend/app.js)
- [Backend tests](../tests/test_backend.py)
- [Architecture](./ARCHITECTURE.md), [API reference](./API.md), [integration checklist](./INTEGRATIONS.md), and [testing guide](./TESTING.md)

## 11. Missing functionality and suggested implementation phases

This section is a planning sequence, not approval to implement.

### Current gaps that block product-vision claims

1. Real OpenAI calls have returned HTTP 429. Until successful real tests pass, note analysis, generated assessments, answer evaluation, and AI tutoring must remain identified as unverified.
2. The current score-based “mastery” does not represent the requested evidence levels and can overstate what an attempt proves.
3. Confidence, confidence calibration, reasoning evidence as a separate field, transfer/application evidence, consistency criteria, and delayed retention checks are absent.
4. Follow-up questions are returned as text, but there is no structured diagnostic exchange that captures and evaluates the learner's follow-up answer.
5. Teacher classes, joining codes, classroom resource separation, assignments, student membership, submissions, and teacher analytics do not exist.
6. Guided onboarding, learning goals, and classroom-sharing consent flows do not exist.
7. AI context currently sends bounded extracted text rather than a retrieval/chunking/indexing system. Gemini handles image/scanned-PDF text extraction, but source citations/provenance are absent.
8. Production storage, deployment, account recovery, retention/deletion/export policy, and operational safeguards are incomplete.
9. Browser dictation and speech synthesis are implemented as optional controls but real device behavior has not been verified. Sign-language recognition and generated visual lessons are not available.

### Suggested future phases

**Phase A — establish trustworthy baseline**

- Restore OpenAI project quota/rate access and run real note analysis, question-generation, evaluation, and tutor workflows without exposing secrets.
- Record provider/model, response-validation, latency, cost, failure, and source-grounding results.
- Remove or relabel score-only “mastery” language until a validated evidence model exists.
- Document data processing, retention, consent, and student-data handling requirements.

**Phase B — define and validate the Understanding Intelligence Engine**

- Design a normalized evidence model for responses, confidence self-report, reasoning, transfer, source, evaluator provenance, and delayed checks.
- Define deterministic, explainable criteria for levels 0–4 plus “not assessed/insufficient evidence.”
- Review educational scenarios with qualified educators and diverse learners before presenting levels as progress claims.
- Add targeted tests for lucky MCQ answers, unexplained correct answers, partial reasoning, suspected misconceptions, uncertain evidence, and later retention.

**Phase C — implement the evidence-driven personal learning loop**

- Add a structured diagnostic follow-up flow and diverse question selection.
- Adapt the teaching action—not just numeric difficulty—to evidence: alternate explanation, worked example, transfer task, prerequisite review, or delayed recall.
- Add retrieval and source provenance for long notes, plus clearer general-knowledge vs note-grounded behavior.
- Update dashboard analytics to show evidence basis, uncertainty, recency, confidence calibration, and retention without overclaiming.

**Phase D — build optional classroom workflows**

- Design classroom ownership, membership, invitations/joining codes, revocation, consent, and access-audit policy.
- Keep classroom resources/assignments separate from personal materials and conversations.
- Add teacher resource management, assignments, assessments, submissions, and authorized class analytics.
- Add tests for voluntary joining, least privilege, cross-class isolation, and no teacher access to personal spaces.

**Phase E — accessibility, quality, and production readiness**

- Run target-device accessibility and speech testing; retain text as a complete fallback.
- Add localization and accessible UI testing; consider visual/sign-language capabilities only after separate feasibility, privacy, safety, and evaluation review.
- Select deployment/database/object-storage/email providers only when that stage is approved; configure secrets and production origins securely.
- Establish backup/restore, deletion/retention, monitoring, rate limits, incident response, and security review before real student deployment.

## Product decision guardrails

- Do not convert this specification directly into code without explicit approval.
- Do not mark an integration “working” based on configuration alone.
- Do not describe a score or AI classification as confirmed understanding without the required evidence.
- Do not merge the personal and classroom workspaces for implementation convenience.
- Do not make teacher involvement, uploads, speech, or external accounts required for independent learning.

## 12. Expanded product vision and current-status addendum — 5 December 2026

This addendum incorporates the expanded LearnMate vision. The capabilities below describe the intended product, not a claim that each feature is already available. Where current implementation status is stated, it reflects the tests and smoke tests recorded in `docs/LEARNMATE_MASTER_PROGRESS.md`.

### Product experience and workspaces

- The public landing page should introduce LearnMate with a friendly, welcoming guide (a 3D robot is a design goal), explain how it helps students and teachers, and offer obvious registration and sign-in paths. The visual guide must not be required for navigation or carry essential information that is unavailable as text.
- After registration, users should be able to set communication and accessibility preferences before entering their role-appropriate workspace. Preferences must be optional, revisitable, and treated as user choices—not diagnoses. Students and teachers should receive distinct, understandable onboarding.
- Student Personal Learning is independent of classrooms, teachers, and uploaded materials. Classroom Learning is a separate, optional context that a student enters deliberately. A teacher must never gain access to a student's private personal conversations or materials just because they share a classroom.
- Both workspaces should provide a text-first AI Tutor. A user can ask educational questions without study materials; selecting an authorized resource changes the tutor to material-grounded mode. The interface must identify the active mode and be honest when a selected source does not support an answer.

### Accessibility and communication

- Every essential journey—including authentication, tutoring, practice, classroom joining, and assessment—must be usable without a microphone or audio output. Typing, readable text, keyboard navigation, and captions/transcripts should remain available wherever relevant.
- Preferences may include text-first learning, captions, visual explanations, reading/contrast adjustments, language, and optional voice interaction. Voice is an enhancement, never a gate.
- Visual explanations such as diagrams or step-by-step demonstrations are a target capability; they must be accurate, accessible to assistive technology where possible, and offered alongside text.
- Indian Sign Language (ISL) support is a future goal for LearnMate's Indian learners. Only reviewed, appropriately sourced sign-language content should be presented as verified. Camera-based sign recognition and automatic text-to-sign video generation are exploratory future work, not current functionality.
- No sign-language API, content supplier, or recognition model has been selected. Do not request credentials or imply that an account is needed until a concrete implementation is approved. A curated, reviewed local collection may be preferable for an initial sign-language learning resource.

### Teacher-led teaching and student support

1. A teacher creates a classroom and receives a unique joining code. Students choose whether to join using their own accounts and should be told what classroom information will be shared.
2. The teacher organizes resources by subject and concept, identifies what was taught, and selects relevant material. Resource formats and processing status must be clear; unsupported, unreadable, or unprocessed content must not be treated as understood by the AI.
3. Teachers should eventually be able to generate quizzes from selected taught concepts and sources, choosing question count and formats (including multiple choice, short answer, and long answer), then review before assigning.
4. For multiple-choice work, learners may explain their choice and optionally report whether they knew, were unsure, or guessed. Written answers should be evaluated for reasoning and conceptual meaning, not keyword overlap alone.
5. A wrong answer or difficulty may have several possible explanations—concept confusion, missing prerequisites, language, an unclear explanation, or a mismatch in teaching approach. These are hypotheses, not diagnoses. The system should gather more evidence with a suitable follow-up before making stronger claims.
6. Teachers should eventually see authorized, evidence-based classroom summaries: concepts with repeated difficulty, how widespread a difficulty is, students who may need support, and the evidence and uncertainty behind each signal. A class-wide pattern may suggest revisiting a lesson; it must not automatically blame a learner or teacher.
7. Students should be able to ask for help privately. The teacher may see a deliberately scoped classroom support request or learning signal, but not the student's private personal tutor conversation. The interface and data model must make that boundary explicit.

### Current implementation status correction

The original 4 December audit below predates subsequent implementation. Use this correction when interpreting its older “missing” observations:

- **Entry/auth and onboarding:** Student and teacher registration/login, session restoration/logout, and student/teacher onboarding/preferences have automated coverage. Browser-level verification remains untested.
- **Personal Learning and practice:** Personal subjects/topics/materials, saved practice, and no-material topic-to-General-Tutor fallback are implemented. The backend still requires readable material to generate a topic practice question; this is surfaced as a separate path to add material or use the general tutor.
- **AI Tutor:** General and material-based modes, source selection, persisted follow-up context, and authorization checks are implemented. Real Gemini smoke tests for general tutoring and selected personal material returned responses in temporary test data. These tests do not establish ongoing availability, accuracy, quota, or production readiness.
- **Classroom basics:** Teacher-owned classroom creation/joining and role/membership-checked classroom resources, assignments, student submissions, and teacher feedback are implemented and covered by backend tests. Personal and classroom learning remain separate.
- **Understanding Intelligence Engine:** The current prototype records reasoning, optional confidence, explanation/application evaluations, consistency, diagnostic follow-ups and delayed-recall evidence, then derives provisional levels with local rules. These rules and AI evaluations have automated tests but have not been independently validated for educational accuracy, fairness, or learning outcomes; labels must remain provisional and non-diagnostic.
- **Still missing or incomplete:** Configurable AI-generated classroom quizzes and their review/publishing lifecycle; evidence-based classroom analytics; scoped private support requests and trends; classroom file uploads; verified visual-lesson and ISL experiences.
- **Tutor resources:** Students can paste study text or add personal PDF, DOCX, TXT, Markdown, JPEG, PNG, or WEBP files from the Tutor page. Text extraction is local for text-selectable documents; images and scanned PDFs require consent and use Gemini multimodal extraction. Backend tests pass, and synthetic PNG/scanned-PDF extraction plus temporary API upload/persistence were verified against live Gemini; ongoing service availability is not guaranteed.
- **Registration/workspace decision:** Keep Student/Teacher role selection during registration. After accessibility preferences, route the account to its matching role-specific workspace. Do not add a separate workspace role switch or change auth/authorization behavior without renewed approval.
- **AI integration:** Gemini is the provider used for the verified live smoke tests recorded in the progress log. The server-side provider configuration and secret must remain private. A status endpoint reporting configured/unverified is not itself a successful request. Quota, network, model availability, quality, and ongoing behavior still require explicit checks.
- **Browser verification:** Tutor resource controls were inspected in the running app at desktop and 360px widths with no horizontal overflow; no upload was submitted in the authenticated session. Registration submission, onboarding, dashboard workflows, responsive behavior across other devices, and keyboard/screen-reader usability remain unverified.

### Integration and credential planning

| Integration/capability | Need and status | Account/credential guidance |
|---|---|---|
| Gemini AI API | Required for live AI tutoring and AI generation/evaluation in the current setup; smoke-tested for general and personal-material tutoring, but runtime availability and quota are not guaranteed. | A provider account and server-side API key are needed for live use. Configure only in a local ignored environment file or a deployment secret store; never paste the key into frontend code, screenshots, or public documentation. No key is requested for this documentation update. |
| Local authentication, SQLite, and classroom workflows | Core account, persistence, and classroom basics run locally; no external API credential is inherently required. | No third-party account required for local development. Production hosting and managed services are later deployment decisions. |
| Document reading and image/OCR support | Personal PDF/DOCX/TXT/Markdown extraction is local; image and scanned-PDF extraction uses the existing Gemini integration. Classroom file upload is not implemented. | No separate OCR account is required. Gemini's server-side API key and usage limits apply; a real multimodal extraction smoke test is still needed. |
| Captions/transcripts and optional voice | Text-first interaction and preference controls exist; browser speech APIs are optional and have not been verified across target devices. | No credential is normally required for browser-native capabilities, but dictation may involve browser/vendor processing. Keep typed interaction fully usable. |
| Reviewed ISL learning content / sign recognition | ISL resources are a future inclusive-learning goal. No verified content integration or recognition model is implemented or selected. | No account or credential is currently needed. Any future vendor, dataset, or content service requires separate review for accuracy, consent, privacy, licensing, and cost before selection. |

Third-party pricing, usage quotas, and availability can change. Confirm the provider's current terms when a real integration is selected; this document does not promise that any external service is free or available without limits.

### Suggested next product phases

1. **Entry and inclusive onboarding:** verify the actual landing/auth journey; make accessibility preferences and workspace choice clear, optional, and revisitable; retain complete text/keyboard use.
2. **Teacher teaching workflow:** extend current classroom basics with classroom resource files and concept organization, then configurable AI quiz generation with teacher review and publication.
3. **Evidence-based learning:** add learner confidence/rationale capture, structured diagnostic follow-ups, evaluator provenance, and cautiously designed evidence aggregation before showing mastery claims.
4. **Classroom insight and private support:** implement scoped student help requests and teacher views of authorized, privacy-preserving concept trends, distinguishing individual and class-wide evidence.
5. **Visual and sign-language support:** validate visual explanations, captions/transcripts, and reviewed ISL content with deaf and non-speaking learners before claiming support; treat camera recognition and generated sign videos as separate research and consent decisions.
6. **Production readiness:** review student-data privacy, retention/deletion, AI-provider costs and quotas, accessibility on target devices, security, and deployment operations before real-world use.
