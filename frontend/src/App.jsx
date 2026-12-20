import { useCallback, useEffect, useState } from "react";

async function api(path, options) {
  const response = await fetch(path, options);
  const text = await response.text();
  let body = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }
  if (!response.ok) {
    const detail = body && body.detail;
    const message =
      typeof detail === "string"
        ? detail
        : detail && detail.reasons
          ? detail.reasons.join(" ")
          : `Request failed (${response.status})`;
    const error = new Error(message);
    error.detail = detail;
    throw error;
  }
  return body;
}

function post(path, payload) {
  return api(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

function DecisionChip({ decision }) {
  if (!decision) return null;
  return (
    <p className={`chip ${decision.verdict}`}>
      {decision.verdict} · {decision.action} · {decision.learn ? "learn" : "do not learn"}
      {decision.patterns?.length ? ` · ${decision.patterns.join(", ")}` : ""}
    </p>
  );
}

function ModeOption({ mode, label, description, active, available, onSelect }) {
  return (
    <button
      className={`mode-option ${active ? "active" : ""} ${!available ? "disabled" : ""}`}
      onClick={onSelect}
      disabled={!available || active}
    >
      <div className="mode-option-header">
        <span className="mode-badge">{mode}</span>
        <span className="mode-label">{label}</span>
        {active ? <span className="mode-active">active</span> : null}
        {!available ? <span className="mode-unavailable">unavailable</span> : null}
      </div>
      <p className="mode-description">{description}</p>
    </button>
  );
}

export default function App() {
  const [boot, setBoot] = useState(null);
  const [status, setStatus] = useState(null);
  const [models, setModels] = useState(null);
  const [error, setError] = useState("");
  const [draft, setDraft] = useState("");
  const [speakReplies, setSpeakReplies] = useState(false);
  const [listening, setListening] = useState(false);
  const [modeLoading, setModeLoading] = useState(false);

  const refresh = useCallback(async () => {
    const [nextBoot, nextStatus, nextModels] = await Promise.all([
      api("/api/bootstrap"),
      api("/api/status"),
      api("/api/intelligence/models"),
    ]);
    setBoot(nextBoot);
    setStatus(nextStatus);
    setModels(nextModels);
  }, []);

  const setMode = useCallback(
    async (mode) => {
      setModeLoading(true);
      try {
        const result = await post("/api/intelligence/mode", { mode });
        await refresh();
        return result;
      } catch (err) {
        setError(err.message);
      } finally {
        setModeLoading(false);
      }
    },
    [refresh],
  );

  const clearChatHistory = useCallback(async () => {
    await post("/api/chat/clear", {});
    await refresh();
  }, [refresh]);

  useEffect(() => {
    // URL load/refresh starts a fresh empty chat transcript (UI history only).
    clearChatHistory().catch((err) => setError(err.message));
  }, [clearChatHistory]);

  async function waitForPlayback(commandId) {
    const deadline = Date.now() + 25000;
    while (Date.now() < deadline) {
      const body = await api(`/api/voice/commands/${commandId}`);
      if (body.status === "done") {
        if (body.played === true) return;
        throw new Error("Speech was not played on this PC. The reply stays in the chat.");
      }
      if (body.status === "failed" || body.status === "denied") {
        throw new Error(body.text || "No speaker is available on this PC. The reply stays in the chat.");
      }
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
    throw new Error("The tray companion did not play speech on this PC. The reply stays in the chat.");
  }

  async function speak(text) {
    const response = await fetch("/api/voice/speak", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(body.detail?.reasons?.join(" ") || body.detail || "Speech failed");
    }
    if (body.status !== "queued" || !body.command_id) {
      throw new Error("The tray companion did not accept that speech request.");
    }
    await waitForPlayback(body.command_id);
  }

  async function send(text) {
    const message = text.trim();
    if (!message) return;
    setError("");
    setDraft("");
    const result = await post("/api/chat", { message });
    await refresh();
    if (speakReplies) {
      try {
        await speak(result.reply);
      } catch (err) {
        setError(err.message);
      }
    }
  }

  async function onSubmit(event) {
    event.preventDefault();
    try {
      await send(draft);
    } catch (err) {
      setError(err.message);
    }
  }

  async function waitForSpeech(commandId) {
    const deadline = Date.now() + 25000;
    while (Date.now() < deadline) {
      const body = await api(`/api/voice/commands/${commandId}`);
      if (body.status === "done") {
        const text = (body.text || "").trim();
        if (body.captured !== true || !text) {
          throw new Error("No speech was heard on this PC. Typed chat still works.");
        }
        return text;
      }
      if (body.status === "failed" || body.status === "denied") {
        throw new Error(body.text || "No microphone is available on this PC. Typed chat still works.");
      }
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
    throw new Error("The tray companion did not hear speech on this PC.");
  }

  async function onListen() {
    setListening(true);
    setError("");
    try {
      const queued = await post("/api/voice/listen", {});
      if (queued.status !== "queued" || !queued.command_id) {
        throw new Error("The tray companion did not accept listening.");
      }
      const heard = await waitForSpeech(queued.command_id);
      setDraft(heard);
      await send(heard);
    } catch (err) {
      setError(err.message);
    } finally {
      setListening(false);
    }
  }

  const messages = boot?.messages || [];
  const currentMode = models?.mode || "HIGH";
  const activeModel = models?.active_model || {};
  const modelAvailability = models?.models || {};

  return (
    <div className="shell">
      <header>
        <div>
          <p className="mark">Zenolith</p>
          <h1>Local companion</h1>
        </div>
        <p className="status">
          {status
            ? `On this PC · ${status.mode || "active"} · ${status.presence || "home-active"} · ${status.quiet_hours ? "quiet hours · " : ""}pattern decision · ${status.ollama ? "local model connected" : "local replies"}`
            : "Connecting"}
        </p>
        <p className="status">
          Intelligence mode: {currentMode} · {activeModel.name || "—"} ({activeModel.backend || "—"})
        </p>
        {Array.isArray(status?.services) && status.services.some((item) => item.state === "failed") ? (
          <p className="error">A background service needs attention.</p>
        ) : null}
        {status?.return_summary ? <p className="status">{status.return_summary}</p> : null}
        {Array.isArray(status?.agents) && status.agents.length > 0 ? (
          <p className="status">
            {status.agents.filter((agent) => agent.status === "active").length} active sub-agents
            {status.pending_approvals?.length ? ` · ${status.pending_approvals.length} waiting for approval` : ""}
          </p>
        ) : null}
      </header>
      {error ? <p className="error">{error}</p> : null}

      <section className="mode-selector">
        <h3>Intelligence Mode</h3>
        <div className="mode-options">
          <ModeOption
            mode="HIGH"
            label="Primary Intelligence"
            description="27B Qwen GGUF Q4_K_M — complex reasoning, programming, detailed explanations"
            active={currentMode === "HIGH"}
            available={modelAvailability.HIGH?.available ?? false}
            onSelect={() => setMode("HIGH")}
          />
          <ModeOption
            mode="QUICK"
            label="Lightweight Intelligence"
            description="2B Qwen merged student — everyday conversation, short answers, low latency"
            active={currentMode === "QUICK"}
            available={modelAvailability.QUICK?.available ?? false}
            onSelect={() => setMode("QUICK")}
          />
        </div>
        {modeLoading && <p className="fine">Switching model…</p>}
      </section>

      <section className="chat">
        <div className="transcript">
          {messages.length === 0 ? (
            <p className="empty">
              Ask anything here — reminders, study notes, files, memory proposals (“remember that…”), or how this companion works. Topics live in the conversation, not as separate modes.
            </p>
          ) : (
            messages.map((message) => (
              <article key={message.id} className={message.role}>
                <span>{message.role}</span>
                <p>{message.content}</p>
              </article>
            ))
          )}
        </div>
        <form onSubmit={onSubmit}>
          <textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder="remember that I prefer tea in the evening"
            rows={3}
          />
          <div className="row">
            <button type="submit">Send</button>
            <button type="button" onClick={onListen} disabled={listening || Boolean(status?.quiet_hours)}>
              {listening ? "Listening…" : "Listen"}
            </button>
            <button
              type="button"
              onClick={() => {
                clearChatHistory().catch((err) => setError(err.message));
              }}
              disabled={messages.length === 0}
            >
              Clear chat
            </button>
            <label>
              <input
                type="checkbox"
                checked={speakReplies}
                onChange={(event) => setSpeakReplies(event.target.checked)}
              />
              Speak replies
            </label>
          </div>
          {status?.quiet_hours ? (
            <p className="fine">
              Quiet hours are holding speech and listening. Typed chat on this PC still answers. Non-urgent notices wait.
            </p>
          ) : null}
        </form>
        <DecisionChip decision={boot?.decisions?.[0]} />
      </section>

      <aside>
        <h2>Memory</h2>
        {(boot?.memories || []).length === 0 ? (
          <p className="empty">Nothing has been accepted into memory yet.</p>
        ) : (
          <ul>
            {boot.memories.map((item) => (
              <li key={item.id}>
                <small>{item.category}</small>
                <p>{item.content}</p>
              </li>
            ))}
          </ul>
        )}
      </aside>
    </div>
  );
}
