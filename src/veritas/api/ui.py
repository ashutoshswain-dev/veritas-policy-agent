from __future__ import annotations

UNDERWRITER_WORKBENCH_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Veritas Underwriter Workbench</title>
  <style>
    :root {
      --bg: #0b1120;
      --panel: #111827;
      --card: #1e293b;
      --border: #334155;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-dark: #082f49;
      --green: #22c55e;
      --red: #ef4444;
      --amber: #f59e0b;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      height: 100vh;
      display: flex;
      flex-direction: column;
    }
    header {
      background: var(--panel);
      border-bottom: 1px solid var(--border);
      padding: 12px 20px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 10px;
      font-weight: 700;
      font-size: 16px;
    }
    .badge {
      font-size: 11px;
      padding: 2px 8px;
      border-radius: 999px;
      background: rgba(56, 189, 248, 0.15);
      color: var(--accent);
      border: 1px solid rgba(56, 189, 248, 0.35);
    }
    .controls {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }
    select, input {
      background: var(--bg);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 6px 10px;
      font-size: 13px;
    }
    .btn-ghost {
      background: transparent;
      color: var(--muted);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 6px 10px;
      font-size: 12px;
      cursor: pointer;
    }
    .btn-ghost:hover { color: var(--text); border-color: var(--accent); }
    main {
      flex: 1;
      overflow-y: auto;
      padding: 20px 16px;
    }
    .chat-wrap {
      max-width: 820px;
      margin: 0 auto;
      display: flex;
      flex-direction: column;
      gap: 16px;
    }
    .empty-state {
      text-align: center;
      padding: 40px 16px;
      color: var(--muted);
    }
    .empty-state h3 { color: var(--text); margin-bottom: 6px; }
    .chips {
      display: flex;
      justify-content: center;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 16px;
    }
    .chip {
      background: var(--card);
      border: 1px solid var(--border);
      color: var(--text);
      border-radius: 999px;
      padding: 7px 14px;
      font-size: 13px;
      cursor: pointer;
    }
    .chip:hover { border-color: var(--accent); }
    .msg {
      display: flex;
      flex-direction: column;
      max-width: 86%;
      gap: 6px;
    }
    .msg.user {
      align-self: flex-end;
      align-items: flex-end;
    }
    .msg.assistant {
      align-self: flex-start;
      align-items: flex-start;
    }
    .bubble {
      padding: 12px 16px;
      border-radius: 14px;
      line-height: 1.55;
      font-size: 14.5px;
      white-space: pre-wrap;
    }
    .msg.user .bubble {
      background: var(--accent);
      color: var(--accent-dark);
      font-weight: 500;
      border-bottom-right-radius: 4px;
    }
    .msg.assistant .bubble {
      background: var(--card);
      border: 1px solid var(--border);
      color: var(--text);
      border-bottom-left-radius: 4px;
    }
    .meta-row {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      align-items: center;
      font-size: 12px;
      color: var(--muted);
    }
    .cite-pill {
      background: rgba(148, 163, 184, 0.12);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 3px 8px;
      font-size: 11.5px;
      color: #cbd5e1;
    }
    .hitl-box {
      margin-top: 6px;
      background: rgba(245, 158, 11, 0.1);
      border: 1px solid rgba(245, 158, 11, 0.45);
      border-radius: 10px;
      padding: 12px;
      width: 100%;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .hitl-title {
      font-size: 13px;
      font-weight: 600;
      color: #fbbf24;
    }
    .hitl-actions {
      display: flex;
      gap: 8px;
    }
    .btn-approve {
      background: var(--green);
      color: #052e16;
      border: 0;
      border-radius: 7px;
      padding: 6px 14px;
      font-weight: 700;
      font-size: 13px;
      cursor: pointer;
    }
    .btn-reject {
      background: var(--red);
      color: #fff;
      border: 0;
      border-radius: 7px;
      padding: 6px 14px;
      font-weight: 700;
      font-size: 13px;
      cursor: pointer;
    }
    .status-pill {
      font-size: 12px;
      font-weight: 600;
      padding: 3px 9px;
      border-radius: 6px;
    }
    .status-approved { background: rgba(34, 197, 94, 0.15); color: #4ade80; }
    .status-rejected { background: rgba(239, 68, 68, 0.15); color: #f87171; }
    footer {
      background: var(--panel);
      border-top: 1px solid var(--border);
      padding: 12px 16px;
    }
    .composer {
      max-width: 820px;
      margin: 0 auto;
      display: flex;
      gap: 10px;
      align-items: flex-end;
    }
    textarea {
      flex: 1;
      background: var(--bg);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 10px 12px;
      font-family: inherit;
      font-size: 14px;
      resize: none;
      min-height: 44px;
      max-height: 140px;
    }
    textarea:focus { outline: none; border-color: var(--accent); }
    .btn-send {
      background: var(--accent);
      color: var(--accent-dark);
      border: 0;
      border-radius: 10px;
      padding: 11px 18px;
      font-weight: 700;
      font-size: 14px;
      cursor: pointer;
      height: 44px;
    }
    .btn-send:disabled { opacity: 0.5; cursor: not-allowed; }
    details.debug-drawer {
      max-width: 820px;
      margin: 8px auto 0;
      font-size: 12px;
      color: var(--muted);
    }
    details.debug-drawer pre {
      background: #060a14;
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px;
      overflow-x: auto;
      max-height: 220px;
      color: #cbd5e1;
    }
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <span>Veritas Underwriter Workbench</span>
      <span class="badge">v0.5.0</span>
    </div>
    <div class="controls">
      <select id="roleKey" title="Active Role">
        <option value="clk_claimant_demo_key">Claimant</option>
        <option value="uwk_underwriter_demo_key">Underwriter</option>
        <option value="adk_admin_demo_key">Admin</option>
      </select>
      <input id="threadId" placeholder="New thread (auto)" style="width: 170px;" />
      <button class="btn-ghost" onclick="newChat()">+ New Chat</button>
    </div>
  </header>

  <main id="scrollArea">
    <div class="chat-wrap" id="chatWrap">
      <div class="empty-state" id="emptyState">
        <h3>Ask about any policy or adjudicate a claim</h3>
        <p>
          Answers are grounded in indexed policy clauses and verified by MCP tools.
        </p>
        <div class="chips">
          <button class="chip" onclick="usePrompt('What is the ICU room rent limit in POL-204?')">
            ICU room rent limit (POL-204)
          </button>
          <button class="chip" onclick="usePrompt('Does POL-309 cover trip delays over 6 hours?')">
            Trip delay coverage (POL-309)
          </button>
          <button
            class="chip"
            data-prompt="Adjudicate hospitalization claim for MEM-1002 on 2026-06-01 for INR 250000"
            onclick="usePrompt(this.dataset.prompt)"
          >
            Adjudicate INR 250,000 claim (HITL)
          </button>
        </div>
      </div>
    </div>
  </main>

  <footer>
    <div class="composer">
      <textarea
        id="queryInput"
        rows="1"
        placeholder="Ask a policy question or submit a claim..."
        onkeydown="handleKey(event)"
      ></textarea>
      <button class="btn-send" id="sendBtn" onclick="sendMessage()">Send</button>
    </div>
    <details class="debug-drawer">
      <summary>Inspect raw JSON trace</summary>
      <pre id="rawJson">No requests yet.</pre>
    </details>
  </footer>

  <script>
    const UW_KEY = "uwk_underwriter_demo_key";
    const chatWrap = document.getElementById("chatWrap");
    const scrollArea = document.getElementById("scrollArea");
    const queryInput = document.getElementById("queryInput");
    const sendBtn = document.getElementById("sendBtn");

    function scrollToBottom() {
      scrollArea.scrollTop = scrollArea.scrollHeight;
    }

    function usePrompt(text) {
      queryInput.value = text;
      sendMessage();
    }

    function newChat() {
      document.getElementById("threadId").value = "";
      chatWrap.innerHTML = "";
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.id = "emptyState";
      empty.innerHTML = `
        <h3>New conversation</h3>
        <p>Ask a policy question or submit a claim for adjudication.</p>
      `;
      chatWrap.appendChild(empty);
    }

    function handleKey(e) {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
      }
    }

    function appendUserBubble(text) {
      const empty = document.getElementById("emptyState");
      if (empty) empty.remove();
      const wrap = document.createElement("div");
      wrap.className = "msg user";
      const bubble = document.createElement("div");
      bubble.className = "bubble";
      bubble.textContent = text;
      wrap.appendChild(bubble);
      chatWrap.appendChild(wrap);
      scrollToBottom();
    }

    function createAssistantPlaceholder() {
      const wrap = document.createElement("div");
      wrap.className = "msg assistant";
      const bubble = document.createElement("div");
      bubble.className = "bubble";
      bubble.textContent = "Thinking...";
      const meta = document.createElement("div");
      meta.className = "meta-row";
      wrap.appendChild(bubble);
      wrap.appendChild(meta);
      chatWrap.appendChild(wrap);
      scrollToBottom();
      return { wrap, bubble, meta };
    }

    function renderResponse(target, payload) {
      document.getElementById("rawJson").textContent = JSON.stringify(payload, null, 2);
      if (payload.thread_id) {
        document.getElementById("threadId").value = payload.thread_id;
      }

      const fa = payload.final_answer;
      target.bubble.textContent = fa && fa.answer
        ? fa.answer
        : (payload.detail || "Request completed.");

      target.meta.innerHTML = "";
      if (fa && Array.isArray(fa.citations)) {
        fa.citations.forEach((c) => {
          const pill = document.createElement("span");
          pill.className = "cite-pill";
          pill.textContent = `${c.chunk_id} · ${c.section_path}`;
          target.meta.appendChild(pill);
        });
      }
      if (payload.latency_ms !== undefined) {
        const lat = document.createElement("span");
        lat.textContent = `${payload.latency_ms} ms`;
        target.meta.appendChild(lat);
      }

      const existingHitl = target.wrap.querySelector(".hitl-box");
      if (existingHitl) existingHitl.remove();

      if (payload.status === "PENDING_APPROVAL" && payload.thread_id) {
        const hitl = document.createElement("div");
        hitl.className = "hitl-box";
        const reasons = (payload.interrupt_payload?.escalation_reasons || []).join("; ");
        hitl.innerHTML = `
          <div class="hitl-title">
            Underwriter Approval Required${reasons ? " — " + reasons : ""}
          </div>
          <div class="hitl-actions">
            <button class="btn-approve">Approve Payout</button>
            <button class="btn-reject">Reject Claim</button>
          </div>
        `;
        const [appBtn, rejBtn] = hitl.querySelectorAll("button");
        appBtn.onclick = () => decideApproval(payload.thread_id, true, hitl, target);
        rejBtn.onclick = () => decideApproval(payload.thread_id, false, hitl, target);
        target.wrap.appendChild(hitl);
      } else if (fa && fa.human_review_status === "APPROVED") {
        const badge = document.createElement("span");
        badge.className = "status-pill status-approved";
        const amt = Number(fa.approved_payout_inr || 0).toLocaleString("en-IN");
        badge.textContent = `Approved · INR ${amt}`;
        target.meta.appendChild(badge);
      } else if (fa && fa.human_review_status === "REJECTED") {
        const badge = document.createElement("span");
        badge.className = "status-pill status-rejected";
        badge.textContent = "Rejected · INR 0";
        target.meta.appendChild(badge);
      }
      scrollToBottom();
    }

    async function sendMessage() {
      const q = queryInput.value.trim();
      if (!q) return;
      queryInput.value = "";
      sendBtn.disabled = true;
      appendUserBubble(q);
      const target = createAssistantPlaceholder();

      const body = { query: q };
      const tid = document.getElementById("threadId").value.trim();
      if (tid) body.thread_id = tid;

      try {
        const res = await fetch("/v1/query/stream", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-API-Key": document.getElementById("roleKey").value,
          },
          body: JSON.stringify(body),
        });

        if (!res.ok) {
          const err = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
          renderResponse(target, err);
          return;
        }

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        const steps = [];

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split("\n\n");
          buffer = frames.pop() || "";

          for (const frame of frames) {
            const lines = frame.split("\n");
            const eventLine = lines.find((l) => l.startsWith("event:"));
            const dataLine = lines.find((l) => l.startsWith("data:"));
            if (!dataLine) continue;
            const eventType = eventLine ? eventLine.replace("event:", "").trim() : "message";
            const data = JSON.parse(dataLine.replace("data:", "").trim());

            if (eventType === "node" && data.node) {
              steps.push(data.node);
              target.bubble.textContent = `Running: ${steps.join(" → ")}...`;
              scrollToBottom();
            } else if (eventType === "final" || data.final_answer !== undefined || data.status) {
              renderResponse(target, data);
            }
          }
        }
      } catch (err) {
        target.bubble.textContent = `Error: ${err.message}`;
      } finally {
        sendBtn.disabled = false;
        queryInput.focus();
      }
    }

    async function decideApproval(threadId, approved, hitlBox, target) {
      hitlBox.querySelectorAll("button").forEach((b) => (b.disabled = true));
      try {
        const res = await fetch(`/v1/threads/${encodeURIComponent(threadId)}/approve`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-API-Key": UW_KEY,
          },
          body: JSON.stringify({
            approved,
            reviewer: "Senior Underwriter",
            notes: approved ? "Verified in Workbench UI" : "Declined in Workbench UI",
          }),
        });
        const data = await res.json();
        renderResponse(target, data);
      } catch (err) {
        target.bubble.textContent = `Approval failed: ${err.message}`;
      }
    }
  </script>
</body>
</html>
"""
