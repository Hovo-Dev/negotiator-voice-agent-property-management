/* Live browser voice calls via ElevenLabs WebRTC (no Twilio, ElevenLabs key only).
   Loads after app.js and reuses its globals: api, $, esc, renderCalls, renderReport, jobId.
   The SDK is imported lazily so the page still works if the CDN is unreachable. */

let _sdk = null;
let _activeConvo = null;

async function loadElevenLabs() {
  if (_sdk) return _sdk;
  // Served from our own origin (not a CSP-restricted artifact), so the CDN import is allowed.
  _sdk = await import("https://cdn.jsdelivr.net/npm/@elevenlabs/client/+esm");
  return _sdk;
}

async function liveRefresh() {
  try {
    const [calls, report] = await Promise.all([
      api(`/api/jobs/${jobId}/calls`),
      api(`/api/jobs/${jobId}/report`),
    ]);
    renderCalls(calls, report);
    if (report.ready) renderReport(report);
  } catch (e) {
    /* ignore transient errors between calls */
  }
}

function setLivePanel(html) {
  const panel = $("live-panel");
  panel.classList.remove("hidden");
  panel.innerHTML = html;
}

function appendLiveTurn(text, source) {
  const log = $("live-log");
  if (!log) return;
  const who = source === "ai" ? "AI agent" : "You (vendor)";
  const div = document.createElement("div");
  div.className = "turn " + (source === "ai" ? "agent" : "vendor");
  div.innerHTML = `<span class="who">${who}</span>${esc(text)}`;
  log.appendChild(div);
  log.scrollTop = log.scrollHeight;
}

function runOneLiveCall(Conversation, ctx, position) {
  return new Promise((resolve) => {
    setLivePanel(`
      <div class="live-head">Call ${position} — <strong>${esc(ctx.vendor_name)}</strong>
        <span class="badge ${ctx.phase}">${ctx.phase}</span></div>
      <div class="live-hint">Answer as the vendor when the agent starts talking. Allow microphone access.</div>
      <div class="transcript" id="live-log"></div>
      <div class="row"><button class="btn" id="btn-end-call">End call &amp; continue</button></div>
    `);

    const turns = [];

    // clientTools run in this browser and POST straight to our backend — no tunnel needed.
    const clientTools = {
      get_price_benchmark: async (params = {}) => {
        const r = await api("/tools/get_price_benchmark", {
          method: "POST",
          body: JSON.stringify({
            category: params.category ?? ctx.dynamic_variables.category,
            region: params.region ?? ctx.dynamic_variables.region,
          }),
        });
        return JSON.stringify(r);
      },
      log_quote: async (params = {}) => {
        // Accept either a line_items array or flat diagnostic/labor/parts fields.
        let line_items = Array.isArray(params.line_items) ? params.line_items : [];
        if (!line_items.length) {
          if (params.diagnostic != null) line_items.push({ label: "Diagnostic / trip fee", amount: Number(params.diagnostic) });
          if (params.labor != null) line_items.push({ label: "Labor", amount: Number(params.labor) });
          if (params.parts != null) line_items.push({ label: "Parts & materials", amount: Number(params.parts) });
        }
        const outcome = params.outcome ?? "itemized_quote";
        const summed = line_items.reduce((s, li) => s + Number(li.amount || 0), 0);
        let total = params.total ?? params.final_total ?? (line_items.length ? summed : null);
        // Non-priced outcomes (decline, callback, no answer) legitimately carry no total.
        total = total == null && outcome !== "itemized_quote" ? null : Number(total ?? summed);
        const body = {
          vendor_name: ctx.vendor_name,
          phase: ctx.phase,
          total,
          line_items,
          opening_total: params.opening_total != null ? Number(params.opening_total) : null,
          final_total: params.final_total != null ? Number(params.final_total) : total,
          negotiated: params.negotiated ?? (ctx.phase === "leverage"),
          outcome: params.outcome ?? "itemized_quote",
          job_id: ctx.dynamic_variables.job_id,
          call_id: ctx.call_id,
        };
        const r = await api("/tools/log_quote", { method: "POST", body: JSON.stringify(body) });
        await liveRefresh();                 // quote fills the dashboard the moment it's logged
        return JSON.stringify(r);
      },
    };

    let settled = false;
    const done = async () => {
      if (settled) return;
      settled = true;
      try { if (_activeConvo) await _activeConvo.endSession(); } catch (e) {}
      _activeConvo = null;
      try {
        await api(`/api/jobs/${jobId}/live-call/transcript`, {
          method: "POST",
          body: JSON.stringify({ call_id: ctx.call_id, turns }),
        });
      } catch (e) {}
      resolve();
    };

    Conversation.startSession({
      conversationToken: ctx.token,          // WebRTC token (key stays server-side)
      connectionType: "webrtc",
      dynamicVariables: ctx.dynamic_variables,
      clientTools,
      onMessage: (m) => {
        const text = m.message ?? m.text ?? "";
        if (text) turns.push({ speaker: m.source === "ai" ? "agent" : "vendor", text });
        appendLiveTurn(text, m.source);
      },
      onDisconnect: done,
      onError: (err) => { console.error("ElevenLabs session error", err); },
    }).then((convo) => {
      _activeConvo = convo;
      const endBtn = $("btn-end-call");
      if (endBtn) endBtn.addEventListener("click", done);
    }).catch((err) => {
      setLivePanel(`<div class="live-hint">Could not start the voice session: ${esc(String(err))}</div>`);
      done();
    });
  });
}

async function runLiveCalls() {
  $("btn-live").disabled = true;
  $("btn-negotiate").disabled = true;
  let Conversation;
  try {
    ({ Conversation } = await loadElevenLabs());
  } catch (e) {
    setLivePanel(`<div class="live-hint">Couldn't load the ElevenLabs SDK (network blocked?). ${esc(String(e))}</div>`);
    return;
  }

  const plan = (await api(`/api/jobs/${jobId}/live-plan`)).calls;
  for (let i = 0; i < plan.length; i++) {
    $("phase-label").textContent = `Live call ${i + 1} of ${plan.length} — ${plan[i].vendor_name} (${plan[i].phase})`;
    let ctx;
    try {
      ctx = await api(`/api/jobs/${jobId}/live-call/start`, { method: "POST", body: JSON.stringify({ index: i }) });
    } catch (e) {
      setLivePanel(`<div class="live-hint">Could not start call ${i + 1}: ${esc(String(e))}</div>`);
      break;
    }
    await runOneLiveCall(Conversation, ctx, `${i + 1} of ${plan.length}`);
    await liveRefresh();
  }

  await api(`/api/jobs/${jobId}/live-call/finish`, { method: "POST" });
  $("live-panel").classList.add("hidden");
  $("phase-label").textContent = "Done — all live calls closed.";
  await liveRefresh();
}

// Enable the live button only when the backend has ElevenLabs configured.
(async () => {
  try {
    const cfg = await api("/api/config/live");
    const btn = $("btn-live");
    if (cfg.enabled) {
      btn.title = "Run the three calls live in your browser";
    } else {
      btn.title = "Set ELEVENLABS_API_KEY + ELEVENLABS_AGENT_ID to enable";
    }
    // Button stays disabled until a job is confirmed (managed alongside btn-negotiate in app.js);
    // we only gate on config here by tagging it.
    btn.dataset.configEnabled = cfg.enabled ? "1" : "0";
    btn.addEventListener("click", runLiveCalls);
  } catch (e) {
    /* config endpoint unavailable — leave live disabled */
  }
})();
