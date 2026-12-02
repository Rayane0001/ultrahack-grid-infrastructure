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
    es.addEventListener("done", (ev) => { answer.innerHTML = JSON.parse(ev.data); steps.hidden = true; end(); });
    es.addEventListener("failed", (ev) => { failed.textContent = JSON.parse(ev.data); failed.hidden = false; end(); });
    es.onerror = () => { if (es.readyState === EventSource.CLOSED) return; failed.textContent = "Connection lost. Ask again."; failed.hidden = false; end(); };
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
