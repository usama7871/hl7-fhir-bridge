/* HL7 -> FHIR console. No frameworks, no CDN, no inline handlers. */
"use strict";

const HIGHLIGHT_MAX_CHARS = 200_000;
const MAX_BATCH_FILES = 50;
const MAX_UPLOAD_BYTES = 900 * 1024;
const HISTORY_KEY = "hl7-console-history";
const HISTORY_LIMIT = 8;
const SEGMENT_CLASS = {
  MSH: "seg-msh",
  PID: "seg-pid",
  OBR: "seg-obr",
  OBX: "seg-obx",
};

const ERROR_HINTS = {
  EMPTY_MESSAGE: "Paste an ORU^R01 message that starts with an MSH segment.",
  MISSING_MSH: "The first segment must be MSH. Check you pasted the whole message.",
  BAD_MSH: "MSH is incomplete. Expected MSH|<encoding>|<sending app>|…",
  BAD_ENCODING: "MSH-2 must contain exactly four distinct encoding characters, e.g. ^~\\&.",
  UNKNOWN_SEGMENT: "Only MSH, PID, OBR and OBX segments are supported in this subset.",
  MISSING_SEGMENT: "An ORU^R01 message needs MSH, PID, OBR and at least one OBX.",
  UNSUPPORTED_MESSAGE: "Only the ORU^R01 message type is supported.",
  UNSUPPORTED_VERSION: "Set MSH-12 to 2.5.1 — other HL7 versions are rejected.",
  NO_OBSERVATIONS: "Add at least one OBX segment with a result value.",
  MISSING_UNIT: "Numeric observations (NM) need a UCUM unit in OBX-6.",
  INVALID_NUMBER: "OBX-5 must be numeric when OBX-2 is NM.",
  INVALID_INTERPRETATION: "OBX-8 must be one of N, H, L, HH or LL.",
  UNSUPPORTED_CODING_SYSTEM: "OBX-3 and OBR-4 must use the LN (LOINC) coding system.",
  MISSING_CODE: "A LOINC code is required in OBX-3 and OBR-4.",
  INVALID_DATE: "Dates must be HL7 YYYYMMDD and a real calendar date.",
  INVALID_DATETIME: "Timestamps must be HL7 YYYYMMDDHHMM[SS].",
  INVALID_RANGE: "The reference range low value is greater than the high value.",
  INVALID_STATUS: "OBX-11 status must be F, P or C.",
  MISSING_STATUS: "OBX-11 status is required.",
  INVALID_SEX: "PID-8 must be M, F, O or U.",
  MALFORMED_SEGMENT: "A segment is missing required fields. Compare it with the samples.",
  UNSUPPORTED_OBX2: "Only NM (numeric) and ST (string) observation values are supported.",
  EMPTY_VALUE: "OBX-5 is empty for a numeric observation.",
  BAD_ESCAPE: "An escape sequence in the message is not terminated or not supported.",
  BAD_REPETITION: "Repetitions are not supported in this field.",
  INTERNAL_ERROR: "The converter hit an unexpected state. The message was rejected.",
  NETWORK: "Could not reach the local server. Is it still running?",
  INVALID_JSON: "The request body was not valid JSON.",
  INVALID_REQUEST: "The request shape was invalid.",
  PAYLOAD_TOO_LARGE: "The message is larger than the 1 MiB limit.",
};

class ApiError extends Error {
  constructor(status, payload, message) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.payload = payload;
  }
}

const state = {
  samples: [],
  bundle: null,
  raw: "",
  busy: false,
  batch: [],
  batchMeta: null,
  loadedName: "",
};

const els = {};

function byId(id) {
  return document.getElementById(id);
}

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined && text !== null) element.textContent = String(text);
  return element;
}

async function api(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new ApiError(0, null, "network");
  }
  let payload = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  if (!response.ok || !payload || payload.ok === false) {
    throw new ApiError(
      response.status,
      payload,
      (payload && payload.error && payload.error.message) || `HTTP ${response.status}`,
    );
  }
  return payload;
}

/* ---------------- editor ---------------- */

function renderGutter(text) {
  const count = text.length ? text.split("\n").length : 1;
  const numbers = [];
  for (let i = 1; i <= count; i += 1) numbers.push(i);
  els.gutter.textContent = numbers.join("\n");
}

function renderHighlight(text) {
  if (!text) {
    els.highlight.textContent = "";
    return;
  }
  if (text.length > HIGHLIGHT_MAX_CHARS) {
    els.highlight.textContent = text;
    return;
  }

  const fragment = document.createDocumentFragment();
  const lines = text.split("\n");

  lines.forEach((line, index) => {
    let cursor = 0;
    const tag = line.slice(0, 3);
    if (/^[A-Z][A-Z0-9]{2}$/.test(tag)) {
      const segment = node("span", `tok-seg ${SEGMENT_CLASS[tag] || "seg-other"}`, tag);
      fragment.appendChild(segment);
      cursor = 3;
    }

    let buffer = "";
    const flush = () => {
      if (buffer) {
        fragment.appendChild(document.createTextNode(buffer));
        buffer = "";
      }
    };

    for (let position = cursor; position < line.length; position += 1) {
      const character = line[position];
      if (character === "|" || character === "^" || character === "~" || character === "&" || character === "\\") {
        flush();
        fragment.appendChild(node("span", "tok-sep", character));
      } else {
        buffer += character;
      }
    }
    flush();

    if (index < lines.length - 1) fragment.appendChild(document.createTextNode("\n"));
  });

  els.highlight.replaceChildren(fragment);
}

function syncScroll() {
  els.highlight.scrollTop = els.message.scrollTop;
  els.highlight.scrollLeft = els.message.scrollLeft;
  els.gutter.scrollTop = els.message.scrollTop;
}

let scrollFrame = 0;
function scheduleScrollSync() {
  if (scrollFrame) return;
  scrollFrame = window.requestAnimationFrame(() => {
    scrollFrame = 0;
    syncScroll();
  });
}

function updateEditorStats() {
  const text = els.message.value;
  const segments = text.split("\n").filter((line) => line.trim() !== "").length;
  els.editorStats.textContent = `${segments} segment${segments === 1 ? "" : "s"}`;
  els.charCount.textContent = `${text.length.toLocaleString()} chars`;
}

function updateEditor() {
  const text = els.message.value;
  renderHighlight(text);
  renderGutter(text);
  updateEditorStats();
  syncScroll();
}

function setMessage(text) {
  els.message.value = text;
  els.message.scrollTop = 0;
  els.message.scrollLeft = 0;
  updateEditor();
}

/* ---------------- result rendering ---------------- */

function setState(name, error) {
  els.emptyState.hidden = name !== "empty";
  els.errorState.hidden = name !== "error";
  els.successState.hidden = name !== "success";

  if (name === "error" && error) {
    els.errorCode.textContent = error.code;
    els.errorMessage.textContent = error.message;
    els.errorHint.textContent = error.hint || "Check the message against the supported ORU^R01 subset.";
    els.resultMeta.textContent = "rejected";
  }
  if (name === "empty") {
    els.resultMeta.textContent = "waiting for a message";
  }
}

function renderSuccess(payload) {
  const summary = payload.summary;
  const meta = payload.meta;

  els.resultMeta.textContent = `${summary.total} resources · ${meta.durationMs} ms`;
  renderStats(summary, meta);
  renderCards(summary);
  renderObservations(summary.observations);
  renderTree(payload.bundle);
  els.raw.textContent = state.raw;

  setTab("overview");
  setState("success");
}

function renderStats(summary, meta) {
  const items = [
    [summary.total, "resources"],
    [summary.observations.length, "observations"],
    [meta.durationMs, "ms"],
    [meta.messageChars.toLocaleString(), "chars"],
  ];
  const fragment = document.createDocumentFragment();
  items.forEach(([value, label], index) => {
    const stat = node("div", index === 0 ? "stat stat-accent" : "stat");
    stat.appendChild(node("b", null, value));
    stat.appendChild(node("span", null, label));
    fragment.appendChild(stat);
  });
  els.stats.replaceChildren(fragment);
}

function renderCards(summary) {
  const cards = document.createDocumentFragment();
  const patient = summary.patient;
  const report = summary.report;

  const patientCard = node("div", "card");
  patientCard.appendChild(node("span", "card-label", "Patient"));
  patientCard.appendChild(node("span", "card-value", patient ? patient.display : "—"));
  const patientMeta = node("div", "card-meta");
  if (patient) {
    if (patient.gender) patientMeta.appendChild(node("span", null, patient.gender));
    if (patient.birthDate) patientMeta.appendChild(node("span", "mono", patient.birthDate));
    if (patient.mrn) patientMeta.appendChild(node("span", "mono", `MRN ${patient.mrn}`));
  }
  patientCard.appendChild(patientMeta);
  cards.appendChild(patientCard);

  const reportCard = node("div", "card");
  reportCard.appendChild(node("span", "card-label", "Diagnostic report"));
  reportCard.appendChild(node("span", "card-value", report ? report.code.display || report.code.code : "—"));
  if (report) {
    const reportMeta = node("div", "card-meta");
    const status = node("span", `badge badge-${report.status || "unknown"}`, report.status || "unknown");
    reportMeta.appendChild(status);
    if (report.code.code) reportMeta.appendChild(node("span", "mono", `LOINC ${report.code.code}`));
    if (report.effectiveDateTime) reportMeta.appendChild(node("span", "mono", report.effectiveDateTime));
    reportCard.appendChild(reportMeta);
  }
  cards.appendChild(reportCard);

  const bundleCard = node("div", "card");
  bundleCard.appendChild(node("span", "card-label", "Bundle"));
  bundleCard.appendChild(node("span", "card-value", summary.bundleType || "—"));
  const bundleMeta = node("div", "card-meta");
  Object.entries(summary.counts).forEach(([type, count]) => {
    bundleMeta.appendChild(node("span", null, `${type} × ${count}`));
  });
  bundleCard.appendChild(bundleMeta);
  cards.appendChild(bundleCard);

  els.cards.replaceChildren(cards);
}

function formatNumber(value) {
  if (typeof value === "number" && Number.isFinite(value)) {
    return value.toLocaleString(undefined, { maximumFractionDigits: 6 });
  }
  return String(value);
}

function renderObservations(observations) {
  const fragment = document.createDocumentFragment();
  if (!observations.length) {
    const row = document.createElement("tr");
    const cell = node("td", null, "No observations in this bundle.");
    cell.colSpan = 6;
    row.appendChild(cell);
    fragment.appendChild(row);
  }

  observations.forEach((observation) => {
    const row = document.createElement("tr");

    const idCell = node("td", "mono", observation.id || "—");
    idCell.dataset.label = "Line";
    row.appendChild(idCell);

    const codeCell = node("td", "mono", observation.code.code || "—");
    codeCell.dataset.label = "LOINC";
    row.appendChild(codeCell);

    const nameCell = document.createElement("td");
    nameCell.dataset.label = "Observation";
    nameCell.appendChild(node("span", "obs-name", observation.code.display || observation.code.code || "Unknown"));
    if (observation.status) nameCell.appendChild(node("span", "obs-sub", observation.status));
    row.appendChild(nameCell);

    const valueCell = node("td", "num");
    valueCell.dataset.label = "Value";
    if (observation.value !== null && observation.value !== undefined) {
      valueCell.appendChild(node("span", "mono", formatNumber(observation.value)));
      if (observation.unit) valueCell.appendChild(document.createTextNode(` ${observation.unit}`));
    } else {
      valueCell.textContent = "—";
    }
    row.appendChild(valueCell);

    const flag = observation.flag || "";
    const flagCell = node("td");
    flagCell.dataset.label = "Flag";
    const badge = node("span", flag ? `flag flag-${flag}` : "flag", flag || "—");
    if (flag) badge.title = flag;
    flagCell.appendChild(badge);
    row.appendChild(flagCell);

    const rangeCell = node("td", "mono");
    rangeCell.dataset.label = "Reference";
    const range = observation.range;
    if (range && range.low !== null && range.low !== undefined && range.high !== null && range.high !== undefined) {
      rangeCell.textContent = `${formatNumber(range.low)}–${formatNumber(range.high)}${range.unit ? ` ${range.unit}` : ""}`;
    } else if (range && range.text) {
      rangeCell.textContent = range.text;
    } else {
      rangeCell.textContent = "—";
    }
    row.appendChild(rangeCell);

    fragment.appendChild(row);
  });

  els.obsBody.replaceChildren(fragment);
}

function leafText(value) {
  if (value === null) return "null";
  if (typeof value === "string") return JSON.stringify(value);
  return String(value);
}

function leafClass(value) {
  if (value === null) return "v-null";
  if (typeof value === "number") return "v-number";
  if (typeof value === "boolean") return "v-bool";
  return "v-string";
}

function buildNode(value, key, depth) {
  const wrapper = node("div", "node");

  if (value && typeof value === "object") {
    const isArray = Array.isArray(value);
    const entries = isArray
      ? value.map((item, index) => [`[${index}]`, item])
      : Object.entries(value);

    const details = document.createElement("details");
    details.open = depth < 2;

    const summary = document.createElement("summary");
    summary.appendChild(node("span", "node-key", key === null ? "" : key));
    summary.appendChild(
      node("span", "node-brace", isArray ? `[ ${entries.length} ]` : `{ ${entries.length} }`),
    );
    details.appendChild(summary);

    const children = node("div", "node-children");
    entries.forEach(([childKey, childValue]) => {
      children.appendChild(buildNode(childValue, childKey, depth + 1));
    });
    details.appendChild(children);
    wrapper.appendChild(details);
    return wrapper;
  }

  const leaf = node("div", "node-leaf");
  leaf.appendChild(node("span", "node-key", key === null ? "" : key));
  leaf.appendChild(node("span", "node-eq", ":"));
  leaf.appendChild(node("span", leafClass(value), leafText(value)));
  wrapper.appendChild(leaf);
  return wrapper;
}

function renderTree(bundle) {
  els.tree.replaceChildren(buildNode(bundle, bundle.resourceType || "Bundle", 0));
}

/* ---------------- actions ---------------- */

function setBusy(busy) {
  state.busy = busy;
  els.convertBtn.disabled = busy;
  els.convertBtn.classList.toggle("is-busy", busy);
  els.convertBtn.querySelector(".btn-label").textContent = busy ? "Converting" : "Convert";
}

async function convert() {
  if (state.busy) return;

  clearBatch();
  setBusy(true);
  try {
    const payload = await api("/api/convert", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: els.message.value }),
    });
    state.bundle = payload.bundle;
    state.raw = JSON.stringify(payload.bundle, null, 2);
    els.copyBtn.disabled = false;
    els.downloadBtn.disabled = false;
    renderSuccess(payload);
    rememberConversion(payload, state.loadedName);
  } catch (error) {
    const { code, message } = describeError(error);
    showErrorDetails(code, message);
  } finally {
    setBusy(false);
  }
}

function showErrorDetails(code, message) {
  state.bundle = null;
  state.raw = "";
  els.copyBtn.disabled = true;
  els.downloadBtn.disabled = true;
  setState("error", {
    code,
    message,
    hint: ERROR_HINTS[code] || ERROR_HINTS.INTERNAL_ERROR,
  });
}

function setTab(name) {
  document.querySelectorAll(".tab").forEach((tab) => {
    const active = tab.dataset.tab === name;
    tab.classList.toggle("is-active", active);
    tab.setAttribute("aria-selected", active ? "true" : "false");
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.hidden = panel.id !== `tab-${name}`;
  });
}

function toast(message) {
  els.toast.textContent = message;
  els.toast.classList.add("is-visible");
  window.clearTimeout(toast.timer);
  toast.timer = window.setTimeout(() => els.toast.classList.remove("is-visible"), 2400);
}

function fallbackCopy(text) {
  const helper = document.createElement("textarea");
  helper.value = text;
  helper.setAttribute("readonly", "");
  helper.style.position = "fixed";
  helper.style.opacity = "0";
  document.body.appendChild(helper);
  helper.select();
  const copied = document.execCommand("copy");
  helper.remove();
  if (!copied) throw new Error("copy failed");
}

async function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return;
  }
  fallbackCopy(text);
}

async function copyBundle() {
  if (!state.raw) return;
  try {
    await copyText(state.raw);
    toast("Bundle JSON copied");
  } catch {
    toast("Copy failed — open the Raw tab and copy manually");
  }
}

function downloadBundle() {
  if (!state.raw) return;
  const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-");
  const blob = new Blob([state.raw], { type: "application/fhir+json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `fhir-bundle-${stamp}.json`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  toast("Downloaded transaction bundle");
}

function formatMessage() {
  const normalized = els.message.value
    .replace(/\r\n?/g, "\n")
    .split("\n")
    .map((line) => line.replace(/[ \t]+$/, ""))
    .join("\n");
  els.message.value = normalized;
  updateEditor();
  toast("Line endings normalized");
}

function clearMessage() {
  els.message.value = "";
  state.bundle = null;
  state.raw = "";
  state.loadedName = "";
  clearBatch();
  els.copyBtn.disabled = true;
  els.downloadBtn.disabled = true;
  els.resultMeta.textContent = "waiting for a message";
  updateEditor();
  setState("empty");
  els.message.focus();
}

/* ---------------- files, batch, history, dialogs ---------------- */

function describeError(error) {
  const details = error instanceof ApiError && error.payload ? error.payload.error : null;
  const code =
    (details && details.code) ||
    (error instanceof ApiError && error.message === "network" ? "NETWORK" : "INTERNAL_ERROR");
  return { code, message: (details && details.message) || "The request failed." };
}

function loadMessageText(text, label) {
  setMessage(text);
  state.loadedName = label || "";
  clearBatch();
}

async function readFiles(files) {
  const list = Array.from(files || []);
  if (!list.length || state.busy) return;

  const totalBytes = list.reduce((sum, file) => sum + file.size, 0);
  if (totalBytes > MAX_UPLOAD_BYTES) {
    toast("Files exceed the 1 MiB request limit");
    return;
  }

  if (list.length === 1) {
    const file = list[0];
    try {
      const text = await file.text();
      loadMessageText(text, file.name);
      toast(`Loaded ${file.name}`);
      await convert();
    } catch {
      toast(`Could not read ${file.name}`);
    }
    return;
  }

  if (list.length > MAX_BATCH_FILES) {
    toast(`Using the first ${MAX_BATCH_FILES} files`);
  }
  await convertBatch(list.slice(0, MAX_BATCH_FILES));
}

async function convertBatch(files) {
  clearBatch();
  setBusy(true);
  try {
    const messages = await Promise.all(
      files.map(async (file) => ({ name: file.name, message: await file.text() })),
    );
    const payload = await api("/api/convert-batch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ messages }),
    });
    renderBatch(payload);
    const firstOk = payload.results.findIndex((item) => item.ok);
    selectBatchItem(firstOk === -1 ? 0 : firstOk);
  } catch (error) {
    const { code, message } = describeError(error);
    showErrorDetails(code, message);
  } finally {
    setBusy(false);
  }
}

function renderBatch(payload) {
  state.batch = payload.results;
  state.batchMeta = payload.meta;
  els.batch.hidden = false;
  els.batchMeta.textContent = `${payload.meta.succeeded}/${payload.meta.count} converted · ${payload.meta.failed} rejected · ${payload.meta.durationMs} ms`;
  els.batchDownload.disabled = !payload.results.some((item) => item.ok);

  const fragment = document.createDocumentFragment();
  payload.results.forEach((item, index) => {
    const row = node("button", item.ok ? "batch-item" : "batch-item is-error");
    row.type = "button";
    const detail = item.ok ? `${item.summary.total} resources` : item.error.code;
    row.appendChild(node("span", "batch-dot"));
    row.appendChild(node("span", "batch-name", item.name));
    row.appendChild(node("span", "batch-detail", detail));
    row.title = item.ok
      ? `${item.summary.patient ? item.summary.patient.display : "Converted"} — click to inspect`
      : item.error.message;
    row.addEventListener("click", () => selectBatchItem(index));
    fragment.appendChild(row);
  });
  els.batchList.replaceChildren(fragment);
}

function selectBatchItem(index) {
  const item = state.batch[index];
  if (!item) return;

  els.batchList.querySelectorAll(".batch-item").forEach((row, rowIndex) => {
    row.classList.toggle("is-active", rowIndex === index);
  });

  if (item.ok) {
    state.bundle = item.bundle;
    state.raw = JSON.stringify(item.bundle, null, 2);
    els.copyBtn.disabled = false;
    els.downloadBtn.disabled = false;
    renderSuccess({ bundle: item.bundle, summary: item.summary, meta: item.meta });
    els.resultMeta.textContent = `${item.name} · ${item.summary.total} resources · ${item.meta.durationMs} ms`;
  } else {
    showErrorDetails(item.error.code, item.error.message);
    els.resultMeta.textContent = `${item.name} · rejected`;
  }
}

function clearBatch() {
  state.batch = [];
  state.batchMeta = null;
  els.batch.hidden = true;
  els.batchList.replaceChildren();
}

function downloadBatch() {
  const bundles = state.batch.filter((item) => item.ok).map((item) => item.bundle);
  if (!bundles.length) return;
  const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-");
  const payload = bundles.length === 1 ? bundles[0] : bundles;
  const blob = new Blob([JSON.stringify(payload, null, 2)], {
    type: "application/fhir+json",
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `fhir-bundles-${stamp}.json`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  toast(`Downloaded ${bundles.length} bundle${bundles.length === 1 ? "" : "s"}`);
}

function readHistory() {
  try {
    const raw = window.sessionStorage.getItem(HISTORY_KEY);
    const list = raw ? JSON.parse(raw) : [];
    if (!Array.isArray(list)) return [];
    return list.filter((item) => item && typeof item.message === "string");
  } catch {
    return [];
  }
}

function writeHistory(list) {
  try {
    window.sessionStorage.setItem(HISTORY_KEY, JSON.stringify(list.slice(0, HISTORY_LIMIT)));
  } catch {
    /* storage can be unavailable in private mode */
  }
}

function rememberConversion(payload, label) {
  if (!payload.summary || !payload.summary.total) return;
  const message = els.message.value;
  if (!message) return;
  const entry = {
    ts: Date.now(),
    label: label || "Converted message",
    resources: payload.summary.total,
    message,
  };
  const rest = readHistory().filter((item) => item.message !== message);
  writeHistory([entry, ...rest]);
}

function renderHistory() {
  const list = readHistory();
  els.historyList.replaceChildren();
  els.historyClear.disabled = !list.length;

  if (!list.length) {
    els.historyList.appendChild(
      node("li", "history-empty", "No conversions yet. Convert a message first."),
    );
    return;
  }

  list.forEach((entry) => {
    const item = document.createElement("li");
    const button = node("button", "history-item");
    button.type = "button";
    button.appendChild(node("span", "history-label", entry.label));
    button.appendChild(
      node(
        "span",
        "history-meta",
        `${entry.resources} resources · ${new Date(entry.ts).toLocaleTimeString()}`,
      ),
    );
    button.addEventListener("click", () => {
      els.historyDialog.close();
      setMessage(entry.message);
      state.loadedName = entry.label;
      clearBatch();
      convert();
    });
    item.appendChild(button);
    els.historyList.appendChild(item);
  });
}

function openHistory() {
  renderHistory();
  if (!els.historyDialog.open) els.historyDialog.showModal();
}

function openApiDialog() {
  const origin = window.location.origin;
  const sample = state.samples.length
    ? state.samples[0].message
    : "MSH|^~\\&|LIS|HOSP|EMR|HOSP|20260101000000||ORU^R01|1|P|2.5.1";
  els.curlCommand.textContent = `curl -s ${origin}/api/convert \\\n  -H "Content-Type: application/json" \\\n  -d '${JSON.stringify({ message: sample })}'`;
  if (!els.apiDialog.open) els.apiDialog.showModal();
}

function wireFileIntake() {
  let dragDepth = 0;

  window.addEventListener("dragenter", (event) => {
    if (!event.dataTransfer || !Array.from(event.dataTransfer.types || []).includes("Files")) {
      return;
    }
    event.preventDefault();
    dragDepth += 1;
    els.dropOverlay.hidden = false;
  });

  window.addEventListener("dragover", (event) => {
    if (!event.dataTransfer) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
  });

  window.addEventListener("dragleave", (event) => {
    event.preventDefault();
    dragDepth = Math.max(0, dragDepth - 1);
    if (dragDepth === 0) els.dropOverlay.hidden = true;
  });

  window.addEventListener("drop", (event) => {
    event.preventDefault();
    dragDepth = 0;
    els.dropOverlay.hidden = true;
    if (event.dataTransfer && event.dataTransfer.files.length) {
      readFiles(Array.from(event.dataTransfer.files));
    }
  });

  document.addEventListener("paste", (event) => {
    const target = event.target;
    const editing =
      target === els.message || (target && ["INPUT", "TEXTAREA"].includes(target.tagName));
    if (editing || els.apiDialog.open || els.historyDialog.open) return;
    const text = event.clipboardData ? event.clipboardData.getData("text") : "";
    if (!text.trim()) return;
    event.preventDefault();
    loadMessageText(text, "");
    toast("Message pasted — converting");
    convert();
  });
}

/* ---------------- boot ---------------- */

async function loadHealth() {
  try {
    const payload = await api("/api/health");
    const label = `v${payload.version}`;
    els.serverVersion.textContent = label;
    els.appVersion.textContent = label;
  } catch {
    /* purely cosmetic */
  }
}

async function loadSamples() {
  try {
    const payload = await api("/api/samples");
    state.samples = payload.samples || [];
  } catch {
    state.samples = [];
  }

  state.samples.forEach((sample) => {
    const option = document.createElement("option");
    option.value = sample.id;
    option.textContent = sample.label;
    option.title = sample.description || "";
    els.sampleSelect.appendChild(option);
  });

  if (state.samples.length) {
    const first = state.samples[0];
    els.sampleSelect.value = first.id;
    setMessage(first.message);
    await convert();
  } else {
    setState("empty");
  }
}

function wire() {
  els.message.addEventListener("input", updateEditor);
  els.message.addEventListener("scroll", scheduleScrollSync, { passive: true });

  els.convertBtn.addEventListener("click", convert);
  els.formatBtn.addEventListener("click", formatMessage);
  els.clearBtn.addEventListener("click", clearMessage);
  els.openBtn.addEventListener("click", () => els.fileInput.click());
  els.historyBtn.addEventListener("click", openHistory);
  els.apiBtn.addEventListener("click", openApiDialog);

  els.fileInput.addEventListener("change", () => {
    const files = Array.from(els.fileInput.files || []);
    els.fileInput.value = "";
    readFiles(files);
  });

  els.batchDownload.addEventListener("click", downloadBatch);
  els.batchClose.addEventListener("click", clearBatch);
  els.historyClear.addEventListener("click", () => {
    writeHistory([]);
    renderHistory();
    toast("History cleared");
  });
  els.copyCurl.addEventListener("click", async () => {
    try {
      await copyText(els.curlCommand.textContent);
      toast("curl command copied");
    } catch {
      toast("Copy failed");
    }
  });

  document.querySelectorAll("dialog.sheet [data-close]").forEach((button) => {
    button.addEventListener("click", () => button.closest("dialog").close());
  });
  document.querySelectorAll("dialog.sheet").forEach((dialog) => {
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close();
    });
  });

  wireFileIntake();

  els.sampleSelect.addEventListener("change", () => {
    const sample = state.samples.find((item) => item.id === els.sampleSelect.value);
    if (!sample) return;
    loadMessageText(sample.message, "");
    convert();
  });

  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => setTab(tab.dataset.tab));
  });

  els.copyBtn.addEventListener("click", copyBundle);
  els.downloadBtn.addEventListener("click", downloadBundle);

  els.expandAll.addEventListener("click", () => {
    els.tree.querySelectorAll("details").forEach((details) => {
      details.open = true;
    });
  });
  els.collapseAll.addEventListener("click", () => {
    els.tree.querySelectorAll("details").forEach((details) => {
      details.open = false;
    });
  });

  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      convert();
    }
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "o") {
      event.preventDefault();
      els.fileInput.click();
    }
  });
}

function boot() {
  const ids = {
    message: "message",
    highlight: "highlight",
    gutter: "gutter",
    editorStats: "editor-stats",
    charCount: "char-count",
    sampleSelect: "sample-select",
    convertBtn: "convert-btn",
    formatBtn: "format-btn",
    clearBtn: "clear-btn",
    openBtn: "open-btn",
    historyBtn: "history-btn",
    fileInput: "file-input",
    emptyState: "empty-state",
    errorState: "error-state",
    errorCode: "error-code",
    errorMessage: "error-message",
    errorHint: "error-hint",
    successState: "success-state",
    resultMeta: "result-meta",
    stats: "stats",
    cards: "summary-cards",
    obsBody: "obs-body",
    tree: "tree",
    raw: "raw",
    copyBtn: "copy-btn",
    downloadBtn: "download-btn",
    expandAll: "expand-all",
    collapseAll: "collapse-all",
    batch: "batch",
    batchList: "batch-list",
    batchMeta: "batch-meta",
    batchDownload: "batch-download",
    batchClose: "batch-close",
    dropOverlay: "drop-overlay",
    apiBtn: "api-btn",
    apiDialog: "api-dialog",
    historyDialog: "history-dialog",
    historyList: "history-list",
    historyClear: "history-clear",
    curlCommand: "curl-command",
    copyCurl: "copy-curl",
    toast: "toast",
    serverVersion: "server-version",
    appVersion: "app-version",
  };

  Object.entries(ids).forEach(([key, id]) => {
    els[key] = byId(id);
  });

  wire();
  setState("empty");
  updateEditor();
  loadHealth();
  loadSamples();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", boot);
} else {
  boot();
}
