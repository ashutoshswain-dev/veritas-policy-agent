from __future__ import annotations

UNDERWRITER_WORKBENCH_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Veritas — Underwriter Adjudication Workbench</title>
  <style>
    :root {
      --bg: #0f172a;
      --panel: #1e293b;
      --border: #334155;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --ok: #22c55e;
      --warn: #f59e0b;
      --bad: #ef4444;
    }
    * { box-sizing: border-box; font-family: ui-sans-serif, system-ui, -apple-system, sans-serif; }
    body { margin: 0; background: var(--bg); color: var(--text); padding: 24px; }
    .container { max-width: 1120px; margin: 0 auto; display: grid; gap: 20px; }
    header { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border); padding-bottom: 14px; }
    h1 { margin: 0; font-size: 1.35rem; }
    .badge { padding: 4px 10px; border-radius: 999px; font-size: 0.78rem; font-weight: 600; background: #0f766e; color: #ccfbf1; }
    .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }
    @media (max-width: 820px) { .grid-2 { grid-template-columns: 1fr; } }
    .card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 16px; display: grid; gap: 12px; }
    .card h2 { margin: 0; font-size: 1rem; color: var(--accent); }
    label { font-size: 0.82rem; color: var(--muted); display: grid; gap: 4px; }
    input, textarea, select { width: 100%; background: #0f172a; color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 8px 10px; font-size: 0.9rem; }
    button { background: var(--accent); color: #082f49; border: none; border-radius: 6px; padding: 9px 14px; font-weight: 700; cursor: pointer; }
    button.approve { background: var(--ok); color: #052e16; }
    button.reject { background: var(--bad); color: #fff; }
    button.secondary { background: #334155; color: var(--text); }
    .row { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
    pre { margin: 0; background: #0b1120; border: 1px solid var(--border); border-radius: 8px; padding: 12px; font-size: 0.8rem; overflow-x: auto; white-space: pre-wrap; }
    .status-PENDING_APPROVAL { color: var(--warn); font-weight: 700; }
    .status-COMPLETED { color: var(--ok); font-weight: 700; }
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>Veritas Policy &amp; Compliance Adjudication Workbench</h1>
        <small style="color: var(--muted)">LangGraph HITL + Hybrid RRF RAG + MCP v2 Deterministic Tools</small>
      </div>
      <span class="badge">v0.4.0 Enterprise</span>
    </header>

    <div class="grid-2">
      <section class="card">
        <h2>1. Submit Claim or Policy Query (Live SSE)</h2>
        <label>API Key
          <select id="apiKey">
            <option value="clk_claimant_demo_key">Claimant Key (clk_claimant_demo_key)</option>
            <option value="uwk_underwriter_demo_key">Underwriter Key (uwk_underwriter_demo_key)</option>
            <option value="adk_admin_demo_key">Admin Key (adk_admin_demo_key)</option>
          </select>
        </label>
        <label>Thread ID (optional)
          <input id="threadId" placeholder="e.g. claim-uw-101" />
        </label>
        <label>Query / Claim Scenario
          <textarea id="queryInput" rows="3">Adjudicate hospitalization claim for MEM-1002 on 2026-06-01 for INR 250000</textarea>
        </label>
        <div class="row">
          <button onclick="runStream()">Run with Live SSE</button>
          <button class="secondary" onclick="presetHighValue()">Preset: High-Value HITL</button>
          <button class="secondary" onclick="presetQa()">Preset: Policy Q&amp;A</button>
        </div>
        <div id="streamLog"></div>
      </section>

      <section class="card">
        <h2>2. Underwriter HITL Review &amp; Audit Trail</h2>
        <label>Target Thread ID
          <input id="reviewThreadId" placeholder="Paste or use thread ID from left" />
        </label>
        <label>Reviewer Name
          <input id="reviewer" value="Priya Menon, Sr. Underwriter" />
        </label>
        <label>Reviewer Notes
          <input id="notes" value="Verified itemized hospital bill and discharge summary." />
        </label>
        <div class="row">
          <button class="approve" onclick="decideThread(true)">Approve Payout</button>
          <button class="reject" onclick="decideThread(false)">Reject Claim</button>
          <button class="secondary" onclick="inspectThread()">Inspect Thread</button>
          <button class="secondary" onclick="inspectAudit()">View Audit Trail</button>
        </div>
        <div id="threadStatus"></div>
      </section>
    </div>

    <section class="card">
      <h2>3. Response &amp; Audit Output</h2>
      <pre id="outputBox">Ready. Submit a query or inspect a thread.</pre>
    </section>
  </div>

  <script>
    const UW_KEY = "uwk_underwriter_demo_key";
    const ADMIN_KEY = "adk_admin_demo_key";

    function presetHighValue() {
      document.getElementById("threadId").value = "claim-hitl-" + Math.floor(Math.random() * 900 + 100);
      document.getElementById("queryInput").value =
        "Adjudicate hospitalization claim for MEM-1002 on 2026-06-01 for INR 250000";
    }
    function presetQa() {
      document.getElementById("threadId").value = "";
      document.getElementById("queryInput").value =
        "What is the ICU room rent limit in POL-204?";
    }
    function setOut(obj) {
      document.getElementById("outputBox").textContent =
        typeof obj === "string" ? obj : JSON.stringify(obj, null, 2);
    }

    async function runStream() {
      const apiKey = document.getElementById("apiKey").value;
      const rawTid = document.getElementById("threadId").value.trim();
      const query = document.getElementById("queryInput").value;
      const body = { query };
      if (rawTid) body.thread_id = rawTid;

      document.getElementById("streamLog").innerHTML = "<small>Streaming nodes...</small>";
      const res = await fetch("/v1/query/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-API-Key": apiKey },
        body: JSON.stringify(body),
      });
      const text = await res.text();
      const blocks = text.split("\\n\\n").filter(Boolean);
      const nodes = [];
      let finalPayload = null;

      for (const b of blocks) {
        const lines = b.split("\\n");
        const ev = (lines[0] || "").replace("event: ", "");
        const dataLine = (lines[1] || "").replace("data: ", "");
        try {
          const parsed = JSON.parse(dataLine);
          if (ev === "node") nodes.push(parsed.node);
          if (ev === "final") finalPayload = parsed;
        } catch (_) {}
      }

      if (finalPayload && finalPayload.thread_id) {
        document.getElementById("reviewThreadId").value = finalPayload.thread_id;
        document.getElementById("threadStatus").innerHTML =
          `Thread <b>${finalPayload.thread_id}</b>: <span class="status-${finalPayload.status}">${finalPayload.status}</span>`;
      }
      document.getElementById("streamLog").innerHTML =
        `<small>Trace: <b>${nodes.join(" -> ") || "none"}</b></small>`;
      setOut(finalPayload || text);
    }

    async function decideThread(approved) {
      const tid = document.getElementById("reviewThreadId").value.trim();
      if (!tid) return setOut("Enter a Target Thread ID first.");
      const res = await fetch(`/v1/threads/${encodeURIComponent(tid)}/approve`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Key": UW_KEY,
          "Idempotency-Key": "ui-" + Date.now() + "-" + (approved ? "app" : "rej"),
        },
        body: JSON.stringify({
          approved,
          reviewer: document.getElementById("reviewer").value,
          notes: document.getElementById("notes").value,
        }),
      });
      const data = await res.json();
      document.getElementById("threadStatus").innerHTML =
        `Thread <b>${tid}</b>: <span class="status-${data.status || "COMPLETED"}">${data.status || res.status}</span>`;
      setOut(data);
    }

    async function inspectThread() {
      const tid = document.getElementById("reviewThreadId").value.trim();
      if (!tid) return setOut("Enter a Target Thread ID first.");
      const res = await fetch(`/v1/threads/${encodeURIComponent(tid)}`, {
        headers: { "X-API-Key": UW_KEY },
      });
      setOut(await res.json());
    }

    async function inspectAudit() {
      const tid = document.getElementById("reviewThreadId").value.trim();
      if (!tid) return setOut("Enter a Target Thread ID first.");
      const res = await fetch(`/v1/audit/${encodeURIComponent(tid)}`, {
        headers: { "X-API-Key": ADMIN_KEY },
      });
      setOut(await res.json());
    }
  </script>
</body>
</html>
"""
