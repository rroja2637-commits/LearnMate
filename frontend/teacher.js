/* Teacher Workspace Controller — isolated from Student UI flows */

const teacherState = {
  overview: null,
  classrooms: [],
  selectedClassroomId: null,
  selectedMaterialClassroomId: null,
  materials: [],
  quizzes: [],
  selectedQuiz: null,
  performance: [],
  analytics: null,
  alertsData: { counts: { open: 0, acknowledged: 0, resolved: 0 }, alerts: [] },
  initialized: false,
};

function tFormatDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

function tFormatPct(val) {
  return val === null || val === undefined ? "Not yet assessed" : `${val}%`;
}

function tPill(text, variant) {
  return make("span", `teacher-pill teacher-pill--${variant}`, text);
}

function syncTeacherChrome() {
  const isTeacher = state.user?.role === "teacher";
  const studentNav = byId("app-navigation");
  const teacherNav = byId("teacher-navigation");
  if (studentNav) studentNav.hidden = isTeacher;
  if (teacherNav) teacherNav.hidden = !isTeacher;
  if (!isTeacher) return;

  initTeacherListeners();
  const aiBanner = byId("teacher-overview-ai-banner");
  const quizAiBanner = byId("t-quiz-ai-state");
  const aiMsg = state.ai?.configured
    ? `AI configured (${state.ai.model}). Quiz generation and answer evaluation verify live availability when requested.`
    : `${state.ai?.message || "AI provider is not configured."} AI quiz generation is disabled until configured.`;
  if (aiBanner) aiBanner.textContent = aiMsg;
  if (quizAiBanner) quizAiBanner.textContent = aiMsg;
  const genBtn = byId("t-qg-submit");
  if (genBtn) genBtn.disabled = !state.ai?.configured;
}

function handleTeacherScreenChange(screen) {
  if (state.user?.role !== "teacher") return;
  syncTeacherChrome();
  if (screen === "teacher-overview") {
    loadTeacherOverview().catch((e) => showMessage(byId("teacher-overview-message"), e.message));
  } else if (screen === "teacher-classrooms") {
    loadTeacherClassrooms().catch((e) => showMessage(byId("t-classroom-message"), e.message));
  } else if (screen === "teacher-materials") {
    loadTeacherMaterialsPage().catch((e) => showMessage(byId("t-materials-message"), e.message));
  } else if (screen === "teacher-quizzes") {
    loadTeacherQuizzesPage().catch((e) => showMessage(byId("t-quiz-message"), e.message));
  } else if (screen === "teacher-performance") {
    loadTeacherPerformancePage().catch((e) => showMessage(byId("t-perf-message"), e.message));
  } else if (screen === "teacher-analytics") {
    loadTeacherAnalyticsPage().catch((e) => showMessage(byId("t-analytics-message"), e.message));
  } else if (screen === "teacher-alerts") {
    loadTeacherAlertsPage().catch((e) => showMessage(byId("t-alerts-message"), e.message));
  }
}

function updateAlertsBadge(openCount) {
  const badge = byId("teacher-alerts-badge");
  if (!badge) return;
  const count = Number(openCount || 0);
  badge.textContent = String(count);
  badge.hidden = count <= 0;
}

function populateClassroomSelect(selectEl, classrooms, includeAll = false, preferredId = null) {
  if (!selectEl) return "";
  const current = preferredId ?? selectEl.value;
  selectEl.replaceChildren();
  if (includeAll) selectEl.add(new Option("All classrooms", ""));
  if (!includeAll && classrooms.length === 0) {
    selectEl.add(new Option("No classrooms yet — create one first", ""));
    return "";
  }
  classrooms.forEach((c) => {
    selectEl.add(new Option(`${c.name}${c.subject ? ` (${c.subject})` : ""}`, c.id));
  });
  if (current && classrooms.some((c) => c.id === current)) {
    selectEl.value = current;
  } else if (!includeAll && classrooms.length > 0) {
    selectEl.value = classrooms[0].id;
  } else if (includeAll) {
    selectEl.value = current && classrooms.some((c) => c.id === current) ? current : "";
  }
  return selectEl.value;
}

async function copyTextWithFeedback(text, messageTarget, label = "Code") {
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    showMessage(messageTarget, `${label} copied: ${text}`, "success");
  } catch {
    showMessage(messageTarget, `Copy ${label.toLowerCase()} manually: ${text}`, "info");
  }
}

// ==================== 1. TEACHER OVERVIEW ====================

async function loadTeacherOverview() {
  showMessage(byId("teacher-overview-message"), "");
  const data = await api("/teacher/overview");
  teacherState.overview = data;
  teacherState.classrooms = data.classrooms || [];

  const s = data.summary || {};
  byId("t-metric-classrooms").textContent = s.classrooms_count ?? 0;
  byId("t-metric-students").textContent = s.enrolled_students_count ?? 0;
  byId("t-metric-materials").textContent = s.materials_count ?? 0;
  byId("t-metric-quizzes").textContent = s.published_quizzes_count ?? 0;
  byId("t-metric-quizzes-sub").textContent = `${s.quizzes_count ?? 0} total quizzes`;
  byId("t-metric-average").textContent = s.class_average !== null && s.class_average !== undefined
    ? `${s.class_average}%`
    : "—";
  byId("t-metric-attempts-sub").textContent = `${s.quiz_attempts_count ?? 0} quiz attempts`;
  byId("t-metric-alerts").textContent = s.open_alerts_count ?? 0;
  updateAlertsBadge(s.open_alerts_count ?? 0);

  const clsBox = byId("t-overview-classrooms");
  clsBox.replaceChildren();
  if (!data.classrooms.length) {
    clsBox.append(make("p", "muted-copy", "No classrooms created yet. Open My Classrooms to create your first class."));
  } else {
    data.classrooms.forEach((c) => {
      const row = make("div", "data-row");
      const mark = make("span", "row-mark", c.name.slice(0, 1).toUpperCase());
      const copy = make("span", "row-copy");
      copy.append(make("b", "", `${c.name}${c.subject ? ` · ${c.subject}` : ""}`));
      const avgText = c.class_average !== null && c.class_average !== undefined ? ` · Avg ${c.class_average}%` : "";
      copy.append(make(
        "small",
        "",
        `${c.student_count} students · ${c.material_count} materials · ${c.published_quiz_count}/${c.quiz_count} published quizzes${avgText} · Code: ${c.active_invitation_code || "—"}`,
      ));
      const actions = make("div", "teacher-actions-row");
      const openBtn = make("button", "button button-secondary button-small", "Open");
      openBtn.type = "button";
      openBtn.addEventListener("click", () => {
        teacherState.selectedClassroomId = c.id;
        setScreen("teacher-classrooms");
      });
      actions.append(openBtn);
      row.append(mark, copy, actions);
      clsBox.append(row);
    });
  }

  const qBox = byId("t-overview-quizzes");
  qBox.replaceChildren();
  if (!data.recent_quizzes.length) {
    qBox.append(make("p", "muted-copy", "No quizzes created yet. Upload study materials and generate an AI quiz."));
  } else {
    data.recent_quizzes.forEach((q) => {
      const row = make("div", "history-row");
      const info = make("span", "row-copy");
      info.append(make("b", "", `${q.title} (${q.classroom_name})`));
      const avgTxt = q.average_score !== null && q.average_score !== undefined ? ` · Avg ${q.average_score}%` : "";
      info.append(make("small", "", `${q.topic} · ${q.total_questions} Qs · Pass ${q.passing_mark}/${q.total_questions} · ${q.attempts_count} attempts${avgTxt}`));
      row.append(info, tPill(q.status, q.status));
      qBox.append(row);
    });
  }

  const aBox = byId("t-overview-alerts");
  aBox.replaceChildren();
  if (!data.recent_alerts.length) {
    aBox.append(make("p", "muted-copy", "No open student alerts."));
  } else {
    data.recent_alerts.forEach((a) => {
      const row = make("div", "history-row");
      const info = make("span", "row-copy");
      info.append(make("b", "", `${a.student_name} · ${a.concept}`));
      info.append(make("small", "", `${a.classroom_name} · ${a.reason}`));
      row.append(info, tPill(a.severity, a.severity));
      aBox.append(row);
    });
  }
}

// ==================== 2. CLASSROOM MANAGEMENT ====================

async function loadTeacherClassrooms() {
  const classrooms = await api("/classrooms");
  teacherState.classrooms = classrooms;
  const list = byId("t-classroom-list");
  list.replaceChildren();

  if (!classrooms.length) {
    list.append(make("p", "muted-copy", "No classrooms created yet."));
    byId("t-classroom-detail").hidden = true;
    byId("t-classroom-placeholder").hidden = false;
    return;
  }

  if (!teacherState.selectedClassroomId || !classrooms.some((c) => c.id === teacherState.selectedClassroomId)) {
    teacherState.selectedClassroomId = classrooms[0].id;
  }

  classrooms.forEach((c) => {
    const btn = make("button", `subject-choice${c.id === teacherState.selectedClassroomId ? " selected" : ""}`);
    btn.type = "button";
    btn.addEventListener("click", () => selectTeacherClassroom(c.id));
    btn.append(make("span", "row-mark", c.name.slice(0, 1).toUpperCase()));
    const copy = make("span", "row-copy");
    copy.append(make("b", "", c.name));
    copy.append(make("small", "", `${c.subject || "General"} · ${c.student_count ?? 0} students · Code ${c.active_invitation_code || "—"}`));
    btn.append(copy);
    list.append(btn);
  });

  await selectTeacherClassroom(teacherState.selectedClassroomId);
}

async function selectTeacherClassroom(classroomId) {
  teacherState.selectedClassroomId = classroomId;
  document.querySelectorAll("#t-classroom-list .subject-choice").forEach((el, idx) => {
    el.classList.toggle("selected", teacherState.classrooms[idx]?.id === classroomId);
  });

  byId("t-classroom-detail").hidden = false;
  byId("t-classroom-placeholder").hidden = true;

  const [statsRes, students, assignments] = await Promise.all([
    api(`/classrooms/${encodeURIComponent(classroomId)}/stats`),
    api(`/classrooms/${encodeURIComponent(classroomId)}/students`),
    api(`/classrooms/${encodeURIComponent(classroomId)}/assignments`),
  ]);

  const cls = statsRes.classroom;
  byId("t-cd-title").textContent = cls.name;
  byId("t-cd-subtitle").textContent = cls.subject || cls.description || "Manage students, invite codes, and classroom statistics.";
  byId("t-cd-code").textContent = statsRes.active_invitation_code || "No active code";

  const editForm = byId("t-edit-classroom-form");
  editForm.elements.name.value = cls.name || "";
  editForm.elements.subject.value = cls.subject || "";
  editForm.elements.description.value = cls.description || "";

  const statsRow = byId("t-cd-stats");
  statsRow.replaceChildren();
  [
    ["Enrolled students", statsRes.student_count],
    ["Materials", statsRes.material_count],
    ["Published quizzes", `${statsRes.published_quiz_count}/${statsRes.quiz_count}`],
    ["Class average", statsRes.class_average !== null && statsRes.class_average !== undefined ? `${statsRes.class_average}%` : "—"],
    ["Pass rate", statsRes.pass_rate !== null && statsRes.pass_rate !== undefined ? `${statsRes.pass_rate}%` : "—"],
    ["Remediations", statsRes.remediation_count],
  ].forEach(([label, val]) => {
    const box = make("div", "teacher-trend-box");
    box.append(make("span", "", label), make("b", "", String(val)));
    statsRow.append(box);
  });

  renderEnrolledStudentsTable(students, classroomId);
  renderTeacherAssignments(assignments, classroomId);
}

function renderEnrolledStudentsTable(students, classroomId) {
  const container = byId("t-cd-students-list");
  container.replaceChildren();
  if (!students.length) {
    container.append(make("p", "muted-copy", "No students enrolled yet. Share the invitation code above so students can join."));
    return;
  }
  const wrap = make("div", "teacher-table-wrap");
  const table = make("table", "teacher-table");
  const thead = document.createElement("thead");
  thead.innerHTML = "<tr><th>Student</th><th>Email</th><th>Joined</th><th>Quizzes</th><th>Avg Score</th><th>Alerts</th><th></th></tr>";
  const tbody = document.createElement("tbody");
  students.forEach((s) => {
    const tr = document.createElement("tr");
    const tdName = make("td", "");
    tdName.append(make("b", "", s.name));
    const tdEmail = make("td", "", s.email);
    const tdJoined = make("td", "", tFormatDate(s.joined_at));
    const tdQ = make("td", "", `${s.quizzes_passed}/${s.quizzes_attempted} passed`);
    const tdAvg = make("td", "", s.average_score !== null ? `${s.average_score}%` : "—");
    const tdAlerts = make("td", "");
    tdAlerts.append(s.open_alerts > 0 ? tPill(`${s.open_alerts} open`, "open") : make("span", "muted-copy", "0"));
    const tdAction = make("td", "");
    const viewBtn = make("button", "button button-secondary button-small", "Details");
    viewBtn.type = "button";
    viewBtn.addEventListener("click", async () => {
      setScreen("teacher-performance");
      await loadTeacherPerformancePage(classroomId);
      await loadIndividualStudentDetail(s.student_id, classroomId);
    });
    tdAction.append(viewBtn);
    tr.append(tdName, tdEmail, tdJoined, tdQ, tdAvg, tdAlerts, tdAction);
    tbody.append(tr);
  });
  table.append(thead, tbody);
  wrap.append(table);
  container.append(wrap);
}

function renderTeacherAssignments(assignments, classroomId) {
  const list = byId("t-cd-assignments-list");
  list.replaceChildren();
  if (!assignments.length) {
    list.append(make("p", "muted-copy", "No assignments created for this classroom yet."));
    return;
  }
  assignments.forEach((a) => {
    const card = make("article", "history-row");
    const info = make("span", "row-copy");
    info.append(make("b", "", a.title));
    info.append(make("small", "", `${a.description || "No instructions"}${a.due_at ? ` · Due: ${tFormatDate(a.due_at)}` : ""}`));
    const btn = make("button", "button button-secondary button-small", "Review submissions");
    btn.type = "button";
    btn.addEventListener("click", () => loadTeacherAssignmentSubmissions(a.id, a.title, classroomId));
    card.append(info, btn);
    list.append(card);
  });
}

async function loadTeacherAssignmentSubmissions(assignmentId, title, classroomId) {
  const list = byId("t-cd-assignments-list");
  const submissions = await api(`/assignments/${encodeURIComponent(assignmentId)}/submissions`);
  list.replaceChildren();
  const back = make("button", "button button-secondary button-small", "← Back to assignments");
  back.type = "button";
  back.addEventListener("click", () => selectTeacherClassroom(classroomId));
  list.append(back, make("h3", "", `Submissions: ${title}`));
  if (!submissions.length) {
    list.append(make("p", "muted-copy", "No student submissions yet."));
    return;
  }
  submissions.forEach((sub) => {
    const card = make("article", "teacher-question-card");
    card.append(make("b", "", `${sub.student_name || "Student"} · ${sub.status}`), make("p", "", sub.content));
    const ta = document.createElement("textarea");
    ta.rows = 2;
    ta.placeholder = "Write teacher feedback…";
    ta.value = sub.feedback || "";
    const save = make("button", "button button-primary button-small", "Save feedback");
    save.type = "button";
    save.addEventListener("click", async () => {
      try {
        await api(`/assignment-submissions/${encodeURIComponent(sub.id)}/feedback`, {
          method: "PUT",
          body: { feedback: ta.value.trim() },
        });
        showMessage(byId("t-classroom-message"), "Assignment feedback saved.", "success");
        await loadTeacherAssignmentSubmissions(assignmentId, title, classroomId);
      } catch (e) {
        showMessage(byId("t-classroom-message"), e.message);
      }
    });
    card.append(ta, save);
    list.append(card);
  });
}

// ==================== 3. STUDY MATERIALS ====================

async function loadTeacherMaterialsPage() {
  const classrooms = await api("/classrooms");
  teacherState.classrooms = classrooms;
  const select = byId("t-mat-classroom");
  const cid = populateClassroomSelect(
    select,
    classrooms,
    false,
    teacherState.selectedMaterialClassroomId || teacherState.selectedClassroomId,
  );
  teacherState.selectedMaterialClassroomId = cid;
  byId("t-material-preview").hidden = true;
  await loadClassroomMaterialsTable(cid);
}

async function loadClassroomMaterialsTable(classroomId) {
  const container = byId("t-materials-list");
  container.replaceChildren();
  if (!classroomId) {
    container.append(make("p", "muted-copy", "Create a classroom first to upload study materials."));
    return;
  }
  const resources = await api(`/classrooms/${encodeURIComponent(classroomId)}/resources`);
  teacherState.materials = resources;
  if (!resources.length) {
    container.append(make("p", "muted-copy", "No study materials uploaded to this classroom yet."));
    return;
  }

  const wrap = make("div", "teacher-table-wrap");
  const table = make("table", "teacher-table");
  const thead = document.createElement("thead");
  thead.innerHTML = "<tr><th>Title</th><th>File / Source</th><th>Type</th><th>Size</th><th>Uploaded</th><th>Actions</th></tr>";
  const tbody = document.createElement("tbody");

  resources.forEach((res) => {
    const tr = document.createElement("tr");
    const tdTitle = make("td", "");
    tdTitle.append(make("b", "", res.title));
    const tdFile = make("td", "", res.original_filename || "Text notes");
    const extLabel = res.original_filename
      ? res.original_filename.split(".").pop().toUpperCase()
      : "TEXT";
    const tdType = make("td", "");
    tdType.append(tPill(extLabel, "draft"));
    const tdSize = make("td", "", res.size_bytes ? formatBytes(res.size_bytes) : `${(res.content || "").length} chars`);
    const tdDate = make("td", "", tFormatDate(res.created_at));
    const tdActions = make("td", "");
    const rowBtns = make("div", "teacher-actions-row");

    const previewBtn = make("button", "button button-secondary button-small", "Preview");
    previewBtn.type = "button";
    previewBtn.addEventListener("click", () => {
      byId("t-preview-title").textContent = `${res.title}${res.original_filename ? ` (${res.original_filename})` : ""}`;
      byId("t-preview-text").textContent = res.content || "(No extracted text)";
      byId("t-preview-download").href = `${API_BASE}/api/classrooms/${encodeURIComponent(classroomId)}/resources/${encodeURIComponent(res.id)}/download`;
      byId("t-material-preview").hidden = false;
    });

    const dlLink = make("a", "button button-secondary button-small", "Download");
    dlLink.href = `${API_BASE}/api/classrooms/${encodeURIComponent(classroomId)}/resources/${encodeURIComponent(res.id)}/download`;
    dlLink.target = "_blank";
    dlLink.rel = "noopener";

    const delBtn = make("button", "button button-danger-quiet", "Delete");
    delBtn.type = "button";
    delBtn.addEventListener("click", async () => {
      if (!window.confirm(`Delete "${res.title}" from this classroom?`)) return;
      try {
        await api(`/classrooms/${encodeURIComponent(classroomId)}/resources/${encodeURIComponent(res.id)}`, {
          method: "DELETE",
        });
        byId("t-material-preview").hidden = true;
        showMessage(byId("t-materials-message"), "Study material deleted.", "success");
        await loadClassroomMaterialsTable(classroomId);
      } catch (e) {
        showMessage(byId("t-materials-message"), e.message);
      }
    });

    rowBtns.append(previewBtn, dlLink, delBtn);
    tdActions.append(rowBtns);
    tr.append(tdTitle, tdFile, tdType, tdSize, tdDate, tdActions);
    tbody.append(tr);
  });

  table.append(thead, tbody);
  wrap.append(table);
  container.append(wrap);
}

// ==================== 4. AI QUIZ GENERATION & REVIEW ====================

function updatePassingHint() {
  const count = Number(byId("t-qg-count")?.value || 5);
  const passing = Number(byId("t-qg-passing")?.value || 1);
  const hint = byId("t-qg-passing-hint");
  if (!hint || !count) return;
  const pct = Math.round((passing / count) * 100);
  hint.textContent = `${passing}/${count} (${pct}%)`;
}

async function loadTeacherQuizzesPage() {
  const classrooms = await api("/classrooms");
  teacherState.classrooms = classrooms;
  const genSelect = byId("t-qg-classroom");
  const filterSelect = byId("t-ql-filter-classroom");
  const genCid = populateClassroomSelect(genSelect, classrooms, false, teacherState.selectedClassroomId);
  populateClassroomSelect(filterSelect, classrooms, true);
  await loadQuizMaterialPicker(genCid);
  await loadTeacherQuizList();
}

async function loadQuizMaterialPicker(classroomId) {
  const picker = byId("t-qg-materials");
  picker.replaceChildren();
  if (!classroomId) {
    picker.append(make("p", "muted-copy", "Create a classroom and upload study materials first."));
    return;
  }
  const resources = await api(`/classrooms/${encodeURIComponent(classroomId)}/resources`);
  if (!resources.length) {
    picker.append(make("p", "muted-copy", "No study materials in this classroom yet. Upload materials first."));
    return;
  }
  resources.forEach((r) => {
    const label = make("label", "teacher-material-check");
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.name = "resource_ids";
    cb.value = r.id;
    cb.checked = true;
    const tag = r.original_filename ? ` (${r.original_filename})` : " (Text notes)";
    label.append(cb, make("span", "", `${r.title}${tag}`));
    picker.append(label);
  });
}

async function loadTeacherQuizList() {
  const cid = byId("t-ql-filter-classroom")?.value || "";
  const status = byId("t-ql-filter-status")?.value || "";
  const params = new URLSearchParams();
  if (cid) params.set("classroom_id", cid);
  if (status) params.set("status", status);
  const qs = params.toString() ? `?${params.toString()}` : "";
  const quizzes = await api(`/teacher/quizzes${qs}`);
  teacherState.quizzes = quizzes;

  const list = byId("t-quiz-list");
  list.replaceChildren();
  if (!quizzes.length) {
    list.append(make("p", "muted-copy", "No quizzes match this filter. Generate one using the form above."));
    return;
  }
  quizzes.forEach((q) => {
    const card = make("button", `subject-choice${teacherState.selectedQuiz?.id === q.id ? " selected" : ""}`);
    card.type = "button";
    card.addEventListener("click", () => openQuizEditor(q.id));
    const copy = make("span", "row-copy");
    copy.append(make("b", "", q.title));
    copy.append(make("small", "", `${q.classroom_name} · ${q.topic} · ${q.total_questions} Qs · Pass ${q.passing_mark}/${q.total_questions} · ${q.attempts_count} attempts`));
    card.append(copy, tPill(q.status, q.status));
    list.append(card);
  });
}

async function openQuizEditor(quizId) {
  const quiz = await api(`/teacher/quizzes/${encodeURIComponent(quizId)}`);
  teacherState.selectedQuiz = quiz;
  document.querySelectorAll("#t-quiz-list .subject-choice").forEach((el, idx) => {
    el.classList.toggle("selected", teacherState.quizzes[idx]?.id === quizId);
  });
  byId("t-quiz-editor").hidden = false;
  byId("t-quiz-placeholder").hidden = true;

  byId("t-qe-eyebrow").textContent = `${quiz.status.toUpperCase()} · ${quiz.quiz_type.toUpperCase()} · ${quiz.difficulty.toUpperCase()}`;
  byId("t-qe-heading").textContent = quiz.title;

  const note = byId("t-qe-note");
  if (quiz.generation_note) {
    note.textContent = quiz.generation_note;
    note.hidden = false;
  } else {
    note.hidden = true;
  }

  byId("t-qe-publish-btn").disabled = quiz.status === "published";
  byId("t-qe-close-btn").disabled = quiz.status === "closed";

  const sf = byId("t-qe-settings-form");
  sf.elements.title.value = quiz.title;
  sf.elements.topic.value = quiz.topic;
  sf.elements.difficulty.value = quiz.difficulty;
  sf.elements.passing_mark.value = quiz.passing_mark;
  sf.elements.passing_mark.max = Math.max(1, quiz.total_questions);

  const qContainer = byId("t-qe-questions");
  qContainer.replaceChildren();
  (quiz.questions || []).forEach((q, idx) => {
    qContainer.append(buildEditableQuestionCard(quiz, q, idx));
  });

  const attWrap = byId("t-qe-attempts-wrap");
  const attList = byId("t-qe-attempts-list");
  attList.replaceChildren();
  if (quiz.attempts && quiz.attempts.length) {
    attWrap.hidden = false;
    quiz.attempts.forEach((a) => {
      const row = make("div", "history-row");
      const info = make("span", "row-copy");
      info.append(make("b", "", `${a.student_name} (Attempt #${a.attempt_number})`));
      info.append(make("small", "", `Score: ${a.score_count}/${a.total_questions} (${a.score_percentage}%) · ${tFormatDate(a.submitted_at)}`));
      row.append(info, tPill(a.passed ? "Passed" : "Remediation", a.passed ? "good" : "bad"));
      attList.append(row);
    });
  } else {
    attWrap.hidden = true;
  }
}

function buildEditableQuestionCard(quiz, q, idx) {
  const card = make("form", "teacher-question-card");
  const head = make("div", "teacher-question-card__head");
  const titleWrap = make("div", "teacher-actions-row");
  titleWrap.append(make("b", "", `Question ${idx + 1}`), tPill(q.question_type.replaceAll("_", " "), "draft"));
  if (q.source_material_title) {
    titleWrap.append(make("span", "teacher-chip", `Source: ${q.source_material_title}`));
  }
  const removeBtn = make("button", "button button-danger-quiet", "Remove");
  removeBtn.type = "button";
  removeBtn.addEventListener("click", async () => {
    if (!window.confirm("Remove this question from the quiz?")) return;
    try {
      const updated = await api(`/teacher/quizzes/${encodeURIComponent(quiz.id)}/questions/${encodeURIComponent(q.id)}`, {
        method: "DELETE",
      });
      showMessage(byId("t-quiz-message"), "Question removed.", "success");
      await loadTeacherQuizList();
      await openQuizEditor(updated.id);
    } catch (e) {
      showMessage(byId("t-quiz-message"), e.message);
    }
  });
  head.append(titleWrap, removeBtn);
  card.append(head);

  const metaGrid = make("div", "teacher-form-grid");
  const typeLabel = make("label", "teacher-field", "Format");
  const typeSelect = document.createElement("select");
  typeSelect.name = "question_type";
  [
    ["mcq", "MCQ"],
    ["short_answer", "Short answer"],
    ["descriptive", "Descriptive"],
    ["long_answer", "Long answer"],
    ["problem_solving", "Problem solving"],
  ].forEach(([val, lbl]) => typeSelect.add(new Option(lbl, val)));
  typeSelect.value = q.question_type;
  typeLabel.append(typeSelect);

  const conceptLabel = make("label", "teacher-field", "Concept tested");
  const conceptInput = document.createElement("input");
  conceptInput.name = "concept";
  conceptInput.maxLength = 120;
  conceptInput.value = q.concept || "";
  conceptLabel.append(conceptInput);
  metaGrid.append(typeLabel, conceptLabel);
  card.append(metaGrid);

  const qTextLabel = make("label", "teacher-field", "Question text");
  const qTextArea = document.createElement("textarea");
  qTextArea.name = "question_text";
  qTextArea.rows = 2;
  qTextArea.required = true;
  qTextArea.value = q.question_text;
  qTextLabel.append(qTextArea);
  card.append(qTextLabel);

  const optsWrap = make("div", "teacher-options-grid");
  optsWrap.hidden = q.question_type !== "mcq";
  const optInputs = ["A", "B", "C", "D"].map((letter, i) => {
    const lbl = make("label", "teacher-field", `Option ${letter}`);
    const inp = document.createElement("input");
    inp.name = `opt_${i}`;
    inp.value = (q.options || [])[i] || "";
    lbl.append(inp);
    optsWrap.append(lbl);
    return inp;
  });
  typeSelect.addEventListener("change", () => {
    optsWrap.hidden = typeSelect.value !== "mcq";
  });
  card.append(optsWrap);

  const ansLabel = make("label", "teacher-field", "Correct answer / answer key");
  const ansInput = document.createElement("input");
  ansInput.name = "correct_answer";
  ansInput.required = true;
  ansInput.value = q.correct_answer || "";
  ansLabel.append(ansInput);
  card.append(ansLabel);

  const explLabel = make("label", "teacher-field", "Explanation");
  const explArea = document.createElement("textarea");
  explArea.name = "explanation";
  explArea.rows = 2;
  explArea.value = q.explanation || "";
  explLabel.append(explArea);
  card.append(explLabel);

  const saveBtn = make("button", "button button-secondary button-small", "Save question changes");
  saveBtn.type = "submit";
  card.append(saveBtn);

  card.addEventListener("submit", async (e) => {
    e.preventDefault();
    const qtype = typeSelect.value;
    const options = qtype === "mcq" ? optInputs.map((i) => i.value.trim()).filter(Boolean) : [];
    try {
      await api(`/teacher/quizzes/${encodeURIComponent(quiz.id)}/questions/${encodeURIComponent(q.id)}`, {
        method: "PUT",
        body: {
          question_text: qTextArea.value.trim(),
          question_type: qtype,
          options,
          correct_answer: ansInput.value.trim(),
          explanation: explArea.value.trim(),
          concept: conceptInput.value.trim(),
        },
      });
      showMessage(byId("t-quiz-message"), `Question ${idx + 1} updated.`, "success");
      await openQuizEditor(quiz.id);
    } catch (err) {
      showMessage(byId("t-quiz-message"), err.message);
    }
  });

  return card;
}

// ==================== 5. STUDENT PERFORMANCE ====================

async function loadTeacherPerformancePage(preferredClassroomId = null) {
  const classrooms = await api("/classrooms");
  teacherState.classrooms = classrooms;
  const select = byId("t-perf-classroom");
  const cid = populateClassroomSelect(select, classrooms, true, preferredClassroomId);
  const qs = cid ? `?classroom_id=${encodeURIComponent(cid)}` : "";
  const rows = await api(`/teacher/performance${qs}`);
  teacherState.performance = rows;
  byId("t-student-detail").hidden = true;
  renderTeacherPerformanceTable();
}

function renderTeacherPerformanceTable() {
  const container = byId("t-perf-table-container");
  container.replaceChildren();
  const query = (byId("t-perf-search")?.value || "").trim().toLowerCase();
  const rows = (teacherState.performance || []).filter(
    (r) => !query || r.student_name.toLowerCase().includes(query) || r.classroom_name.toLowerCase().includes(query),
  );

  if (!rows.length) {
    container.append(make("p", "muted-copy", "No enrolled student performance records match this filter yet."));
    return;
  }

  const table = make("table", "teacher-table");
  const thead = document.createElement("thead");
  thead.innerHTML = (
    "<tr><th>Student</th><th>Classroom</th><th>Attempted</th><th>Passed</th>"
    + "<th>Initial</th><th>Latest</th><th>Improvement</th><th>Average</th>"
    + "<th>Remediations</th><th>Understood</th><th>Needs Improvement</th><th></th></tr>"
  );
  const tbody = document.createElement("tbody");

  rows.forEach((r) => {
    const tr = document.createElement("tr");
    const tdName = make("td", "");
    tdName.append(make("b", "", r.student_name));
    const tdCls = make("td", "", r.classroom_name);
    const tdAtt = make("td", "", String(r.quizzes_attempted));
    const tdPass = make("td", "", String(r.quizzes_passed));
    const tdInit = make("td", "", r.initial_score_label || "—");
    const tdLat = make("td", "", r.latest_score_label || "—");
    const tdImp = make("td", "");
    if (r.improvement === null || r.improvement === undefined) {
      tdImp.textContent = "—";
    } else {
      const sign = r.improvement > 0 ? "+" : "";
      tdImp.append(tPill(`${sign}${r.improvement}%`, r.improvement >= 0 ? "good" : "bad"));
    }
    const tdAvg = make("td", "", r.average_score !== null ? `${r.average_score}%` : "—");
    const tdRem = make("td", "", `${r.remediation_sessions}${r.voluntary_improvement_sessions ? ` (+${r.voluntary_improvement_sessions} voluntary)` : ""}`);

    const tdGood = make("td", "");
    const goodWrap = make("div", "teacher-chip-list");
    (r.concepts_understood.length ? r.concepts_understood : ["—"]).forEach((c) => {
      goodWrap.append(make("span", c === "—" ? "muted-copy" : "teacher-chip teacher-chip--good", c));
    });
    tdGood.append(goodWrap);

    const tdWeak = make("td", "");
    const weakWrap = make("div", "teacher-chip-list");
    (r.concepts_requiring_improvement.length ? r.concepts_requiring_improvement : ["—"]).forEach((c) => {
      weakWrap.append(make("span", c === "—" ? "muted-copy" : "teacher-chip teacher-chip--weak", c));
    });
    tdWeak.append(weakWrap);

    const tdBtn = make("td", "");
    const btn = make("button", "button button-secondary button-small", "View details");
    btn.type = "button";
    btn.addEventListener("click", () => loadIndividualStudentDetail(r.student_id, r.classroom_id));
    tdBtn.append(btn);

    tr.append(tdName, tdCls, tdAtt, tdPass, tdInit, tdLat, tdImp, tdAvg, tdRem, tdGood, tdWeak, tdBtn);
    tbody.append(tr);
  });

  table.append(thead, tbody);
  container.append(table);
}

async function loadIndividualStudentDetail(studentId, classroomId = null) {
  const qs = classroomId ? `?classroom_id=${encodeURIComponent(classroomId)}` : "";
  const detail = await api(`/teacher/students/${encodeURIComponent(studentId)}/performance${qs}`);
  const box = byId("t-student-detail");
  box.replaceChildren();
  box.hidden = false;

  const head = make("div", "surface-heading");
  const titleWrap = make("div", "");
  titleWrap.append(
    make("span", "eyebrow", "INDIVIDUAL STUDENT PERFORMANCE"),
    make("h2", "", `${detail.student.name} (${detail.student.email})`),
  );
  const closeBtn = make("button", "button button-secondary button-small", "Close details");
  closeBtn.type = "button";
  closeBtn.addEventListener("click", () => { box.hidden = true; });
  head.append(titleWrap, closeBtn);
  box.append(head);

  box.append(make("h3", "", "Quiz Attempts"));
  if (!detail.attempts.length) {
    box.append(make("p", "muted-copy", "No quiz attempts recorded yet."));
  } else {
    detail.attempts.forEach((a) => {
      const card = make("div", "teacher-question-card");
      const rowHead = make("div", "teacher-question-card__head");
      rowHead.append(
        make("b", "", `${a.quiz_title} · ${a.classroom_name} · Attempt #${a.attempt_number}`),
        tPill(`${a.score_count}/${a.total_questions} (${a.score_percentage}%) · ${a.passed ? "Passed" : "Below passing"}`, a.passed ? "good" : "bad"),
      );
      card.append(rowHead, make("small", "muted-copy", `Submitted: ${tFormatDate(a.submitted_at)}`));
      (a.answers || []).forEach((ans, i) => {
        const line = make("div", "");
        line.append(make("small", "", `Q${i + 1} [${ans.concept}]: ${ans.question_text} — Answer: "${ans.student_answer}" (${Math.round(ans.score * 100)}%, reasoning: ${ans.reasoning_quality})`));
        if (ans.student_reasoning) {
          line.append(make("div", "muted-copy", `Reasoning: ${ans.student_reasoning}`));
        }
        card.append(line);
      });
      box.append(card);
    });
  }

  box.append(make("h3", "", "Remediation & Voluntary Improvement Sessions"));
  if (!detail.remediation_sessions.length) {
    box.append(make("p", "muted-copy", "No remediation or voluntary improvement sessions yet."));
  } else {
    detail.remediation_sessions.forEach((rem) => {
      const card = make("div", "history-row");
      const info = make("span", "row-copy");
      const modeLabel = rem.session_mode === "voluntary_improvement"
        ? "Voluntary Improvement ('I want to improve more')"
        : "Automatic Remediation";
      info.append(make("b", "", `${modeLabel} · ${rem.quiz_title}`));
      const reassessInfo = rem.reassessment_score !== null && rem.reassessment_score !== undefined
        ? ` · Reassessment: ${rem.reassessment_score}% (${rem.reassessment_passed ? "Passed" : "Failed"})`
        : "";
      info.append(make("small", "", `Concepts: ${(rem.weak_concepts || []).join(", ")} · Status: ${rem.status}${reassessInfo}`));
      card.append(info, tPill(rem.status, rem.status === "completed" ? "good" : "warn"));
      box.append(card);
    });
  }

  box.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

// ==================== 6. LEARNING ANALYTICS ====================

async function loadTeacherAnalyticsPage() {
  const classrooms = await api("/classrooms");
  teacherState.classrooms = classrooms;
  const select = byId("t-ana-classroom");
  const cid = populateClassroomSelect(select, classrooms, true);
  const qs = cid ? `?classroom_id=${encodeURIComponent(cid)}` : "";
  const data = await api(`/teacher/analytics${qs}`);
  teacherState.analytics = data;
  renderTeacherAnalytics(data);
}

function renderConceptBars(container, items, variant, emptyText) {
  container.replaceChildren();
  if (!items.length) {
    container.append(make("p", "muted-copy", emptyText));
    return;
  }
  const list = make("div", "teacher-bar-list");
  items.forEach((c) => {
    const item = make("div", "teacher-bar-item");
    const meta = make("div", "teacher-bar-item__meta");
    meta.append(make("b", "", c.concept), make("span", "", `${c.accuracy}% (${c.attempts} responses)`));
    const track = make("div", "teacher-bar-track");
    const fill = make("div", `teacher-bar-fill teacher-bar-fill--${variant}`);
    fill.style.width = `${Math.max(4, Math.min(100, c.accuracy))}%`;
    track.append(fill);
    item.append(meta, track);
    if (c.struggling_students && c.struggling_students.length && variant !== "good") {
      const names = c.struggling_students.map((s) => `${s.student_name} (${s.misses})`).join(", ");
      item.append(make("small", "muted-copy", `Struggling students: ${names}`));
    }
    list.append(item);
  });
  container.append(list);
}

function renderTeacherAnalytics(data) {
  const sum = byId("t-ana-summary");
  sum.replaceChildren();
  [
    ["Class average", tFormatPct(data.class_average)],
    ["Total quiz attempts", String(data.total_attempts ?? 0)],
    ["Pass rate", tFormatPct(data.pass_rate)],
    ["Voluntary improvements", String(data.improvement_trends?.voluntary_improvement_count ?? 0)],
  ].forEach(([lbl, val]) => {
    const box = make("div", "teacher-trend-box");
    box.append(make("span", "", lbl), make("b", "", val));
    sum.append(box);
  });

  renderConceptBars(
    byId("t-ana-strong"),
    data.strong_concepts || [],
    "good",
    "No strong concepts recorded yet. Complete classroom quizzes to observe concept performance.",
  );
  renderConceptBars(
    byId("t-ana-weak"),
    data.weak_concepts || [],
    "bad",
    "No weak concepts identified from recorded attempts.",
  );

  const misBox = byId("t-ana-misunderstood");
  misBox.replaceChildren();
  if (!data.frequently_misunderstood_concepts?.length) {
    misBox.append(make("p", "muted-copy", "No recurring concept misunderstandings recorded yet."));
  } else {
    data.frequently_misunderstood_concepts.forEach((c) => {
      const row = make("div", "history-row");
      const info = make("span", "row-copy");
      info.append(make("b", "", `${c.concept} (${c.incorrect_count} missed)`));
      const miscText = c.misconceptions?.length ? `Misconceptions: ${c.misconceptions.join("; ")}` : `Accuracy: ${c.accuracy}%`;
      info.append(make("small", "", miscText));
      row.append(info, tPill(`${c.accuracy}%`, c.accuracy < 60 ? "bad" : "warn"));
      misBox.append(row);
    });
  }

  const trendBox = byId("t-ana-trends");
  trendBox.replaceChildren();
  const tr = data.improvement_trends || {};
  const trendGrid = make("div", "teacher-trend-row");
  [
    ["Initial attempt avg", tFormatPct(tr.initial_average)],
    ["Latest attempt avg", tFormatPct(tr.latest_average)],
    ["Reassessment avg", tFormatPct(tr.reassessment_average)],
  ].forEach(([lbl, val]) => {
    const b = make("div", "teacher-trend-box");
    b.append(make("span", "", lbl), make("b", "", val));
    trendGrid.append(b);
  });
  trendBox.append(trendGrid);

  if (tr.quiz_timeline?.length) {
    renderConceptBars(
      trendBox.appendChild(make("div", "")),
      tr.quiz_timeline.map((q) => ({
        concept: q.label,
        accuracy: q.average_score ?? 0,
        attempts: q.attempts_count,
        struggling_students: [],
      })),
      "good",
      "",
    );
  } else {
    trendBox.append(make("p", "muted-copy", "Quiz timeline trends will appear once students submit quizzes."));
  }

  const qBox = byId("t-ana-quizzes");
  qBox.replaceChildren();
  if (!data.quiz_performance?.length) {
    qBox.append(make("p", "muted-copy", "No quizzes created yet."));
  } else {
    const table = make("table", "teacher-table");
    const thead = document.createElement("thead");
    thead.innerHTML = "<tr><th>Quiz</th><th>Classroom</th><th>Topic</th><th>Difficulty</th><th>Status</th><th>Attempts</th><th>Pass Rate</th><th>Avg Score</th></tr>";
    const tbody = document.createElement("tbody");
    data.quiz_performance.forEach((q) => {
      const row = document.createElement("tr");
      row.append(
        make("td", "", q.title),
        make("td", "", q.classroom_name),
        make("td", "", q.topic),
        make("td", "", q.difficulty),
        (() => { const td = make("td", ""); td.append(tPill(q.status, q.status)); return td; })(),
        make("td", "", String(q.attempts_count)),
        make("td", "", q.pass_rate !== null ? `${q.pass_rate}%` : "—"),
        make("td", "", q.average_score !== null ? `${q.average_score}%` : "—"),
      );
      tbody.append(row);
    });
    table.append(thead, tbody);
    qBox.append(table);
  }
}

// ==================== 7. STUDENT ALERTS ====================

async function loadTeacherAlertsPage() {
  const classrooms = await api("/classrooms");
  teacherState.classrooms = classrooms;
  const select = byId("t-alerts-classroom");
  const cid = populateClassroomSelect(select, classrooms, true);
  const status = byId("t-alerts-status")?.value || "";
  const params = new URLSearchParams();
  if (cid) params.set("classroom_id", cid);
  if (status) params.set("status", status);
  const qs = params.toString() ? `?${params.toString()}` : "";

  const data = await api(`/teacher/alerts${qs}`);
  teacherState.alertsData = data;
  updateAlertsBadge((data.counts?.open || 0) + (data.counts?.acknowledged || 0));

  const countsBox = byId("t-alerts-counts");
  countsBox.replaceChildren(
    tPill(`Open: ${data.counts?.open ?? 0}`, "open"),
    tPill(`Acknowledged: ${data.counts?.acknowledged ?? 0}`, "acknowledged"),
    tPill(`Resolved: ${data.counts?.resolved ?? 0}`, "resolved"),
  );

  const list = byId("t-alerts-list");
  list.replaceChildren();
  if (!data.alerts.length) {
    list.append(make("p", "muted-copy", "No student alerts matching this filter."));
    return;
  }

  data.alerts.forEach((a) => {
    const card = make("article", `teacher-alert-card teacher-alert-card--${a.severity} teacher-alert-card--${a.status}`);
    const head = make("div", "teacher-question-card__head");
    const titleWrap = make("div", "teacher-actions-row");
    titleWrap.append(
      make("b", "", a.student_name),
      make("span", "teacher-chip", a.classroom_name),
      make("span", "teacher-chip teacher-chip--weak", a.concept || "General"),
    );
    const pills = make("div", "teacher-actions-row");
    pills.append(tPill(a.severity, a.severity), tPill(a.status, a.status));
    head.append(titleWrap, pills);
    card.append(head);

    card.append(make("p", "", a.reason));
    card.append(make("small", "muted-copy", `Type: ${a.alert_type.replaceAll("_", " ")} · Detected: ${tFormatDate(a.created_at)}`));

    const notesLabel = make("label", "teacher-field", "Support notes");
    const notesArea = document.createElement("textarea");
    notesArea.rows = 2;
    notesArea.maxLength = 4000;
    notesArea.placeholder = "Record outreach, support plan, or follow-up notes…";
    notesArea.value = a.support_notes || "";
    notesLabel.append(notesArea);
    card.append(notesLabel);

    const actions = make("div", "teacher-actions-row");
    const saveNotesBtn = make("button", "button button-secondary button-small", "Save notes");
    saveNotesBtn.type = "button";
    saveNotesBtn.addEventListener("click", async () => {
      try {
        await api(`/teacher/alerts/${encodeURIComponent(a.id)}/notes`, {
          method: "PUT",
          body: { support_notes: notesArea.value.trim() },
        });
        showMessage(byId("t-alerts-message"), "Support notes saved.", "success");
        await loadTeacherAlertsPage();
      } catch (e) {
        showMessage(byId("t-alerts-message"), e.message);
      }
    });
    actions.append(saveNotesBtn);

    if (a.status === "open") {
      const ackBtn = make("button", "button button-secondary button-small", "Acknowledge");
      ackBtn.type = "button";
      ackBtn.addEventListener("click", async () => {
        try {
          await api(`/teacher/alerts/${encodeURIComponent(a.id)}/acknowledge`, {
            method: "POST",
            body: { support_notes: notesArea.value.trim() },
          });
          showMessage(byId("t-alerts-message"), "Alert acknowledged.", "success");
          await loadTeacherAlertsPage();
        } catch (e) {
          showMessage(byId("t-alerts-message"), e.message);
        }
      });
      actions.append(ackBtn);
    }

    if (a.status !== "resolved") {
      const resBtn = make("button", "button button-primary button-small", "Resolve alert");
      resBtn.type = "button";
      resBtn.addEventListener("click", async () => {
        try {
          await api(`/teacher/alerts/${encodeURIComponent(a.id)}/resolve`, {
            method: "POST",
            body: { support_notes: notesArea.value.trim() },
          });
          showMessage(byId("t-alerts-message"), "Alert resolved.", "success");
          await loadTeacherAlertsPage();
        } catch (e) {
          showMessage(byId("t-alerts-message"), e.message);
        }
      });
      actions.append(resBtn);
    }

    card.append(actions);
    list.append(card);
  });
}

// ==================== EVENT LISTENERS ====================

function initTeacherListeners() {
  if (teacherState.initialized) return;
  teacherState.initialized = true;

  // Create classroom
  byId("t-create-classroom-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.currentTarget;
    const fd = new FormData(form);
    const name = fd.get("name")?.toString().trim();
    if (!name) return;
    try {
      const created = await api("/classrooms", {
        method: "POST",
        body: {
          name,
          subject: fd.get("subject")?.toString().trim() || "",
          description: fd.get("description")?.toString().trim() || "",
        },
      });
      form.reset();
      teacherState.selectedClassroomId = created.id;
      showMessage(
        byId("t-classroom-message"),
        `Classroom created. Invitation code: ${created.invitation_code}`,
        "success",
      );
      await loadTeacherClassrooms();
    } catch (err) {
      showMessage(byId("t-classroom-message"), err.message);
    }
  });

  // Edit classroom
  byId("t-edit-classroom-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!teacherState.selectedClassroomId) return;
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/classrooms/${encodeURIComponent(teacherState.selectedClassroomId)}`, {
        method: "PUT",
        body: {
          name: fd.get("name")?.toString().trim(),
          subject: fd.get("subject")?.toString().trim() || "",
          description: fd.get("description")?.toString().trim() || "",
        },
      });
      showMessage(byId("t-classroom-message"), "Classroom details updated.", "success");
      await loadTeacherClassrooms();
    } catch (err) {
      showMessage(byId("t-classroom-message"), err.message);
    }
  });

  // Archive classroom
  byId("t-cd-delete-btn")?.addEventListener("click", async () => {
    if (!teacherState.selectedClassroomId) return;
    if (!window.confirm("Archive this classroom? Enrolled students will no longer see it.")) return;
    try {
      await api(`/classrooms/${encodeURIComponent(teacherState.selectedClassroomId)}`, { method: "DELETE" });
      teacherState.selectedClassroomId = null;
      showMessage(byId("t-classroom-message"), "Classroom archived.", "success");
      await loadTeacherClassrooms();
    } catch (err) {
      showMessage(byId("t-classroom-message"), err.message);
    }
  });

  // Copy & rotate invite code
  byId("t-cd-copy-code")?.addEventListener("click", () => {
    copyTextWithFeedback(byId("t-cd-code")?.textContent?.trim(), byId("t-classroom-message"), "Invitation code");
  });
  byId("t-cd-rotate-code")?.addEventListener("click", async () => {
    if (!teacherState.selectedClassroomId) return;
    try {
      const res = await api(`/classrooms/${encodeURIComponent(teacherState.selectedClassroomId)}/invitations?rotate=true`, {
        method: "POST",
      });
      byId("t-cd-code").textContent = res.code;
      showMessage(byId("t-classroom-message"), `New invitation code generated: ${res.code}`, "success");
      await loadTeacherClassrooms();
    } catch (err) {
      showMessage(byId("t-classroom-message"), err.message);
    }
  });

  // Classroom detail subtabs
  document.querySelectorAll("[data-tc-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tab = btn.dataset.tcTab;
      document.querySelectorAll("[data-tc-tab]").forEach((b) => b.classList.toggle("active", b === btn));
      byId("t-cd-students-panel").hidden = tab !== "students";
      byId("t-cd-assignments-panel").hidden = tab !== "assignments";
    });
  });

  // Classroom assignment creation
  byId("t-cd-assignment-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!teacherState.selectedClassroomId) return;
    const fd = new FormData(e.currentTarget);
    const dueVal = fd.get("due_at")?.toString().trim();
    try {
      await api(`/classrooms/${encodeURIComponent(teacherState.selectedClassroomId)}/assignments`, {
        method: "POST",
        body: {
          title: fd.get("title")?.toString().trim(),
          description: fd.get("description")?.toString().trim() || "",
          due_at: dueVal ? new Date(dueVal).toISOString() : null,
        },
      });
      e.currentTarget.reset();
      showMessage(byId("t-classroom-message"), "Assignment created.", "success");
      await selectTeacherClassroom(teacherState.selectedClassroomId);
    } catch (err) {
      showMessage(byId("t-classroom-message"), err.message);
    }
  });

  // Materials
  byId("t-mat-classroom")?.addEventListener("change", (e) => {
    teacherState.selectedMaterialClassroomId = e.currentTarget.value;
    byId("t-material-preview").hidden = true;
    loadClassroomMaterialsTable(e.currentTarget.value).catch((err) => showMessage(byId("t-materials-message"), err.message));
  });
  byId("t-mat-file")?.addEventListener("change", (e) => {
    byId("t-mat-file-name").textContent = e.target.files[0]?.name || "Up to 20 MB · Text extracted automatically";
  });
  byId("t-upload-material-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const cid = byId("t-mat-classroom")?.value;
    if (!cid) return showMessage(byId("t-materials-message"), "Create and select a classroom first.");
    const form = e.currentTarget;
    const fd = new FormData(form);
    const file = fd.get("file");
    if (!(file instanceof File) || !file.name) {
      return showMessage(byId("t-materials-message"), "Choose a file to upload.");
    }
    const ext = file.name.split(".").pop().toLowerCase();
    const consent = byId("t-mat-consent")?.checked;
    if (["jpg", "jpeg", "png", "webp"].includes(ext) && !consent) {
      return showMessage(byId("t-materials-message"), "Confirm the Gemini extraction consent checkbox for image files.");
    }
    if (consent) fd.set("ai_processing_consent", "true");
    const btn = form.querySelector('button[type="submit"]');
    btn.disabled = true;
    btn.textContent = "Uploading & extracting…";
    try {
      await api(`/classrooms/${encodeURIComponent(cid)}/resources/upload`, {
        method: "POST",
        body: fd,
      });
      form.reset();
      byId("t-mat-file-name").textContent = "Up to 20 MB · Text extracted automatically";
      showMessage(byId("t-materials-message"), "Study material uploaded and text extracted.", "success");
      await loadClassroomMaterialsTable(cid);
    } catch (err) {
      showMessage(byId("t-materials-message"), err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Upload & extract text";
    }
  });
  byId("t-text-material-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const cid = byId("t-mat-classroom")?.value;
    if (!cid) return showMessage(byId("t-materials-message"), "Create and select a classroom first.");
    const form = e.currentTarget;
    const fd = new FormData(form);
    try {
      await api(`/classrooms/${encodeURIComponent(cid)}/resources`, {
        method: "POST",
        body: {
          title: fd.get("title")?.toString().trim(),
          content: fd.get("content")?.toString().trim(),
        },
      });
      form.reset();
      showMessage(byId("t-materials-message"), "Text study notes saved.", "success");
      await loadClassroomMaterialsTable(cid);
    } catch (err) {
      showMessage(byId("t-materials-message"), err.message);
    }
  });
  byId("t-preview-close")?.addEventListener("click", () => {
    byId("t-material-preview").hidden = true;
  });

  // Quiz generator & editor
  byId("t-qg-classroom")?.addEventListener("change", (e) => {
    loadQuizMaterialPicker(e.currentTarget.value).catch((err) => showMessage(byId("t-quiz-message"), err.message));
  });
  byId("t-qg-count")?.addEventListener("input", () => {
    const count = Number(byId("t-qg-count").value || 1);
    const passInput = byId("t-qg-passing");
    passInput.max = count;
    if (Number(passInput.value) > count) passInput.value = count;
    updatePassingHint();
  });
  byId("t-qg-passing")?.addEventListener("input", updatePassingHint);

  byId("t-generate-quiz-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.currentTarget;
    const cid = byId("t-qg-classroom").value;
    const resourceIds = [...form.querySelectorAll('input[name="resource_ids"]:checked')].map((el) => el.value);
    if (!cid) return showMessage(byId("t-quiz-message"), "Select a classroom first.");
    if (!resourceIds.length) return showMessage(byId("t-quiz-message"), "Select at least one classroom study material.");
    const btn = byId("t-qg-submit");
    btn.disabled = true;
    btn.textContent = "Generating quiz…";
    showMessage(byId("t-quiz-message"), "");
    try {
      const quiz = await api("/teacher/quizzes/generate", {
        method: "POST",
        body: {
          classroom_id: cid,
          resource_ids: resourceIds,
          topic: byId("t-qg-topic").value.trim(),
          title: byId("t-qg-title").value.trim() || null,
          quiz_type: byId("t-qg-type").value,
          num_questions: Number(byId("t-qg-count").value),
          difficulty: byId("t-qg-difficulty").value,
          question_format: byId("t-qg-format").value,
          passing_mark: Number(byId("t-qg-passing").value),
        },
      });
      showMessage(byId("t-quiz-message"), "Quiz draft generated from selected study materials. Review and publish when ready.", "success");
      await loadTeacherQuizList();
      await openQuizEditor(quiz.id);
    } catch (err) {
      showMessage(byId("t-quiz-message"), err.message);
    } finally {
      btn.disabled = !state.ai?.configured;
      btn.textContent = "Generate quiz draft with AI";
    }
  });

  byId("t-ql-filter-classroom")?.addEventListener("change", () => loadTeacherQuizList());
  byId("t-ql-filter-status")?.addEventListener("change", () => loadTeacherQuizList());

  byId("t-qe-settings-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!teacherState.selectedQuiz) return;
    const fd = new FormData(e.currentTarget);
    try {
      await api(`/teacher/quizzes/${encodeURIComponent(teacherState.selectedQuiz.id)}`, {
        method: "PUT",
        body: {
          title: fd.get("title")?.toString().trim(),
          topic: fd.get("topic")?.toString().trim(),
          difficulty: fd.get("difficulty")?.toString(),
          passing_mark: Number(fd.get("passing_mark")),
        },
      });
      showMessage(byId("t-quiz-message"), "Quiz draft settings saved.", "success");
      await loadTeacherQuizList();
      await openQuizEditor(teacherState.selectedQuiz.id);
    } catch (err) {
      showMessage(byId("t-quiz-message"), err.message);
    }
  });

  byId("t-add-q-type")?.addEventListener("change", (e) => {
    byId("t-add-q-options-wrap").hidden = e.currentTarget.value !== "mcq";
  });
  byId("t-qe-add-question-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!teacherState.selectedQuiz) return;
    const form = e.currentTarget;
    const fd = new FormData(form);
    const qtype = fd.get("question_type")?.toString() || "mcq";
    const options = qtype === "mcq"
      ? ["opt_a", "opt_b", "opt_c", "opt_d"].map((k) => fd.get(k)?.toString().trim()).filter(Boolean)
      : [];
    try {
      await api(`/teacher/quizzes/${encodeURIComponent(teacherState.selectedQuiz.id)}/questions`, {
        method: "POST",
        body: {
          question_text: fd.get("question_text")?.toString().trim(),
          question_type: qtype,
          options,
          correct_answer: fd.get("correct_answer")?.toString().trim(),
          explanation: fd.get("explanation")?.toString().trim() || "",
          concept: fd.get("concept")?.toString().trim() || "",
        },
      });
      form.reset();
      byId("t-add-q-options-wrap").hidden = false;
      showMessage(byId("t-quiz-message"), "Question added to quiz.", "success");
      await loadTeacherQuizList();
      await openQuizEditor(teacherState.selectedQuiz.id);
    } catch (err) {
      showMessage(byId("t-quiz-message"), err.message);
    }
  });

  byId("t-qe-publish-btn")?.addEventListener("click", async () => {
    if (!teacherState.selectedQuiz) return;
    try {
      await api(`/teacher/quizzes/${encodeURIComponent(teacherState.selectedQuiz.id)}/publish`, { method: "POST" });
      showMessage(byId("t-quiz-message"), "Quiz published to classroom students.", "success");
      await loadTeacherQuizList();
      await openQuizEditor(teacherState.selectedQuiz.id);
    } catch (err) {
      showMessage(byId("t-quiz-message"), err.message);
    }
  });

  byId("t-qe-close-btn")?.addEventListener("click", async () => {
    if (!teacherState.selectedQuiz) return;
    try {
      await api(`/teacher/quizzes/${encodeURIComponent(teacherState.selectedQuiz.id)}/close`, { method: "POST" });
      showMessage(byId("t-quiz-message"), "Quiz closed.", "success");
      await loadTeacherQuizList();
      await openQuizEditor(teacherState.selectedQuiz.id);
    } catch (err) {
      showMessage(byId("t-quiz-message"), err.message);
    }
  });

  byId("t-qe-delete-btn")?.addEventListener("click", async () => {
    if (!teacherState.selectedQuiz) return;
    if (!window.confirm("Delete this quiz and its questions?")) return;
    try {
      await api(`/teacher/quizzes/${encodeURIComponent(teacherState.selectedQuiz.id)}`, { method: "DELETE" });
      teacherState.selectedQuiz = null;
      byId("t-quiz-editor").hidden = true;
      byId("t-quiz-placeholder").hidden = false;
      showMessage(byId("t-quiz-message"), "Quiz deleted.", "success");
      await loadTeacherQuizList();
    } catch (err) {
      showMessage(byId("t-quiz-message"), err.message);
    }
  });

  // Performance, Analytics & Alerts filters
  byId("t-perf-classroom")?.addEventListener("change", (e) => {
    loadTeacherPerformancePage(e.currentTarget.value).catch((err) => showMessage(byId("t-perf-message"), err.message));
  });
  byId("t-perf-search")?.addEventListener("input", () => renderTeacherPerformanceTable());
  byId("t-ana-classroom")?.addEventListener("change", () => {
    loadTeacherAnalyticsPage().catch((err) => showMessage(byId("t-analytics-message"), err.message));
  });
  byId("t-alerts-classroom")?.addEventListener("change", () => {
    loadTeacherAlertsPage().catch((err) => showMessage(byId("t-alerts-message"), err.message));
  });
  byId("t-alerts-status")?.addEventListener("change", () => {
    loadTeacherAlertsPage().catch((err) => showMessage(byId("t-alerts-message"), err.message));
  });
}

window.LearnMateTeacher = {
  syncChrome: syncTeacherChrome,
  onScreenChange: handleTeacherScreenChange,
  loadOverview: loadTeacherOverview,
};
