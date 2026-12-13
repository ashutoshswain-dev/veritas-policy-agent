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
      --sidebar: #090e1a;
      --panel: #111827;
      --card: #1e293b;
      --border: #263244;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-dark: #082f49;
      --green: #22c55e;
      --red: #ef4444;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      height: 100vh;
      display: flex;
      overflow: hidden;
    }
    aside {
      width: 260px;
      background: var(--sidebar);
      border-right: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      padding: 14px;
      gap: 12px;
    }
    .new-btn {
      width: 100%;
      background: var(--card);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 10px 12px;
      font-weight: 600;
      font-size: 13.5px;
      cursor: pointer;
      text-align: left;
    }
    .new-btn:hover { border-color: var(--accent); }
    .side-label {
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--muted);
      padding: 0 4px;
    }
    .thread-list {
      flex: 1;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    .thread-item {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      padding: 8px 10px;
      border-radius: 8px;
      font-size: 13px;
      color: var(--muted);
      cursor: pointer;
    }
    .thread-item:hover, .thread-item.active {
      background: var(--card);
      color: var(--text);
    }
    .thread-title {
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      flex: 1;
    }
    .del-thread {
      background: transparent;
      border: 0;
      color: var(--muted);
      cursor: pointer;
      font-size: 14px;
      padding: 0 4px;
    }
    .del-thread:hover { color: var(--red); }
    .workspace {
      flex: 1;
      display: flex;
      flex-direction: column;
      min-width: 0;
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
      font-size: 15.5px;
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
    }
    select, .btn-pill {
      background: var(--bg);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 6px 10px;
      font-size: 12.5px;
      cursor: pointer;
    }
    .btn-pill:hover { border-color: var(--accent); }
    main {
      flex: 1;
      overflow-y: auto;
      padding: 24px 16px;
    }
    .chat-wrap {
      max-width: 820px;
      margin: 0 auto;
      display: flex;
      flex-direction: column;
      gap: 18px;
    }
    .welcome {
      text-align: center;
      padding: 24px 8px;
    }
    .welcome h2 { margin: 0 0 6px; font-size: 20px; }
    .welcome p { margin: 0 0 18px; color: var(--muted); font-size: 14px; }
    .grid-prompts {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
      gap: 10px;
      text-align: left;
    }
    .prompt-card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 11px 13px;
      cursor: pointer;
      color: var(--text);
    }
    .prompt-card:hover { border-color: var(--accent); }
    .prompt-cat {
      font-size: 11px;
      font-weight: 700;
      color: var(--accent);
      margin-bottom: 4px;
      text-transform: uppercase;
    }
    .prompt-text { font-size: 13px; line-height: 1.4; color: #e2e8f0; }
    .msg {
      display: flex;
      flex-direction: column;
      max-width: 86%;
      gap: 6px;
    }
    .msg.user { align-self: flex-end; align-items: flex-end; }
    .msg.assistant { align-self: flex-start; align-items: flex-start; }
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
    .hitl-title { font-size: 13px; font-weight: 600; color: #fbbf24; }
    .hitl-actions { display: flex; gap: 8px; }
    .btn-approve, .btn-reject {
      border: 0;
      border-radius: 7px;
      padding: 6px 14px;
      font-weight: 700;
      font-size: 13px;
      cursor: pointer;
    }
    .btn-approve { background: var(--green); color: #052e16; }
    .btn-reject { background: var(--red); color: #fff; }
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
      max-height: 150px;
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
      max-height: 200px;
      color: #cbd5e1;
    }
    @media (max-width: 720px) { aside { display: none; } }
  </style>
</head>
<body>
  <aside>
    <button class="new-btn" onclick="startNewThread()">+ New Chat</button>
    <div class="side-label">Recent Conversations</div>
    <div class="thread-list" id="threadList"></div>
  </aside>

  <div class="workspace">
    <header>
      <div class="brand">
        <span>Veritas Underwriter Workbench</span>
        <span class="badge">v0.5.0</span>
      </div>
      <div class="controls">
        <select id="roleKey" title="Active Role">
          <option value="clk_claimant_demo_key">Role: Claimant</option>
          <option value="uwk_underwriter_demo_key">Role: Underwriter</option>
          <option value="adk_admin_demo_key">Role: Admin</option>
        </select>
        <button class="btn-pill" onclick="togglePromptLibrary()">Prompt Library</button>
      </div>
    </header>

    <main id="scrollArea">
      <div class="chat-wrap" id="chatWrap"></div>
    </main>

    <footer>
      <div class="composer">
        <textarea
          id="queryInput"
          rows="1"
          placeholder="Ask any question or follow-up across POL-204, POL-309, POL-401, POL-502..."
          onkeydown="handleKey(event)"
        ></textarea>
        <button class="btn-send" id="sendBtn" onclick="sendMessage()">Send</button>
      </div>
      <details class="debug-drawer">
        <summary>Inspect raw JSON trace</summary>
        <pre id="rawJson">No requests yet.</pre>
      </details>
    </footer>
  </div>

  <script>
    const UW_KEY = "uwk_underwriter_demo_key";
    const STORAGE_KEY = "veritas_chat_threads_v1";
    const SAMPLE_PROMPTS = [
      {
        cat: "Health · POL-204",
        text: "What is the ICU room rent limit in POL-204?",
      },
      {
        cat: "Health · POL-204",
        text: "What is the waiting period for pre-existing diseases in POL-204?",
      },
      {
        cat: "Travel · POL-309",
        text: "Does POL-309 cover trip delays over 6 hours due to severe weather?",
      },
      {
        cat: "Travel · POL-309",
        text: "What is the checked baggage loss reimbursement cap in POL-309?",
      },
      {
        cat: "Auto · POL-401",
        text: "Does POL-401 cover zero-depreciation claims and roadside assistance?",
      },
      {
        cat: "Home · POL-502",
        text: "What perils and jewelry sub-limits apply under POL-502?",
      },
      {
        cat: "Claim Adjudication",
        text:
          "Adjudicate hospitalization claim for MEM-1001 on 2026-06-15 " +
          "for INR 80000 with 2 room days at INR 7000/day",
      },
      {
        cat: "High-Value HITL",
        text: "Adjudicate hospitalization claim for MEM-1002 on 2026-06-01 for INR 250000",
      },
    ];

    let threads = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
    let activeThreadId = null;

    const chatWrap = document.getElementById("chatWrap");
    const scrollArea = document.getElementById("scrollArea");
    const queryInput = document.getElementById("queryInput");
    const sendBtn = document.getElementById("sendBtn");

    function saveThreads() {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(threads));
      renderSidebar();
    }

    function renderSidebar() {
      const list = document.getElementById("threadList");
      list.innerHTML = "";
      threads.forEach((t) => {
        const item = document.createElement("div");
        item.className = "thread-item" + (t.id === activeThreadId ? " active" : "");
        const title = document.createElement("span");
        title.className = "thread-title";
        title.textContent = t.title || t.id;
        title.onclick = () => loadThread(t.id);
        const del = document.createElement("button");
        del.className = "del-thread";
        del.textContent = "×";
        del.title = "Delete chat";
        del.onclick = (e) => {
          e.stopPropagation();
          threads = threads.filter((x) => x.id !== t.id);
          if (activeThreadId === t.id) startNewThread();
          else saveThreads();
        };
        item.appendChild(title);
        item.appendChild(del);
        list.appendChild(item);
      });
    }

    function renderWelcome() {
      chatWrap.innerHTML = "";
      const box = document.createElement("div");
      box.className = "welcome";
      box.innerHTML = `
        <h2>Ask anything — unlimited multi-turn questions</h2>
        <p>Start with any prompt below or type your own follow-up questions in the thread.</p>
      `;
      const grid = document.createElement("div");
      grid.className = "grid-prompts";
      SAMPLE_PROMPTS.forEach((p) => {
        const card = document.createElement("div");
        card.className = "prompt-card";
        card.innerHTML = `
          <div class="prompt-cat">${p.cat}</div>
          <div class="prompt-text">${p.text}</div>
        `;
        card.onclick = () => {
          queryInput.value = p.text;
          sendMessage();
        };
        grid.appendChild(card);
      });
      box.appendChild(grid);
      chatWrap.appendChild(box);
    }

    function togglePromptLibrary() {
      if (chatWrap.querySelector(".welcome")) {
        if (activeThreadId) loadThread(activeThreadId);
      } else {
        renderWelcome();
      }
    }

    function startNewThread() {
      activeThreadId = null;
      renderSidebar();
      renderWelcome();
      queryInput.focus();
    }

    function loadThread(id) {
      activeThreadId = id;
      renderSidebar();
      chatWrap.innerHTML = "";
      const thread = threads.find((t) => t.id === id);
      if (!thread || !thread.turns.length) {
        renderWelcome();
        return;
      }
      thread.turns.forEach((turn) => {
        if (turn.role === "user") {
          appendUserBubble(turn.text);
        } else {
          const target = createAssistantPlaceholder();
          renderResponse(target, turn.payload, false);
        }
      });
    }

    function scrollToBottom() {
      scrollArea.scrollTop = scrollArea.scrollHeight;
    }

    function handleKey(e) {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
      }
    }

    function appendUserBubble(text) {
      const welcome = chatWrap.querySelector(".welcome");
      if (welcome) welcome.remove();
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

    function recordAssistantTurn(payload) {
      if (!payload || !payload.thread_id) return;
      let thread = threads.find((t) => t.id === payload.thread_id);
      if (!thread) return;
      const last = thread.turns[thread.turns.length - 1];
      if (last && last.role === "assistant") {
        last.payload = payload;
      } else {
        thread.turns.push({ role: "assistant", payload });
      }
      saveThreads();
    }

    function renderResponse(target, payload, persist = true) {
      document.getElementById("rawJson").textContent = JSON.stringify(payload, null, 2);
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
      if (persist) recordAssistantTurn(payload);
      scrollToBottom();
    }

    async function sendMessage() {
      const q = queryInput.value.trim();
      if (!q) return;
      queryInput.value = "";
      sendBtn.disabled = true;

      if (!activeThreadId) {
        activeThreadId = "thr-" + Math.random().toString(36).slice(2, 10);
        threads.unshift({ id: activeThreadId, title: q.slice(0, 42), turns: [] });
      }
      const thread = threads.find((t) => t.id === activeThreadId);
      thread.turns.push({ role: "user", text: q });
      saveThreads();

      appendUserBubble(q);
      const target = createAssistantPlaceholder();

      try {
        const res = await fetch("/v1/query/stream", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-API-Key": document.getElementById("roleKey").value,
          },
          body: JSON.stringify({ query: q, thread_id: activeThreadId }),
        });

        if (!res.ok) {
          const err = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
          renderResponse(target, err, false);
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
              renderResponse(target, data, true);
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
        renderResponse(target, data, true);
      } catch (err) {
        target.bubble.textContent = `Approval failed: ${err.message}`;
      }
    }

    renderSidebar();
    renderWelcome();
  </script>
</body>
</html>
"""
