const $ = (s, r = document) => r.querySelector(s);
const jobsEl = $("#jobs");
const emptyEl = $("#empty");
const fileInput = $("#file-input");
const dropzone = $("#dropzone");
const modelPill = $("#model-status");

const STATUS_LABEL = {
  queued: "En file",
  loading_model: "Chargement modèle",
  transcribing: "Transcription",
  done: "Terminé",
  error: "Erreur",
};

function fmtDuration(s) {
  if (!s) return "—";
  s = Math.round(s);
  const m = Math.floor(s / 60), sec = s % 60;
  return m ? `${m} min ${sec.toString().padStart(2, "0")} s` : `${sec} s`;
}
function fmtElapsed(job) {
  if (!job.started_at) return "";
  const end = job.finished_at || Date.now() / 1000;
  return `${Math.max(0, Math.round(end - job.started_at))}s`;
}

// ---- uploads ----
async function uploadFiles(fileList) {
  const files = [...fileList];
  if (!files.length) return;
  const fd = new FormData();
  files.forEach((f) => fd.append("files", f));
  try {
    const res = await fetch("/api/upload", { method: "POST", body: fd });
    const data = await res.json();
    (data.errors || []).forEach((e) =>
      console.warn("Rejeté:", e.filename, e.error));
    if (data.errors?.length) {
      alert("Certains fichiers ont été ignorés :\n" +
        data.errors.map((e) => `• ${e.filename} (${e.error})`).join("\n"));
    }
    refresh();
  } catch (err) {
    alert("Échec de l'envoi : " + err);
  }
}

fileInput.addEventListener("change", () => { uploadFiles(fileInput.files); fileInput.value = ""; });
$("#browse-btn").addEventListener("click", () => fileInput.click());
dropzone.addEventListener("click", (e) => { if (e.target.id !== "browse-btn") fileInput.click(); });
dropzone.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") fileInput.click(); });
["dragenter", "dragover"].forEach((ev) =>
  dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.add("drag"); }));
["dragleave", "drop"].forEach((ev) =>
  dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.remove("drag"); }));
dropzone.addEventListener("drop", (e) => uploadFiles(e.dataTransfer.files));

// ---- rendering ----
function jobCard(job) {
  const el = document.createElement("div");
  el.className = "job";
  el.dataset.id = job.id;
  el.dataset.status = job.status;

  const active = job.status === "transcribing" || job.status === "loading_model";
  const indet = job.status === "loading_model";
  const pct = Math.max(0, Math.min(100, job.progress || 0));

  let queueNote = "";
  if (job.status === "queued")
    queueNote = job.queue_position ? `position ${job.queue_position}` : "en attente";

  const subLeft = job.status === "loading_model" ? "Chargement du modèle (une fois)…"
    : job.status === "transcribing" ? `${pct.toFixed(0)} %`
    : job.status === "done" ? `Durée audio : ${fmtDuration(job.duration)}`
    : job.status === "queued" ? queueNote : "";
  const subRight = active && job.started_at ? `⏱ ${fmtElapsed(job)}`
    : job.status === "done" ? "✓" : "";

  el.innerHTML = `
    <div class="row1">
      <span class="fname" title="${escapeHtml(job.filename)}">${escapeHtml(job.filename)}</span>
      <span class="badge ${job.status}">${STATUS_LABEL[job.status] || job.status}</span>
    </div>
    <div class="actions"></div>
    <div class="bar-wrap">
      <div class="bar ${indet ? "indet" : ""} ${job.status === "transcribing" ? "working" : ""}"><span style="width:${pct}%"></span></div>
      <div class="bar-sub"><span>${subLeft}</span><span>${subRight}</span></div>
    </div>
    ${job.status === "error" ? `<div class="err-text">⚠ ${escapeHtml(job.error)}</div>` : ""}
  `;

  const actions = $(".actions", el);
  if (job.status === "done") {
    const view = btn("Voir", "ghost");
    view.addEventListener("click", () => openModal(job));
    const dl = document.createElement("a");
    dl.className = "btn"; dl.textContent = ".txt";
    dl.href = `/api/jobs/${job.id}/download?fmt=txt`; dl.download = "";
    actions.append(view, dl);
  }
  if (job.status !== "transcribing" && job.status !== "loading_model") {
    const del = document.createElement("button");
    del.className = "icon-btn"; del.title = "Retirer"; del.textContent = "✕";
    del.addEventListener("click", () => removeJob(job.id));
    actions.append(del);
  }
  return el;
}

function btn(text, kind = "") {
  const b = document.createElement("button");
  b.className = "btn " + kind; b.textContent = text; return b;
}
function escapeHtml(s) {
  return (s || "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

async function removeJob(id) {
  await fetch(`/api/jobs/${id}`, { method: "DELETE" });
  refresh();
}

// Patch only the moving parts of a card so the bar keeps its CSS transition
// (smooth fill) and the glass filter isn't re-baked every poll.
function updateCard(el, job) {
  const pct = Math.max(0, Math.min(100, job.progress || 0));
  const span = el.querySelector(".bar > span");
  if (span) span.style.width = pct + "%";
  const subs = el.querySelectorAll(".bar-sub span");
  if (subs[0] && job.status === "transcribing") subs[0].textContent = `${pct.toFixed(0)} %`;
  if (subs[1] && job.started_at) subs[1].textContent = `⏱ ${fmtElapsed(job)}`;
}

function render(jobs) {
  emptyEl.style.display = jobs.length ? "none" : "block";
  // Update in place where possible to avoid flicker.
  const seen = new Set();
  jobs.forEach((job) => {
    seen.add(job.id);
    const existing = jobsEl.querySelector(`.job[data-id="${job.id}"]`);
    // Same status → just patch the live numbers, keep the node (bar animates,
    // timer ticks). Status change → rebuild (badge / actions / structure differ).
    if (existing && existing.dataset.status === job.status) {
      updateCard(existing, job);
      return;
    }
    const card = jobCard(job);
    if (existing) existing.replaceWith(card);
    else jobsEl.appendChild(card);
  });
  [...jobsEl.children].forEach((c) => { if (!seen.has(c.dataset.id)) c.remove(); });

  const active = jobs.filter((j) => j.status === "transcribing" || j.status === "loading_model").length;
  const queued = jobs.filter((j) => j.status === "queued").length;
  const done = jobs.filter((j) => j.status === "done").length;
  $("#queue-summary").textContent = jobs.length
    ? `${done} terminé(s) · ${active} en cours · ${queued} en file`
    : "Aucun fichier";
}

function setModelPill(loaded) {
  modelPill.classList.toggle("ready", loaded);
  modelPill.classList.toggle("loading", !loaded);
  $(".label", modelPill).textContent = loaded ? "Modèle prêt" : "Modèle au repos";
}

// ---- modal ----
async function openModal(job) {
  $("#modal-title").textContent = job.filename;
  $("#modal-body").textContent = "Chargement…";
  $("#modal-dl-txt").href = `/api/jobs/${job.id}/download?fmt=txt`;
  $("#modal-dl-srt").href = `/api/jobs/${job.id}/download?fmt=srt`;
  $("#modal").classList.remove("hidden");
  try {
    const res = await fetch(`/api/jobs/${job.id}/transcript`);
    $("#modal-body").textContent = res.ok ? await res.text() : "Transcription indisponible.";
  } catch { $("#modal-body").textContent = "Erreur de chargement."; }
}
$("#modal-close").addEventListener("click", () => $("#modal").classList.add("hidden"));
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") $("#modal").classList.add("hidden"); });

// ---- polling ----
let timer = null;
async function refresh() {
  try {
    const res = await fetch("/api/jobs");
    const data = await res.json();
    render(data.jobs);
    setModelPill(data.model_loaded);
    const busy = data.jobs.some((j) => j.status === "transcribing" || j.status === "loading_model" || j.status === "queued");
    schedule(busy ? 800 : 2500);
  } catch {
    schedule(3000);
  }
}
function schedule(ms) { clearTimeout(timer); timer = setTimeout(refresh, ms); }

refresh();
