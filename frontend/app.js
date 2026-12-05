const state = {
  user: null,
  ai: null,
  overview: null,
  subjects: [],
  topics: [],
  materials: [],
  recommendations: [],
  sessions: [],
  attempts: [],
  pendingDiagnostic: { pending_submissions: [], diagnostic_sequences: [] },
  delayedRecalls: [],
  currentSubjectId: null,
  sessionId: null,
  currentQuestion: null,
  questionStartedAt: 0,
  isDelayedRecall: false,
  activeSequence: null,
  diagnosticStepStartedAt: 0,
  conversationId: null,
  classroomId: null,
  classrooms: [],
  preferences: null,
  preferredLanguage: "English",
  activeQuizId: null,
  tutorSending: false,
  onboardingRevisit: false,
};

const COMMUNICATION_LANGUAGES = [
  ["English", "en-IN", "English", "ltr"],
  ["Kannada", "kn-IN", "Kannada (ಕನ್ನಡ)", "ltr"],
  ["Hindi", "hi-IN", "Hindi (हिन्दी)", "ltr"],
  ["Tamil", "ta-IN", "Tamil (தமிழ்)", "ltr"],
  ["Telugu", "te-IN", "Telugu (తెలుగు)", "ltr"],
  ["Malayalam", "ml-IN", "Malayalam (മലയാളം)", "ltr"],
  ["Marathi", "mr-IN", "Marathi (मराठी)", "ltr"],
  ["Urdu", "ur-IN", "Urdu (اردو)", "rtl"],
];

const COMMUNICATION_PRESETS = {
  "listen-type": { input_modes: ["text"], output_modes: ["speech", "written", "captions"], learning_styles: ["step_by_step"] },
  "speak-read": { input_modes: ["voice"], output_modes: ["written", "captions"], learning_styles: ["step_by_step"] },
  "text-first": { input_modes: ["text"], output_modes: ["written", "captions"], learning_styles: ["step_by_step"] },
  "voice-text": { input_modes: ["text", "voice"], output_modes: ["speech", "written", "captions"], learning_styles: ["step_by_step"] },
};
let activeRecognition = null;
let activeSpeechControls = null;

const byId = (id) => document.getElementById(id);
const make = (tag, className, text) => {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
};

window.pickOption = (options, title) => {
  const choice = prompt(`${title}\\n\\n` + options.join("\\n\\n"), "");
  if (choice === null || choice.trim() === "") return null;
  const num = parseInt(choice.trim());
  if (Number.isNaN(num) || num < 1 || num > options.length) return null;
  return options[num - 1];
};

const API_BASE = (window.location.port === "8000" || window.location.port === "8001")
  ? ""
  : window.location.protocol + "//" + window.location.hostname + ":8000";

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const isForm = options.body instanceof FormData;
  if (options.body && !isForm) headers.set("Content-Type", "application/json");
  let response;
  try {
    response = await fetch(`${API_BASE}/api${path}`, {

      ...options,
      headers,
      body: options.body && !isForm ? JSON.stringify(options.body) : options.body,
      credentials: "include",
    });
  } catch (error) {
    if (error instanceof TypeError) {
      throw new Error("The LearnMate server could not be reached. Start the backend and try again.");
    }
    throw error;
  }
  const contentType = response.headers.get("content-type") || "";
  const result = response.status === 204
    ? null
    : contentType.includes("application/json")
      ? await response.json()
      : null;
  if (!response.ok) {
    if (response.status === 401 && state.user) {
      state.user = null;
      showSignedOut("Your session expired. Please sign in again.", true);
    }
    const detail = result && typeof result.detail === "string"
      ? result.detail
      : `The request failed with status ${response.status}.`;
    throw new Error(detail);
  }
  return result;
}

function showMessage(target, text, kind = "error") {
  if (!target) return;
  target.textContent = text;
  target.classList.toggle("success-message", kind === "success");
  target.hidden = !text;
}

function populateLanguageOptions() {
  [
    "student-preferred-language",
    "input-language",
    "output-language",
    "study-language",
    "tutor-language",
    "onboarding-input-language",
    "onboarding-output-language",
  ].forEach((id) => {
    const select = byId(id);
    if (!select) return;
    select.replaceChildren();
    COMMUNICATION_LANGUAGES.forEach(([name, , displayLabel]) => select.add(new Option(displayLabel || name, name)));
  });
}

function languageName(tag) {
  return COMMUNICATION_LANGUAGES.find(([name, languageTag]) => languageTag === tag || name === tag)?.[0] || "English";
}

function languageTag(name) {
  return COMMUNICATION_LANGUAGES.find(([label]) => label === name)?.[1] || "en-IN";
}

function languageDirection(nameOrTag) {
  const entry = COMMUNICATION_LANGUAGES.find(([name, tag]) => name === nameOrTag || tag === nameOrTag);
  return entry?.[3] || "ltr";
}

function hasUrduScript(text) {
  return /[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]/.test(text || "");
}

function getActiveStudentLanguage() {
  return byId("student-preferred-language")?.value
    || state.preferredLanguage
    || "English";
}

function applyStudentLanguageUI(langValue) {
  const canonical = languageName(langValue);
  const tag = languageTag(canonical);
  const dir = state.user?.role === "student" ? languageDirection(canonical) : "ltr";
  state.preferredLanguage = canonical;
  [
    "student-preferred-language",
    "study-language",
    "tutor-language",
    "output-language",
  ].forEach((id) => {
    const el = byId(id);
    if (el && el.value !== canonical) el.value = canonical;
  });
  document.documentElement.lang = tag;
  document.body.dataset.language = canonical;
  document.body.dataset.textDir = dir;
  [
    "question-area",
    "diagnostic-area",
    "student-quiz-runner",
    "tutor-thread",
    "tutor-input",
    "classroom-resource-list",
  ].forEach((id) => {
    const el = byId(id);
    if (el) el.dir = dir;
  });
}

async function setStudentPreferredLanguage(langValue, { reloadActiveQuiz = true } = {}) {
  const canonical = languageName(langValue);
  applyStudentLanguageUI(canonical);
  if (!state.user) return;
  try {
    const saved = await api("/student/language", {
      method: "PUT",
      body: { language: canonical },
    });
    applyStudentLanguageUI(saved.preferred_language || canonical);
    if (state.preferences) {
      state.preferences.output_language = saved.language_tag || languageTag(canonical);
    }
    if (
      reloadActiveQuiz
      && state.user?.role === "student"
      && state.activeQuizId
      && byId("student-quiz-runner")
      && !byId("student-quiz-runner").hidden
      && byId("student-quiz-runner").querySelector("form")
    ) {
      await openStudentQuizRunner(state.activeQuizId);
    }
  } catch (error) {
    notify(`Unable to save language preference: ${error.message}`, "error");
  }
}

async function loadStudentLanguagePreference() {
  if (!state.user) return;
  try {
    const info = await api("/student/language");
    applyStudentLanguageUI(info.preferred_language || "English");
  } catch (error) {
    applyStudentLanguageUI("English");
  }
}

function speechRecognitionConstructor() {
  return window.SpeechRecognition || window.webkitSpeechRecognition || null;
}

function updateVoiceInputStatus() {
  const button = byId("tutor-mic");
  if (!button) return;
  const status = byId("voice-input-status");
  if (!speechRecognitionConstructor()) {
    button.disabled = true;
    status.textContent = "Voice dictation is not supported by this browser. You can type instead.";
    return;
  }
  if (!state.preferences?.input_modes.includes("voice")) {
    button.disabled = true;
    status.textContent = "Enable Voice dictation in Accessibility settings and save to use this control.";
    return;
  }
  if (!state.ai?.configured) {
    button.disabled = true;
    status.textContent = "AI is unavailable, so the study companion cannot accept a question right now.";
    return;
  }
  button.disabled = false;
  status.textContent = "Click Dictate to start. Review the transcript before sending; your browser may process voice input online.";
}

function applyCommunicationPreferences(preferences) {
  state.preferences = preferences;
  const form = byId("preferences-form");
  form.elements.communication_profile.value = preferences.communication_profile;
  form.querySelectorAll('input[name="input_modes"]').forEach((input) => {
    input.checked = preferences.input_modes.includes(input.value);
  });
  form.querySelectorAll('input[name="output_modes"]').forEach((input) => {
    input.checked = preferences.output_modes.includes(input.value);
  });
  form.querySelectorAll('input[name="learning_styles"]').forEach((input) => {
    input.checked = preferences.learning_styles.includes(input.value);
  });
  form.elements.input_language.value = languageName(preferences.input_language);
  form.elements.output_language.value = languageName(preferences.output_language);
  form.elements.speech_rate.value = String(preferences.speech_rate);
  form.elements.caption_size.value = preferences.caption_size;
  form.elements.simple_language.checked = preferences.simple_language;
  form.elements.high_contrast.checked = preferences.high_contrast;
  applyStudentLanguageUI(languageName(preferences.output_language));
  document.body.dataset.captionSize = preferences.caption_size;
  document.body.classList.toggle("high-contrast", preferences.high_contrast);
  updateVoiceInputStatus();
}

async function loadCommunicationPreferences() {
  try {
    const preferences = await api("/preferences/communication");
    applyCommunicationPreferences(preferences);
  } catch (error) {
    showMessage(byId("preferences-message"), `Unable to load your communication preferences: ${error.message}`);
    updateVoiceInputStatus();
  }
}

function selectCheckboxValues(form, name, values) {
  form.querySelectorAll(`input[name="${name}"]`).forEach((input) => {
    input.checked = values.includes(input.value);
  });
}

function applyCommunicationPreset(profile) {
  const preset = COMMUNICATION_PRESETS[profile];
  if (!preset) return;
  const form = byId("preferences-form");
  selectCheckboxValues(form, "input_modes", preset.input_modes);
  selectCheckboxValues(form, "output_modes", preset.output_modes);
  selectCheckboxValues(form, "learning_styles", preset.learning_styles);
}

async function saveCommunicationPreferences(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const values = (name) => [...form.querySelectorAll(`input[name="${name}"]:checked`)]
    .map((input) => input.value);
  const payload = {
    communication_profile: form.elements.communication_profile.value,
    input_modes: values("input_modes"),
    output_modes: values("output_modes"),
    learning_styles: values("learning_styles"),
    input_language: languageTag(form.elements.input_language.value),
    output_language: languageTag(form.elements.output_language.value),
    speech_rate: Number(form.elements.speech_rate.value),
    caption_size: form.elements.caption_size.value,
    simple_language: form.elements.simple_language.checked,
    high_contrast: form.elements.high_contrast.checked,
  };
  if (!payload.input_modes.length || !payload.output_modes.length || !payload.learning_styles.length) {
    showMessage(byId("preferences-message"), "Choose at least one input method, output method, and learning approach.");
    return;
  }
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    const saved = await api("/preferences/communication", { method: "PUT", body: payload });
    applyCommunicationPreferences(saved);
    showMessage(byId("preferences-message"), "Your preferences are saved to your account.", "success");
  } catch (error) {
    showMessage(byId("preferences-message"), error.message);
  } finally {
    button.disabled = false;
  }
}

function startVoiceDictation() {
  if (activeRecognition) {
    activeRecognition.stop();
    return;
  }
  const Recognition = speechRecognitionConstructor();
  if (!Recognition) {
    updateVoiceInputStatus();
    return;
  }
  const tag = languageTag(byId("input-language").value);
  if (!tag) {
    showMessage(byId("voice-input-status"), "Voice input is not configured for this language. Choose another language or type instead.");
    return;
  }
  const button = byId("tutor-mic");
  const input = byId("tutor-input");
  const recognition = new Recognition();
  activeRecognition = recognition;
  recognition.lang = tag;
  recognition.interimResults = false;
  recognition.maxAlternatives = 1;
  recognition.onstart = () => {
    button.setAttribute("aria-pressed", "true");
    button.textContent = "Listening…";
    byId("voice-input-status").textContent = "Listening. Speak now; you can review or edit the transcript before sending.";
  };
  recognition.onresult = (event) => {
    const transcript = event.results[0][0].transcript.trim();
    if (transcript) {
      input.value = input.value.trim()
        ? `${input.value.trim()} ${transcript}`
        : transcript;
      input.focus();
      byId("voice-input-status").textContent = "Transcript ready. Review or edit it before sending.";
    }
  };
  recognition.onerror = (event) => {
    const detail = event.error === "not-allowed"
      ? "Microphone permission was denied. Allow it in your browser settings or type instead."
      : `Voice recognition failed (${event.error}). You can type instead.`;
    byId("voice-input-status").textContent = detail;
  };
  recognition.onend = () => {
    activeRecognition = null;
    button.setAttribute("aria-pressed", "false");
    button.textContent = "Dictate";
  };
  try {
    recognition.start();
  } catch (error) {
    activeRecognition = null;
    byId("voice-input-status").textContent = `Could not start voice recognition: ${error.message}`;
  }
}

function resetSpeechControls(controls) {
  if (!controls) return;
  controls.listen.disabled = false;
  controls.pause.disabled = true;
  controls.resume.disabled = true;
  controls.stop.disabled = true;
}

function pauseSpeech() {
  if (!activeSpeechControls || !window.speechSynthesis?.speaking) return;
  window.speechSynthesis.pause();
  activeSpeechControls.pause.disabled = true;
  activeSpeechControls.resume.disabled = false;
  byId("speech-status").textContent = "Playback paused.";
}

function resumeSpeech() {
  if (!activeSpeechControls) return;
  window.speechSynthesis.resume();
  activeSpeechControls.pause.disabled = false;
  activeSpeechControls.resume.disabled = true;
  byId("speech-status").textContent = "Playback resumed.";
}

function stopSpeech() {
  const controls = activeSpeechControls;
  activeSpeechControls = null;
  if (window.speechSynthesis) window.speechSynthesis.cancel();
  resetSpeechControls(controls);
  if (controls) byId("speech-status").textContent = "Playback stopped.";
}

function speakMessage(text, controls) {
  const speech = window.speechSynthesis;
  const language = byId("tutor-language").value;
  const tag = languageTag(language);
  const status = byId("speech-status");
  if (!speech || typeof speech.speak !== "function") {
    status.textContent = "Spoken playback is not supported by this browser; the written transcript remains available.";
    status.hidden = false;
    return;
  }
  const baseLanguage = tag?.split("-")[0];
  const voice = speech.getVoices().find((item) => item.lang.toLowerCase() === tag?.toLowerCase())
    || speech.getVoices().find((item) => item.lang.toLowerCase().split("-")[0] === baseLanguage);
  if (!tag || !voice) {
    status.textContent = `No matching ${language} voice is available in this browser. The written transcript remains available.`;
    status.hidden = false;
    return;
  }
  if (activeSpeechControls) resetSpeechControls(activeSpeechControls);
  speech.cancel();
  activeSpeechControls = controls;
  controls.listen.disabled = true;
  controls.pause.disabled = false;
  controls.resume.disabled = true;
  controls.stop.disabled = false;
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.voice = voice;
  utterance.lang = tag;
  utterance.rate = state.preferences?.speech_rate || 1;
  utterance.onend = () => {
    if (activeSpeechControls === controls) {
      activeSpeechControls = null;
      resetSpeechControls(controls);
      status.textContent = "Playback finished.";
    }
  };
  utterance.onerror = () => {
    if (activeSpeechControls === controls) {
      activeSpeechControls = null;
      resetSpeechControls(controls);
      status.textContent = "Browser speech playback failed. The written transcript remains available.";
    }
  };
  status.textContent = "Playing the written response through your browser's speech voice.";
  status.hidden = false;
  speech.speak(utterance);
}

function notify(text, kind = "info") {
  const element = byId("global-message");
  element.textContent = text;
  element.className = `global-message ${kind}`;
  element.hidden = false;
  window.clearTimeout(notify.timeout);
  notify.timeout = window.setTimeout(() => {
    element.hidden = true;
  }, 6000);
}

function setAuthMode(mode) {
  const registering = mode === "register";
  byId("login-form").hidden = registering;
  byId("register-form").hidden = !registering;
  byId("login-tab").classList.toggle("active", !registering);
  byId("register-tab").classList.toggle("active", registering);
  showMessage(byId("auth-error"), "");
  byId("onboarding-screen").hidden = true;
  byId("auth-screen").hidden = false;
  byId("landing-screen").hidden = true;
  byId("public-header").hidden = true;
}

function showSignedOut(message = "", showLogin = false) {
  state.user = null;
  state.preferences = null;
  state.preferredLanguage = "English";
  state.activeQuizId = null;
  state.tutorSending = false;
  state.onboardingRevisit = false;
  showMessage(byId("tutor-send-error"), "");
  state.sessionId = null;
  state.currentQuestion = null;
  state.isDelayedRecall = false;
  state.activeSequence = null;
  state.pendingDiagnostic = { pending_submissions: [], diagnostic_sequences: [] };
  state.delayedRecalls = [];
  if (byId("question-area")) byId("question-area").hidden = true;
  if (byId("diagnostic-area")) byId("diagnostic-area").hidden = true;
  if (byId("student-language-control")) byId("student-language-control").hidden = true;
  document.documentElement.lang = "en";
  delete document.body.dataset.language;
  delete document.body.dataset.textDir;
  document.body.classList.remove("high-contrast");
  delete document.body.dataset.captionSize;
  byId("app-screen").hidden = true;
  byId("app-header").hidden = true;
  byId("onboarding-screen").hidden = true;
  byId("auth-screen").hidden = true;
  byId("landing-screen").hidden = showLogin;
  byId("public-header").hidden = false;
  if (showLogin) setAuthMode("login");
  if (message) {
    if (showLogin) showMessage(byId("auth-error"), message);
    else notify(message, "error");
  }
}

function showWorkspace() {
  byId("landing-screen").hidden = true;
  byId("auth-screen").hidden = true;
  byId("onboarding-screen").hidden = true;
  byId("public-header").hidden = true;
  byId("app-screen").hidden = false;
  byId("app-header").hidden = false;
  byId("user-label").textContent = `${state.user.name} · ${state.user.role}`;
  byId("dashboard-title").textContent = state.user.role === "teacher"
    ? "Your teaching workspace"
    : "Your learning overview";
  byId("role-label").textContent = state.user.role === "teacher"
    ? "TEACHER WORKSPACE"
    : "YOUR LEARNING SPACE";
  byId("teacher-notice").hidden = state.user.role !== "teacher";
  const langControl = byId("student-language-control");
  if (langControl) langControl.hidden = state.user.role !== "student";
  window.LearnMateTeacher?.syncChrome();
  setScreen(state.user.role === "teacher" ? "teacher-overview" : "dashboard");
}

function setScreen(screen) {
  document.querySelectorAll("[data-panel]").forEach((panel) => {
    panel.hidden = panel.dataset.panel !== screen;
    panel.classList.toggle("active", panel.dataset.panel === screen);
  });
  document.querySelectorAll(".app-navigation [data-screen]").forEach((button) => {
    button.classList.toggle("active", button.dataset.screen === screen);
  });
  byId("app-navigation").classList.remove("open");
  byId("teacher-navigation")?.classList.remove("open");
  document.querySelector(".menu-toggle").setAttribute("aria-expanded", "false");
  if (screen === "tutor") {
    loadTutorSources();
    loadConversations().catch((error) => showMessage(byId("tutor-message"), error.message));
  }
  if (screen === "classrooms") loadClassrooms().catch((error) => showMessage(byId("classroom-message"), error.message));
  if (screen.startsWith("teacher-")) {
    window.LearnMateTeacher?.onScreenChange(screen);
  }
}

function setAIStatus(ai) {
  state.ai = ai;
  const providerName = ai.provider === "gemini"
    ? "Gemini"
    : ai.provider === "openai"
      ? "OpenAI"
      : "An AI provider";
  const statusUnavailable = ai.availability === "unavailable";
  const text = ai.configured
    ? `AI configured · live availability not checked`
    : statusUnavailable
      ? "AI status unavailable"
      : "AI not configured";
  byId("header-ai-status").textContent = text;
  byId("header-ai-status").classList.toggle("connected", ai.configured);
  byId("landing-ai-note").textContent = ai.configured
    ? `${providerName} is configured for ${ai.model}; this status check does not verify live availability. General tutoring needs no notes; material-based learning uses a source you select.`
    : `${ai.message} Practice generation, material analysis, evaluation, and AI tutoring remain unavailable until configured.`;
  byId("ai-notice").textContent = ai.configured
    ? `An API key is configured for ${ai.model}. AI features will be verified when a real request succeeds.`
    : `${ai.message} Real AI functions are disabled; no sample answers are shown.`;
  byId("library-ai-state").textContent = ai.configured
    ? ai.provider === "gemini"
      ? `Gemini topic analysis checks availability when requested. Temporary 503 overloads are retried once; if it remains busy, wait briefly and try Analyze topics again. Your uploaded material remains saved.`
      : `AI topic analysis uses ${ai.model}. Availability is checked when requested, and errors do not delete your uploaded material.`
    : `AI material analysis is unavailable: ${ai.message}`;
  byId("study-ai-state").textContent = ai.configured
    ? `AI generation can be attempted with ${ai.model}; verify a successful request before relying on it.`
    : `AI practice is unavailable: ${ai.message}`;
  byId("tutor-ai-state").textContent = ai.configured
    ? `The study companion uses your topic notes when available, or general educational knowledge otherwise. Live AI responses still require a successful provider request from ${ai.model}.`
    : `AI tutoring is unavailable: ${ai.message}`;
  byId("start-session").disabled = !ai.configured;
  byId("new-conversation").disabled = !ai.configured;
  byId("tutor-input").disabled = !ai.configured;
  const tutorSendBtn = byId("tutor-send-button") || byId("tutor-form").querySelector('button[type="submit"]');
  if (tutorSendBtn) tutorSendBtn.disabled = !ai.configured || state.tutorSending;
  byId("study-language").disabled = !ai.configured;
  byId("tutor-language").disabled = !ai.configured;
  updateVoiceInputStatus();
  window.LearnMateTeacher?.syncChrome();
}

async function loadAIStatus() {
  try {
    setAIStatus(await api("/ai/status"));
  } catch (error) {
    setAIStatus({
      provider: "openai",
      model: "",
      configured: false,
      availability: "unavailable",
      message: "AI status could not be loaded. AI features are unavailable until the service status can be checked.",
    });
    notify("AI status could not be loaded. Your account and saved learning data are still available.", "error");
  }
}

async function refreshData() {
  const [
    overview,
    subjects,
    materials,
    recommendations,
    sessions,
    attempts,
    pendingDiagnostic,
    delayedRecalls,
  ] = await Promise.all([
    api("/learning/overview"),
    api("/subjects"),
    api("/materials"),
    api("/learning/recommendations"),
    api("/learning/sessions"),
    api("/learning/attempts?limit=20"),
    api("/learning/diagnostic/pending"),
    api("/learning/delayed-recall"),
  ]);
  const topicsBySubject = await Promise.all(
    subjects.map((subject) => api(`/subjects/${encodeURIComponent(subject.id)}/topics`)),
  );
  state.overview = overview;
  state.subjects = subjects;
  state.materials = materials;
  state.topics = topicsBySubject.flat();
  state.recommendations = recommendations;
  state.sessions = sessions;
  state.attempts = attempts;
  state.pendingDiagnostic = pendingDiagnostic || { pending_submissions: [], diagnostic_sequences: [] };
  state.delayedRecalls = delayedRecalls || [];
  state.currentSubjectId = subjects.some((subject) => subject.id === state.currentSubjectId)
    ? state.currentSubjectId
    : subjects[0]?.id || null;
  renderWorkspace();
}

function renderWorkspace() {
  renderDashboard();
  renderLibrary();
  renderTopicSelectors();
  renderPendingDiagnosticAndRecalls();
  renderAnalytics();
}

function renderDashboard() {
  if (!state.overview) return;
  byId("metric-subjects").textContent = state.overview.subjects;
  byId("metric-materials").textContent = state.overview.materials;
  byId("metric-topics").textContent = state.overview.topics;
  byId("metric-attempts").textContent = state.overview.answer_attempts;

  const subjectList = byId("dashboard-subjects");
  subjectList.replaceChildren();
  if (state.subjects.length === 0) {
    subjectList.append(make("p", "muted-copy", "No subjects saved yet."));
  } else {
    state.subjects.slice(0, 5).forEach((subject) => {
      const row = make("button", "data-row");
      row.type = "button";
      row.addEventListener("click", () => {
        state.currentSubjectId = subject.id;
        renderLibrary();
        setScreen("library");
      });
      row.append(make("span", "row-mark", subject.name.slice(0, 1).toUpperCase()));
      const copy = make("span", "row-copy");
      copy.append(make("b", "", subject.name));
      copy.append(make("small", "", `${subject.topic_count} topics · ${subject.material_count} materials`));
      row.append(copy, make("span", "row-arrow", "↗"));
      subjectList.append(row);
    });
  }

  const recommendationList = byId("recommendation-list");
  recommendationList.replaceChildren();
  if (state.recommendations.length === 0) {
    recommendationList.append(make("p", "muted-copy", "Add a subject and topic to begin building learning recommendations from your own records."));
  } else {
    state.recommendations.slice(0, 5).forEach((item) => {
      const row = make("article", "recommendation-row");
      const details = make("div", "row-copy");
      details.append(make("b", "", item.topic));
      details.append(make("small", "", `${item.subject} · ${item.reason}`));
      const badge = make(
        "span",
        `level-badge${item.understanding_level !== null && item.understanding_level !== undefined ? ` level-${item.understanding_level}` : ""}`,
        item.understanding_label || "Not yet assessed",
      );
      row.append(details, badge);
      recommendationList.append(row);
    });
  }
}

function renderLibrary() {
  const list = byId("subject-list");
  list.replaceChildren();
  byId("subjects-empty").hidden = state.subjects.length > 0;
  state.subjects.forEach((subject) => {
    const row = make("button", `subject-choice${subject.id === state.currentSubjectId ? " selected" : ""}`);
    row.type = "button";
    row.addEventListener("click", () => {
      state.currentSubjectId = subject.id;
      renderLibrary();
    });
    row.append(make("span", "row-mark", subject.name.slice(0, 1).toUpperCase()));
    const text = make("span", "row-copy");
    text.append(make("b", "", subject.name));
    text.append(make("small", "", `${subject.topic_count} topics · ${subject.material_count} materials`));
    row.append(text);
    list.append(row);
  });

  const subject = state.subjects.find((item) => item.id === state.currentSubjectId);
  byId("subject-detail").hidden = !subject;
  byId("detail-placeholder").hidden = Boolean(subject);
  if (!subject) return;
  byId("selected-subject-name").textContent = subject.name;
  byId("selected-subject-description").textContent = subject.description || "Add topics and source materials for this subject.";

  const topics = state.topics.filter((topic) => topic.subject_id === subject.id);
  const topicList = byId("topic-list");
  topicList.replaceChildren();
  byId("topics-empty").hidden = topics.length > 0;
  topics.forEach((topic) => {
    const row = make("div", "topic-row");
    const text = make("span", "row-copy");
    text.append(make("b", "", topic.name));
    if (topic.description) text.append(make("small", "", topic.description));
    const practice = make("button", "button button-small button-secondary", "Practice →");
    practice.type = "button";
    practice.addEventListener("click", () => {
      byId("study-topic").value = topic.id;
      setScreen("study");
    });
    row.append(text, practice);
    topicList.append(row);
  });

  const subjectMaterials = state.materials.filter((material) => material.subject_id === subject.id);
  const materialList = byId("material-list");
  materialList.replaceChildren();
  byId("materials-empty").hidden = subjectMaterials.length > 0;
  subjectMaterials.forEach((material) => {
    const row = make("div", "material-row");
    const icon = make("span", "file-mark", "▤");
    const info = make("span", "row-copy");
    info.append(make("b", "", material.title));
    info.append(make("small", "", `${material.original_name} · ${formatBytes(material.size_bytes)}`));
    const analyze = make("button", "button button-small button-secondary", "Analyze topics");
    analyze.type = "button";
    analyze.disabled = !state.ai?.configured;
    analyze.title = state.ai?.configured ? "" : "Configure the selected AI provider on the backend to analyze materials.";
    analyze.addEventListener("click", () => analyzeMaterial(material.id, analyze));
    const remove = make("button", "icon-action", "×");
    remove.type = "button";
    remove.setAttribute("aria-label", `Delete ${material.title}`);
    remove.addEventListener("click", () => deleteMaterial(material.id));
    row.append(icon, info, analyze, remove);
    materialList.append(row);
  });
}

function renderTopicSelectors() {
  for (const id of ["study-topic", "tutor-topic"]) {
    const select = byId(id);
    if (!select) continue;
    const previous = select.value;
    const placeholder = id === "tutor-topic"
      ? "General questions (no topic required)"
      : "Choose a topic";
    select.replaceChildren(new Option(placeholder, ""));
    state.topics.forEach((topic) => {
      const subject = state.subjects.find((item) => item.id === topic.subject_id);
      select.add(new Option(`${subject?.name || "Subject"} · ${topic.name}`, topic.id));
    });
    if (state.topics.some((topic) => topic.id === previous)) select.value = previous;
  }
  // Add "General questions" as first option for study-topic when no subjects
  const studySelect = byId("study-topic");
  if (state.subjects.length === 0) {
    studySelect.insertBefore(new Option("General questions (no topic required)", ""), studySelect.firstChild);
  }
  byId("study-empty").hidden = state.topics.length > 0 || Boolean(state.sessionId);
}

function formatPercent(value) {
  return value === null || value === undefined ? "Not observed" : `${Math.round(value * 100)}%`;
}

function buildConfidenceFieldset(name = "confidence") {
  const fieldset = make("fieldset", "confidence-group");
  const legend = document.createElement("legend");
  legend.textContent = "How confident are you in your answer? (optional)";
  const row = make("div", "confidence-options");
  [
    ["low", "Low confidence"],
    ["medium", "Medium confidence"],
    ["high", "High confidence"],
  ].forEach(([value, labelText]) => {
    const pill = make("label", "confidence-pill");
    const input = document.createElement("input");
    input.type = "radio";
    input.name = name;
    input.value = value;
    pill.append(input, make("span", "", labelText));
    row.append(pill);
  });
  fieldset.append(legend, row);
  return fieldset;
}

function buildReasoningField(name = "reasoning", labelText = "Explain your reasoning in your own words (helps verify understanding)") {
  const label = make("label", "reasoning-field");
  label.append(make("span", "", labelText));
  const area = document.createElement("textarea");
  area.name = name;
  area.rows = 3;
  area.maxLength = 20_000;
  area.placeholder = "Why do you think this answer is right? Walk through your steps…";
  label.append(area);
  return label;
}

function renderEvidenceSplit(container, observed, inferred) {
  if ((!observed || !observed.length) && (!inferred || !inferred.length)) return;
  const split = make("div", "evidence-split");
  const obsBox = make("div", "evidence-box");
  obsBox.append(make("h4", "", "Observed evidence"));
  const obsList = document.createElement("ul");
  (observed && observed.length ? observed : ["No explicit reasoning text supplied."]).forEach((text) => {
    obsList.append(make("li", "", text));
  });
  obsBox.append(obsList);

  const infBox = make("div", "evidence-box");
  infBox.append(make("h4", "", "AI & engine conclusions (inferred)"));
  const infList = document.createElement("ul");
  (inferred && inferred.length ? inferred : ["Waiting for additional diagnostic evidence."]).forEach((text) => {
    infList.append(make("li", "", text));
  });
  infBox.append(infList);

  split.append(obsBox, infBox);
  container.append(split);
}

function renderPendingDiagnosticAndRecalls() {
  const pendingBanner = byId("pending-diagnostic-banner");
  const recallBanner = byId("delayed-recall-banner");
  if (!pendingBanner || !recallBanner) return;

  const pendingSubs = state.pendingDiagnostic?.pending_submissions || [];
  const openSeqs = state.pendingDiagnostic?.diagnostic_sequences || [];

  pendingBanner.replaceChildren();
  if (pendingSubs.length > 0) {
    const item = pendingSubs[0];
    pendingBanner.hidden = false;
    pendingBanner.append(
      make("span", "", `Saved answer waiting for AI evaluation (${item.topic_name}): "${item.answer.slice(0, 80)}${item.answer.length > 80 ? "…" : ""}" `),
    );
    const retryBtn = make("button", "button button-small button-secondary", "Retry evaluation");
    retryBtn.type = "button";
    retryBtn.disabled = !state.ai?.configured;
    retryBtn.addEventListener("click", () => retryPendingSubmission(item));
    pendingBanner.append(retryBtn);
  } else if (openSeqs.length > 0 && !state.activeSequence) {
    const seq = openSeqs[0];
    pendingBanner.hidden = false;
    pendingBanner.append(
      make("span", "", `Unfinished diagnostic follow-up for ${seq.topic_name} (${seq.active_step.step_purpose.replaceAll("_", " ")}). `),
    );
    const resumeBtn = make("button", "button button-small button-secondary", "Resume follow-up");
    resumeBtn.type = "button";
    resumeBtn.addEventListener("click", () => {
      state.activeSequence = seq;
      byId("study-topic").value = seq.topic_id;
      setScreen("study");
      renderDiagnosticStep(seq);
    });
    pendingBanner.append(resumeBtn);
  } else {
    pendingBanner.hidden = true;
  }

  const dueRecalls = (state.delayedRecalls || []).filter((item) => item.status === "due");
  recallBanner.replaceChildren();
  if (dueRecalls.length > 0) {
    const due = dueRecalls[0];
    recallBanner.hidden = false;
    recallBanner.append(
      make("span", "", `Retention check due for ${due.topic} (${due.subject}). `),
    );
    const btn = make("button", "button button-small button-primary", "Run retention check →");
    btn.type = "button";
    btn.disabled = !state.ai?.configured;
    btn.addEventListener("click", () => startDelayedRecall(due.topic_id));
    recallBanner.append(btn);
  } else {
    recallBanner.hidden = true;
  }
}

function renderAnalytics() {
  const list = byId("analytics-list");
  list.replaceChildren();
  byId("analytics-empty").hidden = state.recommendations.length > 0;
  state.recommendations.forEach((item) => {
    const card = make("article", "uie-topic-card");
    const header = make("div", "uie-topic-header");
    const title = make("div", "analytics-title");
    title.append(make("b", "", item.topic));
    title.append(make("small", "", `${item.subject} · ${item.attempts} attempts · Time recorded: ${formatDuration(item.response_time_ms)}`));

    const badges = make("div", "uie-badges");
    const lvl = item.understanding_level;
    const lvlBadge = make(
      "span",
      `level-badge${lvl !== null && lvl !== undefined ? ` level-${lvl}` : ""}`,
      item.understanding_label || "Not yet assessed",
    );
    const uncBadge = make(
      "span",
      "uncertainty-tag",
      `Uncertainty: ${(item.uncertainty_status || "insufficient_evidence").replaceAll("_", " ")}`,
    );
    badges.append(lvlBadge, uncBadge);
    header.append(title, badges);

    const dims = item.evidence_dimensions || {};
    const grid = make("div", "evidence-grid");
    const cells = [
      [
        "Correctness",
        dims.correctness?.rate === null || dims.correctness?.rate === undefined
          ? "Not yet assessed"
          : `${Math.round(dims.correctness.rate * 100)}% (${dims.correctness.correct_count}/${dims.correctness.observation_count})`,
        "Observed across attempts & follow-ups",
      ],
      [
        "Reasoning evidence",
        formatPercent(dims.reasoning?.score),
        dims.reasoning?.latest_quality ? `Latest quality: ${dims.reasoning.latest_quality}` : "Explain steps to record evidence",
      ],
      [
        "Conceptual explanation",
        formatPercent(dims.conceptual_explanation?.score),
        "Own-words explanation quality",
      ],
      [
        "Transfer & application",
        formatPercent(dims.transfer_application?.score),
        "Applying concept to new problems",
      ],
      [
        "Confidence calibration",
        (dims.confidence_calibration?.status || "insufficient_data").replaceAll("_", " "),
        dims.confidence?.average ? `Avg confidence: ${Math.round(dims.confidence.average * 100)}%` : "Select confidence during practice",
      ],
      [
        "Consistency",
        formatPercent(dims.consistency?.score),
        dims.consistency?.formats_observed?.length
          ? `Formats: ${dims.consistency.formats_observed.map((f) => f.replaceAll("_", " ")).join(", ")}`
          : "Needs multiple question formats",
      ],
      [
        "Delayed recall / retention",
        (dims.delayed_recall?.status || "not_tested").replaceAll("_", " "),
        dims.delayed_recall?.score !== null && dims.delayed_recall?.score !== undefined
          ? `Recall score: ${Math.round(dims.delayed_recall.score * 100)}%`
          : "Scheduled once Level 3 is reached",
      ],
      [
        "Misconceptions",
        `${(item.misconceptions || []).filter((m) => m.status !== "resolved").length} active`,
        (item.misconceptions || []).some((m) => m.status !== "resolved")
          ? (item.misconceptions || []).find((m) => m.status !== "resolved").description
          : "No unresolved misconceptions",
      ],
    ];
    cells.forEach(([label, val, hint]) => {
      const cell = make("div", "evidence-cell");
      cell.append(make("span", "", label), make("b", "", val), make("small", "", hint));
      grid.append(cell);
    });

    const nextBox = make("div", "uie-next-box");
    const nextText = make("div", "");
    nextText.append(make("b", "", `Next step: ${item.next_action_label || item.reason}`));
    if (item.next_action_reason && item.next_action_reason !== item.next_action_label) {
      nextText.append(make("div", "", item.next_action_reason));
    }
    nextBox.append(nextText);
    const retentionStatus = dims.delayed_recall?.status;
    if (retentionStatus === "due" || retentionStatus === "scheduled") {
      const recallBtn = make("button", "button button-small button-secondary", "Check retention →");
      recallBtn.type = "button";
      recallBtn.disabled = !state.ai?.configured;
      recallBtn.addEventListener("click", () => startDelayedRecall(item.topic_id));
      nextBox.append(recallBtn);
    }

    card.append(header, grid, nextBox);
    list.append(card);
  });

  const recallList = byId("delayed-recall-list");
  if (recallList) {
    recallList.replaceChildren();
    byId("delayed-recall-empty").hidden = state.delayedRecalls.length > 0;
    state.delayedRecalls.forEach((recall) => {
      const row = make("article", "history-row");
      const info = make("span", "row-copy");
      info.append(make("b", "", `${recall.topic} · ${recall.status.toUpperCase()}`));
      info.append(make("small", "", `${recall.subject} · Scheduled for ${new Date(recall.scheduled_for).toLocaleString()}`));
      row.append(info);
      if (recall.status === "due" || recall.status === "scheduled") {
        const btn = make("button", "button button-small button-secondary", "Check retention →");
        btn.type = "button";
        btn.disabled = !state.ai?.configured;
        btn.addEventListener("click", () => startDelayedRecall(recall.topic_id));
        row.append(btn);
      } else if (recall.recall_score !== null && recall.recall_score !== undefined) {
        row.append(make("span", "history-value", `Recall: ${Math.round(recall.recall_score * 100)}%`));
      }
      recallList.append(row);
    });
  }

  const sessionList = byId("session-history");
  sessionList.replaceChildren();
  byId("sessions-empty").hidden = state.sessions.length > 0;
  state.sessions.slice(0, 10).forEach((session) => {
    const row = make("article", "history-row");
    const title = make("span", "row-copy");
    title.append(make("b", "", session.topic || session.subject));
    title.append(make("small", "", `${session.subject} · ${new Date(session.started_at).toLocaleString()}`));
    row.append(title, make("span", "history-value", `${formatDuration(session.duration_seconds * 1000)} · ${session.answer_attempts} answers`));
    sessionList.append(row);
  });

  const attemptList = byId("attempt-history");
  attemptList.replaceChildren();
  byId("attempts-empty").hidden = state.attempts.length > 0;
  state.attempts.forEach((attempt) => {
    const row = make("article", "attempt-row");
    row.append(make("b", "", attempt.question));
    const confLabel = attempt.confidence_level ? ` · Confidence: ${attempt.confidence_level}` : "";
    const recallTag = attempt.is_delayed_recall ? " · Delayed recall" : "";
    row.append(make("small", "", `${attempt.subject} · ${attempt.topic} · ${Math.round(attempt.score * 100)}% · ${formatDuration(attempt.response_ms)}${confLabel}${recallTag}`));
    row.append(make("p", "", attempt.feedback));
    if (attempt.reasoning_text) {
      row.append(make("small", "", `Your reasoning: ${attempt.reasoning_text}`));
    }
    if (attempt.misconceptions.length) {
      row.append(make("small", "attempt-gaps", `Misconceptions / gaps: ${attempt.misconceptions.join("; ")}`));
    }
    attemptList.append(row);
  });
}

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDuration(milliseconds) {
  const seconds = Math.round(milliseconds / 1000);
  if (seconds < 60) return `${seconds} sec`;
  return `${Math.floor(seconds / 60)} min ${seconds % 60} sec`;
}

async function loadWorkspace() {
  showWorkspace();
  try {
    await refreshData();
    await loadCommunicationPreferences();
    await loadStudentLanguagePreference();
    await loadClassrooms();
    const cb = byId("create-classroom-btn");
    if (cb) cb.hidden = !(state.user && state.user.role === "teacher");
  } catch (error) {
    notify(`Unable to load your saved learning data: ${error.message}`, "error");
  }
}

async function createSubject(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const name = new FormData(form).get("name").trim();
  try {
    const subject = await api("/subjects", { method: "POST", body: { name } });
    form.reset();
    state.currentSubjectId = subject.id;
    await refreshData();
    showMessage(byId("library-message"), "Subject saved to your account.", "success");
  } catch (error) {
    showMessage(byId("library-message"), error.message);
  }
}

async function createTopic(event) {
  event.preventDefault();
  if (!state.currentSubjectId) return;
  const form = event.currentTarget;
  const name = new FormData(form).get("name").trim();
  try {
    await api(`/subjects/${encodeURIComponent(state.currentSubjectId)}/topics`, {
      method: "POST",
      body: { name },
    });
    form.reset();
    await refreshData();
    notify("Topic saved.", "success");
  } catch (error) {
    showMessage(byId("library-message"), error.message);
  }
}

async function uploadMaterial(event) {
  event.preventDefault();
  if (!state.currentSubjectId) return showMessage(byId("library-message"), "Choose a subject first.");
  const form = event.currentTarget;
  const formData = new FormData(form);
  const file = formData.get("file");
  if (!file?.name) return showMessage(byId("library-message"), "Choose a study file.");
  const extension = file.name.split(".").pop().toLowerCase();
  if ((extension === "pdf" || ["jpg", "jpeg", "png", "webp"].includes(extension))
      && !byId("library-resource-consent").checked) {
    return showMessage(byId("library-message"), "Please consent before uploading a file that may be sent to Gemini for text extraction.");
  }
  if (byId("library-resource-consent").checked) formData.set("ai_processing_consent", "true");
  formData.set("subject_id", state.currentSubjectId);
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  button.textContent = "Uploading…";
  try {
    await api("/materials", { method: "POST", body: formData });
    form.reset();
    byId("file-name").textContent = "PDF, DOCX, TXT, Markdown, JPEG, PNG, or WEBP · up to 20 MB";
    await refreshData();
    showMessage(byId("library-message"), "Study material uploaded and text extracted.", "success");
  } catch (error) {
    showMessage(byId("library-message"), error.message);
  } finally {
    button.disabled = false;
    button.textContent = "Upload and extract text";
  }
}

async function saveTutorResource(formData, button) {
  if (!byId("tutor-resource-consent").checked) {
    showMessage(byId("tutor-resource-message"), "Please confirm the AI processing notice before adding a resource.");
    return false;
  }
  formData.set("ai_processing_consent", "true");
  const originalLabel = button.textContent;
  button.disabled = true;
  button.textContent = "Saving and extracting…";
  showMessage(byId("tutor-resource-message"), "");
  try {
    const material = await api("/materials", { method: "POST", body: formData });
    state.materials = [material, ...state.materials.filter((item) => item.id !== material.id)];
    if (state.overview) state.overview.materials += 1;
    renderWorkspace();
    await loadTutorSources();
    byId("tutor-mode").value = "material";
    byId("tutor-source").value = `material:${material.id}`;
    const conversationStarted = await createConversation();
    showMessage(
      byId("tutor-resource-message"),
      conversationStarted
        ? `${material.title} was saved and selected for Material-Based Learning. Ask your question below.`
        : `${material.title} was saved and selected. The tutor chat did not start; see the message above.`,
      "success",
    );
    return true;
  } catch (error) {
    showMessage(byId("tutor-resource-message"), error.message);
    return false;
  } finally {
    button.disabled = false;
    button.textContent = originalLabel;
  }
}

async function saveTutorTextResource(event) {
  event.preventDefault();
  const text = byId("tutor-resource-text").value.trim();
  if (!text) {
    showMessage(byId("tutor-resource-message"), "Paste some study text first.");
    return;
  }
  const title = byId("tutor-resource-title").value.trim() || "Pasted study notes";
  const safeName = title.replace(/[<>:"/\\|?*\x00-\x1f]/g, "_").slice(0, 120) || "study-notes";
  const file = new File([text], `${safeName}.txt`, { type: "text/plain" });
  const formData = new FormData();
  formData.append("file", file);
  formData.append("title", title);
  const button = event.currentTarget.querySelector('button[type="submit"]');
  if (await saveTutorResource(formData, button)) event.currentTarget.reset();
}

async function uploadTutorResource(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const formData = new FormData(form);
  const file = formData.get("file");
  if (!(file instanceof File) || !file.name) {
    showMessage(byId("tutor-resource-message"), "Choose a study file first.");
    return;
  }
  const title = byId("tutor-resource-title").value.trim();
  if (title) formData.append("title", title);
  const button = form.querySelector('button[type="submit"]');
  if (await saveTutorResource(formData, button)) {
    form.reset();
    byId("tutor-resource-title").value = "";
  }
}

async function analyzeMaterial(materialId, button) {
  showMessage(byId("library-message"), "");
  const label = button.textContent;
  button.disabled = true;
  button.textContent = "Analyzing…";
  try {
    const result = await api(`/materials/${encodeURIComponent(materialId)}/analyze`, {
      method: "POST",
      body: { language: byId("study-language").value },
    });
    await refreshData();
    showMessage(byId("library-message"), `${result.topics.length} topic(s) analyzed and saved from this material.`, "success");
  } catch (error) {
    showMessage(byId("library-message"), error.message);
  } finally {
    button.disabled = false;
    button.textContent = label;
  }
}

async function deleteMaterial(materialId) {
  if (!window.confirm("Delete this uploaded study material and its extracted text?")) return;
  try {
    await api(`/materials/${encodeURIComponent(materialId)}`, { method: "DELETE" });
    await refreshData();
    notify("Study material deleted.", "success");
  } catch (error) {
    showMessage(byId("library-message"), error.message);
  }
}

async function deleteSubject() {
  if (!state.currentSubjectId || !window.confirm("Delete this subject, its topics, and its uploaded material?")) return;
  try {
    await api(`/subjects/${encodeURIComponent(state.currentSubjectId)}`, { method: "DELETE" });
    state.currentSubjectId = null;
    await refreshData();
    showMessage(byId("library-message"), "Subject and its associated data were deleted.", "success");
  } catch (error) {
    showMessage(byId("library-message"), error.message);
  }
}

function showPracticeWithoutMaterialOptions(topic) {
  const target = byId("study-message");
  showMessage(
    target,
    "No readable study material is required to learn this concept. Choose one of these options:",
    "info",
  );
  const actions = make("div", "practice-fallback-actions");
  const addMaterial = make("button", "button button-secondary", "Add study material");
  addMaterial.type = "button";
  addMaterial.addEventListener("click", () => {
    if (topic?.subject_id) {
      state.currentSubjectId = topic.subject_id;
      renderLibrary();
    }
    setScreen("library");
  });
  const tutor = make("button", "button button-primary", "Learn this concept with AI Tutor");
  tutor.type = "button";
  tutor.addEventListener("click", () => openConceptTutor(topic));
  actions.append(addMaterial, tutor);
  target.append(actions);
}

async function openConceptTutor(topic) {
  if (!topic) return;
  try {
    byId("tutor-mode").value = "general";
    byId("tutor-source-label").hidden = true;
    updateTutorModeStatus("general");
    const conversation = await api("/ai/conversations", {
      method: "POST",
      body: { topic_id: topic.id },
    });
    state.conversationId = conversation.id;
    setScreen("tutor");
    await loadConversations();
    byId("conversation-select").value = conversation.id;
    byId("tutor-input").value = `Teach me the concept: ${topic.name}`;
    byId("tutor-input").focus();
    showMessage(
      byId("tutor-message"),
      `General AI Learning is active for ${topic.name}. No study material is required.`,
      "success",
    );
  } catch (error) {
    showMessage(byId("tutor-message"), error.message);
  }
}

async function startPractice() {
  const topicId = byId("study-topic").value;
  if (!topicId) return showMessage(byId("study-message"), "Choose a topic before starting practice.");
  if (!state.ai?.configured) return showMessage(byId("study-message"), state.ai?.message || "Configure the AI provider first.");
  const topic = state.topics.find((item) => item.id === topicId);
  const subjectId = topic?.subject_id;
  const hasReadableMaterial = subjectId
    && state.materials.some((item) => item.subject_id === subjectId);
  if (!hasReadableMaterial) {
    showPracticeWithoutMaterialOptions(topic);
    return;
  }
  
  // Show personal learning option picker for topics without a subject context
  if (!state.currentSubjectId) {
    const options = [
      "Start practice with this topic (standard question type)",
      "Ask AI anything about this topic (conversational learning)",
      "Learn this skill from zero (structured roadmap)",
    ];
    const choice = window.pickOption(
      options,
      "Choose how you'd like to practice with this topic:"
    );
    if (choice === null) return;
    const choiceIndex = parseInt(choice, 10) - 1;
    if (choiceIndex === 0) {
      // Standard practice session
    } else if (choiceIndex === 1) {
      // Conversational learning - skip to tutor
      state.isDelayedRecall = false;
      state.activeSequence = null;
      byId("diagnostic-area").hidden = true;
      byId("start-session").disabled = true;
      byId("start-session").textContent = "Preparing tutor session…";
      state.sessionId = null;
      setScreen("tutor");
      byId("study-empty").hidden = true;
      showMessage(byId("study-message"), "Opening conversational tutor for this topic…", "success");
      return;
    } else if (choiceIndex === 2) {
      // Skill learning roadmap - need to set up goals
      showMessage(
        byId("study-message"),
        "Skill roadmap requires a subject for organization. Please add a subject first.",
        "info"
      );
      return;
    }
  }
  
  showMessage(byId("study-message"), "");
  state.isDelayedRecall = false;
  state.activeSequence = null;
  byId("diagnostic-area").hidden = true;
  byId("start-session").disabled = true;
  byId("start-session").textContent = "Preparing your session…";
  try {
    const session = await api("/learning/sessions", {
      method: "POST",
      body: { topic_id: topicId },
    });
    state.sessionId = session.id;
    byId("finish-session").hidden = false;
    await loadNextQuestion();
    byId("study-empty").hidden = true;
  } catch (error) {
    if (state.sessionId) {
      await finishPractice(false);
    }
    showMessage(byId("study-message"), error.message);
  } finally {
    byId("start-session").disabled = !state.ai?.configured;
    byId("start-session").textContent = "Start practice";
  }
}

async function startDelayedRecall(topicId) {
  if (!state.ai?.configured) return showMessage(byId("study-message"), state.ai?.message || "Configure the AI provider first.");
  setScreen("study");
  byId("study-topic").value = topicId;
  showMessage(byId("study-message"), "");
  byId("diagnostic-area").hidden = true;
  state.activeSequence = null;
  try {
    const result = await api(`/topics/${encodeURIComponent(topicId)}/delayed-recall/start?language=${encodeURIComponent(byId("study-language").value)}`, {
      method: "POST",
    });
    state.sessionId = result.session_id;
    state.isDelayedRecall = true;
    state.currentQuestion = result.questions[0];
    state.questionStartedAt = performance.now();
    byId("finish-session").hidden = false;
    byId("study-empty").hidden = true;
    renderQuestion();
  } catch (error) {
    showMessage(byId("study-message"), error.message);
  }
}

async function loadNextQuestion() {
  const topicId = byId("study-topic").value;
  if (!state.sessionId || !topicId) return;
  showMessage(byId("study-message"), "");
  byId("question-area").hidden = true;
  byId("diagnostic-area").hidden = true;
  state.activeSequence = null;
  try {
    const result = await api(`/topics/${encodeURIComponent(topicId)}/questions`, {
      method: "POST",
      body: {
        session_id: state.sessionId,
        question_type: byId("question-type").value,
        language: byId("study-language").value,
        count: 1,
        is_delayed_recall: state.isDelayedRecall,
      },
    });
    state.currentQuestion = result.questions[0];
    state.questionStartedAt = performance.now();
    renderQuestion();
  } catch (error) {
    showMessage(byId("study-message"), error.message);
    throw error;
  }
}

function renderQuestion() {
  const area = byId("question-area");
  area.replaceChildren();
  area.hidden = false;
  const question = state.currentQuestion;
  const heading = make("div", "question-meta");
  const recallPrefix = state.isDelayedRecall ? "Delayed recall · " : "";
  heading.append(make("span", "eyebrow", `${recallPrefix}${question.question_type.replaceAll("_", " ")} · Difficulty ${question.difficulty}/5`));
  const prompt = make("h2", "question-prompt", question.question);
  const form = make("form", "answer-form");
  form.id = "answer-form";
  if (question.question_type === "mcq") {
    question.options.forEach((option, index) => {
      const label = make("label", "option-row");
      const input = document.createElement("input");
      input.type = "radio";
      input.name = "answer";
      input.value = option;
      input.required = true;
      label.append(input, make("span", "option-letter", String.fromCharCode(65 + index)), make("span", "", option));
      form.append(label);
    });
  } else {
    const answer = document.createElement("textarea");
    answer.name = "answer";
    answer.required = true;
    answer.minLength = 1;
    answer.maxLength = 20_000;
    answer.rows = 5;
    answer.placeholder = "Write your answer in your own words…";
    form.append(answer);
  }
  form.append(buildReasoningField("reasoning"), buildConfidenceFieldset("confidence"));
  const submit = make("button", "button button-primary", "Submit answer");
  submit.type = "submit";
  form.append(submit);
  form.addEventListener("submit", submitAnswer);
  area.append(heading, prompt, form);
}

function showRetryBox(container, message, onRetry) {
  const existing = container.querySelector(".retry-bar");
  if (existing) existing.remove();
  const bar = make("div", "retry-bar");
  bar.append(make("span", "", `${message} Your submission has been saved locally; no fake evaluation was shown.`));
  const btn = make("button", "button button-small button-secondary", "Retry AI evaluation");
  btn.type = "button";
  btn.addEventListener("click", onRetry);
  bar.append(btn);
  container.append(bar);
}

async function retryPendingSubmission(item) {
  showMessage(byId("study-message"), "");
  try {
    const result = await api(`/assessments/${encodeURIComponent(item.assessment_id)}/retry`, {
      method: "POST",
    });
    state.sessionId = item.session_id;
    state.currentQuestion = {
      id: item.assessment_id,
      question: item.question,
      question_type: item.question_type,
      difficulty: item.difficulty,
      options: item.options,
    };
    byId("study-topic").value = item.topic_id;
    byId("finish-session").hidden = false;
    byId("study-empty").hidden = true;
    setScreen("study");
    renderQuestion();
    renderEvaluation(result);
    await refreshData();
  } catch (error) {
    showMessage(byId("study-message"), error.message);
  }
}

async function submitAnswer(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = new FormData(form);
  const answer = data.get("answer")?.toString().trim();
  const reasoning = data.get("reasoning")?.toString().trim() || "";
  const confidence = data.get("confidence")?.toString() || null;
  if (!answer || !state.currentQuestion) return;
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  button.textContent = "Evaluating…";
  try {
    const result = await api(`/assessments/${encodeURIComponent(state.currentQuestion.id)}/answer`, {
      method: "POST",
      body: {
        answer,
        reasoning,
        confidence,
        response_ms: Math.max(0, Math.round(performance.now() - state.questionStartedAt)),
        language: byId("study-language").value,
        is_delayed_recall: state.isDelayedRecall,
      },
    });
    renderEvaluation(result);
    await refreshData();
  } catch (error) {
    showMessage(byId("study-message"), error.message);
    showRetryBox(byId("question-area"), error.message, async () => {
      try {
        const retried = await api(`/assessments/${encodeURIComponent(state.currentQuestion.id)}/retry`, { method: "POST" });
        renderEvaluation(retried);
        await refreshData();
      } catch (retryError) {
        showMessage(byId("study-message"), retryError.message);
      }
    });
    await refreshData().catch(() => {});
    button.disabled = false;
    button.textContent = "Submit answer";
  }
}

function renderEvaluation(result) {
  const area = byId("question-area");
  const existingRetry = area.querySelector(".retry-bar");
  if (existingRetry) existingRetry.remove();
  const resultPanel = make("section", `evaluation ${result.is_correct ? "evaluation-correct" : "evaluation-review"}`);
  const profile = result.understanding_profile;
  const heading = make("h3", "", `${Math.round(result.score * 100)}% · ${result.is_correct ? "Correct" : "Review this answer"}`);
  resultPanel.append(heading);

  if (profile) {
    const badgeRow = make("div", "uie-badges");
    const lvl = profile.understanding_level;
    badgeRow.append(
      make("span", `level-badge${lvl !== null && lvl !== undefined ? ` level-${lvl}` : ""}`, profile.understanding_label),
      make("span", "uncertainty-tag", `Uncertainty: ${result.uncertainty_status || profile.uncertainty_status}`),
    );
    if (result.calibration_label) {
      badgeRow.append(make("span", "uncertainty-tag", `Confidence: ${result.confidence_level} (${result.calibration_label})`));
    }
    resultPanel.append(badgeRow);
  }

  resultPanel.append(make("p", "", result.feedback));
  resultPanel.append(make("p", "explanation-copy", result.simple_explanation));
  renderEvidenceSplit(resultPanel, result.observed_evidence, result.inferred_conclusions);

  if (result.misconception_details && result.misconception_details.length) {
    const gaps = make("div", "knowledge-gaps");
    gaps.append(make("b", "", "Misconceptions or gaps to revisit"));
    const list = make("ul");
    result.misconception_details.forEach((item) => {
      const extra = item.better_model ? ` — Better model: ${item.better_model}` : "";
      list.append(make("li", "", `${item.description}${extra}`));
    });
    gaps.append(list);
    resultPanel.append(gaps);
  } else if (result.misconceptions && result.misconceptions.length) {
    const gaps = make("div", "knowledge-gaps");
    gaps.append(make("b", "", "Ideas to revisit"));
    const list = make("ul");
    result.misconceptions.forEach((item) => list.append(make("li", "", item)));
    gaps.append(list);
    resultPanel.append(gaps);
  }

  if (result.recommended_next_action) {
    resultPanel.append(make("p", "follow-up-copy", `Recommended next step: ${result.recommended_next_action}`));
  }

  if (result.diagnostic_sequence && result.diagnostic_sequence.active_step) {
    state.activeSequence = result.diagnostic_sequence;
    renderDiagnosticStep(result.diagnostic_sequence);
  } else {
    const next = make("button", "button button-primary", "Next adaptive question →");
    next.type = "button";
    next.disabled = !state.ai?.configured;
    next.addEventListener("click", () => loadNextQuestion().catch(() => {}));
    resultPanel.append(next);
  }

  const question = area.querySelector(".question-prompt");
  const answerForm = area.querySelector("#answer-form");
  if (answerForm) answerForm.remove();
  area.insertBefore(resultPanel, question.nextSibling);
  showMessage(byId("study-message"), "");
}

function renderDiagnosticStep(sequence) {
  const area = byId("diagnostic-area");
  area.replaceChildren();
  area.hidden = false;
  const step = sequence.active_step;
  state.diagnosticStepStartedAt = performance.now();

  const header = make("div", "diagnostic-header");
  header.append(
    make("span", "eyebrow", `DIAGNOSTIC FOLLOW-UP · STEP ${step.step_order} · ${step.step_purpose.replaceAll("_", " ").toUpperCase()}`),
    make("span", "uncertainty-tag", step.question_type.replaceAll("_", " ")),
  );
  area.append(header);
  if (sequence.uncertainty_reason) {
    area.append(make("p", "muted-copy", sequence.uncertainty_reason));
  }
  area.append(make("h2", "question-prompt", step.question));

  if (step.evaluation_status === "pending_ai_retry" && step.student_answer) {
    showRetryBox(area, "Your follow-up answer is saved and waiting for AI evaluation.", () => retryDiagnosticStep(step.id));
    return;
  }

  const form = make("form", "answer-form");
  form.id = "diagnostic-answer-form";
  if (step.question_type === "mcq" && step.options?.length) {
    step.options.forEach((option, index) => {
      const label = make("label", "option-row");
      const input = document.createElement("input");
      input.type = "radio";
      input.name = "answer";
      input.value = option;
      input.required = true;
      label.append(input, make("span", "option-letter", String.fromCharCode(65 + index)), make("span", "", option));
      form.append(label);
    });
  } else {
    const textarea = document.createElement("textarea");
    textarea.name = "answer";
    textarea.required = true;
    textarea.minLength = 1;
    textarea.maxLength = 20_000;
    textarea.rows = step.question_type === "descriptive" ? 5 : 4;
    textarea.placeholder = "Explain your thinking clearly…";
    form.append(textarea);
  }
  form.append(
    buildReasoningField("reasoning", "Additional reasoning or steps (optional)"),
    buildConfidenceFieldset("confidence"),
  );
  const submit = make("button", "button button-primary", "Submit follow-up answer");
  submit.type = "submit";
  form.append(submit);
  form.addEventListener("submit", (event) => submitDiagnosticAnswer(event, step.id));
  area.append(form);
}

async function submitDiagnosticAnswer(event, stepId) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = new FormData(form);
  const answer = data.get("answer")?.toString().trim();
  const reasoning = data.get("reasoning")?.toString().trim() || "";
  const confidence = data.get("confidence")?.toString() || null;
  if (!answer) return;
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  button.textContent = "Evaluating follow-up…";
  try {
    const result = await api(`/diagnostic/steps/${encodeURIComponent(stepId)}/answer`, {
      method: "POST",
      body: {
        answer,
        reasoning,
        confidence,
        response_ms: Math.max(0, Math.round(performance.now() - state.diagnosticStepStartedAt)),
        language: byId("study-language").value,
      },
    });
    renderDiagnosticEvaluation(result);
    await refreshData();
  } catch (error) {
    showMessage(byId("study-message"), error.message);
    showRetryBox(byId("diagnostic-area"), error.message, () => retryDiagnosticStep(stepId));
    await refreshData().catch(() => {});
    button.disabled = false;
    button.textContent = "Submit follow-up answer";
  }
}

async function retryDiagnosticStep(stepId) {
  showMessage(byId("study-message"), "");
  try {
    const result = await api(`/diagnostic/steps/${encodeURIComponent(stepId)}/retry`, {
      method: "POST",
    });
    renderDiagnosticEvaluation(result);
    await refreshData();
  } catch (error) {
    showMessage(byId("study-message"), error.message);
  }
}

function renderDiagnosticEvaluation(result) {
  const area = byId("diagnostic-area");
  area.replaceChildren();
  area.hidden = false;

  const panel = make("section", `evaluation ${result.is_correct ? "evaluation-correct" : "evaluation-review"}`);
  panel.append(make("h3", "", `Follow-up evaluation · ${Math.round(result.score * 100)}%`));
  const profile = result.understanding_profile;
  if (profile) {
    const badgeRow = make("div", "uie-badges");
    const lvl = profile.understanding_level;
    badgeRow.append(
      make("span", `level-badge${lvl !== null && lvl !== undefined ? ` level-${lvl}` : ""}`, profile.understanding_label),
      make("span", "uncertainty-tag", `Reasoning: ${result.reasoning_quality}`),
      make("span", "uncertainty-tag", `Uncertainty: ${result.uncertainty_status}`),
    );
    panel.append(badgeRow);
  }
  panel.append(make("p", "", result.feedback));
  panel.append(make("p", "explanation-copy", result.simple_explanation));
  renderEvidenceSplit(panel, result.observed_evidence, result.inferred_conclusions);
  if (result.recommended_next_action) {
    panel.append(make("p", "follow-up-copy", `Next step: ${result.recommended_next_action}`));
  }
  area.append(panel);

  if (result.next_step) {
    const nextSequence = {
      id: result.sequence_id,
      status: result.sequence_status,
      uncertainty_reason: "Now apply this concept to a concrete transfer or application task.",
      active_step: result.next_step,
    };
    state.activeSequence = nextSequence;
    const nextWrap = make("div", "");
    area.append(nextWrap);
    // Render application step below evaluation summary
    const appHeader = make("div", "diagnostic-header");
    appHeader.append(
      make("span", "eyebrow", `STEP ${result.next_step.step_order} · TRANSFER & APPLICATION`),
      make("span", "uncertainty-tag", result.next_step.question_type.replaceAll("_", " ")),
    );
    area.append(appHeader, make("h2", "question-prompt", result.next_step.question));
    const form = make("form", "answer-form");
    form.id = "diagnostic-answer-form";
    const textarea = document.createElement("textarea");
    textarea.name = "answer";
    textarea.required = true;
    textarea.rows = 4;
    textarea.placeholder = "Show how you apply the concept…";
    form.append(textarea, buildReasoningField("reasoning", "Reasoning / justification (optional)"), buildConfidenceFieldset("confidence"));
    const submit = make("button", "button button-primary", "Submit application answer");
    submit.type = "submit";
    form.append(submit);
    state.diagnosticStepStartedAt = performance.now();
    form.addEventListener("submit", (event) => submitDiagnosticAnswer(event, result.next_step.id));
    area.append(form);
  } else {
    state.activeSequence = null;
    const nextBtn = make("button", "button button-primary", "Next adaptive question →");
    nextBtn.type = "button";
    nextBtn.disabled = !state.ai?.configured || !state.sessionId;
    nextBtn.addEventListener("click", () => loadNextQuestion().catch(() => {}));
    area.append(nextBtn);
  }
}

async function finishPractice(showNotice = true) {
  if (!state.sessionId) return;
  const sessionId = state.sessionId;
  try {
    await api(`/learning/sessions/${encodeURIComponent(sessionId)}/finish`, { method: "POST" });
    state.sessionId = null;
    state.currentQuestion = null;
    state.isDelayedRecall = false;
    state.activeSequence = null;
    byId("question-area").hidden = true;
    byId("diagnostic-area").hidden = true;
    byId("finish-session").hidden = true;
    byId("study-empty").hidden = state.topics.length > 0;
    if (showNotice) notify("Learning session saved.", "success");
    await refreshData();
  } catch (error) {
    showMessage(byId("study-message"), error.message);
  }
}

async function loadConversations() {
  const conversations = await api("/ai/conversations");
  const select = byId("conversation-select");
  const selected = state.conversationId;
  select.replaceChildren(new Option("New conversation", ""));
  conversations.forEach((conversation) => {
    const topic = state.topics.find((item) => item.id === conversation.topic_id);
    select.add(new Option(`${topic?.name || conversation.topic} · ${new Date(conversation.created_at).toLocaleDateString()}`, conversation.id));
  });
  if (conversations.some((item) => item.id === selected)) {
    select.value = selected;
    const active = conversations.find((item) => item.id === selected);
    updateTutorModeStatus(active?.source_type || "general");
    await loadConversationMessages(selected);
  } else {
    state.conversationId = null;
    renderConversationMessages([]);
  }
}

async function createConversation(event) {
  if (event) event.preventDefault();
  showMessage(byId("tutor-send-error"), "");
  if (!state.ai?.configured) {
    showMessage(byId("tutor-message"), state.ai?.message || "Configure the AI provider first.");
    return false;
  }
  const mode = byId("tutor-mode").value;
  const sourceValue = byId("tutor-source").value;
  if (mode === "material" && !sourceValue) {
    showMessage(byId("tutor-message"), "Choose a personal study material or an authorized classroom resource.");
    return false;
  }
  let payload = { topic_id: null };
  if (mode === "material") {
    const [sourceType, sourceId] = sourceValue.split(":", 2);
    if (sourceType === "material") payload.material_id = sourceId;
    if (sourceType === "resource") payload.classroom_resource_id = sourceId;
  }
  try {
    const conversation = await api("/ai/conversations", { method: "POST", body: payload });
    state.conversationId = conversation.id;
    await loadConversations();
    byId("conversation-select").value = conversation.id;
    updateTutorModeStatus(conversation.source_type || (mode === "material" ? "study_material" : "general"));
    showMessage(
      byId("tutor-message"),
      mode === "material"
        ? `Material-Based Learning active: ${conversation.source_title}.`
        : "General AI Learning active.",
      "success",
    );
    return true;
  } catch (error) {
    showMessage(byId("tutor-message"), error.message);
    return false;
  }
}

async function loadConversationMessages(conversationId) {
  const messages = await api(`/ai/conversations/${encodeURIComponent(conversationId)}/messages`);
  renderConversationMessages(messages);
}

async function loadTutorSources() {
  const select = byId("tutor-source");
  if (!select) return;
  select.replaceChildren(new Option("Choose a personal or classroom source", ""));
  const personalMaterials = state.materials || [];
  personalMaterials.forEach((material) => {
    select.add(new Option(`Personal material · ${material.title}`, `material:${material.id}`));
  });
  if (state.user?.role !== "student") return;
  try {
    const classrooms = await api("/classrooms");
    for (const classroom of classrooms) {
      const resources = await api(`/classrooms/${encodeURIComponent(classroom.id)}/resources`);
      resources.forEach((resource) => {
        select.add(new Option(
          `Classroom · ${classroom.name} · ${resource.title}`,
          `resource:${resource.id}`,
        ));
      });
    }
  } catch (error) {
    showMessage(byId("tutor-message"), `Classroom resources could not be loaded: ${error.message}`);
  }
}

function updateTutorModeStatus(sourceType) {
  const status = byId("tutor-mode-status");
  if (!status) return;
  if (sourceType === "personal_material") {
    status.textContent = "Material-Based Learning is active using a selected personal study material.";
  } else if (sourceType === "classroom_resource") {
    status.textContent = "Material-Based Learning is active using a selected authorized classroom resource.";
  } else {
    status.textContent = "General AI Learning is active. No uploaded or classroom material is required.";
  }
}

function renderConversationMessages(messages) {
  const thread = byId("tutor-thread");
  thread.replaceChildren();
  if (messages.length === 0) {
    thread.append(make("div", "empty-state", "Ask a general question or choose a topic to begin."));
    return;
  }
  messages.forEach((message) => {
    const bubble = make("article", `chat-message ${message.role === "student" ? "chat-user" : "chat-assistant"}`);
    bubble.dir = (hasUrduScript(message.content) || languageDirection(getActiveStudentLanguage()) === "rtl")
      ? "rtl"
      : "ltr";
    bubble.append(make("span", "chat-role", message.role === "student" ? "YOU" : "LEARNMATE"));
    bubble.append(make("p", "", message.content));
    if (
      message.role === "assistant"
      && state.preferences?.output_modes.includes("speech")
    ) {
      const actions = make("div", "chat-actions");
      const listen = make("button", "button button-secondary button-small", "Listen");
      const pause = make("button", "button button-secondary button-small", "Pause");
      const resume = make("button", "button button-secondary button-small", "Resume");
      const stop = make("button", "button button-secondary button-small", "Stop");
      const controls = { listen, pause, resume, stop };
      listen.type = "button";
      listen.setAttribute("aria-label", "Listen to this response");
      const speechAvailable = Boolean(
        window.speechSynthesis
        && typeof window.speechSynthesis.speak === "function",
      );
      listen.disabled = !speechAvailable;
      pause.disabled = true;
      resume.disabled = true;
      stop.disabled = true;
      listen.addEventListener("click", () => speakMessage(message.content, controls));
      pause.addEventListener("click", pauseSpeech);
      resume.addEventListener("click", resumeSpeech);
      stop.addEventListener("click", stopSpeech);
      actions.append(listen, pause, resume, stop);
      bubble.append(actions);
    }
    thread.append(bubble);
  });
  thread.scrollTop = thread.scrollHeight;
}

function appendTutorLoadingBubbles(messageText, activeLang) {
  const thread = byId("tutor-thread");
  if (!thread) return;
  const empty = thread.querySelector(".empty-state");
  if (empty) empty.remove();
  const dir = (hasUrduScript(messageText) || languageDirection(activeLang) === "rtl") ? "rtl" : "ltr";

  const userBubble = make("article", "chat-message chat-user tutor-pending-user");
  userBubble.dir = dir;
  userBubble.append(make("span", "chat-role", "YOU"), make("p", "", messageText));

  const loadingBubble = make("article", "chat-message chat-assistant tutor-loading-bubble");
  loadingBubble.id = "tutor-loading-bubble";
  loadingBubble.dir = languageDirection(activeLang);
  loadingBubble.setAttribute("aria-busy", "true");
  loadingBubble.append(
    make("span", "chat-role", "LEARNMATE"),
    make("p", "muted-copy", "Thinking…"),
  );

  thread.append(userBubble, loadingBubble);
  thread.scrollTop = thread.scrollHeight;
}

function removeTutorLoadingBubbles() {
  const thread = byId("tutor-thread");
  if (!thread) return;
  thread.querySelectorAll(".tutor-pending-user, .tutor-loading-bubble").forEach((el) => el.remove());
}

function showTutorError(text) {
  showMessage(byId("tutor-message"), text);
  showMessage(byId("tutor-send-error"), text);
}

async function ensureActiveTutorConversation() {
  if (state.conversationId) return true;
  const mode = byId("tutor-mode")?.value || "general";
  const sourceValue = byId("tutor-source")?.value || "";
  if (mode === "material" && !sourceValue) {
    showTutorError("Choose a personal study material or an authorized classroom resource first.");
    return false;
  }
  const payload = { topic_id: null };
  if (mode === "material") {
    const [sourceType, sourceId] = sourceValue.split(":", 2);
    if (sourceType === "material") payload.material_id = sourceId;
    if (sourceType === "resource") payload.classroom_resource_id = sourceId;
  }
  const conversation = await api("/ai/conversations", { method: "POST", body: payload });
  state.conversationId = conversation.id;
  updateTutorModeStatus(conversation.source_type || (mode === "material" ? "study_material" : "general"));
  return true;
}

async function sendTutorMessage(event) {
  event.preventDefault();
  if (state.tutorSending) return;

  const form = event.currentTarget;
  const input = byId("tutor-input");
  const message = input.value.trim();
  const button = byId("tutor-send-button") || form.querySelector('button[type="submit"]');

  showTutorError("");
  if (!message) {
    showTutorError("Enter a question before sending.");
    input.focus();
    return;
  }
  if (!state.ai?.configured) {
    showTutorError(state.ai?.message || "AI tutoring is unavailable until an AI provider is configured.");
    return;
  }

  const activeLang = byId("tutor-language")?.value || getActiveStudentLanguage();
  state.tutorSending = true;
  if (button) {
    button.disabled = true;
    button.textContent = "Thinking…";
  }
  input.readOnly = true;

  let createdConversation = false;
  try {
    if (!state.conversationId) {
      const ok = await ensureActiveTutorConversation();
      if (!ok) return;
      createdConversation = true;
    }

    appendTutorLoadingBubbles(message, activeLang);

    await api(`/ai/conversations/${encodeURIComponent(state.conversationId)}/messages`, {
      method: "POST",
      body: {
        message,
        language: activeLang,
        simple_language: Boolean(state.preferences?.simple_language),
        learning_styles: state.preferences?.learning_styles || ["step_by_step"],
      },
    });
    input.value = "";
    removeTutorLoadingBubbles();
    if (createdConversation) {
      await loadConversations();
      if (byId("conversation-select")) byId("conversation-select").value = state.conversationId;
    } else {
      await loadConversationMessages(state.conversationId);
    }
    showTutorError("");
  } catch (error) {
    removeTutorLoadingBubbles();
    if (createdConversation && state.conversationId) {
      await loadConversations().catch(() => {});
    }
    showTutorError(error.message || "Unable to get a response from the AI Tutor.");
  } finally {
    state.tutorSending = false;
    input.readOnly = false;
    if (button) {
      button.disabled = !state.ai?.configured;
      button.innerHTML = 'Send <span aria-hidden="true">↑</span>';
    }
    input.focus();
  }
}

async function authenticate(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const registering = form.id === "register-form";
  const payload = Object.fromEntries(new FormData(form));
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  button.textContent = registering ? "Creating account…" : "Signing in…";
  showMessage(byId("auth-error"), "");
  try {
    state.user = await api(registering ? "/auth/register" : "/auth/login", {
      method: "POST",
      body: payload,
    });
  } catch (error) {
    state.user = null;
    showMessage(byId("auth-error"), error.message);
    return;
  } finally {
    button.disabled = false;
    button.textContent = registering ? "Create account →" : "Sign in →";
  }
  try {
    const onboarding = await checkOnboarding();
    if (!onboarding) await loadWorkspace();
  } catch (error) {
    notify(`Unable to load your saved learning data: ${error.message}`, "error");
  }
}

async function logout() {
  if (state.sessionId) await finishPractice(false);
  try {
    await api("/auth/logout", { method: "POST" });
    showSignedOut();
  } catch (error) {
    notify(error.message, "error");
  }
}

function finishStartup() {
  const startupScreen = byId("startup-screen");
  if (startupScreen) startupScreen.hidden = true;
}

async function initialize() {
  try {
    try {
      await api("/health");
    } catch (error) {
      showSignedOut();
      notify(`The LearnMate server could not be reached: ${error.message}`, "error");
      return;
    }

    let session;
    try {
      session = await api("/auth/session");
    } catch (error) {
      showSignedOut();
      notify(`Your session could not be restored: ${error.message}`, "error");
      finishStartup();
      await loadAIStatus();
      return;
    }

    if (session.authenticated) {
      state.user = session.user;
      try {
        const onboarding = await checkOnboarding();
        if (!onboarding) await loadWorkspace();
      } catch (error) {
        // An onboarding/data problem must not discard a valid authenticated session.
        showWorkspace();
        notify(`Your account was restored, but saved learning data could not be loaded: ${error.message}`, "error");
      }
    } else {
      showSignedOut();
    }

    finishStartup();
    // AI status is deliberately isolated from health/session restoration.
    await loadAIStatus();
  } finally {
    finishStartup();
  }
}

document.addEventListener("click", (event) => {
  const authButton = event.target.closest("[data-auth]");
  if (authButton) setAuthMode(authButton.dataset.auth);
  const screenButton = event.target.closest("[data-screen]");
  if (screenButton) setScreen(screenButton.dataset.screen);
  const homeButton = event.target.closest("[data-action='home']");
  if (homeButton) {
    event.preventDefault();
    if (state.user) setScreen(state.user.role === "teacher" ? "teacher-overview" : "dashboard");
    else showSignedOut();
  }
});

byId("login-tab").addEventListener("click", () => setAuthMode("login"));
byId("register-tab").addEventListener("click", () => setAuthMode("register"));
document.querySelectorAll("[data-password-toggle]").forEach((button) => {
  button.addEventListener("click", () => {
    const input = byId(button.dataset.passwordToggle);
    if (!input) return;
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    button.textContent = show ? "Hide" : "Show";
    button.setAttribute("aria-label", show ? "Hide password" : "Show password");
    button.setAttribute("aria-pressed", String(show));
  });
});
byId("login-form").addEventListener("submit", authenticate);
byId("register-form").addEventListener("submit", authenticate);
byId("logout-button").addEventListener("click", logout);
byId("subject-form").addEventListener("submit", createSubject);
byId("topic-form").addEventListener("submit", createTopic);
byId("upload-form").addEventListener("submit", uploadMaterial);
byId("tutor-text-resource-form").addEventListener("submit", saveTutorTextResource);
byId("tutor-file-resource-form").addEventListener("submit", uploadTutorResource);
byId("delete-subject-button").addEventListener("click", deleteSubject);
byId("start-session").addEventListener("click", startPractice);
byId("finish-session").addEventListener("click", () => finishPractice());
byId("tutor-form").addEventListener("submit", sendTutorMessage);
byId("tutor-input").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (state.tutorSending) return;
    const form = byId("tutor-form");
    if (typeof form.requestSubmit === "function") {
      form.requestSubmit(byId("tutor-send-button") || undefined);
    } else {
      form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    }
  }
});
byId("tutor-input").addEventListener("input", () => {
  showMessage(byId("tutor-send-error"), "");
});
byId("tutor-mic").addEventListener("click", startVoiceDictation);
byId("preferences-form").addEventListener("submit", saveCommunicationPreferences);
byId("communication-profile").addEventListener("change", (event) => {
  applyCommunicationPreset(event.currentTarget.value);
});
byId("preferences-form").querySelectorAll("input, select").forEach((input) => {
  if (input.id !== "communication-profile") {
    input.addEventListener("change", () => {
      byId("communication-profile").value = "custom";
    });
  }
});
if (byId("revisit-onboarding-button")) {
  byId("revisit-onboarding-button").addEventListener("click", revisitOnboarding);
}
if (byId("onboarding-skip-btn")) {
  byId("onboarding-skip-btn").addEventListener("click", skipOnboarding);
}
if (byId("onboarding-communication-profile")) {
  byId("onboarding-communication-profile").addEventListener("change", (event) => {
    const preset = COMMUNICATION_PRESETS[event.currentTarget.value];
    const form = byId("onboarding-form");
    if (!preset || !form) return;
    selectCheckboxValues(form, "onboarding_input_modes", preset.input_modes);
    selectCheckboxValues(form, "onboarding_output_modes", preset.output_modes);
    selectCheckboxValues(form, "onboarding_learning_styles", preset.learning_styles);
  });
}
if (byId("onboarding-form")) {
  byId("onboarding-form")
    .querySelectorAll('input[name="onboarding_input_modes"], input[name="onboarding_output_modes"], input[name="onboarding_learning_styles"]')
    .forEach((input) => {
      input.addEventListener("change", () => {
        if (byId("onboarding-communication-profile")) {
          byId("onboarding-communication-profile").value = "custom";
        }
      });
    });
}
byId("new-conversation").addEventListener("click", createConversation);
byId("tutor-mode").addEventListener("change", (event) => {
  const materialMode = event.currentTarget.value === "material";
  byId("tutor-source-label").hidden = !materialMode;
  updateTutorModeStatus(materialMode ? "study_material" : "general");
  if (materialMode) loadTutorSources();
});
byId("conversation-select").addEventListener("change", async (event) => {
  state.conversationId = event.target.value || null;
  if (state.conversationId) {
    try {
      const conversation = (await api("/ai/conversations")).find((item) => item.id === state.conversationId);
      updateTutorModeStatus(conversation?.source_type || "general");
      await loadConversationMessages(state.conversationId);
    } catch (error) {
      showMessage(byId("tutor-message"), error.message);
    }
  } else {
    renderConversationMessages([]);
  }
});
byId("upload-form").elements.file.addEventListener("change", (event) => {
  byId("file-name").textContent = event.target.files[0]?.name || "PDF, DOCX, TXT, or Markdown · up to 20 MB";
});
byId("join-classroom-form").addEventListener("submit", joinClassroomSubmit);
byId("create-classroom-form").addEventListener("submit", createClassroomSubmit);
byId("copy-code-btn").addEventListener("click", copyInvitationCode);
byId("classroom-resource-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.classroomId) return;
  const data = new FormData(event.currentTarget);
  try {
    await api(`/classrooms/${encodeURIComponent(state.classroomId)}/resources`, {
      method: "POST",
      body: {
        title: data.get("title")?.toString().trim(),
        content: data.get("content")?.toString().trim(),
      },
    });
    event.currentTarget.reset();
    showMessage(byId("classroom-detail-message"), "Resource added.", "success");
    await loadClassroomResources(state.classroomId);
  } catch (error) {
    showMessage(byId("classroom-detail-message"), error.message);
  }
});
byId("classroom-assignment-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.classroomId) return;
  const data = new FormData(event.currentTarget);
  const dueValue = data.get("due_at")?.toString().trim();
  try {
    await api(`/classrooms/${encodeURIComponent(state.classroomId)}/assignments`, {
      method: "POST",
      body: {
        title: data.get("title")?.toString().trim(),
        description: data.get("description")?.toString().trim() || "",
        due_at: dueValue ? new Date(dueValue).toISOString() : null,
      },
    });
    event.currentTarget.reset();
    showMessage(byId("classroom-detail-message"), "Assignment created.", "success");
    await loadClassroomAssignments(state.classroomId);
  } catch (error) {
    showMessage(byId("classroom-detail-message"), error.message);
  }
});
document.querySelector(".menu-toggle").addEventListener("click", (event) => {
  const nav = state.user?.role === "teacher" ? byId("teacher-navigation") : byId("app-navigation");
  const open = nav.classList.toggle("open");
  event.currentTarget.setAttribute("aria-expanded", String(open));
});

byId("study-language")?.addEventListener("change", (event) => {
  if (state.user?.role === "student") {
    setStudentPreferredLanguage(event.target.value, { reloadActiveQuiz: false });
  }
});
byId("tutor-language")?.addEventListener("change", (event) => {
  if (state.user?.role === "student") {
    setStudentPreferredLanguage(event.target.value, { reloadActiveQuiz: false });
  }
});
byId("student-preferred-language")?.addEventListener("change", (event) => {
  if (state.user?.role === "student") {
    setStudentPreferredLanguage(event.target.value, { reloadActiveQuiz: true });
  }
});
populateLanguageOptions();
window.addEventListener("pagehide", () => {
  if (activeRecognition) activeRecognition.stop();
  stopSpeech();
});
initialize();
// Classroom helpers
let lastInvitationCode = "";

async function loadClassrooms() {
  const list = byId("classroom-list");
  if (!list) return;
  list.replaceChildren();
  byId("student-classroom-actions").hidden = state.user?.role !== "student";
  byId("teacher-classroom-actions").hidden = state.user?.role !== "teacher";
  try {
    const classrooms = await api("/classrooms");
    state.classrooms = classrooms;
    if (!classrooms.length) {
      list.append(make("p", "muted-copy", state.user.role === "teacher"
        ? "No classrooms created yet. Use the form above."
        : "No classrooms joined yet. Enter an invitation code above."));
      byId("classroom-detail").hidden = true;
      return;
    }
    classrooms.forEach((classroom) => {
      const card = make("button", "data-row");
      card.type = "button";
      const copy = make("span", "row-copy");
      copy.append(make("b", "", classroom.name));
      copy.append(make("small", "", classroom.subject || classroom.description || "Open classroom"));
      card.append(copy, make("span", "row-arrow", "→"));
      card.addEventListener("click", () => loadClassroomDetail(classroom.id));
      list.append(card);
    });
  } catch (error) {
    showMessage(byId("classroom-message"), error.message);
  }
}

async function loadClassroomDetail(classroomId) {
  state.classroomId = classroomId;
  byId("classroom-detail").hidden = false;
  const classroom = (state.classrooms || []).find((item) => item.id === classroomId);
  byId("classroom-detail-name").textContent = classroom
    ? `${classroom.name}${classroom.subject ? ` · ${classroom.subject}` : ""}`
    : "Selected classroom";
  byId("teacher-resource-actions").hidden = state.user?.role !== "teacher";
  await loadClassroomResources(classroomId);
  await loadClassroomAssignments(classroomId);
  const quizSection = byId("student-classroom-quizzes");
  if (quizSection) {
    quizSection.hidden = state.user?.role !== "student";
    if (state.user?.role === "student") {
      await loadStudentClassroomQuizzes(classroomId);
    }
  }
}

async function explainClassroomPdfResource(classroomId, resource, explanationContainer, button) {
  const originalText = button.textContent;
  button.disabled = true;
  button.textContent = "Explaining…";
  try {
    const lang = getActiveStudentLanguage();
    const res = await api(
      `/classrooms/${encodeURIComponent(classroomId)}/resources/${encodeURIComponent(resource.id)}/explain`,
      {
        method: "POST",
        body: { language: lang },
      },
    );
    explanationContainer.replaceChildren();
    explanationContainer.hidden = false;
    explanationContainer.dir = res.text_direction || languageDirection(res.language || lang);
    explanationContainer.append(
      make("h4", "", `${res.title} (${res.language})`),
      make("p", "", res.explanation),
    );
    if (res.key_concepts?.length) {
      const ul = document.createElement("ul");
      res.key_concepts.forEach((c) => ul.append(make("li", "", c)));
      explanationContainer.append(ul);
    }
    if (res.examples?.length) {
      const exUl = document.createElement("ul");
      res.examples.forEach((ex) => exUl.append(make("li", "", ex)));
      explanationContainer.append(exUl);
    }
  } catch (error) {
    showMessage(byId("classroom-detail-message"), error.message);
  } finally {
    button.disabled = false;
    button.textContent = originalText;
  }
}

async function loadClassroomResources(classroomId) {
  const list = byId("classroom-resource-list");
  list.replaceChildren();
  try {
    const resources = await api(`/classrooms/${encodeURIComponent(classroomId)}/resources`);
    if (!resources.length) {
      list.append(make("p", "muted-copy", "No resources have been shared yet."));
      return;
    }
    resources.forEach((resource) => {
      const card = make("article", "history-row");
      const copy = make("span", "row-copy");
      const isPdf = Boolean(resource.is_pdf)
        || (resource.media_type || "").toLowerCase().includes("pdf")
        || (resource.original_filename || "").toLowerCase().endsWith(".pdf");
      const pdfFileName = resource.original_filename
        || (resource.title && resource.title.toLowerCase().endsWith(".pdf") ? resource.title : `${resource.title || "document"}.pdf`);

      if (isPdf) {
        const fileHeader = make("div", "pdf-resource-header");
        const pdfIcon = make("span", "pdf-file-icon", "PDF");
        pdfIcon.setAttribute("aria-hidden", "true");
        const fileMeta = make("div", "pdf-file-meta");
        fileMeta.append(make("b", "", pdfFileName));
        if (resource.size_bytes) {
          fileMeta.append(make("small", "", formatBytes(resource.size_bytes)));
        }
        fileHeader.append(pdfIcon, fileMeta);
        copy.append(fileHeader);
      } else {
        copy.append(make("b", "", resource.title));
        if (resource.original_filename) {
          copy.append(make("small", "", `File: ${resource.original_filename}${resource.size_bytes ? ` · ${formatBytes(resource.size_bytes)}` : ""}`));
        }
        if (resource.content) {
          copy.append(make("p", "", resource.content));
        }
      }

      const actionsRow = make("div", "resource-actions-row");
      let pdfWrap = null;
      let explainBox = null;
      if (resource.resource_type === "file" || isPdf) {
        const baseUrl = `${API_BASE}/api/classrooms/${encodeURIComponent(classroomId)}/resources/${encodeURIComponent(resource.id)}/download`;
        const previewUrl = `${baseUrl}?preview=true`;
        if (isPdf) {
          const viewBtn = make("button", "button button-small button-primary", "View PDF");
          viewBtn.type = "button";
          viewBtn.setAttribute("aria-expanded", "false");
          pdfWrap = make("div", "pdf-viewer-wrap");
          pdfWrap.hidden = true;
          viewBtn.addEventListener("click", () => {
            const opening = pdfWrap.hidden;
            pdfWrap.hidden = !opening;
            viewBtn.setAttribute("aria-expanded", String(opening));
            viewBtn.textContent = opening ? "Hide PDF" : "View PDF";
            if (opening && !pdfWrap.querySelector("iframe")) {
              const frame = document.createElement("iframe");
              frame.className = "pdf-preview-frame";
              frame.src = previewUrl;
              frame.title = pdfFileName;
              pdfWrap.append(frame);
            }
          });
          const openTab = make("a", "button button-small button-secondary", "Open PDF");
          openTab.href = previewUrl;
          openTab.target = "_blank";
          openTab.rel = "noopener";
          actionsRow.append(viewBtn, openTab);
        }
        const dl = make("a", "button button-small button-secondary", isPdf ? "Download PDF" : "Download");
        dl.href = baseUrl;
        if (isPdf) dl.download = pdfFileName;
        dl.target = "_blank";
        dl.rel = "noopener";
        actionsRow.append(dl);
      }
      if (state.user?.role === "student" && isPdf) {
        explainBox = make("div", "pdf-explanation-box");
        explainBox.hidden = true;
        const explainBtn = make("button", "button button-small button-secondary", "Explain in my language");
        explainBtn.type = "button";
        explainBtn.disabled = !state.ai?.configured;
        explainBtn.addEventListener("click", () => explainClassroomPdfResource(classroomId, resource, explainBox, explainBtn));
        actionsRow.append(explainBtn);
      }
      if (actionsRow.children.length) copy.append(actionsRow);
      if (pdfWrap) copy.append(pdfWrap);
      if (explainBox) copy.append(explainBox);
      card.append(copy);
      list.append(card);
    });
  } catch (error) {
    showMessage(byId("classroom-detail-message"), error.message);
  }
}

async function loadStudentClassroomQuizzes(classroomId) {
  const list = byId("student-quiz-list");
  const runner = byId("student-quiz-runner");
  if (!list || !runner) return;
  list.replaceChildren();
  runner.hidden = true;
  runner.replaceChildren();
  showMessage(byId("student-quiz-message"), "");
  try {
    const quizzes = await api(`/classrooms/${encodeURIComponent(classroomId)}/quizzes`);
    if (!quizzes.length) {
      list.append(make("p", "muted-copy", "No quizzes have been published in this classroom yet."));
      return;
    }
    quizzes.forEach((quiz) => {
      const card = make("article", "history-row");
      const copy = make("span", "row-copy");
      copy.append(make("b", "", quiz.title));
      const latest = quiz.latest_attempt;
      const attemptNote = latest
        ? ` · Latest: ${latest.score_count}/${latest.total_questions} (${latest.score_percentage}%) ${latest.passed ? "· Passed" : "· Below passing"}`
        : "";
      copy.append(make(
        "small",
        "",
        `${quiz.topic} · ${quiz.difficulty} · ${quiz.total_questions} questions · Pass mark: ${quiz.passing_mark}/${quiz.total_questions}${attemptNote}`,
      ));
      const actions = make("div", "teacher-actions-row");
      const startBtn = make("button", "button button-small button-primary", latest ? "Retake quiz" : "Start quiz");
      startBtn.type = "button";
      startBtn.disabled = !state.ai?.configured;
      startBtn.addEventListener("click", () => openStudentQuizRunner(quiz.id));
      actions.append(startBtn);
      if (quiz.active_remediation) {
        const remLabel = quiz.active_remediation.session_mode === "voluntary_improvement"
          ? "Continue improvement"
          : "Open remediation";
        const remBtn = make("button", "button button-small button-secondary", remLabel);
        remBtn.type = "button";
        remBtn.addEventListener("click", async () => {
          const session = await api(`/remediation/${encodeURIComponent(quiz.active_remediation.id)}`);
          runner.hidden = false;
          runner.replaceChildren();
          renderStudentRemediationBox(runner, quiz.id, session);
        });
        actions.append(remBtn);
      }
      card.append(copy, actions);
      list.append(card);
    });
  } catch (error) {
    showMessage(byId("student-quiz-message"), error.message);
  }
}

async function openStudentQuizRunner(quizId) {
  const runner = byId("student-quiz-runner");
  if (!runner) return;
  state.activeQuizId = quizId;
  showMessage(byId("student-quiz-message"), "");
  try {
    const activeLang = getActiveStudentLanguage();
    const quiz = await api(`/quizzes/${encodeURIComponent(quizId)}?language=${encodeURIComponent(activeLang)}`);
    runner.hidden = false;
    runner.dir = quiz.text_direction || languageDirection(quiz.language || activeLang);
    runner.replaceChildren();

    const header = make("div", "surface-heading compact");
    const info = make("div", "");
    info.append(
      make("span", "eyebrow", `${quiz.difficulty.toUpperCase()} · PASSING MARK ${quiz.passing_mark}/${quiz.total_questions} · ${quiz.language || activeLang}`),
      make("h3", "", quiz.title),
      make("p", "muted-copy", `Topic: ${quiz.topic}. Provide both your answer and your reasoning.`),
    );
    if (quiz.localization_fallback && activeLang !== "English") {
      info.append(make("small", "muted-copy", `Showing original wording because ${activeLang} translation is currently unavailable.`));
    }
    header.append(info);
    runner.append(header);

    const form = make("form", "answer-form");
    (quiz.questions || []).forEach((q, idx) => {
      const box = make("div", "student-quiz-question");
      box.append(
        make("span", "eyebrow", `Question ${idx + 1} · ${q.question_type.replaceAll("_", " ")}`),
        make("b", "", q.question_text),
      );
      if (q.question_type === "mcq" && q.options?.length) {
        q.options.forEach((opt, optIdx) => {
          const lbl = make("label", "option-row");
          const inp = document.createElement("input");
          inp.type = "radio";
          inp.name = `q_ans_${q.id}`;
          inp.value = q.option_values?.[optIdx] ?? opt;
          inp.required = true;
          lbl.append(inp, make("span", "option-letter", String.fromCharCode(65 + optIdx)), make("span", "", opt));
          box.append(lbl);
        });
      } else {
        const ta = document.createElement("textarea");
        ta.name = `q_ans_${q.id}`;
        ta.rows = 3;
        ta.required = true;
        ta.placeholder = "Write your answer…";
        box.append(ta);
      }
      box.append(
        buildReasoningField(`q_reason_${q.id}`, "Explain your reasoning"),
        buildConfidenceFieldset(`q_conf_${q.id}`),
      );
      form.append(box);
    });

    const submitBtn = make("button", "button button-primary", "Submit quiz answers");
    submitBtn.type = "submit";
    form.append(submitBtn);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(form);
      const answers = (quiz.questions || []).map((q) => ({
        question_id: q.id,
        answer: (fd.get(`q_ans_${q.id}`) || "").toString().trim(),
        reasoning: (fd.get(`q_reason_${q.id}`) || "").toString().trim(),
        confidence: fd.get(`q_conf_${q.id}`) ? fd.get(`q_conf_${q.id}`).toString() : null,
      }));
      submitBtn.disabled = true;
      submitBtn.textContent = "Evaluating answers…";
      try {
        const submitLang = getActiveStudentLanguage();
        const result = await api(`/quizzes/${encodeURIComponent(quiz.id)}/attempt`, {
          method: "POST",
          body: {
            answers,
            language: submitLang,
          },
        });
        renderStudentQuizEvaluation(runner, quiz.id, result);
        await loadStudentClassroomQuizzes(state.classroomId);
        // Keep evaluation visible after refreshing list
        const updatedRunner = byId("student-quiz-runner");
        updatedRunner.hidden = false;
        renderStudentQuizEvaluation(updatedRunner, quiz.id, result);
      } catch (err) {
        showMessage(byId("student-quiz-message"), err.message);
        submitBtn.disabled = false;
        submitBtn.textContent = "Submit quiz answers";
      }
    });
    runner.append(form);
  } catch (error) {
    showMessage(byId("student-quiz-message"), error.message);
  }
}

function renderStudentQuizEvaluation(container, quizId, result) {
  container.replaceChildren();
  const dir = result.text_direction || languageDirection(result.language || getActiveStudentLanguage());
  container.dir = dir;
  const summary = make("section", `evaluation ${result.passed ? "evaluation-correct" : "evaluation-review"}`);
  summary.dir = dir;
  summary.append(
    make("h3", "", `Score: ${result.score_count}/${result.total_questions} (${result.score_percentage}%) · ${result.passed ? "Passed" : "Below Passing Mark"}`),
    make("p", "", result.passed
      ? `You met the passing mark (${result.passing_mark}/${result.total_questions}). Review your feedback below or choose "I want to improve more" for deeper practice.`
      : `Passing mark is ${result.passing_mark}/${result.total_questions}. Personalized remediation has been started below using your classroom study materials.`),
  );

  (result.answers || []).forEach((ans, idx) => {
    const item = make("div", "student-quiz-question");
    item.append(
      make("b", "", `Q${idx + 1} (${ans.concept}): ${ans.is_correct ? "Correct" : "Needs review"} · ${Math.round(ans.score * 100)}%`),
      make("p", "", ans.feedback),
      make("p", "explanation-copy", ans.simple_explanation),
    );
    if (ans.reasoning_evaluation) {
      item.append(make("p", "muted-copy", ans.reasoning_evaluation));
    }
    if (ans.example) {
      item.append(make("p", "muted-copy", ans.example));
    }
    if (ans.misconceptions?.length) {
      const gaps = make("div", "knowledge-gaps");
      const ul = document.createElement("ul");
      ans.misconceptions.forEach((m) => ul.append(make("li", "", m)));
      gaps.append(ul);
      item.append(gaps);
    }
    summary.append(item);
  });

  if (result.can_improve_more) {
    const improveBtn = make("button", "button button-secondary", "I want to improve more");
    improveBtn.type = "button";
    improveBtn.addEventListener("click", async () => {
      improveBtn.disabled = true;
      improveBtn.textContent = "Preparing practice…";
      try {
        const session = await api(
          `/quizzes/${encodeURIComponent(quizId)}/attempts/${encodeURIComponent(result.attempt_id)}/improve`,
          {
            method: "POST",
            body: { language: getActiveStudentLanguage() },
          },
        );
        renderStudentRemediationBox(container, quizId, session);
      } catch (err) {
        showMessage(byId("student-quiz-message"), err.message);
        improveBtn.disabled = false;
        improveBtn.textContent = "I want to improve more";
      }
    });
    summary.append(improveBtn);
  }
  container.append(summary);

  if (result.remediation_session) {
    renderStudentRemediationBox(container, quizId, result.remediation_session);
  }
}

function renderStudentRemediationBox(container, quizId, session) {
  const existing = container.querySelector(".remediation-box");
  if (existing) existing.remove();
  const box = make("section", "remediation-box");
  box.dir = session.text_direction || languageDirection(session.language || getActiveStudentLanguage());
  const isVoluntary = session.session_mode === "voluntary_improvement";
  box.append(
    make("span", "eyebrow", `${isVoluntary ? "VOLUNTARY IMPROVEMENT" : "PERSONALIZED REMEDIATION"} · ${session.language || getActiveStudentLanguage()}`),
    make("h3", "", isVoluntary ? "Deepen Your Understanding" : "Let's Strengthen These Concepts"),
  );
  if (session.learning_gap_explanation) {
    box.append(make("p", "muted-copy", session.learning_gap_explanation));
  }
  box.append(make("p", "", session.explanation_text));

  if (session.concept_revision?.length) {
    const revBox = make("div", "remediation-revision");
    revBox.append(make("h4", "", "Concept revision"));
    const ul = document.createElement("ul");
    session.concept_revision.forEach((pt) => ul.append(make("li", "", pt)));
    revBox.append(ul);
    box.append(revBox);
  }

  if (session.material_examples?.length) {
    const exBox = make("div", "evidence-box");
    exBox.append(make("h4", "", "Examples from classroom study materials"));
    const ul = document.createElement("ul");
    session.material_examples.forEach((ex) => ul.append(make("li", "", ex)));
    exBox.append(ul);
    box.append(exBox);
  }

  (session.practice_questions || []).forEach((pq, idx) => {
    const qBox = make("div", "student-quiz-question");
    qBox.append(
      make("span", "eyebrow", `Practice ${idx + 1} · ${pq.concept}`),
      make("b", "", pq.question),
    );
    if (pq.hint) {
      qBox.append(make("div", "remediation-hint", `Hint: ${pq.hint}`));
    }
    if (pq.student_answer) {
      qBox.append(
        make("p", "", `Your answer: ${pq.student_answer} (${pq.is_correct ? "Correct" : "Review"})`),
        make("p", "", pq.feedback || ""),
      );
      if (pq.simple_explanation) {
        qBox.append(make("p", "explanation-copy", pq.simple_explanation));
      }
    } else {
      const form = make("form", "answer-form");
      if (pq.question_type === "mcq" && pq.options?.length) {
        pq.options.forEach((opt, i) => {
          const lbl = make("label", "option-row");
          const inp = document.createElement("input");
          inp.type = "radio";
          inp.name = "answer";
          inp.value = opt;
          inp.required = true;
          lbl.append(inp, make("span", "option-letter", String.fromCharCode(65 + i)), make("span", "", opt));
          form.append(lbl);
        });
      } else {
        const ta = document.createElement("textarea");
        ta.name = "answer";
        ta.rows = 3;
        ta.required = true;
        ta.placeholder = "Your practice answer…";
        form.append(ta);
      }
      form.append(buildReasoningField("reasoning", "Explain your reasoning"));
      const subBtn = make("button", "button button-secondary button-small", "Check practice answer");
      subBtn.type = "submit";
      form.append(subBtn);
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(form);
        subBtn.disabled = true;
        subBtn.textContent = "Evaluating…";
        try {
          const updated = await api(`/remediation/${encodeURIComponent(session.id)}/practice/submit`, {
            method: "POST",
            body: {
              question_id: pq.id,
              answer: (fd.get("answer") || "").toString().trim(),
              reasoning: (fd.get("reasoning") || "").toString().trim(),
              language: getActiveStudentLanguage(),
            },
          });
          renderStudentRemediationBox(container, quizId, updated);
        } catch (err) {
          showMessage(byId("student-quiz-message"), err.message);
          subBtn.disabled = false;
          subBtn.textContent = "Check practice answer";
        }
      });
      qBox.append(form);
    }
    box.append(qBox);
  });

  if (session.reassessment_instructions) {
    box.append(make("p", "info-banner", session.reassessment_instructions));
  }

  if (session.status === "completed") {
    const doneBanner = make("div", `evaluation ${session.reassessment_passed ? "evaluation-correct" : "evaluation-review"}`);
    doneBanner.append(
      make("h3", "", `Reassessment Complete: ${session.reassessment_score}% (${session.reassessment_passed ? "Passed" : "Needs further support"})`),
    );
    (session.reassessment_questions || []).forEach((rq, i) => {
      doneBanner.append(make("p", "", `Q${i + 1}: ${rq.is_correct ? "Correct" : "Incorrect"} — ${rq.feedback || ""}`));
    });
    box.append(doneBanner);
  } else if (session.status === "reassessment_ready" && session.reassessment_questions?.length) {
    const rForm = make("form", "answer-form");
    rForm.append(make("h3", "", "Reassessment"));
    session.reassessment_questions.forEach((rq, idx) => {
      const rqBox = make("div", "student-quiz-question");
      rqBox.append(make("span", "eyebrow", `Reassessment ${idx + 1} · ${rq.concept}`), make("b", "", rq.question));
      if (rq.question_type === "mcq" && rq.options?.length) {
        rq.options.forEach((opt, i) => {
          const lbl = make("label", "option-row");
          const inp = document.createElement("input");
          inp.type = "radio";
          inp.name = `r_ans_${rq.id}`;
          inp.value = opt;
          inp.required = true;
          lbl.append(inp, make("span", "option-letter", String.fromCharCode(65 + i)), make("span", "", opt));
          rqBox.append(lbl);
        });
      } else {
        const ta = document.createElement("textarea");
        ta.name = `r_ans_${rq.id}`;
        ta.rows = 3;
        ta.required = true;
        ta.placeholder = "Your reassessment answer…";
        rqBox.append(ta);
      }
      rqBox.append(buildReasoningField(`r_reason_${rq.id}`, "Explain your reasoning"));
      rForm.append(rqBox);
    });
    const rSub = make("button", "button button-primary", "Submit reassessment");
    rSub.type = "submit";
    rForm.append(rSub);
    rForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(rForm);
      rSub.disabled = true;
      rSub.textContent = "Evaluating reassessment…";
      try {
        const completed = await api(`/remediation/${encodeURIComponent(session.id)}/reassessment/submit`, {
          method: "POST",
          body: {
            answers: session.reassessment_questions.map((rq) => ({
              question_id: rq.id,
              answer: (fd.get(`r_ans_${rq.id}`) || "").toString().trim(),
              reasoning: (fd.get(`r_reason_${rq.id}`) || "").toString().trim(),
            })),
            language: getActiveStudentLanguage(),
          },
        });
        renderStudentRemediationBox(container, quizId, completed);
      } catch (err) {
        showMessage(byId("student-quiz-message"), err.message);
        rSub.disabled = false;
        rSub.textContent = "Submit reassessment";
      }
    });
    box.append(rForm);
  } else {
    const startReassess = make("button", "button button-primary", "Take reassessment");
    startReassess.type = "button";
    startReassess.addEventListener("click", async () => {
      startReassess.disabled = true;
      startReassess.textContent = "Generating reassessment…";
      try {
        const updated = await api(`/remediation/${encodeURIComponent(session.id)}/reassessment/start`, {
          method: "POST",
          body: { language: getActiveStudentLanguage() },
        });
        renderStudentRemediationBox(container, quizId, updated);
      } catch (err) {
        showMessage(byId("student-quiz-message"), err.message);
        startReassess.disabled = false;
        startReassess.textContent = "Take reassessment";
      }
    });
    box.append(startReassess);
  }

  container.append(box);
}

async function loadClassroomAssignments(classroomId) {
  const list = byId("classroom-assignment-list");
  list.replaceChildren();
  try {
    const assignments = await api(`/classrooms/${encodeURIComponent(classroomId)}/assignments`);
    if (!assignments.length) {
      list.append(make("p", "muted-copy", "No assignments have been created yet."));
      return;
    }
    assignments.forEach((assignment) => {
      const card = make("article", "history-row");
      card.append(make("b", "", assignment.title));
      card.append(make("p", "", assignment.description || "No instructions provided."));
      if (assignment.due_at) card.append(make("small", "", `Due: ${assignment.due_at}`));
      if (state.user?.role === "student") {
        const form = make("form", "assignment-submit-form");
        const text = document.createElement("textarea");
        text.name = "content";
        text.rows = 3;
        text.maxLength = 50000;
        text.required = true;
        text.placeholder = "Write or paste your submission…";
        text.value = assignment.submission_content || "";
        const submit = make("button", "button button-small button-primary", assignment.submission_id ? "Update submission" : "Submit work");
        submit.type = "submit";
        form.append(text, submit);
        form.addEventListener("submit", (event) => submitClassroomAssignment(event, assignment.id));
        card.append(form);
        if (assignment.submission_status) {
          card.append(make("small", "", `Status: ${assignment.submission_status}${assignment.submission_feedback ? ` · Feedback: ${assignment.submission_feedback}` : ""}`));
        }
      } else {
        const review = make("button", "button button-small button-secondary", "Review submissions");
        review.type = "button";
        review.addEventListener("click", () => loadAssignmentSubmissions(assignment.id));
        card.append(review);
      }
      list.append(card);
    });
  } catch (error) {
    showMessage(byId("classroom-detail-message"), error.message);
  }
}

async function submitClassroomAssignment(event, assignmentId) {
  event.preventDefault();
  const content = new FormData(event.currentTarget).get("content")?.toString().trim();
  if (!content) return;
  try {
    await api(`/assignments/${encodeURIComponent(assignmentId)}/submissions`, {
      method: "POST",
      body: { content },
    });
    showMessage(byId("classroom-detail-message"), "Assignment submitted.", "success");
    await loadClassroomAssignments(state.classroomId);
  } catch (error) {
    showMessage(byId("classroom-detail-message"), error.message);
  }
}

async function loadAssignmentSubmissions(assignmentId) {
  try {
    const submissions = await api(`/assignments/${encodeURIComponent(assignmentId)}/submissions`);
    const list = byId("classroom-assignment-list");
    list.replaceChildren();
    if (!submissions.length) {
      list.append(make("p", "muted-copy", "No student submissions yet."));
      return;
    }
    submissions.forEach((submission) => {
      const card = make("article", "history-row");
      card.append(make("b", "", submission.student_name || "Student"));
      card.append(make("p", "", submission.content));
      card.append(make("small", "", `Status: ${submission.status || "submitted"}`));
      const feedback = document.createElement("textarea");
      feedback.rows = 2;
      feedback.maxLength = 10000;
      feedback.placeholder = "Write feedback…";
      feedback.value = submission.feedback || "";
      const save = make("button", "button button-small button-primary", "Save feedback");
      save.type = "button";
      save.addEventListener("click", async () => {
        try {
          await api(`/assignment-submissions/${encodeURIComponent(submission.id)}/feedback`, {
            method: "PUT",
            body: { feedback: feedback.value.trim() },
          });
          showMessage(byId("classroom-detail-message"), "Feedback saved.", "success");
          await loadAssignmentSubmissions(assignmentId);
        } catch (error) {
          showMessage(byId("classroom-detail-message"), error.message);
        }
      });
      card.append(feedback, save);
      list.append(card);
    });
  } catch (error) {
    showMessage(byId("classroom-detail-message"), error.message);
  }
}

async function joinClassroomSubmit(event) {
  event.preventDefault();
  const code = byId("join-code").value.trim();
  if (!code) return;
  try {
    await api("/classrooms/join", { method: "POST", body: { code } });
    showMessage(byId("join-message"), "Classroom joined.", "success");
    byId("join-code").value = "";
    await loadClassrooms();
  } catch (error) {
    showMessage(byId("join-message"), error.message);
  }
}

async function createClassroomSubmit(event) {
  event.preventDefault();
  const data = new FormData(event.currentTarget);
  const name = data.get("name")?.toString().trim();
  if (!name) return;
  try {
    const classroom = await api("/classrooms", {
      method: "POST",
      body: {
        name,
        subject: data.get("subject")?.toString().trim() || "",
        description: data.get("description")?.toString().trim() || "",
      },
    });
    const invitation = await api(`/classrooms/${encodeURIComponent(classroom.id)}/invitations`, { method: "POST" });
    lastInvitationCode = invitation.code;
    byId("invitation-panel").textContent = `Invitation code: ${invitation.code}`;
    byId("invitation-panel").hidden = false;
    byId("copy-code-btn").hidden = false;
    showMessage(byId("create-message"), "Classroom created. Share the invitation code.", "success");
    event.currentTarget.reset();
    await loadClassrooms();
  } catch (error) {
    showMessage(byId("create-message"), error.message);
  }
}

async function copyInvitationCode() {
  if (!lastInvitationCode) return;
  try {
    await navigator.clipboard.writeText(lastInvitationCode);
    showMessage(byId("create-message"), "Invitation code copied.", "success");
  } catch {
    showMessage(byId("create-message"), `Copy failed. Invitation code: ${lastInvitationCode}`, "error");
  }
}


function onboardingEndpointBase() {
  return state.user?.role === "teacher" ? "/teacher/onboarding" : "/student/onboarding";
}

function showOnboardingScreen({ revisit = false, profile = null, preferences = null } = {}) {
  state.onboardingRevisit = revisit;
  const isTeacher = state.user?.role === "teacher";
  byId("landing-screen").hidden = true;
  byId("public-header").hidden = true;
  byId("auth-screen").hidden = true;
  byId("app-screen").hidden = true;
  byId("app-header").hidden = true;
  byId("onboarding-screen").hidden = false;
  showMessage(byId("onboarding-message"), "");

  byId("onboarding-eyebrow").textContent = isTeacher ? "TEACHER SETUP" : "WELCOME TO LEARNMATE";
  byId("onboarding-title").textContent = isTeacher
    ? "Set up your teaching workspace"
    : "Personalize your learning space";
  byId("onboarding-subtitle").textContent = isTeacher
    ? "Share your optional teaching context and communication preferences. You can skip now or update these anytime in Preferences."
    : "Share optional interests, learning goals, and communication preferences. You can skip now or update these anytime in Preferences.";

  byId("student-onboarding-fields").hidden = isTeacher;
  byId("teacher-onboarding-fields").hidden = !isTeacher;

  const form = byId("onboarding-form");
  if (isTeacher) {
    form.elements.teaching_level.value = profile?.teaching_level || "College / University";
    form.elements.teacher_subjects.value = (profile?.subjects || []).join(", ");
    form.elements.institution_or_context.value = profile?.institution_or_context || "";
    form.elements.teaching_goals.value = (profile?.teaching_goals || []).join(", ");
    form.elements.teaching_focus.value = profile?.teaching_focus || "";
  } else {
    form.elements.education_level.value = profile?.education_level || "Secondary school";
    form.elements.subjects.value = (profile?.subjects || []).join(", ");
    form.elements.learning_goals.value = (profile?.learning_goals || []).join(", ");
    form.elements.interests.value = profile?.interests || "";
    form.elements.study_availability.value = profile?.study_availability || "";
  }

  const prefs = preferences || state.preferences || {
    communication_profile: "custom",
    input_modes: ["text"],
    output_modes: ["written", "captions"],
    learning_styles: ["step_by_step"],
    input_language: "en-IN",
    output_language: "en-IN",
    simple_language: false,
    high_contrast: false,
  };
  form.elements.onboarding_communication_profile.value = prefs.communication_profile || "custom";
  selectCheckboxValues(form, "onboarding_input_modes", prefs.input_modes || ["text"]);
  selectCheckboxValues(form, "onboarding_output_modes", prefs.output_modes || ["written", "captions"]);
  selectCheckboxValues(form, "onboarding_learning_styles", prefs.learning_styles || ["step_by_step"]);
  form.elements.onboarding_input_language.value = languageName(prefs.input_language || "en-IN");
  form.elements.onboarding_output_language.value = profile?.preferred_language || languageName(prefs.output_language || "en-IN");
  form.elements.onboarding_simple_language.checked = Boolean(prefs.simple_language);
  form.elements.onboarding_high_contrast.checked = Boolean(prefs.high_contrast);

  byId("onboarding-skip-btn").textContent = revisit ? "Back to Preferences" : "Skip for now";
}

async function checkOnboarding() {
  if (!state.user || (state.user.role !== "student" && state.user.role !== "teacher")) return false;
  try {
    const data = await api(onboardingEndpointBase());
    if (!data.completed && !data.skipped) {
      let prefs = state.preferences;
      try {
        prefs = await api("/preferences/communication");
        applyCommunicationPreferences(prefs);
      } catch (e) {
        console.error(e);
      }
      showOnboardingScreen({ revisit: false, profile: data.profile, preferences: prefs });
      return true;
    }
  } catch (e) {
    console.error(e);
  }
  return false;
}

async function revisitOnboarding() {
  if (!state.user) return;
  try {
    const [data, prefs] = await Promise.all([
      api(onboardingEndpointBase()),
      api("/preferences/communication"),
    ]);
    applyCommunicationPreferences(prefs);
    showOnboardingScreen({ revisit: true, profile: data.profile, preferences: prefs });
  } catch (e) {
    notify(`Unable to open onboarding: ${e.message}`, "error");
  }
}

async function skipOnboarding() {
  const msg = byId("onboarding-message");
  showMessage(msg, "");
  if (state.onboardingRevisit) {
    state.onboardingRevisit = false;
    byId("onboarding-screen").hidden = true;
    showWorkspace();
    setScreen("accessibility");
    return;
  }
  const skipBtn = byId("onboarding-skip-btn");
  skipBtn.disabled = true;
  try {
    await api(`${onboardingEndpointBase()}/skip`, { method: "POST" });
    state.onboardingRevisit = false;
    byId("onboarding-screen").hidden = true;
    await loadWorkspace();
  } catch (e) {
    showMessage(msg, e.message);
  } finally {
    skipBtn.disabled = false;
  }
}

async function submitOnboarding(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const fd = new FormData(form);
  const msg = byId("onboarding-message");
  showMessage(msg, "");

  const checkedValues = (name) =>
    [...form.querySelectorAll(`input[name="${name}"]:checked`)].map((input) => input.value);

  const inputModes = checkedValues("onboarding_input_modes");
  const outputModes = checkedValues("onboarding_output_modes");
  const learningStyles = checkedValues("onboarding_learning_styles");
  if (!inputModes.length || !outputModes.length || !learningStyles.length) {
    showMessage(msg, "Choose at least one input method, output method, and learning approach.");
    return;
  }

  const outputLanguageName = String(fd.get("onboarding_output_language") || "English");
  const inputLanguageName = String(fd.get("onboarding_input_language") || "English");
  const communicationPreferences = {
    communication_profile: String(fd.get("onboarding_communication_profile") || "custom"),
    input_modes: inputModes,
    output_modes: outputModes,
    learning_styles: learningStyles,
    input_language: languageTag(inputLanguageName) || "en-IN",
    output_language: languageTag(outputLanguageName) || "en-IN",
    speech_rate: state.preferences?.speech_rate || 1.0,
    caption_size: state.preferences?.caption_size || "medium",
    simple_language: form.elements.onboarding_simple_language.checked,
    high_contrast: form.elements.onboarding_high_contrast.checked,
  };

  const splitCsv = (raw) => String(raw || "").split(",").map((s) => s.trim()).filter(Boolean);
  const isTeacher = state.user?.role === "teacher";
  const payload = isTeacher
    ? {
        teaching_level: String(fd.get("teaching_level") || "").trim(),
        subjects: splitCsv(fd.get("teacher_subjects")),
        institution_or_context: String(fd.get("institution_or_context") || "").trim(),
        teaching_goals: splitCsv(fd.get("teaching_goals")),
        preferred_language: outputLanguageName,
        teaching_focus: String(fd.get("teaching_focus") || "").trim(),
        communication_preferences: communicationPreferences,
      }
    : {
        education_level: String(fd.get("education_level") || "").trim(),
        subjects: splitCsv(fd.get("subjects")),
        interests: String(fd.get("interests") || "").trim(),
        learning_goals: splitCsv(fd.get("learning_goals")),
        preferred_language: outputLanguageName,
        learning_preferences: [...new Set([...learningStyles, ...inputModes, ...outputModes])],
        study_availability: String(fd.get("study_availability") || "").trim(),
        communication_preferences: communicationPreferences,
      };

  const submitBtn = byId("onboarding-submit-btn");
  submitBtn.disabled = true;
  const wasRevisit = state.onboardingRevisit;
  try {
    const saved = await api(onboardingEndpointBase(), { method: "PUT", body: payload });
    if (saved?.communication_preferences) {
      applyCommunicationPreferences(saved.communication_preferences);
    }
    state.onboardingRevisit = false;
    byId("onboarding-screen").hidden = true;
    await loadWorkspace();
    if (wasRevisit) {
      setScreen("accessibility");
      showMessage(byId("preferences-message"), "Your onboarding profile and preferences are updated.", "success");
    }
  } catch (e) {
    showMessage(msg, e.message);
  } finally {
    submitBtn.disabled = false;
  }
}

window.submitOnboarding = submitOnboarding;
window.skipOnboarding = skipOnboarding;
window.revisitOnboarding = revisitOnboarding;


