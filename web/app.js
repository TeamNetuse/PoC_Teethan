// Teethan PoC demo — UC1, Case 1 active. Cases 2..5 locked.

const CASES = [
  {
    id: 1,
    title: "Normal Pattern",
    desc: "Balanced recruitment, stable function.",
    enabled: true,
    payload: {
      patient_id: "SIM001",
      exam_id: "EX001",
      indexes: {
        masseter_activity: 78.2,
        temporal_activity: 74.9,
        muscle_ratio: 1.04,
        torsion_index: 2.1,
        symmetry_index: 5.8,
        barycenter_shift: 1.2,
      },
      quality: { noise_level: "low", signal_drop: false },
      metadata: { exam_date: "2025-02-10T09:30:00", device: "TEETHAN_4P" },
    },
  },
  { id: 2, title: "Lateral Asymmetry", desc: "Uneven side-to-side load.", enabled: false },
  { id: 3, title: "Torsional Behaviour", desc: "Rotational activation pattern.", enabled: false },
  { id: 4, title: "Overload Pattern", desc: "Elevated masseter activity.", enabled: false },
  { id: 5, title: "Noise / Artefact", desc: "Signal interference detected.", enabled: false },
];

const state = {
  currentCase: CASES[0],
  payload: null,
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

function renderCases() {
  const grid = $("#case-grid");
  grid.innerHTML = "";
  for (const c of CASES) {
    const el = document.createElement(c.enabled ? "button" : "div");
    el.className = "case" + (c.enabled ? "" : " locked") + (state.currentCase.id === c.id ? " active" : "");
    el.innerHTML = `
      <div class="case-num">Case ${c.id}</div>
      <div class="case-title">${c.title}</div>
      <div class="case-desc">${c.desc}</div>
      ${c.enabled ? "" : `<div class="lock-badge" title="Coming soon">${lockSvg()}</div><div class="soon">Coming soon</div>`}
    `;
    if (c.enabled) {
      el.addEventListener("click", () => {
        state.currentCase = c;
        renderCases();
        renderInput();
        clearOutput();
      });
    }
    grid.appendChild(el);
  }
}

function renderInput() {
  const c = state.currentCase;
  $("#case-label").textContent = `Case ${c.id} · ${c.title}`;
  state.payload = clone(c.payload);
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
      <div>Run the interpretation to see clinical and patient-facing summaries.</div>
    </div>`;
  setOutputTag("idle", "tag-muted");
  $("#run-meta").textContent = "";
}

function setOutputTag(text, cls) {
  const el = $("#output-status");
  el.textContent = text;
  el.className = "tag " + (cls || "tag-muted");
}

function setLoading(loading) {
  const btn = $("#run-btn");
  btn.disabled = loading;
  btn.classList.toggle("loading", loading);
  btn.querySelector("span").textContent = loading ? "Interpreting…" : "Interpret";
}

function renderError(msg) {
  $("#output-body").innerHTML = `<div class="error-box">${msg}</div>`;
  setOutputTag("error", "tag-err");
}

function field(label, swatchClass, text) {
  if (!text) return "";
  return `
    <div class="field">
      <div class="field-label"><span class="swatch ${swatchClass}"></span>${label}</div>
      <div class="field-text">${text}</div>
    </div>`;
}

function renderOutput(out) {
  const conf = typeof out.confidence_score === "number"
    ? `<div class="field">
        <div class="field-label">Confidence</div>
        <div class="confidence">
          <div class="bar"><span style="width:${Math.round(out.confidence_score * 100)}%"></span></div>
          <div class="confidence-val">${out.confidence_score.toFixed(2)}</div>
        </div>
      </div>`
    : "";

  $("#output-body").innerHTML =
    field("Clinical explanation", "", out.clinical_explanation) +
    field("Patient explanation", "p", out.patient_explanation) +
    field("Suggested checks", "s", out.suggested_checks) +
    field("Data quality feedback", "q", out.data_quality_feedback) +
    conf;
  setOutputTag("ready", "tag-ok");
}

async function runInterpret() {
  const c = state.currentCase;
  if (!c.enabled) return;
  if (!validateAll()) {
    renderError("Some input values are invalid — fix them before running.");
    return;
  }
  const payloadText = JSON.stringify(state.payload);
  setLoading(true);
  setOutputTag("running…", "tag-muted");
  $("#output-body").innerHTML = `<div class="empty"><div class="empty-icon">
    <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v3M12 18v3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M3 12h3M18 12h3M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/></svg>
  </div><div>Asking the model…</div></div>`;

  const t0 = performance.now();
  try {
    const res = await fetch("/interpret", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: payloadText,
    });
    const elapsed = Math.round(performance.now() - t0);
    if (!res.ok) {
      const txt = await res.text();
      renderError(`Request failed (${res.status}). ${escapeHtml(txt).slice(0, 400)}`);
      $("#run-meta").innerHTML = `<span><b>${elapsed}</b> ms</span>`;
      return;
    }
    const data = await res.json();
    renderOutput(data);
    $("#run-meta").innerHTML = `<span>Latency <b>${elapsed}</b> ms</span><span>Case <b>${c.id}</b></span>`;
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

renderCases();
renderInput();
clearOutput();
$("#run-btn").addEventListener("click", runInterpret);
$("#reset-btn").addEventListener("click", () => { renderInput(); clearOutput(); });
probeApi();
