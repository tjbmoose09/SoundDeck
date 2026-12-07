"use strict";
(() => {
  const labels = {youtube:"YouTube Music", soundcloud:"SoundCloud", video:"YouTube"};
  const mode = $("#music-source"), list = $("#music-results"), summary = $("#music-summary"), jobText = $("#music-job");
  let busy = false, checking = false, pending = false, searchVersion = 0, sourceVersion = 0;
  try {
    const saved = localStorage.getItem("sounddeck-music-source");
    if (["auto","index","youtube","soundcloud"].includes(saved)) mode.value = saved;
  } catch {}
  const request = (action, fields = {}, timeout = 6000) => api("/api/music", {action, ...fields}, false, timeout);
  function setPending(value) {
    pending = value;
    for (const button of list.querySelectorAll("button")) button.disabled = value;
  }
  async function sources() {
    const version = ++sourceVersion;
    try {
      const state = await request("sources");
      if (version !== sourceVersion) return;
      const names = state.players.map(id => labels[id]).join(" and ");
      $("#music-detected").textContent = (names ? "Open on PC · " + names : "Auto searches both music services") + "  ·  " + state.count + " indexed items";
    } catch (err) { if (version === sourceVersion) $("#music-detected").textContent = err.message; }
  }
  async function checkJob() {
    if (checking || document.hidden || $("#music").hidden) return;
    checking = true;
    try {
      const job = await request("status");
      setPending(Boolean(job.pending));
      if (job.message) jobText.textContent = job.message;
    } catch (err) { jobText.textContent = err.message; }
    finally { checking = false; }
  }
  async function play(id) {
    if (pending) return;
    setPending(true);
    try {
      const job = await request("play", {id});
      jobText.textContent = job.message;
    } catch (err) { jobText.textContent = err.message; setPending(false); }
    await checkJob();
  }
  function show(rows) {
    list.replaceChildren();
    for (const track of rows) {
      const item = document.createElement("li"), info = document.createElement("div");
      const title = document.createElement("span"), detail = document.createElement("span"), button = document.createElement("button");
      title.className = "song-title"; title.textContent = track.title;
      detail.className = "song-detail"; detail.textContent = [track.artist, labels[track.provider], track.duration].filter(Boolean).join(" · ");
      button.className = "secondary track-play"; button.type = "button"; button.textContent = "▶ Play";
      button.setAttribute("aria-label", "Play " + track.title + " on " + labels[track.provider]);
      button.disabled = pending;
      button.onclick = () => {
        if (track.provider === "video") {
          $("#show-youtube").click();
          document.dispatchEvent(new CustomEvent("sounddeck-open-video", {detail: track.id}));
        } else play(track.id);
      };
      info.append(title, detail); item.append(info, button); list.append(item);
    }
  }
  async function search(event) {
    event?.preventDefault();
    const query = $("#music-query").value.trim();
    if (!query) return;
    const version = ++searchVersion;
    busy = true; $("#music-search").disabled = true; summary.textContent = "Searching…"; show([]);
    try {
      const result = await request("search", {query, provider:mode.value}, 27000);
      if (version !== searchVersion) return;
      show(result.rows);
      const where = result.sources.map(id => labels[id]).join(" and ") || "local index";
      summary.textContent = [result.rows.length ? result.rows.length + " matches · " + where : "No matches in " + where + ".", ...result.warnings].join(" ");
      sources();
    } catch (err) { if (version === searchVersion) summary.textContent = err.message; }
    finally { if (version === searchVersion) { busy = false; $("#music-search").disabled = false; } }
  }
  $("#music-form").onsubmit = search;
  mode.onchange = () => {
    try { localStorage.setItem("sounddeck-music-source", mode.value); } catch {}
    if ($("#music-query").value.trim()) search();
    else if (!busy) { show([]); summary.textContent = ""; }
  };
  document.addEventListener("sounddeck-view", e => { if (e.detail === "music") { sources(); checkJob(); } });
  setInterval(() => { if (pending) checkJob(); }, 850);
  document.addEventListener("visibilitychange", () => { if (!document.hidden && !$("#music").hidden) { sources(); checkJob(); } });
})();
