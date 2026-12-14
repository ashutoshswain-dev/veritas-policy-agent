from __future__ import annotations

UNDERWRITER_WORKBENCH_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Veritas Underwriter Workbench</title>
  <style>
    :root {
      --bg: #090d16;
      --sidebar: #060911;
      --panel: #0f1624;
      --card: #162033;
      --card-hover: #1d2940;
      --border: #243249;
      --text: #f1f5f9;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-dark: #06283d;
      --green: #22c55e;
      --red: #ef4444;
      --amber: #f59e0b;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      height: 100vh;
      display: flex;
      overflow: hidden;
    }
    aside {
      width: 268px;
      background: var(--sidebar);
      border-right: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      padding: 14px;
      gap: 10px;
    }
    .side-top { display: flex; flex-direction: column; gap: 8px; }
    .new-btn {
      width: 100%;
      background: linear-gradient(135deg, #0ea5e9, #38bdf8);
      color: #041e30;
      border: 0;
      border-radius: 10px;
      padding: 10px 12px;
      font-weight: 700;
      font-size: 13.5px;
      cursor: pointer;
      text-align: center;
    }
    .new-btn:hover { filter: brightness(1.06); }
    .upload-btn {
      width: 100%;
      background: var(--card);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 8px 12px;
      font-weight: 600;
      font-size: 12.5px;
      cursor: pointer;
      text-align: center;
    }
    .upload-btn:hover { border-color: var(--accent); }
    .side-label {
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--muted);
      padding: 6px 4px 0;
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
      padding: 9px 10px;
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
    .side-footer {
      border-top: 1px solid var(--border);
      padding-top: 10px;
      font-size: 11.5px;
      color: var(--muted);
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    .dot-ok {
      display: inline-block;
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: var(--green);
      margin-right: 5px;
    }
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
      background: rgba(56, 189, 248, 0.14);
      color: var(--accent);
      border: 1px solid rgba(56, 189, 248, 0.35);
    }
    .controls {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }
    select, .btn-pill {
      background: var(--bg);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 6px 11px;
      font-size: 12.5px;
      cursor: pointer;
    }
    .btn-pill:hover { border-color: var(--accent); }
    main {
      flex: 1;
      overflow-y: auto;
      padding: 24px 18px;
    }
    .chat-wrap {
      max-width: 840px;
      margin: 0 auto;
      display: flex;
      flex-direction: column;
      gap: 18px;
    }
    .welcome {
      text-align: center;
      padding: 20px 8px;
    }
    .welcome h2 { margin: 0 0 6px; font-size: 21px; }
    .welcome p { margin: 0 0 18px; color: var(--muted); font-size: 14px; }
    .grid-prompts {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(245px, 1fr));
      gap: 10px;
      text-align: left;
    }
    .prompt-card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 11px;
      padding: 12px 14px;
      cursor: pointer;
      transition: border-color 0.15s, background 0.15s;
    }
    .prompt-card:hover { border-color: var(--accent); background: var(--card-hover); }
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
      padding: 13px 17px;
      border-radius: 15px;
      line-height: 1.6;
      font-size: 14.5px;
    }
    .bubble table {
      width: 100%;
      border-collapse: collapse;
      margin: 10px 0;
      font-size: 13px;
    }
    .bubble th, .bubble td {
      border: 1px solid var(--border);
      padding: 7px 10px;
      text-align: left;
      vertical-align: top;
    }
    .bubble th {
      background: rgba(56, 189, 248, 0.1);
      color: var(--accent);
      font-weight: 600;
    }
    .bubble h3, .bubble h4 {
      margin: 6px 0 8px;
      font-size: 15px;
      color: #f8fafc;
    }
    .msg.user .bubble {
      background: linear-gradient(135deg, #0ea5e9, #38bdf8);
      color: var(--accent-dark);
      font-weight: 500;
      border-bottom-right-radius: 4px;
      white-space: pre-wrap;
    }
    .msg.assistant .bubble {
      background: var(--card);
      border: 1px solid var(--border);
      color: var(--text);
      border-bottom-left-radius: 4px;
    }
    .bubble p { margin: 0 0 10px; line-height: 1.62; }
    .bubble p:last-child { margin-bottom: 0; }
    .bubble ul, .bubble ol { margin: 8px 0 10px; padding-left: 22px; }
    .bubble ul:last-child, .bubble ol:last-child { margin-bottom: 0; }
    .bubble li { margin: 5px 0; line-height: 1.58; }
    .bubble code {
      background: rgba(15, 23, 42, 0.85);
      border: 1px solid var(--border);
      border-radius: 5px;
      padding: 1px 6px;
      font-size: 12.5px;
      color: var(--accent);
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
      background: rgba(56, 189, 248, 0.08);
      border: 1px solid rgba(56, 189, 248, 0.28);
      border-radius: 6px;
      padding: 3px 8px;
      font-size: 11.5px;
      color: #bae6fd;
    }
    .mode-pill {
      background: rgba(16, 185, 129, 0.12);
      border: 1px solid rgba(16, 185, 129, 0.35);
      color: #6ee7b7;
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 500;
    }
    .copy-btn {
      background: transparent;
      border: 1px solid var(--border);
      color: var(--muted);
      padding: 2px 8px;
      border-radius: 6px;
      font-size: 11px;
      cursor: pointer;
    }
    .copy-btn:hover { color: var(--text); border-color: var(--accent); }
    .turn-badge {
      background: rgba(148, 163, 184, 0.14);
      border: 1px solid var(--border);
      color: var(--muted);
      padding: 2px 7px;
      border-radius: 6px;
      font-size: 11px;
      font-weight: 600;
    }
    .quote-btn {
      background: transparent;
      border: 1px solid var(--border);
      color: #bae6fd;
      padding: 2px 8px;
      border-radius: 6px;
      font-size: 11px;
      cursor: pointer;
    }
    .quote-btn:hover { border-color: var(--accent); background: rgba(56, 189, 248, 0.1); }
    .quoted-tag {
      font-size: 11px;
      color: #bae6fd;
      background: rgba(56, 189, 248, 0.12);
      border: 1px solid rgba(56, 189, 248, 0.28);
      padding: 2px 8px;
      border-radius: 999px;
      margin-bottom: 4px;
    }
    .quote-banner {
      display: none;
      max-width: 820px;
      margin: 0 auto 8px;
      padding: 7px 12px;
      background: rgba(56, 189, 248, 0.1);
      border: 1px solid rgba(56, 189, 248, 0.35);
      border-radius: 10px;
      font-size: 12px;
      color: #e0f2fe;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
    }
    .quote-banner.open { display: flex; }
    .quote-dismiss {
      background: transparent;
      border: none;
      color: var(--muted);
      cursor: pointer;
      font-size: 14px;
      line-height: 1;
    }
    .followup-row {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      margin-top: 4px;
    }
    .followup-chip {
      background: rgba(30, 41, 59, 0.8);
      border: 1px solid rgba(56, 189, 248, 0.3);
      color: #bae6fd;
      padding: 5px 11px;
      border-radius: 999px;
      font-size: 12px;
      cursor: pointer;
      transition: background 0.15s, border-color 0.15s;
    }
    .followup-chip:hover {
      background: rgba(56, 189, 248, 0.15);
      border-color: var(--accent);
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
      max-width: 840px;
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
      max-width: 840px;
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
    .modal-backdrop {
      position: fixed;
      inset: 0;
      background: rgba(2, 6, 23, 0.75);
      display: none;
      align-items: center;
      justify-content: center;
      z-index: 50;
      padding: 16px;
    }
    .modal-backdrop.open { display: flex; }
    .modal {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 14px;
      max-width: 620px;
      width: 100%;
      padding: 20px;
      display: flex;
      flex-direction: column;
      gap: 12px;
      max-height: 82vh;
      overflow-y: auto;
    }
    .modal h3 { margin: 0; font-size: 16px; }
    .modal input {
      width: 100%;
      background: var(--bg);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px 10px;
      font-size: 13px;
    }
    .modal pre {
      background: #060a14;
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px;
      font-size: 12px;
      overflow-x: auto;
      color: #cbd5e1;
      margin: 0;
    }
    @media (max-width: 720px) { aside { display: none; } }
  </style>
</head>
<body>
  <aside>
    <div class="side-top">
      <button class="new-btn" onclick="startNewThread()">+ New Chat</button>
      <button class="upload-btn" onclick="openModal('uploadModal')">+ Upload Policy PDF</button>
    </div>
    <div class="side-label">Indexed Policies</div>
    <div
      id="policyList"
      style="display:flex;flex-direction:column;gap:3px;max-height:150px;overflow-y:auto;"
    ></div>
    <div class="side-label">Recent Conversations</div>
    <div class="thread-list" id="threadList"></div>
    <div class="side-footer" id="sysStatus">
      <span><span class="dot-ok"></span>Connecting...</span>
    </div>
  </aside>

  <div class="workspace">
    <header>
      <div class="brand">
        <span>Veritas Underwriter Workbench</span>
        <span class="badge">v0.5.0</span>
        <span class="mode-pill" id="modePill">Connecting...</span>
      </div>
      <div class="controls">
        <select id="roleKey" title="Active Role">
          <option value="clk_claimant_demo_key">Role: Claimant</option>
          <option value="uwk_underwriter_demo_key">Role: Underwriter</option>
          <option value="adk_admin_demo_key">Role: Admin</option>
        </select>
        <button class="btn-pill" onclick="openModal('llmModal')">API Key / Model</button>
        <button class="btn-pill" onclick="openModal('claimPdfModal')">Adjudicate Claim PDF</button>
        <button class="btn-pill" onclick="exportDecisionMemo()">Export Decision Memo</button>
        <button class="btn-pill" onclick="inspectAudit()">Audit Trail</button>
        <button class="btn-pill" onclick="togglePromptLibrary()">Prompt Library</button>
      </div>
    </header>

    <main id="scrollArea">
      <div class="chat-wrap" id="chatWrap"></div>
    </main>

    <footer>
      <div class="quote-banner" id="quoteBanner">
        <span id="quoteBannerText"></span>
        <button class="quote-dismiss" type="button" onclick="clearQuotedTurn()" title="Dismiss">
          ×
        </button>
      </div>
      <div class="composer">
        <textarea
          id="queryInput"
          rows="1"
          placeholder="Ask anything — general insurance questions, policy lookups, or follow-ups..."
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

  <!-- Gemini API Key / Model Modal -->
  <div
    class="modal-backdrop"
    id="llmModal"
    onclick="if(event.target===this)closeModal('llmModal')"
  >
    <div class="modal">
      <h3>Configure Gemini LLM (`GeminiAgentLLM`)</h3>
      <p style="margin:0;color:var(--muted);font-size:13px;">
        Paste a Google Gemini API key to switch from offline <code>DeterministicRuleLLM</code>
        to full natural-language reasoning (saved locally to <code>.env</code>, git-ignored).
      </p>
      <input id="geminiKeyInput" type="password" placeholder="AIzaSy..." />
      <div style="display:flex;gap:8px;justify-content:flex-end;">
        <button class="btn-pill" onclick="closeModal('llmModal')">Cancel</button>
        <button class="btn-send" style="height:36px;padding:6px 14px;" onclick="saveGeminiKey()">
          Activate Gemini
        </button>
      </div>
      <pre id="llmKeyOut" style="display:none;"></pre>
    </div>
  </div>

  <!-- Upload Policy PDF Modal -->
  <div
    class="modal-backdrop"
    id="uploadModal"
    onclick="if(event.target===this)closeModal('uploadModal')"
  >
    <div class="modal">
      <h3>Ingest Policy PDF into Live Knowledge Base</h3>
      <p style="margin:0;color:var(--muted);font-size:13px;">
        Uploads a PDF via <code>POST /v1/policies/ingest/pdf</code>, chunks sections,
        embeds vectors,
        and hot-reloads the retriever immediately.
      </p>
      <input id="pdfDocId" placeholder="Policy Code (e.g., POL-610)" />
      <input id="pdfTitle" placeholder="Policy Title (e.g., Dental & Vision Rider 2026)" />
      <input id="pdfFile" type="file" accept=".pdf,application/pdf" />
      <div style="display:flex;gap:8px;justify-content:flex-end;">
        <button class="btn-pill" onclick="closeModal('uploadModal')">Cancel</button>
        <button class="btn-send" style="height:36px;padding:6px 14px;" onclick="uploadPolicyPdf()">
          Ingest PDF
        </button>
      </div>
      <pre id="uploadOut" style="display:none;"></pre>
    </div>
  </div>

  <!-- Claim Bill PDF Adjudicator Modal -->
  <div
    class="modal-backdrop"
    id="claimPdfModal"
    onclick="if(event.target===this)closeModal('claimPdfModal')"
  >
    <div class="modal">
      <h3>Adjudicate Claim Bill / Medical Invoice PDF</h3>
      <p style="margin:0;color:var(--muted);font-size:13px;">
        Uploads a hospital invoice or claim bill PDF via
        <code>POST /v1/claims/adjudicate/pdf</code>,
        extracts line items, and computes the deterministic deduction ledger.
      </p>
      <input id="claimPdfMemberId" placeholder="Optional Member ID override (e.g., MEM-1001)" />
      <input id="claimPdfFile" type="file" accept=".pdf,application/pdf" />
      <div style="display:flex;gap:8px;justify-content:flex-end;">
        <button class="btn-pill" onclick="closeModal('claimPdfModal')">Cancel</button>
        <button
          class="btn-send"
          style="height:36px;padding:6px 14px;"
          onclick="adjudicateClaimPdf()"
        >
          Adjudicate PDF
        </button>
      </div>
      <pre id="claimPdfOut" style="display:none;"></pre>
    </div>
  </div>

  <!-- Audit Trail Modal -->
  <div
    class="modal-backdrop"
    id="auditModal"
    onclick="if(event.target===this)closeModal('auditModal')"
  >
    <div class="modal">
      <h3>Tamper-Evident HMAC-SHA256 Audit Trail</h3>
      <pre id="auditOut">Loading...</pre>
      <div style="display:flex;justify-content:flex-end;">
        <button class="btn-pill" onclick="closeModal('auditModal')">Close</button>
      </div>
    </div>
  </div>

  <script>
    const UW_KEY = "uwk_underwriter_demo_key";
    const ADMIN_KEY = "adk_admin_demo_key";
    const STORAGE_KEY = "veritas_chat_threads_v2";
    const SAMPLE_PROMPTS = [
      { cat: "Health · POL-204", text: "What is the ICU room rent limit in POL-204?" },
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
      { cat: "Home · POL-502", text: "What perils and jewelry sub-limits apply under POL-502?" },
      {
        cat: "Claim Adjudication",
        text: "Adjudicate hospitalization claim for MEM-1001 on 2026-06-15 " +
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

    function openModal(id) { document.getElementById(id).classList.add("open"); }
    function closeModal(id) { document.getElementById(id).classList.remove("open"); }

    function escapeHtml(str) {
      return str
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
    }

    function formatInlineMarkdown(str) {
      return str
        .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
        .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>")
        .replace(/`([^`]+)`/g, "<code>$1</code>");
    }

    function renderMarkdown(raw) {
      const escaped = escapeHtml(raw || "");
      const lines = escaped.split("\n");
      let html = "";
      let inList = false;
      let i = 0;

      while (i < lines.length) {
        const trimmed = lines[i].trim();

        if (
          trimmed.startsWith("|") &&
          i + 1 < lines.length &&
          /^\|[\s\-:|]+\|$/.test(lines[i + 1].trim())
        ) {
          if (inList) { html += "</ul>"; inList = false; }
          const parseRow = (row) =>
            row.replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
          const headers = parseRow(trimmed);
          html += "<table><thead><tr>";
          headers.forEach((h) => { html += `<th>${formatInlineMarkdown(h)}</th>`; });
          html += "</tr></thead><tbody>";
          i += 2;
          while (i < lines.length && lines[i].trim().startsWith("|")) {
            const cells = parseRow(lines[i].trim());
            html += "<tr>";
            cells.forEach((c) => { html += `<td>${formatInlineMarkdown(c)}</td>`; });
            html += "</tr>";
            i += 1;
          }
          html += "</tbody></table>";
          continue;
        }

        if (/^###\s+/.test(trimmed)) {
          if (inList) { html += "</ul>"; inList = false; }
          html += `<h4>${formatInlineMarkdown(trimmed.replace(/^###\s+/, ""))}</h4>`;
        } else if (/^##\s+/.test(trimmed)) {
          if (inList) { html += "</ul>"; inList = false; }
          html += `<h3>${formatInlineMarkdown(trimmed.replace(/^##\s+/, ""))}</h3>`;
        } else if (/^[-*•]\s+/.test(trimmed)) {
          if (!inList) { html += "<ul>"; inList = true; }
          html += `<li>${formatInlineMarkdown(trimmed.replace(/^[-*•]\s+/, ""))}</li>`;
        } else {
          if (inList) { html += "</ul>"; inList = false; }
          if (trimmed) html += `<p>${formatInlineMarkdown(trimmed)}</p>`;
        }
        i += 1;
      }
      if (inList) html += "</ul>";
      return html || "<p></p>";
    }

    async function refreshPolicies() {
      try {
        const res = await fetch("/v1/policies");
        const data = await res.json();
        const box = document.getElementById("policyList");
        box.innerHTML = "";
        (data.policies || []).forEach((p) => {
          const row = document.createElement("div");
          row.className = "thread-item";
          row.title = `Click to summarize all points in ${p.doc_id}`;
          row.innerHTML =
            `<span class="thread-title"><strong>${p.doc_id}</strong> · ${p.title}</span>` +
            `<span style="font-size:11px;color:var(--accent);">${p.chunk_count}c</span>`;
          row.onclick = () => {
            queryInput.value = `Summarize and cover all points in ${p.doc_id}`;
            sendMessage();
          };
          box.appendChild(row);
        });
      } catch {}
    }

    async function refreshStatus() {
      try {
        const res = await fetch("/v1/system/status");
        const data = await res.json();
        document.getElementById("sysStatus").innerHTML = `
          <span><span class="dot-ok"></span>${data.llm_mode}</span>
          <span>Embedder: ${data.embedder_mode}</span>
          <span>Indexed Chunks: ${data.chunks_indexed}</span>
        `;
        const pill = document.getElementById("modePill");
        if (pill) {
          if (data.gemini_model) {
            const nice = data.gemini_model
              .replace("gemini-", "Gemini ")
              .replace("-flash-lite", " Flash-Lite")
              .replace("-flash", " Flash");
            pill.textContent = `${nice} · Full Chat + Grounded RAG`;
          } else {
            pill.textContent = `${data.llm_mode} · Grounded RAG`;
          }
        }
      } catch {
        document.getElementById("sysStatus").textContent = "Server offline";
        const pill = document.getElementById("modePill");
        if (pill) pill.textContent = "Server offline";
      }
    }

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
        <p>
          Start with any prompt below, upload a new policy PDF,
          or ask follow-up questions in the thread.
        </p>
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
      let asstTurn = 0;
      thread.turns.forEach((turn) => {
        if (turn.role === "user") {
          appendUserBubble(turn.text, turn.quotedTurn || null);
        } else {
          asstTurn += 1;
          const target = createAssistantPlaceholder(asstTurn);
          renderResponse(target, turn.payload, false);
        }
      });
    }

    let pendingQuotedTurn = null;
    function setQuotedTurn(turnIndex, excerpt) {
      pendingQuotedTurn = { turn_index: turnIndex, excerpt };
      const banner = document.getElementById("quoteBanner");
      const txt = document.getElementById("quoteBannerText");
      if (banner && txt) {
        txt.textContent = `Replying to Turn #${turnIndex}: "${excerpt}"`;
        banner.classList.add("open");
      }
      queryInput.focus();
    }
    function clearQuotedTurn() {
      pendingQuotedTurn = null;
      const banner = document.getElementById("quoteBanner");
      if (banner) banner.classList.remove("open");
    }

    function scrollToBottom() { scrollArea.scrollTop = scrollArea.scrollHeight; }

    function handleKey(e) {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
      }
    }

    function appendUserBubble(text, quotedTurn = null) {
      const welcome = chatWrap.querySelector(".welcome");
      if (welcome) welcome.remove();
      const wrap = document.createElement("div");
      wrap.className = "msg user";
      if (quotedTurn && quotedTurn.turn_index) {
        const qt = document.createElement("span");
        qt.className = "quoted-tag";
        qt.textContent = `↪ Quoted Turn #${quotedTurn.turn_index}`;
        wrap.appendChild(qt);
      }
      const bubble = document.createElement("div");
      bubble.className = "bubble";
      bubble.textContent = text;
      wrap.appendChild(bubble);
      chatWrap.appendChild(wrap);
      scrollToBottom();
    }

    function createAssistantPlaceholder(explicitTurn = null) {
      const turnNum = explicitTurn || (chatWrap.querySelectorAll(".msg.assistant").length + 1);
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
      return { wrap, bubble, meta, turnNum };
    }

    function recordAssistantTurn(payload) {
      if (!payload || !payload.thread_id) return;
      const thread = threads.find((t) => t.id === payload.thread_id);
      if (!thread) return;
      const last = thread.turns[thread.turns.length - 1];
      if (last && last.role === "assistant") last.payload = payload;
      else thread.turns.push({ role: "assistant", payload });
      saveThreads();
    }

    function renderResponse(target, payload, persist = true) {
      document.getElementById("rawJson").textContent = JSON.stringify(payload, null, 2);
      const fa = payload.final_answer;
      const text = fa && fa.answer ? fa.answer : (payload.detail || "Request completed.");
      target.bubble.innerHTML = renderMarkdown(text);

      target.meta.innerHTML = "";
      const turnBadge = document.createElement("span");
      turnBadge.className = "turn-badge";
      turnBadge.textContent = `Turn #${target.turnNum || 1}`;
      target.meta.appendChild(turnBadge);
      if (fa && Array.isArray(fa.citations)) {
        fa.citations.forEach((c) => {
          const pill = document.createElement("span");
          pill.className = "cite-pill";
          pill.textContent = `${c.chunk_id} · ${c.section_path}`;
          target.meta.appendChild(pill);
        });
      }
      if (fa && Array.isArray(fa.critic_findings)) {
        fa.critic_findings.forEach((f) => {
          const pill = document.createElement("span");
          pill.className = "cite-pill";
          pill.style.borderColor =
            f.severity === "BLOCKER"
              ? "#ef4444"
              : f.severity === "WARNING"
                ? "#f59e0b"
                : "#38bdf8";
          pill.textContent = `[${f.severity}] ${f.rule_code}`;
          target.meta.appendChild(pill);
        });
      }
      if (payload.latency_ms !== undefined) {
        const lat = document.createElement("span");
        lat.textContent = `${payload.latency_ms} ms`;
        target.meta.appendChild(lat);
      }

      const copyBtn = document.createElement("button");
      copyBtn.className = "copy-btn";
      copyBtn.type = "button";
      copyBtn.textContent = "Copy";
      copyBtn.onclick = async () => {
        try {
          await navigator.clipboard.writeText(text);
          copyBtn.textContent = "Copied ✓";
          setTimeout(() => { copyBtn.textContent = "Copy"; }, 1400);
        } catch {}
      };
      target.meta.appendChild(copyBtn);

      const quoteBtn = document.createElement("button");
      quoteBtn.className = "quote-btn";
      quoteBtn.type = "button";
      quoteBtn.textContent = "Quote / Cross-Question";
      quoteBtn.onclick = () => {
        const cleanExcerpt = text.replace(/\s+/g, " ").trim().slice(0, 110);
        setQuotedTurn(target.turnNum || 1, cleanExcerpt);
      };
      target.meta.appendChild(quoteBtn);

      const existingFollowups = target.wrap.querySelector(".followup-row");
      if (existingFollowups) existingFollowups.remove();
      if (fa && Array.isArray(fa.suggested_followups) && fa.suggested_followups.length > 0) {
        const fRow = document.createElement("div");
        fRow.className = "followup-row";
        fa.suggested_followups.slice(0, 3).forEach((fq) => {
          const chip = document.createElement("button");
          chip.type = "button";
          chip.className = "followup-chip";
          chip.textContent = fq;
          chip.onclick = () => {
            queryInput.value = fq;
            sendMessage();
          };
          fRow.appendChild(chip);
        });
        target.wrap.appendChild(fRow);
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
      const qt = pendingQuotedTurn;
      clearQuotedTurn();
      queryInput.value = "";
      sendBtn.disabled = true;

      if (!activeThreadId) {
        activeThreadId = "thr-" + Math.random().toString(36).slice(2, 10);
        threads.unshift({ id: activeThreadId, title: q.slice(0, 42), turns: [] });
      }
      const thread = threads.find((t) => t.id === activeThreadId);
      thread.turns.push({ role: "user", text: q, quotedTurn: qt });
      saveThreads();

      appendUserBubble(q, qt);
      const target = createAssistantPlaceholder();

      try {
        const res = await fetch("/v1/query/stream", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-API-Key": document.getElementById("roleKey").value,
          },
          body: JSON.stringify({ query: q, thread_id: activeThreadId, quoted_turn: qt }),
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

    async function saveGeminiKey() {
      const key = document.getElementById("geminiKeyInput").value.trim();
      const out = document.getElementById("llmKeyOut");
      out.style.display = "block";
      out.textContent = "Activating model...";
      const res = await fetch("/v1/system/llm-key", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ api_key: key }),
      });
      const data = await res.json();
      out.textContent = JSON.stringify(data, null, 2);
      refreshStatus();
      refreshPolicies();
    }

    async function uploadPolicyPdf() {
      const docId = document.getElementById("pdfDocId").value.trim();
      const title = document.getElementById("pdfTitle").value.trim();
      const fileInput = document.getElementById("pdfFile");
      const out = document.getElementById("uploadOut");
      out.style.display = "block";
      if (!docId || !title || !fileInput.files.length) {
        out.textContent = "Please provide Policy Code, Title, and a PDF file.";
        return;
      }
      const fd = new FormData();
      fd.append("doc_id", docId);
      fd.append("title", title);
      fd.append("file", fileInput.files[0]);
      out.textContent = "Uploading and indexing...";
      const res = await fetch("/v1/policies/ingest/pdf", {
        method: "POST",
        headers: { "X-API-Key": ADMIN_KEY },
        body: fd,
      });
      const data = await res.json();
      out.textContent = JSON.stringify(data, null, 2);
      refreshStatus();
      refreshPolicies();
    }

    async function adjudicateClaimPdf() {
      const fileInput = document.getElementById("claimPdfFile");
      const memberOverride = document.getElementById("claimPdfMemberId").value.trim();
      const out = document.getElementById("claimPdfOut");
      out.style.display = "block";
      if (!fileInput.files.length) {
        out.textContent = "Please select a claim bill PDF file.";
        return;
      }
      const fd = new FormData();
      fd.append("file", fileInput.files[0]);
      if (memberOverride) fd.append("member_id", memberOverride);
      if (activeThreadId) fd.append("thread_id", activeThreadId);
      out.textContent = "Extracting line items and adjudicating claim...";
      const res = await fetch("/v1/claims/adjudicate/pdf", {
        method: "POST",
        headers: { "X-API-Key": document.getElementById("roleKey").value },
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) {
        out.textContent = JSON.stringify(data, null, 2);
        return;
      }
      out.style.display = "none";
      closeModal("claimPdfModal");

      const welcome = chatWrap.querySelector(".welcome");
      if (welcome) welcome.remove();
      const userLabel = `Adjudicate Claim PDF: ${fileInput.files[0].name}`;
      appendUserBubble(userLabel);
      if (!activeThreadId) {
        activeThreadId = data.thread_id;
        threads.unshift({ id: activeThreadId, title: userLabel.slice(0, 44), turns: [] });
      }
      const activeThread = threads.find((t) => t.id === activeThreadId);
      if (activeThread) activeThread.turns.push({ role: "user", text: userLabel });

      const target = createAssistantPlaceholder();
      const payload = {
        thread_id: data.thread_id,
        request_id: data.request_id,
        status: data.status,
        trace: ["claim_parser", "calculator", "retriever"],
        latency_ms: data.latency_ms,
        final_answer: {
          answer: data.markdown_table,
          citations: data.cited_sections || [],
          critic_findings: data.critic_findings || [],
          abstained: false,
          requires_human_approval: data.deduction_ledger.requires_human_approval,
          escalation_reasons: data.deduction_ledger.escalation_reasons || [],
          approved_payout_inr: data.deduction_ledger.approved_payout_inr,
          human_review_status: data.deduction_ledger.requires_human_approval
            ? "PENDING"
            : "NOT_REQUIRED",
        },
      };
      renderResponse(target, payload);
      rawJson.textContent = JSON.stringify(data, null, 2);
    }

    async function exportDecisionMemo() {
      if (!activeThreadId) {
        alert("Start or select a conversation thread first to export its Decision Memo.");
        return;
      }
      const apiKey = document.getElementById("roleKey").value;
      const res = await fetch(
        `/v1/threads/${encodeURIComponent(activeThreadId)}/dossier?format=markdown`,
        { headers: { "X-API-Key": apiKey } }
      );
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
        alert(`Decision Memo export blocked: ${err.detail || res.statusText}`);
        return;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `veritas-dossier-${activeThreadId}.md`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    }

    async function inspectAudit() {
      openModal("auditModal");
      const out = document.getElementById("auditOut");
      if (!activeThreadId) {
        out.textContent = "Start or select a conversation thread first to inspect its audit chain.";
        return;
      }
      out.textContent = "Fetching HMAC-SHA256 audit ledger...";
      const res = await fetch(`/v1/audit/${encodeURIComponent(activeThreadId)}`, {
        headers: { "X-API-Key": ADMIN_KEY },
      });
      const data = await res.json();
      out.textContent = JSON.stringify(data, null, 2);
    }

    renderSidebar();
    renderWelcome();
    refreshStatus();
    refreshPolicies();
  </script>
</body>
</html>
"""
