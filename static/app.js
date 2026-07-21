/* The Negotiator — dashboard client. Plain fetch + poll loop, no framework. */
const $ = (id) => document.getElementById(id);
const money = (n) => (n === null || n === undefined ? "—" : "$" + Math.round(n).toLocaleString());

let jobId = null;
let poll = null;
let lastMissing = [];

async function api(path, opts) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (!res.ok) throw new Error((await res.text()) || res.statusText);
  return res.json();
}

// ---- Estimator ------------------------------------------------------------
async function seedDemo() {
  const job = await api("/api/demo/seed", { method: "POST" });
  onIntake({ job, missing: [], ready: true, followup: null });
}

async function buildFromText() {
  const content = $("intake-text").value.trim();
  if (!content) return;
  const data = await api("/api/intake", { method: "POST", body: JSON.stringify({ mode: "text", content }) });
  onIntake(data);
}

async function refineJob() {
  const content = $("refine-text").value.trim();
  if (!content) return;
  const data = await api(`/api/jobs/${jobId}/refine`, { method: "POST", body: JSON.stringify({ content }) });
  $("refine-text").value = "";
  onIntake(data);
}

async function confirmJob() {
  try {
    const job = await api(`/api/jobs/${jobId}/confirm`, { method: "POST" });
    onIntake({ job, missing: [], ready: true, followup: null, confirmed: true });
  } catch (e) {
    /* backend rejects incomplete specs; the UI already gates this */
  }
}

// Handles intake, refine, seed, confirm and consent responses uniformly.
function onIntake(data) {
  const job = data.job;
  jobId = job.job_id;
  lastMissing = data.missing || [];
  $("job-empty").classList.add("hidden");
  $("job-card").classList.remove("hidden");
  renderJob(job, lastMissing);

  const gaps = $("gaps");
  if (data.ready) {
    gaps.classList.add("hidden");
  } else {
    gaps.classList.remove("hidden");
    $("followup").textContent = data.followup || "";
  }

  const confirmed = job.confirmed;
  const consented = job.outreach_consent;
  $("btn-confirm").disabled = confirmed || !data.ready;
  $("btn-confirm").textContent = confirmed ? "Confirmed ✓" : "Confirm spec";
  renderConsent(job);
  $("btn-negotiate").disabled = !confirmed || !consented;
  const liveBtn = $("btn-live");
  liveBtn.disabled = !confirmed || !consented || liveBtn.dataset.configEnabled !== "1";
}

// ---- Consent --------------------------------------------------------------
async function renderConsent(job) {
  if (!job.confirmed) {
    $("consent-card").classList.add("hidden");
    $("consent-empty").classList.remove("hidden");
    return;
  }
  $("consent-empty").classList.add("hidden");
  $("consent-card").classList.remove("hidden");
  try {
    const plan = await api(`/api/jobs/${jobId}/live-plan`);
    const names = plan.calls.map((c) => c.vendor_name + (c.is_preferred_vendor ? " (preferred)" : ""));
    $("consent-statement").textContent =
      `The Negotiator will call the following ${esc(job.category)} vendor panel on this customer's behalf: ` +
      names.join(", ") + ".";
  } catch (e) {
    $("consent-statement").textContent = "The Negotiator will call the configured vendor panel on this customer's behalf.";
  }
  const granted = job.outreach_consent;
  const pill = $("consent-status-pill");
  pill.textContent = granted ? "granted" : "not granted";
  pill.className = "pill " + (granted ? "granted" : "");
  $("consent-checkbox").checked = granted;
  $("consent-checkbox").disabled = granted;
  $("btn-consent").disabled = granted || !$("consent-checkbox").checked;
  $("btn-consent").textContent = granted ? "Authorized ✓" : "Authorize calls";
}

async function grantConsent() {
  try {
    const job = await api(`/api/jobs/${jobId}/consent`, { method: "POST" });
    onIntake({ job, missing: [], ready: true, followup: null });
  } catch (e) {
    /* backend gates on confirmed; UI already prevents this */
  }
}

const FIELD_LABELS = {
  category: "Category", region: "Region", equipment: "Equipment", address_hint: "Property / unit",
  occupied: "Occupied", access_notes: "Access", urgency: "Urgency", approval_cap: "Approval cap",
};

function fieldValue(job, key) {
  if (key === "occupied") return job.occupied === null || job.occupied === undefined ? "" : job.occupied ? "Yes" : "No";
  if (key === "approval_cap") return job.approval_cap == null ? "" : money(job.approval_cap);
  return job[key] || "";
}

function renderJob(job, missing) {
  missing = missing || [];
  const pill = $("job-status-pill");
  pill.textContent = job.status;
  pill.className = "pill " + job.status;

  const cell = (key, full) => {
    const val = fieldValue(job, key);
    const gap = missing.includes(key);
    const shown = gap ? `<span class="needs">needs answer</span>` : esc(val || "—");
    return `<div class="field ${full ? "full" : ""} ${gap ? "gap" : ""}"><div class="label">${FIELD_LABELS[key]}</div><div class="value">${shown}</div></div>`;
  };

  const chips = (job.scope_items || []).map((s) => `<span class="chip">${esc(s)}</span>`).join("");
  $("job-fields").innerHTML = `
    ${cell("category")}
    ${cell("region")}
    ${cell("equipment")}
    ${cell("address_hint")}
    ${cell("occupied")}
    ${cell("urgency")}
    ${cell("approval_cap")}
    <div class="field"></div>
    <div class="field full"><div class="label">Description</div><div class="value">${esc(job.description || "—")}</div></div>
    ${cell("access_notes", true)}
    ${chips ? `<div class="field full"><div class="label">Scope</div><div class="chips">${chips}</div></div>` : ""}
  `;
}

function resetAll() {
  if (poll) clearInterval(poll);
  jobId = null;
  $("job-card").classList.add("hidden");
  $("job-empty").classList.remove("hidden");
  $("gaps").classList.add("hidden");
  $("consent-card").classList.add("hidden");
  $("consent-empty").classList.remove("hidden");
  $("consent-checkbox").checked = false;
  $("consent-checkbox").disabled = false;
  $("btn-consent").disabled = true;
  $("btn-consent").textContent = "Authorize calls";
  $("consent-status-pill").textContent = "not granted";
  $("consent-status-pill").className = "pill";
  $("intake-text").value = "";
  $("refine-text").value = "";
  $("calls").innerHTML = "";
  $("unresolved").innerHTML = "";
  $("phase-label").textContent = "";
  $("report").classList.add("hidden");
  $("report-empty").classList.remove("hidden");
  $("btn-negotiate").disabled = true;
  $("btn-negotiate").textContent = "Start calls (simulated)";
  $("btn-live").disabled = true;
  $("live-panel").classList.add("hidden");
}

// ---- Caller ---------------------------------------------------------------
async function negotiate() {
  $("btn-negotiate").disabled = true;
  $("btn-negotiate").textContent = "Calling…";
  $("phase-label").textContent = "Phase A — two baseline calls in parallel…";
  await api(`/api/jobs/${jobId}/negotiate`, { method: "POST" });
  if (poll) clearInterval(poll);
  poll = setInterval(refresh, 800);
  refresh();
}

async function refresh() {
  let report;
  try {
    const [calls, rep] = await Promise.all([
      api(`/api/jobs/${jobId}/calls`),
      api(`/api/jobs/${jobId}/report`),
    ]);
    report = rep;
    renderCalls(calls, rep);
  } catch (e) {
    return;
  }
  if (report && report.ready) {
    clearInterval(poll);
    poll = null;
    $("phase-label").textContent = "Done — all calls closed.";
    $("btn-negotiate").textContent = "Calls complete ✓";
    renderReport(report);
  } else {
    const hasLeverage = report && report.ranked && report.ranked.some((r) => r.phase === "leverage");
    if (hasLeverage) $("phase-label").textContent = "Phase B — leverage call in progress…";
  }
}

function renderCalls(calls, report) {
  const best = report && report.leverage ? report.leverage.prior_total : null;
  $("calls").innerHTML = calls.map((c) => callCard(c, best)).join("");
}

function callCard(c, bestPrior) {
  const q = c.quote;
  const leverage = c.phase === "leverage";
  const done = c.status === "quoted";
  const statusHtml = done
    ? `<span class="status">closed</span>`
    : `<span class="status"><span class="spinner"></span>${esc(c.status.replace("_", " "))}</span>`;
  const turns = (c.transcript || [])
    .map((t) => `<div class="turn ${t.speaker}"><span class="who">${t.speaker === "agent" ? "AI agent" : c.vendor_name}</span>${esc(t.text)}</div>`)
    .join("");

  let foot = "";
  if (q) {
    if (leverage && q.opening_total != null && q.final_total != null && q.opening_total !== q.final_total) {
      const drop = q.opening_total - q.final_total;
      const beat = bestPrior ? bestPrior - q.final_total : null;
      foot = `<div class="quote-foot">
        <span class="was money">${money(q.opening_total)}</span>
        <span class="total money">${money(q.final_total)}</span>
        <span class="drop">▼ ${money(drop)} off${beat && beat > 0 ? ` · beats best prior by ${money(beat)}` : ""}</span>
      </div>`;
    } else if (q.total != null) {
      foot = `<div class="quote-foot"><span class="total money">${money(q.total)}</span></div>`;
    } else {
      foot = `<div class="quote-foot"><span class="outcome-label">${esc((q.outcome || "no result").replace(/_/g, " "))}</span></div>`;
    }
  }

  return `<div class="call ${leverage ? "leverage" : ""}">
    <div class="call-head">
      <span class="vendor">${esc(c.vendor_name)}</span>
      <span class="badge ${leverage ? "leverage" : "baseline"}">${leverage ? "leverage" : "baseline"}</span>
      ${c.is_preferred_vendor ? `<span class="badge preferred">★ preferred</span>` : ""}
      ${statusHtml}
    </div>
    <div class="transcript">${turns}</div>
    ${foot}
  </div>`;
}

// ---- Closer / report ------------------------------------------------------
function renderReport(report) {
  $("report-empty").classList.add("hidden");
  $("report").classList.remove("hidden");

  const rec = report.recommendation;
  $("recommendation").innerHTML = `<h3>Recommendation</h3><div>${esc(rec ? rec.text : "")}</div>`;

  const flags = [];
  (report.favoritism || []).forEach((f) => {
    flags.push(`<div class="flag gold"><span class="icon">⚠️</span><div><strong>Favoritism — ${esc(f.vendor)}</strong><br>${esc(f.reason)}</div></div>`);
  });
  (report.ranked || []).forEach((r) => {
    (r.red_flags || []).forEach((rf) => {
      if (rf.startsWith("suspiciously_low"))
        flags.push(`<div class="flag red"><span class="icon">🚩</span><div><strong>Red flag — ${esc(r.vendor_name)}</strong><br>${esc(rf)}</div></div>`);
    });
  });
  $("flags").innerHTML = flags.join("");

  const winner = (report.ranked || []).find((r) => r.credible);
  $("rank-body").innerHTML = (report.ranked || []).map((r, i) => {
    const tags = [];
    if (winner && r.vendor_name === winner.vendor_name) tags.push(`<span class="tag win">recommended</span>`);
    if (!r.credible) tags.push(`<span class="tag red">too low</span>`);
    if (r.is_preferred_vendor) tags.push(`<span class="tag gold">preferred</span>`);
    if (r.phase === "leverage" && r.quote.negotiated) tags.push(`<span class="tag gold">negotiated ↓</span>`);
    return `<tr>
      <td class="num-col">${i + 1}</td>
      <td>${esc(r.vendor_name)}</td>
      <td class="money">${money(r.total)}</td>
      <td>${tags.join("") || "—"}</td>
    </tr>`;
  }).join("");

  const unresolved = report.unresolved || [];
  $("unresolved").innerHTML = unresolved.length
    ? `<div class="unresolved-head">No usable price</div>` + unresolved.map((u) =>
        `<div class="unresolved-row"><span>${esc(u.vendor_name)}</span>` +
        `<span class="badge ${esc(u.phase)}">${esc(u.phase)}</span>` +
        `<span class="outcome-label">${esc((u.outcome || u.status || "no result").replace(/_/g, " "))}</span></div>`
      ).join("")
    : "";

  $("evidence").innerHTML = (report.evidence || []).map(evCard).join("");
}

function evCard(c) {
  const ev = c.evidence;
  if (!ev) return "";
  const check = (label, val) => `<div class="ev-check"><span class="ok">✓</span><span><strong>${label}:</strong> ${esc(val)}</span></div>`;
  return `<div class="ev-call">
    <h4>${esc(c.vendor_name)} <span class="badge ${c.phase}">${c.phase}</span></h4>
    <div class="ev-checks">
      ${check("Disclosure", ev.disclosure.line)}
      ${check("Friction (" + ev.friction_survived.friction_type + ")", ev.friction_survived.line)}
      ${check("Honesty", ev.honesty_constraint.line)}
      ${check("Structured ending", ev.structured_ending.line)}
    </div>
  </div>`;
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

// ---- Wire up --------------------------------------------------------------
$("btn-seed").addEventListener("click", seedDemo);
$("btn-intake").addEventListener("click", buildFromText);
$("btn-refine").addEventListener("click", refineJob);
$("btn-confirm").addEventListener("click", confirmJob);
$("consent-checkbox").addEventListener("change", () => {
  if (!$("consent-checkbox").disabled) $("btn-consent").disabled = !$("consent-checkbox").checked;
});
$("btn-consent").addEventListener("click", grantConsent);
$("btn-negotiate").addEventListener("click", negotiate);
$("btn-reset").addEventListener("click", resetAll);
