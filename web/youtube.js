"use strict";
(() => {
  const form = $("#video-form"), input = $("#video-query"), feedback = $("#video-feedback");
  const results = $("#video-results"), stage = $("#video-stage"), target = $("#video-target");
  const request = (action, fields = {}, timeout = 8000) => api("/api/music", {action, ...fields}, false, timeout);
  const isLink = text => /^(?:[a-z][a-z\d+.-]*:\/\/|(?:[\w-]+\.)*(?:youtube(?:-nocookie)?\.com|youtu\.be)(?:[/?#:]|$))/i.test(text);
  let version = 0, receiving = false, sending = false;

  function here() {
    return desktop || target.value === "here";
  }
  function closeVideo() {
    $("#video-frame").replaceChildren();
    stage.hidden = true;
    $("#video-external").removeAttribute("href");
  }
  function showVideo(video) {
    if (!/^[\w-]{11}$/.test(video.videoId)) return;
    const embed = new URL("https://www.youtube-nocookie.com/embed/" + video.videoId);
    embed.searchParams.set("autoplay", "1");
    embed.searchParams.set("playsinline", "1");
    const watch = new URL("https://www.youtube.com/watch");
    watch.searchParams.set("v", video.videoId);
    if (Number.isInteger(video.start) && video.start > 0) {
      embed.searchParams.set("start", video.start);
      watch.searchParams.set("t", video.start + "s");
    }
    const player = document.createElement("iframe");
    player.title = video.title;
    player.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
    player.allowFullscreen = true;
    player.referrerPolicy = "strict-origin-when-cross-origin";
    player.src = embed.href;
    $("#video-frame").replaceChildren(player);
    $("#video-title").textContent = video.title;
    $("#video-external").href = watch.href;
    stage.hidden = false;
    stage.scrollIntoView({block:"nearest"});
  }
  function resultButtons() {
    $("#video-submit").disabled = sending;
    target.disabled = sending;
    for (const button of results.querySelectorAll("button")) {
      button.textContent = here() ? "Watch here" : "Play on PC";
      button.disabled = sending;
    }
  }
  async function openVideo(fields) {
    if (sending) return;
    const turn = ++version, local = here();
    sending = true;
    resultButtons();
    feedback.textContent = local ? "Loading video…" : "Sending to host PC…";
    try {
      if (local) {
        const video = await request("video", fields);
        if (turn !== version) return;
        showVideo(video);
        feedback.textContent = "";
      } else {
        const job = await request("send-video", fields);
        if (turn !== version) return;
        closeVideo();
        feedback.textContent = job.message;
        let status = job;
        while (turn === version && status.pending && status.id === job.id) {
          await new Promise(resolve => setTimeout(resolve, 850));
          if (turn !== version) return;
          status = await request("status");
        }
        if (turn === version && status.id === job.id) feedback.textContent = status.message;
      }
    } catch (err) { if (turn === version) feedback.textContent = err.message; }
    finally { sending = false; resultButtons(); }
  }
  function showResults(rows) {
    results.replaceChildren();
    for (const row of rows) {
      const item = document.createElement("li"), info = document.createElement("div");
      const title = document.createElement("strong"), details = document.createElement("span");
      title.className = "song-title"; title.textContent = row.title;
      details.className = "song-detail"; details.textContent = [row.artist,row.duration].filter(Boolean).join(" · ");
      info.append(title, details);
      const button = document.createElement("button");
      button.type = "button"; button.className = "secondary";
      button.onclick = () => openVideo({id:row.id});
      item.append(info, button); results.append(item);
    }
    resultButtons();
  }
  form.onsubmit = async e => {
    e.preventDefault();
    const query = input.value.trim();
    if (!query) return;
    if (isLink(query)) {
      await openVideo({url:query});
      return;
    }
    const turn = ++version;
    results.replaceChildren();
    if (query.length > 160) { feedback.textContent = "Use up to 160 characters for a search."; return; }
    feedback.textContent = "Searching YouTube…";
    try {
      const found = await request("search", {query, provider:"video"}, 20000);
      if (turn !== version) return;
      showResults(found.rows);
      feedback.textContent = [found.rows.length ? found.rows.length + " videos" : "No videos found.", ...found.warnings].join(" ");
    } catch (err) { if (turn === version) feedback.textContent = err.message; }
  };
  input.oninput = () => { $("#video-submit").textContent = isLink(input.value.trim()) ? "Load video" : "Search"; };
  target.onchange = resultButtons;
  $("#video-close").onclick = closeVideo;
  async function receive() {
    if (!desktop || receiving || document.hidden || locked.open) return;
    receiving = true;
    try {
      const {video} = await request("host-video");
      if (video) {
        ++version;
        $("#show-youtube").click();
        showVideo(video);
        feedback.textContent = "Video received from your controller.";
      }
    } catch { /* The next desktop refresh retries pending deliveries. */ }
    finally { receiving = false; }
  }
  function access() {
    $("#video-target-field").hidden = desktop;
    resultButtons();
    if (desktop) receive();
  }
  document.addEventListener("sounddeck-host-video", receive);
  document.addEventListener("sounddeck-access", access);
  document.addEventListener("sounddeck-open-video", e => openVideo({id:e.detail}));
  document.addEventListener("sounddeck-unpaired", () => { ++version; closeVideo(); results.replaceChildren(); feedback.textContent = ""; });
  if (desktop || state) access();
})();
