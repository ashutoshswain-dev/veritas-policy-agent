from __future__ import annotations

UNDERWRITER_WORKBENCH_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Veritas Underwriter Workbench</title>
  <style>
    body {
      font-family: sans-serif;
      background: #0f172a;
      color: #f8fafc;
      margin: 24px;
    }
    .box { max-width: 980px; margin: 0 auto; display: grid; gap: 16px; }
    .card {
      background: #1e293b;
      border: 1px solid #334155;
      border-radius: 8px;
      padding: 16px;
    }
    input, textarea, select {
      width: 100%;
      margin: 6px 0 12px;
      padding: 8px;
      background: #0f172a;
      color: #f8fafc;
      border: 1px solid #334155;
      border-radius: 6px;
    }
    button {
      padding: 8px 14px;
      border: 0;
      border-radius: 6px;
      font-weight: 700;
      cursor: pointer;
      margin-right: 8px;
      background: #38bdf8;
      color: #082f49;
    }
    pre {
      background: #0b1120;
      padding: 12px;
      border-radius: 6px;
      overflow-x: auto;
      white-space: pre-wrap;
    }
  </style>
</head>
<body>
  <div class="box">
    <div class="card">
      <h2>Veritas Underwriter Workbench</h2>
      <select id="k">
        <option value="clk_claimant_demo_key">Claimant</option>
        <option value="uwk_underwriter_demo_key">Underwriter</option>
        <option value="adk_admin_demo_key">Admin</option>
      </select>
      <input id="t" placeholder="Thread ID (optional)" />
      <textarea id="q" rows="2">Adjudicate claim for MEM-1002 on 2026-06-01 for INR 250000</textarea>
      <button onclick="runQ()">Submit (SSE)</button>
      <button onclick="act(true)">Approve</button>
      <button onclick="act(false)">Reject</button>
    </div>
    <div class="card"><pre id="out">Ready.</pre></div>
  </div>
  <script>
    const UW = "uwk_underwriter_demo_key";
    function show(x) {
      const el = document.getElementById("out");
      el.textContent = typeof x === "string" ? x : JSON.stringify(x, null, 2);
    }
    async function runQ() {
      const body = { query: document.getElementById("q").value };
      const tid = document.getElementById("t").value.trim();
      if (tid) body.thread_id = tid;
      const r = await fetch("/v1/query/stream", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Key": document.getElementById("k").value,
        },
        body: JSON.stringify(body),
      });
      const txt = await r.text();
      const parts = txt
        .split("\n\n")
        .map((p) => p.split("\n")[1]?.replace("data: ", ""))
        .filter(Boolean);
      const last = parts.length ? JSON.parse(parts[parts.length - 1]) : null;
      if (last && last.thread_id) document.getElementById("t").value = last.thread_id;
      show(last || txt);
    }
    async function act(approved) {
      const tid = document.getElementById("t").value.trim();
      if (!tid) return show("Missing thread_id");
      const url = "/v1/threads/" + encodeURIComponent(tid) + "/approve";
      const r = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-API-Key": UW },
        body: JSON.stringify({ approved, reviewer: "Underwriter" }),
      });
      show(await r.json());
    }
  </script>
</body>
</html>
"""
