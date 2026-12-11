(() => {
  const $ = (id) => document.getElementById(id);
  const PRIO_NAME = { P1: "Critical", P2: "High", P3: "Normal", P4: "Low" };
  const PRIO_COLOR = { P1: "#B3261E", P2: "#D4590A", P3: "#E2B100", P4: "#4A78A6" };
  const CATS = ["Billing", "Bug report", "Account", "Order issue", "Feature request", "Other"];
  const TEAMS = ["Payments team", "Engineering", "Account support", "Security team", "Fulfilment team", "Product team", "General support"];
  let chart = null;
  let current = [];

  function say(text, kind) {
    const m = $("msg");
    m.textContent = text || "";
    m.className = "msg" + (kind ? " " + kind : "");
  }

  async function api(path, opts) {
    const res = await fetch(path, opts);
    let data = null;
    try { data = await res.json(); } catch (_) {}
    if (!res.ok) {
      let d = data && data.detail;
      if (Array.isArray(d)) d = d.map((x) => x.msg).join("; ");
      throw new Error(d || "Request failed (" + res.status + ")");
    }
    return data;
  }

  const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

  function fillSelect(sel, items) {
    items.forEach((v) => { const o = document.createElement("option"); o.value = v; o.textContent = v; sel.appendChild(o); });
  }

  function showResult(t) {
    $("result-empty").hidden = true;
    $("result").hidden = false;
    const p = $("r-prio");
    p.className = "tag-big p" + t.priority.slice(1);
    p.innerHTML = "<b></b><span></span>";
    p.querySelector("b").textContent = t.priority;
    p.querySelector("span").textContent = PRIO_NAME[t.priority];
    $("r-id").textContent = "Ticket #" + t.ticket_ref + (t.subject ? " · " + t.subject : "");
    $("r-cat").textContent = t.category;
    $("r-sent").textContent = t.sentiment;
    $("r-team").textContent = t.team;
    $("r-conf").textContent = "(confidence " + Math.round(t.confidence * 100) + "%)";
    $("r-signals").textContent = t.signals.length ? "Matched on: " + t.signals.join(", ") : "";
    const r = $("r-reply");
    r.value = t.reply;
    r.readOnly = true;
    $("edit-btn").textContent = "Edit";
  }

  function esc(s) { const d = document.createElement("div"); d.textContent = s; return d.innerHTML; }

  function renderRows(list) {
    current = list;
    const body = $("rows");
    body.innerHTML = list.map((t, i) =>
      `<tr data-i="${i}" tabindex="0"><td>${esc(t.ticket_ref)}</td>` +
      `<td class="txt">${esc(t.subject || t.body.slice(0, 60))}<small>${esc(t.body)}</small></td>` +
      `<td>${esc(t.category)}</td><td><span class="pill p${t.priority.slice(1)}">${t.priority}</span></td>` +
      `<td>${esc(t.sentiment)}</td><td>${esc(t.team)}</td></tr>`).join("");
    $("rows-empty").hidden = list.length > 0;
  }

  async function loadTickets() {
    const q = new URLSearchParams();
    if ($("f-cat").value) q.set("category", $("f-cat").value);
    if ($("f-prio").value) q.set("priority", $("f-prio").value);
    if ($("f-team").value) q.set("team", $("f-team").value);
    renderRows(await api("/api/tickets?" + q));
  }

  async function loadStats() {
    const s = await api("/api/stats");
    const empty = s.total === 0;
    $("chart-empty").hidden = !empty;
    $("chart").parentElement.hidden = empty;
    const urgent = (s.by_priority.P1 || 0) + (s.by_priority.P2 || 0);
    const upset = (s.by_sentiment.Angry || 0) + (s.by_sentiment.Frustrated || 0);
    $("kpis").innerHTML =
      `<div><b>${s.total}</b>tickets</div><div><b>${urgent}</b>P1 and P2</div>` +
      `<div><b>${s.total ? Math.round((upset / s.total) * 100) : 0}%</b>upset customers</div>`;
    if (empty) { if (chart) { chart.destroy(); chart = null; } return; }
    const m = s.by_category_priority;
    const data = {
      labels: CATS,
      datasets: ["P1", "P2", "P3", "P4"].map((p) => ({
        label: p + " " + PRIO_NAME[p],
        backgroundColor: PRIO_COLOR[p],
        data: CATS.map((c) => (m[c] && m[c][p]) || 0),
      })),
    };
    if (chart) { chart.data = data; chart.update(); return; }
    chart = new Chart($("chart"), {
      type: "bar",
      data,
      options: {
        indexAxis: "y",
        responsive: true,
        maintainAspectRatio: false,
        scales: { x: { stacked: true, beginAtZero: true, ticks: { precision: 0 }, title: { display: true, text: "Tickets" } }, y: { stacked: true } },
        plugins: { legend: { position: "bottom" } },
      },
    });
  }

  async function refresh() { await Promise.all([loadTickets(), loadStats()]); }

  // ---- actions
  $("ticket-text").addEventListener("input", (e) => {
    $("counter").textContent = e.target.value.length.toLocaleString() + " / 2,000 characters";
  });

  $("triage-btn").addEventListener("click", async () => {
    const text = $("ticket-text").value.trim();
    if (!text) { say("Enter the ticket text first.", "err"); return; }
    $("triage-btn").disabled = true;
    try {
      const t = await post("/api/triage", { subject: $("subject").value, text });
      showResult(t);
      say("Ticket triaged and saved.", "ok");
      await refresh();
    } catch (e) { say(e.message, "err"); }
    finally { $("triage-btn").disabled = false; }
  });

  $("sample-btn").addEventListener("click", async () => {
    $("sample-btn").disabled = true;
    try {
      const r = await api("/api/samples/load", { method: "POST" });
      say("Loaded " + r.processed + " sample tickets.", "ok");
      await refresh();
    } catch (e) { say(e.message, "err"); }
    finally { $("sample-btn").disabled = false; }
  });

  $("clear-btn").addEventListener("click", async () => {
    if (!window.confirm("Delete all stored tickets?")) return;
    try { await api("/api/tickets", { method: "DELETE" }); say("All tickets cleared.", "ok"); $("result").hidden = true; $("result-empty").hidden = false; await refresh(); }
    catch (e) { say(e.message, "err"); }
  });

  async function uploadCsv(file) {
    if (!file) return;
    if (file.size > 4_000_000) { say("That file is over 4 MB. Split it into smaller CSVs.", "err"); return; }
    try {
      const text = await file.text();
      const r = await post("/api/triage/csv", { csv: text });
      if (r.tickets.length) showResult(r.tickets[r.tickets.length - 1]);
      say("Triaged " + r.processed + " tickets" + (r.skipped ? " (" + r.skipped + " rows without a body were skipped)" : "") + ".", "ok");
      await refresh();
    } catch (e) { say(e.message, "err"); }
  }

  const dz = $("dropzone");
  dz.addEventListener("click", () => $("csv-file").click());
  dz.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("csv-file").click(); } });
  $("csv-file").addEventListener("change", (e) => { uploadCsv(e.target.files[0]); e.target.value = ""; });
  ["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("over"); }));
  dz.addEventListener("drop", (e) => uploadCsv(e.dataTransfer.files[0]));

  $("copy-btn").addEventListener("click", async () => {
    const r = $("r-reply");
    try { await navigator.clipboard.writeText(r.value); }
    catch (_) { r.select(); document.execCommand("copy"); }
    say("Reply copied.", "ok");
  });
  $("edit-btn").addEventListener("click", () => {
    const r = $("r-reply");
    r.readOnly = !r.readOnly;
    $("edit-btn").textContent = r.readOnly ? "Edit" : "Done";
    if (!r.readOnly) r.focus();
  });

  fillSelect($("f-cat"), CATS);
  fillSelect($("f-prio"), ["P1", "P2", "P3", "P4"]);
  fillSelect($("f-team"), TEAMS);
  ["f-cat", "f-prio", "f-team"].forEach((id) => $(id).addEventListener("change", loadTickets));

  $("rows").addEventListener("click", (e) => {
    const tr = e.target.closest("tr");
    if (!tr) return;
    document.querySelectorAll("#rows tr.sel").forEach((x) => x.classList.remove("sel"));
    tr.classList.add("sel");
    showResult(current[+tr.dataset.i]);
    window.scrollTo({ top: 0, behavior: "smooth" });
  });
  $("rows").addEventListener("keydown", (e) => { if (e.key === "Enter") e.target.closest("tr")?.click(); });

  refresh().catch((e) => say(e.message, "err"));
})();
