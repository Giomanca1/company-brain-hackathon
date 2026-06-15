/**
 * Integrated chat — POST /ask on the main page.
 * Request body: { "question": "..." } exactly.
 */
(function () {
  "use strict";

  function $(id) { return document.getElementById(id); }

  function esc(s) {
    const d = document.createElement("div");
    d.textContent = s;
    return d.innerHTML;
  }

  function isHtml(s) {
    return /<[a-z][\s\S]*>/i.test(s || "");
  }

  function toPlainText(s) {
    if (!s) return "";
    if (!isHtml(s)) return s;
    const d = document.createElement("div");
    d.innerHTML = s;
    return (d.textContent || d.innerText || "").replace(/\n{3,}/g, "\n\n").trim();
  }

  function renderAnswer(a) {
    if (!a) return "<p><em>No answer.</em></p>";
    if (isHtml(a)) return a;
    return a.split(/\n\n+/).map((p) => `<p>${esc(p).replace(/\n/g, "<br>")}</p>`).join("");
  }

  function setLoading(on) {
    const btn = $("send-btn");
    const app = $("app");
    if (btn) btn.classList.toggle("is-loading", on);
    if (btn) btn.disabled = on;
    if (app) app.classList.toggle("is-loading", on);
  }

  function scrollChat() {
    const panel = $("chat-panel");
    if (panel) panel.scrollTop = panel.scrollHeight;
  }

  function addUser(text) {
    const wrap = $("chat-messages");
    if (!wrap) return;
    const el = document.createElement("div");
    el.className = "msg msg-user";
    el.innerHTML = `<div class="msg-bubble">${esc(text)}</div>`;
    wrap.appendChild(el);
    $("app")?.classList.add("chat-active");
    scrollChat();
  }

  function addError(msg) {
    const wrap = $("chat-messages");
    if (!wrap) return;
    $("loading-msg")?.remove();
    const el = document.createElement("div");
    el.className = "msg msg-error";
    el.innerHTML = `<div class="msg-bubble">${esc(msg)}</div>`;
    wrap.appendChild(el);
    scrollChat();
  }

  function addAssistant(data, question, elapsed) {
    $("loading-msg")?.remove();
    const wrap = $("chat-messages");
    if (!wrap) return;

    const sources = data.sources || [];
    const multi = sources.length > 1;
    const v = (data.verticale || "kb").toLowerCase();

    let timing = "";
    if (typeof elapsed === "number" && isFinite(elapsed)) {
      timing = `<span class="answer-time" title="Round-trip response time">answered in ${elapsed.toFixed(1)}s</span>`;
    }

    let chain = "";
    if (multi) {
      chain = `
        <div class="source-chain">
          <span class="chain-step">Question</span>
          <span class="chain-arrow" aria-hidden="true">→</span>
          <span class="chain-step">Retrieved sources</span>
          <span class="chain-arrow" aria-hidden="true">→</span>
          <span class="chain-step">Grounded answer</span>
        </div>`;
    }

    const chips = sources.map((s) => `<span class="source-chip">${esc(s)}</span>`).join("");

    let artifact = "";
    if (data.artifact_url) {
      artifact = `<a class="artifact-btn" href="${esc(data.artifact_url)}" target="_blank" rel="noopener">Open artifact</a>`;
    }

    const el = document.createElement("div");
    el.className = "msg msg-assistant";
    el.innerHTML = `
      <div class="answer-card">
        <div class="answer-body">${renderAnswer(data.answer)}</div>
        ${artifact}
        <div class="answer-footer">
          <div class="answer-meta">
            <span class="vert-badge vert-${esc(v)}">${esc(v)}</span>
            ${timing}
            <button type="button" class="copy-btn" aria-label="Copy answer">Copy</button>
          </div>
          ${chain}
          <div class="ingredients-block">
            <span class="ingredients-label">Ingredients used</span>
            <div class="source-chips">${chips || '<span class="source-chip muted">none listed</span>'}</div>
          </div>
        </div>
      </div>
      <div class="msg-context muted">Re: ${esc(question)}</div>`;
    wrap.appendChild(el);

    const copyBtn = el.querySelector(".copy-btn");
    if (copyBtn) {
      copyBtn.addEventListener("click", async () => {
        const text = toPlainText(data.answer);
        try {
          await navigator.clipboard.writeText(text);
          copyBtn.textContent = "Copied";
          copyBtn.classList.add("is-copied");
          setTimeout(() => {
            copyBtn.textContent = "Copy";
            copyBtn.classList.remove("is-copied");
          }, 1800);
        } catch {
          copyBtn.textContent = "Failed";
          setTimeout(() => { copyBtn.textContent = "Copy"; }, 1800);
        }
      });
    }

    scrollChat();
  }

  function addLoading() {
    const wrap = $("chat-messages");
    if (!wrap) return;
    const el = document.createElement("div");
    el.className = "msg msg-assistant";
    el.id = "loading-msg";
    el.innerHTML = `
      <div class="answer-card loading-card">
        <div class="loading-row">
          <span class="inline-spinner"></span>
          <span>Retrieving company knowledge…</span>
        </div>
      </div>`;
    wrap.appendChild(el);
    $("app")?.classList.add("chat-active");
    scrollChat();
  }

  async function ask(question) {
    const q = (question || "").trim();
    if (!q) return;

    const input = $("prompt-input");
    addUser(q);
    if (input) {
      input.value = "";
      input.style.height = "auto";
    }
    setLoading(true);
    addLoading();

    try {
      const t0 = performance.now();
      const res = await fetch("/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q }),
      });
      if (!res.ok) {
        addError(`Request failed (${res.status}). Try again.`);
        return;
      }
      const data = await res.json();
      const elapsed = Math.round((performance.now() - t0) / 100) / 10;
      addAssistant(data, q, elapsed);
    } catch (err) {
      addError(`Network error: ${err.message}`);
    } finally {
      setLoading(false);
      input?.focus();
    }
  }

  const PLACEHOLDER_QUESTIONS = [
    "How many open opportunities does Primato Supermercati have?",
    "Is PAS-PEN-500 below minimum stock?",
    "What was the last complaint from NordSpesa?",
    "Does the complaint qualify for a return?",
    "What is the shelf life of PAS-SPA-500?",
    "Which semolina does PAS-SPA-500 use?",
    "Show negotiation value grouped by customer channel.",
    "Generate a 4-slide HTML deck for a sales visit.",
  ];

  let placeholderTimer = null;
  let placeholderIndex = 0;

  function startPlaceholderCycle(input) {
    if (!input || placeholderTimer) return;
    const tick = () => {
      if (input.value || document.activeElement === input) return;
      input.setAttribute("placeholder", PLACEHOLDER_QUESTIONS[placeholderIndex]);
      placeholderIndex = (placeholderIndex + 1) % PLACEHOLDER_QUESTIONS.length;
    };
    tick();
    placeholderTimer = setInterval(tick, 3200);
  }

  function stopPlaceholderCycle() {
    if (placeholderTimer) {
      clearInterval(placeholderTimer);
      placeholderTimer = null;
    }
  }

  function init() {
    const form = $("prompt-form");
    const input = $("prompt-input");

    form?.addEventListener("submit", (e) => {
      e.preventDefault();
      ask(input?.value || "");
    });

    input?.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        ask(input.value);
      }
    });

    input?.addEventListener("input", () => {
      input.style.height = "auto";
      input.style.height = Math.min(input.scrollHeight, 120) + "px";
    });

    input?.addEventListener("focus", stopPlaceholderCycle);
    input?.addEventListener("blur", () => {
      if (!input.value) startPlaceholderCycle(input);
    });

    document.addEventListener("keydown", (e) => {
      if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey) return;
      const tag = (document.activeElement?.tagName || "").toLowerCase();
      if (tag === "input" || tag === "textarea" || document.activeElement?.isContentEditable) return;
      e.preventDefault();
      input?.focus();
    });

    if (input) startPlaceholderCycle(input);

    document.addEventListener("aldente:ask", (e) => {
      const q = e.detail?.question;
      if (q) {
        if (input) input.value = q;
        ask(q);
      }
    });

    const preset = new URLSearchParams(location.search).get("q");
    if (preset) {
      const decoded = decodeURIComponent(preset.replace(/\+/g, " "));
      if (input) input.value = decoded;
      ask(decoded);
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
