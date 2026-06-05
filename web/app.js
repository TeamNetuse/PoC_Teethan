// Teethan PoC demo.
// - UC1 + UC3: one /interpret call returns clinical + patient explanations.
// - UC2: separate /detect_patterns endpoint — deterministic Python detector
//        flags 5 Annex A / Q&A patterns (lateral asymmetry, antero-posterior
//        asymmetry, overload, inhibition, torsional behavior), LLM phrases
//        the contextual notes per pattern.

const UCS = [
  {
    id: "UC1",
    title: "Clinical Reasoning",
    desc: "Pattern-based bite interpretation for the clinician.",
    endpoint: "/interpret",
    runLabel: "Interpret",
    enabled: true,
  },
  {
    id: "UC2",
    title: "Pattern Intelligence",
    desc: "Hybrid detector flags Annex A patterns (lateral & AP asymmetry, overload, inhibition, torsion).",
    endpoint: "/detect_patterns",
    runLabel: "Detect patterns",
    enabled: true,
  },
  {
    id: "UC3",
    title: "Patient-Friendly Summary",
    desc: "Plain-language summary for the patient — same LLM call as UC1.",
    endpoint: "/interpret",
    runLabel: "Interpret",
    enabled: true,
  },
];

function getUC(id) {
  return UCS.find((u) => u.id === id) || UCS[0];
}

// Canonical cases from Elinext Q&A 080525. Side comments mark the primary
// pattern the model is expected to identify.
const CASE_PRESETS = [
  {
    id: "case1",
    label: "Case 1 · Normal pattern",
    payload: {
      patient_id: "SIM001", exam_id: "EX001",
      indexes: { masseter_activity: 88.2, temporal_activity: 84.9, muscle_ratio: 1.04, torsion_index: -2.1, symmetry_index: -5.8, barycenter_shift: 1.2 },
      quality: { noise_level: "low", signal_drop: false },
      metadata: { exam_date: "2025-02-10T09:30:00", device: "TEETHAN_4P" },
    },
  },
  {
    id: "case1a",
    label: "Case 1A · Normal pattern (edge values)",
    payload: {
      patient_id: "SIM006", exam_id: "EX006",
      indexes: { masseter_activity: 110.78, temporal_activity: 87.38, muscle_ratio: 1.02, torsion_index: -9.43, symmetry_index: -2.97, barycenter_shift: 8.92 },
      quality: { noise_level: "low", signal_drop: false },
      metadata: { exam_date: "2026-03-03T16:30:00", device: "TEETHAN_4P" },
    },
  },
  {
    id: "case2",
    label: "Case 2 · Lateral Asymmetry (masseter)",
    payload: {
      patient_id: "SIM002", exam_id: "EX002",
      indexes: { masseter_activity: 61.4, temporal_activity: 92.5, muscle_ratio: 1.51, torsion_index: -8.9, symmetry_index: -18.2, barycenter_shift: -9.4 },
      quality: { noise_level: "low", signal_drop: false },
      metadata: { exam_date: "2025-02-12T11:45:00", device: "TEETHAN_XT" },
    },
  },
  {
    id: "case2a",
    label: "Case 2A · Lateral Asymmetry (temporalis)",
    payload: {
      patient_id: "OT2806241843", exam_id: "EX001",
      indexes: { masseter_activity: 113.21, temporal_activity: 123.55, muscle_ratio: 0.48, torsion_index: 9.88, symmetry_index: 15.87, barycenter_shift: 9.13 },
      quality: { noise_level: "low", signal_drop: false },
      metadata: { exam_date: "2024-06-28T18:43:00", device: "TEETHAN_XT" },
    },
  },
  {
    id: "case2_1",
    label: "Case 2.1 · Antero-posterior (anterior)",
    payload: {
      patient_id: "SC1810240942", exam_id: "EX001",
      indexes: { masseter_activity: 115.37, temporal_activity: 110.54, muscle_ratio: 1.08, torsion_index: -7.34, symmetry_index: 7.71, barycenter_shift: -15.52 },
      quality: { noise_level: "low", signal_drop: false },
      metadata: { exam_date: "2025-05-30T09:42:00", device: "TEETHAN_XT" },
    },
  },
  {
    id: "case2_1a",
    label: "Case 2.1A · Antero-posterior (posterior)",
    payload: {
      patient_id: "GM1604241819", exam_id: "EX001",
      indexes: { masseter_activity: 112.49, temporal_activity: 114.49, muscle_ratio: 1.05, torsion_index: 8.78, symmetry_index: 3.62, barycenter_shift: 32.72 },
      quality: { noise_level: "low", signal_drop: false },
      metadata: { exam_date: "2025-05-30T09:42:00", device: "TEETHAN_XT" },
    },
  },
  {
    id: "case3",
    label: "Case 3 · Torsional Behavior",
    payload: {
      patient_id: "SIM003", exam_id: "EX003",
      indexes: { masseter_activity: 70.1, temporal_activity: 86.7, muscle_ratio: 0.85, torsion_index: 14.3, symmetry_index: -9.1, barycenter_shift: 3.7 },
      quality: { noise_level: "medium", signal_drop: false },
      metadata: { exam_date: "2025-02-13T10:15:00", device: "TEETHAN_XT" },
    },
  },
  {
    id: "case3a",
    label: "Case 3A · Torsional Behavior (clean)",
    payload: {
      patient_id: "GI2404240947", exam_id: "EX001",
      indexes: { masseter_activity: 114.02, temporal_activity: 120.49, muscle_ratio: 1.08, torsion_index: 11.29, symmetry_index: 10.25, barycenter_shift: -11.04 },
      quality: { noise_level: "low", signal_drop: false },
      metadata: { exam_date: "2024-04-24T09:47:00", device: "TEETHAN_XT" },
    },
  },
  {
    id: "case4",
    label: "Case 4 · Overload",
    payload: {
      patient_id: "SIM004", exam_id: "EX004",
      indexes: { masseter_activity: 130.4, temporal_activity: 68.2, muscle_ratio: 1.91, torsion_index: -17.3, symmetry_index: -2.5, barycenter_shift: 8.4 },
      quality: { noise_level: "low", signal_drop: false },
      metadata: { exam_date: "2025-02-14T16:20:00", device: "TEETHAN_4P" },
    },
  },
  {
    id: "case4a",
    label: "Case 4A · Overload (borderline)",
    payload: {
      patient_id: "AP0602251200", exam_id: "EX001",
      indexes: { masseter_activity: 87.48, temporal_activity: 84.48, muscle_ratio: 1.16, torsion_index: 8.98, symmetry_index: -6.62, barycenter_shift: 10.44 },
      quality: { noise_level: "low", signal_drop: false },
      metadata: { exam_date: "2025-06-02T12:00:00", device: "TEETHAN_4P" },
    },
  },
  {
    id: "case4b",
    label: "Case 4B · Inhibition",
    payload: {
      patient_id: "AP2205250950", exam_id: "EX001",
      indexes: { masseter_activity: 89.75, temporal_activity: 88.16, muscle_ratio: 0.79, torsion_index: 7.04, symmetry_index: -3.16, barycenter_shift: 10.72 },
      quality: { noise_level: "low", signal_drop: false },
      metadata: { exam_date: "2025-06-02T12:00:00", device: "TEETHAN_4P" },
    },
  },
  {
    id: "case5",
    label: "Case 5 · Noise / Artefact",
    payload: {
      patient_id: "SIM005", exam_id: "EX005",
      indexes: { masseter_activity: 215.0, temporal_activity: 12.2, muscle_ratio: 17.63, torsion_index: 45.6, symmetry_index: 58.3, barycenter_shift: 22.0 },
      quality: { noise_level: "high", signal_drop: true },
      metadata: { exam_date: "2025-02-15T14:00:00", device: "TEETHAN_XT" },
    },
  },
];

const state = {
  activeUC: "UC1",
  lastRunUC: null,
  payload: null,
  presetId: CASE_PRESETS[0].id,
  guardrails: true,
};

const ENUMS = {
  noise_level: ["low", "medium", "high"],
  device: ["TEETHAN_XT", "TEETHAN_4P"],
};

function clone(obj) { return JSON.parse(JSON.stringify(obj)); }

function setAt(obj, path, value) {
  let cur = obj;
  for (let i = 0; i < path.length - 1; i++) cur = cur[path[i]];
  cur[path[path.length - 1]] = value;
}

const $ = (sel) => document.querySelector(sel);

function lockSvg() {
  return `<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>`;
}

function renderUcs() {
  const grid = $("#uc-grid");
  grid.innerHTML = "";
  for (const u of UCS) {
    const el = document.createElement(u.enabled ? "button" : "div");
    el.className = "case" + (u.enabled ? "" : " locked") + (state.activeUC === u.id ? " active" : "");
    const lockedTitle = u.lockedHint || "Planned for a next milestone.";
    el.title = u.enabled ? "" : lockedTitle;
    const milestoneLabel = u.milestone || "Next milestone";
    el.innerHTML = `
      <div class="case-num">${u.id}</div>
      <div class="case-title">${u.title}</div>
      <div class="case-desc">${u.desc}</div>
      ${u.enabled ? "" : `<div class="lock-badge" title="${lockedTitle}">${lockSvg()}</div><div class="soon">${milestoneLabel}</div>`}
    `;
    if (u.enabled) {
      el.addEventListener("click", () => {
        if (state.activeUC === u.id) return;
        state.activeUC = u.id;
        renderUcs();
        applyActiveUC();
      });
    }
    grid.appendChild(el);
  }
}

function emptyMessageFor(uc) {
  return uc === "UC2"
    ? `Press <b>Detect patterns</b> to check this exam against 5 multi-index pattern rules.`
    : `Run the interpretation to see <b>clinical (UC1)</b> and <b>patient (UC3)</b> summaries.`;
}

function applyActiveUC() {
  const u = getUC(state.activeUC);
  const btn = $("#run-btn");
  btn.querySelector("span").textContent = u.runLabel;
  // UC1 and UC3 share /interpret, so a UC1↔UC3 toggle doesn't invalidate the
  // current output. Switching to/from UC2 hits a different endpoint and
  // returns a different shape — clear the output in that case.
  const wasUC2 = state.lastRunUC === "UC2";
  const goingUC2 = state.activeUC === "UC2";
  if (wasUC2 !== goingUC2) clearOutput();
  $("#output-title").textContent = goingUC2 ? "Pattern detection" : "Interpretation";
  $("#output-empty-msg").innerHTML = emptyMessageFor(state.activeUC);
}

function getPreset(id) {
  return CASE_PRESETS.find((p) => p.id === id) || CASE_PRESETS[0];
}

function renderPresetSelect() {
  const sel = $("#preset-select");
  sel.innerHTML = "";
  for (const p of CASE_PRESETS) {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = p.label;
    if (p.id === state.presetId) opt.selected = true;
    sel.appendChild(opt);
  }
  sel.addEventListener("change", () => {
    state.presetId = sel.value;
    renderInput();
    clearOutput();
  });
}

function renderInput() {
  const preset = getPreset(state.presetId);
  $("#case-label").textContent = preset.label;
  state.payload = clone(preset.payload);
  const pre = $("#input-json");
  pre.innerHTML = "";
  pre.appendChild(buildObject(state.payload, [], 0));
  validateAll();
}

function spanEl(text, cls) {
  const s = document.createElement("span");
  if (cls) s.className = cls;
  s.textContent = text;
  return s;
}

function buildObject(obj, path, indent) {
  const wrap = document.createElement("span");
  wrap.appendChild(spanEl("{", "p"));
  wrap.appendChild(document.createTextNode("\n"));
  const entries = Object.entries(obj);
  entries.forEach(([k, v], i) => {
    wrap.appendChild(document.createTextNode("  ".repeat(indent + 1)));
    wrap.appendChild(spanEl(`"${k}"`, "k"));
    wrap.appendChild(spanEl(": ", "p"));
    if (v && typeof v === "object" && !Array.isArray(v)) {
      wrap.appendChild(buildObject(v, [...path, k], indent + 1));
    } else {
      wrap.appendChild(buildValue(v, [...path, k]));
    }
    if (i < entries.length - 1) wrap.appendChild(spanEl(",", "p"));
    wrap.appendChild(document.createTextNode("\n"));
  });
  wrap.appendChild(document.createTextNode("  ".repeat(indent)));
  wrap.appendChild(spanEl("}", "p"));
  return wrap;
}

function buildValue(v, path) {
  const key = path[path.length - 1];
  if (ENUMS[key]) return enumControl(v, path, ENUMS[key]);
  if (typeof v === "boolean") return boolControl(v, path);
  if (typeof v === "number") return numControl(v, path);
  return strControl(v, path);
}

function autoSize(inp) { inp.size = Math.max(1, inp.value.length); }

function numControl(v, path) {
  const inp = document.createElement("input");
  inp.type = "text";
  inp.inputMode = "decimal";
  inp.className = "j-input j-num";
  inp.value = String(v);
  autoSize(inp);
  inp.addEventListener("input", () => {
    autoSize(inp);
    const raw = inp.value.trim();
    const n = Number(raw);
    if (raw === "" || Number.isNaN(n)) {
      inp.classList.add("invalid");
    } else {
      inp.classList.remove("invalid");
      setAt(state.payload, path, n);
    }
    validateAll();
  });
  return inp;
}

function strControl(v, path) {
  const wrap = document.createElement("span");
  wrap.appendChild(spanEl('"', "s"));
  const inp = document.createElement("input");
  inp.type = "text";
  inp.className = "j-input j-str";
  inp.value = String(v);
  autoSize(inp);
  inp.addEventListener("input", () => {
    autoSize(inp);
    setAt(state.payload, path, inp.value);
    validateAll();
  });
  wrap.appendChild(inp);
  wrap.appendChild(spanEl('"', "s"));
  return wrap;
}

function boolControl(v, path) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "j-input j-bool";
  btn.textContent = String(v);
  btn.addEventListener("click", () => {
    const next = btn.textContent !== "true";
    btn.textContent = String(next);
    setAt(state.payload, path, next);
    validateAll();
  });
  return btn;
}

function enumControl(v, path, options) {
  const wrap = document.createElement("span");
  wrap.appendChild(spanEl('"', "s"));
  const sel = document.createElement("select");
  sel.className = "j-input j-enum";
  for (const o of options) {
    const opt = document.createElement("option");
    opt.value = o;
    opt.textContent = o;
    if (o === v) opt.selected = true;
    sel.appendChild(opt);
  }
  sel.addEventListener("change", () => {
    setAt(state.payload, path, sel.value);
    validateAll();
  });
  wrap.appendChild(sel);
  wrap.appendChild(spanEl('"', "s"));
  return wrap;
}

function validateAll() {
  const status = $("#json-status");
  const runBtn = $("#run-btn");
  const invalid = $("#input-json").querySelector(".j-input.invalid");
  if (invalid) {
    status.textContent = "invalid";
    status.title = "Some values are invalid";
    status.className = "tag tag-err";
    runBtn.disabled = true;
    return false;
  }
  status.textContent = "valid";
  status.title = "JSON validity";
  status.className = "tag tag-ok";
  runBtn.disabled = false;
  return true;
}

function clearOutput() {
  $("#output-body").innerHTML = `
    <div class="empty">
      <div class="empty-icon">
        <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v4l3 2"/></svg>
      </div>
      <div id="output-empty-msg">${emptyMessageFor(state.activeUC)}</div>
    </div>`;
  setOutputTag("idle", "tag-muted");
  $("#run-meta").textContent = "";
  const track = $("#stage-track");
  if (track) { track.style.display = "none"; track.innerHTML = ""; }
}

function setOutputTag(text, cls) {
  const el = $("#output-status");
  el.textContent = text;
  el.className = "tag " + (cls || "tag-muted");
}

function setLoading(loading) {
  const btn = $("#run-btn");
  const u = getUC(state.activeUC);
  const busyLabel = state.activeUC === "UC2" ? "Detecting…" : "Interpreting…";
  btn.disabled = loading;
  btn.classList.toggle("loading", loading);
  btn.querySelector("span").textContent = loading ? busyLabel : u.runLabel;
}

function renderError(msg) {
  $("#output-body").innerHTML = `<div class="error-box">${msg}</div>`;
  setOutputTag("error", "tag-err");
}

function field(label, swatchClass, text, opts = {}) {
  if (!text) return "";
  const tag = opts.tag
    ? `<span class="uc-tag ${opts.tagClass || ""}">${opts.tag}</span>`
    : "";
  const desc = opts.desc ? `<div class="field-desc">${opts.desc}</div>` : "";
  return `
    <div class="field">
      <div class="field-label"><span class="swatch ${swatchClass}"></span>${label}${tag}</div>
      ${desc}
      <div class="field-text">${text}</div>
    </div>`;
}

function patternTitle(name) {
  return {
    lateral_asymmetry: "Lateral Asymmetry",
    antero_posterior_asymmetry: "Antero-posterior Asymmetry",
    overload: "Overload",
    inhibition: "Inhibition",
    torsional_behavior: "Torsional Behavior",
  }[name] || name;
}

// Display order for the "all in range" checklist when no patterns fire.
// Mirrors src/patterns/registry.py::DETECTORS so the UI matches the backend.
const MONITORED_PATTERNS = [
  "lateral_asymmetry",
  "antero_posterior_asymmetry",
  "overload",
  "inhibition",
  "torsional_behavior",
];

function renderUC2Output(data) {
  const body = $("#output-body");
  const parts = [];

  if (data.signal_quality_note) {
    parts.push(
      `<div class="uc2-quality-block"><b>Signal quality blocks detection.</b> ${escapeHtml(data.signal_quality_note)}</div>`
    );
    body.innerHTML = parts.join("");
    setOutputTag("blocked", "tag-warn");
    return;
  }

  if (!data.detected_patterns || data.detected_patterns.length === 0) {
    const items = MONITORED_PATTERNS.map((n) => `
      <div class="checklist-row">
        <span class="checklist-name">${escapeHtml(patternTitle(n))}</span>
        <span class="pattern-pill in-range">in range</span>
      </div>
    `).join("");
    parts.push(`
      <div class="uc2-no-patterns">
        <div class="uc2-no-patterns-head">
          <span class="check-icon">${checkSvg()}</span>
          <div>
            <div class="uc2-no-patterns-title">No patterns flagged</div>
            <div class="uc2-no-patterns-sub">All ${MONITORED_PATTERNS.length} monitored patterns are within customer-confirmed ranges.</div>
          </div>
        </div>
        <div class="uc2-checklist">${items}</div>
      </div>
    `);
    body.innerHTML = parts.join("");
    setOutputTag("no patterns", "tag-ok");
    return;
  }

  if (data.summary) {
    parts.push(
      `<div class="uc2-summary"><b>Summary.</b> ${escapeHtml(data.summary)}</div>`
    );
  }

  parts.push(`<div class="pattern-list">`);
  for (const p of data.detected_patterns) {
    const sidePill = p.side
      ? `<span class="pattern-pill side">${escapeHtml(p.side)}</span>`
      : "";
    const sevClass = p.severity === "marked" ? "severity-marked" : "severity-borderline";
    parts.push(`
      <div class="pattern-card">
        <div class="pattern-card-head">
          <div class="pattern-name">${escapeHtml(p.label || patternTitle(p.name))}</div>
          <span class="pattern-pill ${sevClass}">${escapeHtml(p.severity)}</span>
          ${sidePill}
          <span class="pattern-pill" title="Indexes that triggered the rule">${escapeHtml((p.involved_indexes || []).join(", "))}</span>
        </div>
        <div class="pattern-rationale" title="Deterministic detector output">${escapeHtml(p.rationale)}</div>
        <div class="pattern-note">${escapeHtml(p.clinical_note)}</div>
        <div class="pattern-checks">
          <div class="pattern-checks-label">May verify</div>
          <div>${escapeHtml(p.attention_points)}</div>
        </div>
      </div>
    `);
  }
  parts.push(`</div>`);

  if (typeof data.confidence_score === "number") {
    parts.push(`
      <div class="field" style="margin-top:14px;">
        <div class="field-label">Confidence<span class="uc-tag uc-soft">optional</span></div>
        <div class="confidence">
          <div class="bar"><span style="width:${Math.round(data.confidence_score * 100)}%"></span></div>
          <div class="confidence-val">${data.confidence_score.toFixed(2)}</div>
        </div>
      </div>
    `);
  }

  body.innerHTML = parts.join("");
  setOutputTag("ready", "tag-ok");
}

function checkSvg() {
  return `<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l4 4 10-10"/></svg>`;
}

function renderOutput(out) {
  const conf = typeof out.confidence_score === "number"
    ? `<div class="field">
        <div class="field-label">Confidence<span class="uc-tag uc-soft">optional</span></div>
        <div class="field-desc">Model self-rated confidence (0–1). Lower when data is degraded or values are extreme.</div>
        <div class="confidence">
          <div class="bar"><span style="width:${Math.round(out.confidence_score * 100)}%"></span></div>
          <div class="confidence-val">${out.confidence_score.toFixed(2)}</div>
        </div>
      </div>`
    : "";

  $("#output-body").innerHTML =
    `<div class="output-note">All five fields below are returned by a single <code>POST /interpret</code> call. UC1 and UC3 share the same LLM call — one for the clinician, one for the patient.</div>` +
    field("Clinical explanation", "", out.clinical_explanation, {
      tag: "UC1 · for clinician",
      tagClass: "uc-1",
      desc: "Pattern-based reading of the six indexes, 2–4 sentences. Professional language, non-diagnostic.",
    }) +
    field("Patient explanation", "p", out.patient_explanation, {
      tag: "UC3 · for patient",
      tagClass: "uc-3",
      desc: "Plain English, 1–2 sentences, no medical jargon. Reassuring tone. Generated in the same LLM call as UC1.",
    }) +
    field("Suggested checks", "s", out.suggested_checks, {
      desc: "Optional follow-ups a clinician may consider. Non-prescriptive (\"may verify…\", not \"should treat…\").",
    }) +
    field("Data quality feedback", "q", out.data_quality_feedback, {
      desc: "Signal-quality note. If poor, the exam should be repeated rather than interpreted.",
    }) +
    conf;
  setOutputTag("ready", "tag-ok");
}

// --- Live stage tracking ---------------------------------------------------
// The /stream endpoints emit Server-Sent Events so we can show which stage is
// running (primary → guardrails scan → LLM judge → regenerate) and how long
// each took.

const STAGE_META = {
  primary: { label: "Primary response", group: "primary" },
  detect: { label: "Pattern detector", group: "primary" },
  validate: { label: "Guardrails · pattern scan", group: "guard" },
  judge: { label: "Guardrails · Agent judge", group: "guard" },
  regenerate: { label: "Guardrails · regenerating", group: "guard" },
};

function fmtSecs(ms) {
  return (ms / 1000).toFixed(1) + "s";
}

function spinnerSvg() {
  return `<svg class="spin" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 3a9 9 0 1 0 9 9" opacity="0.9"/></svg>`;
}
function checkMiniSvg() {
  return `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l4 4 10-10"/></svg>`;
}

function stageDetail(s) {
  if (s.stage === "validate" || s.stage === "judge") {
    if (s.status === "done") {
      const n = s.violations || 0;
      return `<span class="stage-meta ${n ? "warn" : "ok"}">${n} violation${n === 1 ? "" : "s"}</span>`;
    }
  }
  if (s.stage === "regenerate" && s.status === "done") {
    const bits = [];
    if (s.regenerated) bits.push("regenerated");
    if (s.fallback_used) bits.push("safe fallback");
    if (bits.length) return `<span class="stage-meta warn">${bits.join(" · ")}</span>`;
  }
  if (s.stage === "detect" && s.status === "done" && !s.blocked) {
    return `<span class="stage-meta">${s.detected || 0} hit${s.detected === 1 ? "" : "s"}</span>`;
  }
  return "";
}

function renderStages(stages) {
  const el = $("#stage-track");
  if (!stages.length) { el.style.display = "none"; el.innerHTML = ""; return; }
  el.style.display = "";
  const totalDone = stages.filter((s) => s.status === "done").reduce((a, s) => a + (s.ms || 0), 0);
  const rows = stages.map((s) => {
    const meta = STAGE_META[s.stage] || { label: s.stage, group: "primary" };
    const running = s.status === "running";
    const icon = running ? spinnerSvg() : checkMiniSvg();
    const ms = running ? "" : `<span class="stage-ms">${fmtSecs(s.ms)}</span>`;
    return `<div class="stage-item ${running ? "running" : "done"} g-${meta.group}">
      <span class="stage-ic">${icon}</span>
      <span class="stage-name">${meta.label}</span>
      ${stageDetail(s)}
      ${ms}
    </div>`;
  }).join("");
  const allDone = stages.every((s) => s.status === "done");
  const totalRow = allDone
    ? `<div class="stage-total"><span>Total compute</span><span class="stage-ms">${fmtSecs(totalDone)}</span></div>`
    : "";
  el.innerHTML = rows + totalRow;
}

function parseSseBlock(raw) {
  let event = "message";
  const dataLines = [];
  for (const line of raw.split("\n")) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
  }
  let data = null;
  if (dataLines.length) {
    try { data = JSON.parse(dataLines.join("\n")); } catch { data = null; }
  }
  return { event, data };
}

async function runInterpret() {
  if (!validateAll()) {
    renderError("Some input values are invalid — fix them before running.");
    return;
  }
  const uc = getUC(state.activeUC);
  const payloadText = JSON.stringify(state.payload);
  setLoading(true);
  setOutputTag("running…", "tag-muted");
  const busyLabel = state.activeUC === "UC2" ? "Running the detector…" : "Asking the model…";
  $("#output-body").innerHTML = `<div class="empty"><div class="empty-icon">
    <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v3M12 18v3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M3 12h3M18 12h3M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/></svg>
  </div><div>${busyLabel}</div></div>`;

  const stages = [];
  renderStages(stages);
  const streamUrl = uc.endpoint + "/stream" + (state.guardrails ? "" : "?guardrails=false");

  const t0 = performance.now();
  try {
    const res = await fetch(streamUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: payloadText,
    });
    if (!res.ok || !res.body) {
      const txt = await res.text().catch(() => "");
      renderError(`Request failed (${res.status}). ${escapeHtml(txt).slice(0, 400)}`);
      $("#run-meta").innerHTML = `<span>Wall clock <b>${fmtSecs(performance.now() - t0)}</b></span>`;
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    let result = null;
    let streamErr = null;

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let sep;
      while ((sep = buf.indexOf("\n\n")) >= 0) {
        const raw = buf.slice(0, sep);
        buf = buf.slice(sep + 2);
        if (!raw.trim()) continue;
        const { event, data } = parseSseBlock(raw);
        if (event === "stage" && data) {
          if (data.status === "start") {
            stages.push({ ...data, status: "running" });
          } else if (data.status === "done") {
            const item = [...stages].reverse().find((s) => s.stage === data.stage && s.status === "running");
            if (item) Object.assign(item, data, { status: "done" });
            else stages.push({ ...data });
          }
          renderStages(stages);
          setOutputTag("running…", "tag-muted");
        } else if (event === "result" && data) {
          result = data;
        } else if (event === "error" && data) {
          streamErr = data;
        }
      }
    }

    const elapsed = Math.round(performance.now() - t0);
    if (streamErr) {
      renderError(`Request failed (${streamErr.status || 502}). ${escapeHtml(streamErr.detail || "Upstream error")}`);
      $("#run-meta").innerHTML = `<span>Wall clock <b>${fmtSecs(elapsed)}</b></span>`;
      return;
    }
    if (!result) {
      renderError("Stream ended without a result.");
      return;
    }
    if (state.activeUC === "UC2") {
      renderUC2Output(result);
    } else {
      renderOutput(result);
    }
    state.lastRunUC = state.activeUC;
    $("#run-meta").innerHTML = `<span>Wall clock <b>${fmtSecs(elapsed)}</b></span><span><code>${uc.endpoint}</code></span>`;
  } catch (e) {
    renderError(`Network error: ${escapeHtml(String(e))}`);
  } finally {
    setLoading(false);
  }
}

function escapeHtml(s) {
  return s.replace(/[&<>"']/g, (m) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[m]));
}

async function probeApi() {
  try {
    const r = await fetch("/openapi.json", { method: "GET" });
    const status = $("#api-status");
    if (r.ok) {
      status.textContent = "API online";
    } else {
      status.textContent = "API unreachable";
      status.previousElementSibling.classList.replace("dot-ok", "dot-err");
    }
  } catch {
    const status = $("#api-status");
    status.textContent = "API unreachable";
    status.previousElementSibling.classList.replace("dot-ok", "dot-err");
  }
}

renderUcs();
renderPresetSelect();
renderInput();
clearOutput();
applyActiveUC();
$("#run-btn").addEventListener("click", runInterpret);
$("#reset-btn").addEventListener("click", () => { renderInput(); clearOutput(); });
$("#guardrails-toggle").addEventListener("change", (e) => {
  state.guardrails = e.target.checked;
});
probeApi();
