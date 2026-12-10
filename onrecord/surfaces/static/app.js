// Progressive enhancement: stream the answer (SSE), rate without reload, copy a note with its links.
const form = document.querySelector("form.ask");
const steps = document.querySelector(".steps");
const failed = document.querySelector(".failed");
const answer = document.getElementById("answer");

if (form && window.EventSource) {
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = form.q.value.trim();
    if (!q) return;
    const button = form.querySelector("button");
    button.disabled = true;
    failed.hidden = true;
    answer.innerHTML = "";
    steps.hidden = false;
    steps.querySelectorAll("li").forEach((li) => li.classList.remove("done"));
    const es = new EventSource(form.dataset.stream + "?q=" + encodeURIComponent(q));
    const end = () => { es.close(); button.disabled = false; };
    es.addEventListener("step", (ev) => {
      const li = steps.querySelector(`[data-step="${JSON.parse(ev.data)}"]`);
      if (li) li.classList.add("done");
    });
    es.addEventListener("done", (ev) => {  // R12: on a phone the answer, not the box, fills the screen
      answer.innerHTML = JSON.parse(ev.data); steps.hidden = true; end(); answer.scrollIntoView({ block: "start" });
    });
    es.addEventListener("failed", (ev) => { failed.textContent = JSON.parse(ev.data); failed.hidden = false; end(); });
    es.onerror = () => { if (es.readyState === EventSource.CLOSED) return; failed.textContent = "Connection lost. Ask again."; failed.hidden = false; end(); };
  });
  document.querySelector("form.examples").addEventListener("submit", (e) => {  // an example goes through the stream too
    e.preventDefault();
    form.q.value = e.submitter.value;
    form.requestSubmit();
    form.scrollIntoView();
  });
  document.addEventListener("submit", (e) => {  // "Our analysis" under an answer: asked through the stream too
    if (!e.target.closest("form.more")) return;
    e.preventDefault();
    form.q.value = e.submitter.value;
    form.requestSubmit();
  });
}

document.addEventListener("submit", async (e) => {
  const f = e.target.closest("form.rate");
  if (!f) return;
  e.preventDefault();
  const b = e.submitter;
  const r = await fetch(f.action, { method: "POST", body: new URLSearchParams({ rating: b.value }) });
  if (r.ok) f.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
});

document.addEventListener("click", async (e) => {  // F17: the positions as a Markdown table
  const a = e.target.closest("a[data-table]");
  if (!a || !navigator.clipboard) return;
  e.preventDefault();
  await navigator.clipboard.writeText(document.getElementById("table-" + a.dataset.table).content.textContent);
  a.textContent = "Copied (Markdown)";
});

document.addEventListener("click", async (e) => {
  const a = e.target.closest("a[data-note]");
  if (!a || !window.ClipboardItem) return;
  e.preventDefault();
  const html = document.getElementById("note-" + a.dataset.note).innerHTML;
  const text = new DOMParser().parseFromString(html, "text/html").body.innerText;
  await navigator.clipboard.write([new ClipboardItem({
    "text/html": new Blob([html], { type: "text/html" }), "text/plain": new Blob([text], { type: "text/plain" }) })]);
  a.textContent = "Copied, with sources";
});

// Replay: frames arrive one instant at a time; nothing later is sent before its time.
const replay = document.querySelector("form.replay");
if (replay && window.EventSource) {
  const clock = document.querySelector("[data-clock]"), now = document.querySelector("[data-price]");
  const peak = document.querySelector("[data-peak]"), scale = document.querySelector("[data-scale]");
  const feed = document.querySelector(".feed"), line = document.querySelector(".spark polyline");
  const failed = document.querySelector(".failed");
  let es;
  replay.addEventListener("submit", (e) => {
    e.preventDefault();
    if (es) es.close();
    feed.innerHTML = ""; peak.textContent = ""; failed.hidden = true;
    const pts = [], button = replay.querySelector("button");
    button.disabled = true;
    const pause = new URLSearchParams(location.search).get("pause");
    es = new EventSource(replay.dataset.stream + "?day=" + encodeURIComponent(replay.day.value) + (pause ? "&pause=" + encodeURIComponent(pause) : ""));
    const end = () => { es.close(); button.disabled = false; };
    es.addEventListener("frame", (ev) => {
      const f = JSON.parse(ev.data);
      clock.textContent = f.time;
      for (const p of f.prices) {
        if (!pts.length || p.price > Math.max(...pts)) peak.textContent = `Highest so far: ${p.text}, quarter-hour of ${p.time}`;
        pts.push(p.price); now.textContent = `quarter-hour of ${p.time}: ${p.text}`;
      }
      const max = Math.max(500, ...pts), min = Math.min(0, ...pts);
      scale.textContent = `Imbalance price, measured: 00:00 (left) to 24:00 (right), Belgian time; bottom ${Math.round(min).toLocaleString("en")} EUR/MWh, top ${Math.round(max).toLocaleString("en")} EUR/MWh.`;
      line.setAttribute("points", pts.map((v, i) => `${i * 10},${150 - (140 * (v - min)) / (max - min)}`).join(" "));
      for (const it of f.items) {
        const li = document.createElement("li");
        li.className = it.alert ? "alert" : it.kind;
        const t = document.createElement("time"); t.textContent = it.time;
        const s = document.createElement("span"); s.textContent = (it.alert ? "Alert: " : "") + it.text + " ";
        if (it.url) { const a = document.createElement("a"); a.href = it.url; a.textContent = it.source; s.append(a); }
        li.append(t, s); feed.prepend(li);
      }
    });
    es.addEventListener("end", end);
    es.onerror = () => { if (es.readyState === EventSource.CLOSED) return; failed.textContent = "Replay stopped: connection lost."; failed.hidden = false; end(); };
  });
  if (new URLSearchParams(location.search).has("play")) replay.requestSubmit();  // a shareable link starts playing
}
