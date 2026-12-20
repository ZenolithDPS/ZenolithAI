function getInvoke() {
  if (window.__TAURI__?.core?.invoke) {
    return window.__TAURI__.core.invoke.bind(window.__TAURI__.core);
  }
  if (window.__TAURI_INTERNALS__?.invoke) {
    return window.__TAURI_INTERNALS__.invoke.bind(window.__TAURI_INTERNALS__);
  }
  return null;
}

const invokeFn = getInvoke();
async function invoke(cmd, args) {
  if (!invokeFn) {
    throw new Error("Tauri bridge unavailable — open this UI from zenolith-desktop.");
  }
  return invokeFn(cmd, args);
}

const els = {
  error: document.getElementById("error"),
  transcript: document.getElementById("transcript"),
  draft: document.getElementById("draft"),
  form: document.getElementById("form"),
  ptt: document.getElementById("ptt"),
  pttNote: document.getElementById("ptt-note"),
  clear: document.getElementById("clear"),
  refresh: document.getElementById("refresh"),
  refreshSystem: document.getElementById("refresh-system"),
  decision: document.getElementById("decision"),
  railStatus: document.getElementById("rail-status"),
  approvals: document.getElementById("approvals"),
  systemGrid: document.getElementById("system-grid"),
  legend: document.getElementById("legend"),
  settingsBody: document.getElementById("settings-body"),
  recovery: document.getElementById("recovery"),
  recoveryFailed: document.getElementById("recovery-failed"),
  recoveryStatus: document.getElementById("recovery-status"),
  recoveryLogs: document.getElementById("recovery-logs"),
  recoveryRestart: document.getElementById("recovery-restart"),
  recoveryRecheck: document.getElementById("recovery-recheck"),
  recoveryNote: document.getElementById("recovery-note"),
};

const localTurns = [];
let lastSystem = null;

function showError(message) {
  if (!message) {
    els.error.hidden = true;
    els.error.textContent = "";
    return;
  }
  els.error.hidden = false;
  els.error.textContent = message;
}

function renderTranscript() {
  if (localTurns.length === 0) {
    els.transcript.innerHTML =
      '<p class="empty">Ask anything. Replies are authored on this PC through ZenolithAI’s local path.</p>';
    return;
  }
  els.transcript.innerHTML = localTurns.map(() => `<article><span></span><p></p></article>`).join("");
  [...els.transcript.querySelectorAll("article")].forEach((node, i) => {
    const turn = localTurns[i];
    node.className = turn.role;
    node.querySelector("span").textContent = turn.role;
    node.querySelector("p").textContent = turn.content;
  });
  els.transcript.scrollTop = els.transcript.scrollHeight;
}

function textOr(v, fallback = "—") {
  if (v === null || v === undefined || v === "") return fallback;
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

function badge(kind) {
  const k = (kind && kind.kind) || kind || "unknown";
  return `<span class="badge ${k}">${k}</span>`;
}

function card(title, provenance, rows) {
  const body = rows
    .map(([k, v]) => `<div><dt>${k}</dt><dd>${textOr(v)}</dd></div>`)
    .join("");
  return `<article class="card"><h2>${title}</h2>${badge(provenance)}<dl>${body}</dl></article>`;
}

function renderSystem(snap) {
  lastSystem = snap;
  const c = snap.core || {};
  const m = snap.model_runtime || {};
  const mem = snap.memory || {};
  const corp = snap.corpus_training || {};
  const sch = snap.scheduler || {};
  const conn = snap.connector || {};
  const health = snap.health_recovery || {};
  const api = snap.api || {};
  const arch = snap.architecture || {};

  els.systemGrid.innerHTML = [
    card("Core", c.provenance, [
      ["Display name", c.display_name],
      ["Model id", c.model_id],
      ["Learning", c.learning],
      ["Routing", c.routing],
    ]),
    card("Model / runtime", m.provenance, [
      ["Local weights reachable", m.local_weights_reachable],
      ["Bootstrap size", m.parameter_size],
      ["Quantization", m.quantization],
      ["GPU", m.gpu],
      ["Decode tok/s", m.decode_tokens_per_second],
      ["Zenolith weights present", m.zenolith_weights_present],
      ["Training started", m.training_started],
      ["Checkpoint downloaded", m.checkpoint_downloaded],
    ]),
    card("Memory", mem.provenance, [
      ["Approved memories", mem.approved_memory_count],
      ["Bootstrap messages", mem.chat_messages_in_bootstrap],
      ["Pending approvals", Array.isArray(mem.pending_approvals) ? mem.pending_approvals.length : 0],
      ["Inbox preview chars", mem.inbox_preview_chars],
    ]),
    card("Corpus / training", corp.provenance, [
      ["Approved examples", corp.approved_training_examples],
      ["Held-out", corp.held_out_examples],
      ["Held-out used for training", corp.held_out_used_for_training],
      ["Ready for 10k", corp.ready_for_10000],
      ["Blocked", corp.blocked],
      ["Training started", corp.training_started],
      ["Gates", corp.gates],
    ]),
    card("Scheduler / brain-activity (ZP-20)", sch.provenance, [
      ["Phase", sch.phase],
      ["Propose-only auto-cron", sch.propose_only_auto_cron],
      ["Brain-activity", sch.brain_activity],
      ["Status", sch.status],
      ["Controls available", sch.controls_available],
      ["Bootstrap jobs count", sch.bootstrap_jobs_count],
    ]),
    card("Brain-activity detail", (snap.brain_activity && snap.brain_activity.provenance) || { kind: "measured" }, [
      ["Adaptive", snap.brain_activity?.adaptive],
      ["Fixed-timer cognitive cron", snap.brain_activity?.fixed_timer_cron],
      ["Linked propose-only auto-cron", snap.brain_activity?.linked_propose_only_auto_cron],
      ["Silence ≠ approval", snap.brain_activity?.silence_is_not_approval],
      ["Windows apply allowed", snap.brain_activity?.windows_apply_allowed],
      ["Live endpoint", snap.brain_activity?.endpoint],
      ["Paused", snap.brain_activity?.live?.paused],
      ["Last focus", snap.brain_activity?.live?.last_cycle?.focus],
    ]),
    card("Connectors", conn.provenance, [
      ["Moltbook", conn.moltbook],
      ["Optional cloud", conn.optional_cloud],
      ["Network-marked skills", conn.skills_network],
    ]),
    card("Health / recovery", health.provenance, [
      ["Service account", health.health?.service_account],
      ["Secrets in health report", health.secrets_included_in_health],
      ["Active agents", health.agents_active],
      ["Eval goal complete", health.evaluation_goal_complete],
      ["Background services", Array.isArray(health.services) ? health.services.length : 0],
    ]),
    card("API bind", api.provenance, [
      ["Base", api.base],
      ["Network", api.bind],
      ["Local only", api.local],
      ["Token source", api.token_source],
      ["Token value exposed", api.token_value_exposed],
    ]),
    card("Architecture truth", arch.provenance, [
      ["App body", arch.app_body],
      ["Nervous system", arch.nervous_system],
      ["Bootstrap brain", arch.bootstrap_brain],
      ["End state", arch.end_state],
      ["Not claimed", Array.isArray(arch.not_claimed) ? arch.not_claimed.join("; ") : "—"],
    ]),
  ].join("");

  const legend = snap.claim_labels_legend || {};
  els.legend.innerHTML =
    "<strong>Claim labels</strong><br>" +
    Object.entries(legend)
      .map(([k, v]) => `<div><span class="badge ${k}">${k}</span> ${v}</div>`)
      .join("");

  renderSettings(snap);
}

function renderSettings(snap) {
  const s = snap.settings || {};
  const corp = snap.corpus_training || {};
  const sch = snap.scheduler || {};
  els.settingsBody.innerHTML = `
    <div class="block">
      <h2>Presence &amp; modes ${badge(s.provenance)}</h2>
      <p>Mode: <strong>${textOr(s.mode)}</strong> · Presence: <strong>${textOr(s.presence)}</strong></p>
      <p>Quiet hours active: <strong>${textOr(s.quiet_hours_active)}</strong> · Proactive: <strong>${textOr(s.proactive)}</strong> · Heavy work: <strong>${textOr(s.heavy_work)}</strong></p>
      <p class="sub">Game Focus: ${textOr(s.game_focus)}</p>
    </div>
    <div class="block">
      <h2>Desktop body</h2>
      <p>Tray: ${textOr(s.tray)}</p>
      <p>Hotkey: ${textOr(s.hotkey)}</p>
      <p>Voice: ${textOr(s.voice)}</p>
      <p>Voice wake: ${textOr(s.voice_wake)}</p>
    </div>
    <div class="block">
      <h2>Training &amp; Windows gates</h2>
      <p>${textOr(s.training_gates)}</p>
      <p>Approved examples: <strong>${textOr(corp.approved_training_examples)}</strong> · Training started: <strong>${textOr(corp.training_started)}</strong></p>
      <p>Windows apply: ${textOr(s.windows_apply)}</p>
    </div>
    <div class="block">
      <h2>Next phases</h2>
      <p>ZP-20 auto-cron: <strong>${textOr(sch.status)}</strong></p>
      <p>ZP-21 automated optimization: gated until ZP-20 verified.</p>
      <p class="sub">F2 / F6 / F11 remain partial (pattern gates improved; freeform trained honesty not proven).</p>
    </div>
  `;
}

function renderApprovals(status) {
  const pending = status?.pending_approvals;
  if (!Array.isArray(pending) || pending.length === 0) {
    els.approvals.hidden = true;
    els.approvals.textContent = "";
    return;
  }
  els.approvals.hidden = false;
  els.approvals.textContent = `${pending.length} approval item(s) waiting in the local queue (Python tray / API). Tauri shows the count only.`;
}

async function refreshStatus() {
  const status = await invoke("companion_status");
  const mode = status?.mode || "active";
  const presence = status?.presence || "home-active";
  const weights = status?.local_weights === false ? "weights down" : "weights up";
  els.railStatus.textContent = `${mode} · ${presence} · ${weights}`;
  renderApprovals(status);
  return status;
}

async function refreshSystem() {
  const snap = await invoke("companion_system");
  renderSystem(snap);
  await refreshStatus();
}

async function sendChat(message) {
  const text = message.trim();
  if (!text) return;
  showError("");
  els.draft.value = "";
  localTurns.push({ role: "user", content: text });
  renderTranscript();
  const result = await invoke("companion_chat", { message: text });
  const reply = (result && result.reply) || "(empty reply)";
  localTurns.push({ role: "assistant", content: reply });
  renderTranscript();
  const d = result?.decision;
  els.decision.textContent = d
    ? `${d.verdict || "?"} · ${d.action || "?"} · ${(d.patterns || []).join(", ")}`
    : "";
  await refreshStatus();
}

document.querySelectorAll(".nav").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".nav").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`panel-${btn.dataset.panel}`).classList.add("active");
  });
});

els.form.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await sendChat(els.draft.value);
  } catch (err) {
    showError(err?.message || String(err));
  }
});

els.ptt.addEventListener("click", async () => {
  els.ptt.disabled = true;
  if (els.pttNote) {
    els.pttNote.textContent = "Queuing local listen… Tauri is not opening the microphone.";
  }
  showError("");
  try {
    const result = await invoke("companion_voice_ptt");
    const detail =
      result?.detail ||
      "Push-to-talk did not capture speech. Typed chat still works.";
    if (result?.ok && result?.captured && (result?.text || "").trim()) {
      els.draft.value = String(result.text).trim();
      if (els.pttNote) {
        els.pttNote.textContent = "Heard via Python tray. Review the draft, then Send.";
      }
    } else {
      showError(detail);
      if (els.pttNote) {
        els.pttNote.textContent =
          "Fail-closed: no Tauri mic capture. Start the Python tray under Daelia’s session for real listen, or keep using typed chat.";
      }
    }
  } catch (err) {
    showError(err?.message || String(err));
  } finally {
    els.ptt.disabled = false;
  }
});

els.clear.addEventListener("click", async () => {
  try {
    await invoke("companion_clear_chat");
    localTurns.length = 0;
    els.decision.textContent = "";
    renderTranscript();
    showError("");
  } catch (err) {
    showError(err?.message || String(err));
  }
});

els.refresh.addEventListener("click", () => {
  refreshStatus().catch((err) => showError(err?.message || String(err)));
});

els.refreshSystem.addEventListener("click", () => {
  refreshSystem().catch((err) => showError(err?.message || String(err)));
});

let recoveryPoll = null;
function setRecoveryPolling(on) {
  if (recoveryPoll) {
    clearInterval(recoveryPoll);
    recoveryPoll = null;
  }
  if (!on) return;
  // Auto-clear recovery when API returns; never navigates to Cursor preview ports.
  recoveryPoll = setInterval(() => {
    runRecoveryProbe()
      .then((probe) => {
        if (probe?.ok) {
          setRecoveryPolling(false);
          refreshSystem().catch(() => {});
          showError("");
        }
      })
      .catch(() => {});
  }, 8000);
}

function renderRecovery(probe) {
  if (!els.recovery) return;
  const failed = Array.isArray(probe?.failed_services) ? probe.failed_services : [];
  const services = probe?.services || {};
  const show = !probe?.ok;
  els.recovery.hidden = !show;
  setRecoveryPolling(show);
  if (els.recoveryFailed) {
    els.recoveryFailed.textContent = show
      ? `Failed service(s): ${failed.length ? failed.join(", ") : "unknown"}`
      : "";
  }
  if (els.recoveryLogs) {
    els.recoveryLogs.textContent =
      probe?.logs_location || probe?.backend_log || "desktop-runtime/";
  }
  if (els.recoveryStatus) {
    const rows = ["backend", "local_weights", "desktop_ui"].map((key) => {
      const svc = services[key] || {};
      const ok = !!svc.ok;
      return `<li><span class="svc ${ok ? "ok" : "bad"}">${key}: ${ok ? "ok" : "down"}</span><span class="fine">${textOr(svc.detail)}</span></li>`;
    });
    els.recoveryStatus.innerHTML = rows.join("");
  }
  if (els.railStatus && show) {
    els.railStatus.textContent = `recovery · ${failed.join(", ") || "service down"}`;
  }
}

async function runRecoveryProbe() {
  const probe = await invoke("companion_recovery_probe");
  renderRecovery(probe);
  return probe;
}

async function boot() {
  try {
    await invoke("companion_ensure_services");
  } catch (err) {
    if (els.recoveryNote) {
      els.recoveryNote.textContent = err?.message || String(err);
    }
  }
  try {
    const probe = await runRecoveryProbe();
    if (probe?.ok) {
      await refreshSystem();
      showError("");
    } else {
      showError("Local services need recovery before chat can load.");
    }
  } catch (err) {
    renderRecovery({
      ok: false,
      failed_services: ["backend"],
      logs_location: "desktop-runtime/",
      services: {
        backend: { ok: false, detail: err?.message || String(err) },
        local_weights: { ok: false, detail: "Not probed — bridge/API error first." },
        desktop_ui: { ok: true, detail: "Bundled desktop UI loaded." },
      },
    });
    showError(err?.message || String(err));
  }
}

if (els.recoveryRecheck) {
  els.recoveryRecheck.addEventListener("click", () => {
    boot().catch((err) => showError(err?.message || String(err)));
  });
}

if (els.recoveryRestart) {
  els.recoveryRestart.addEventListener("click", async () => {
    els.recoveryRestart.disabled = true;
    if (els.recoveryNote) {
      els.recoveryNote.textContent = "Starting local API under this session…";
    }
    try {
      const result = await invoke("companion_restart_backend");
      if (els.recoveryNote) {
        els.recoveryNote.textContent = result?.detail || "Restart finished.";
      }
      const probe = result?.probe || (await runRecoveryProbe());
      renderRecovery(probe);
      if (probe?.ok) {
        await refreshSystem();
        showError("");
      }
    } catch (err) {
      if (els.recoveryNote) {
        els.recoveryNote.textContent = err?.message || String(err);
      }
      showError(err?.message || String(err));
    } finally {
      els.recoveryRestart.disabled = false;
    }
  });
}

boot();
