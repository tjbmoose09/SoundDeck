"use strict";
(() => {
  const panel = $("#remote"), tabs = $("#remote-tabs"), track = $("#remote-track");
  const seek = $("#remote-seek"), speed = $("#remote-rate"), volume = $("#remote-volume");
  const buttons = [...panel.querySelectorAll("[data-command], [data-step]")];
  let players = [], selected = null, current = null, editing = null, volumeEdit = null;
  let fetching = false, sending = false, generation = 0, signature = "";
  let coverToken = null, coverUrl = null;
  const visible = () => !panel.hidden && !locked.open && !document.hidden && !window.soundDeckIdle;
  const time = seconds => {
    const s = Math.floor(seconds || 0), h = Math.floor(s / 3600);
    return (h ? h + ":" : "") + String(Math.floor(s / 60) % 60).padStart(h ? 2 : 1, "0") +
      ":" + String(s % 60).padStart(2, "0");
  };
  function error(text = "") {
    $("#remote-error").textContent = text;
    $("#remote-error").hidden = !text;
  }

  async function artwork(token) {
    if (coverToken === token) return;
    const image = $("#remote-art");
    if (coverUrl) URL.revokeObjectURL(coverUrl);
    coverUrl = null;
    coverToken = token;
    image.hidden = true;
    image.removeAttribute("src");
    if (!token) return;
    try {
      const blob = await api("/api/artwork/" + token, null, true, 6500);
      if (token === coverToken) {
        coverUrl = URL.createObjectURL(blob);
        image.src = coverUrl;
        image.hidden = false;
      }
    } catch { /* Optional artwork. Keep the local sleeve when a player has no image. */ }
  }

  function drawTabs() {
    tabs.hidden = players.length === 0;
    const next = JSON.stringify(players.map(p => [p.source, p.app]));
    const changed = signature !== next;
    if (changed) {
      signature = next;
      tabs.replaceChildren();
      const counts = new Map();
      for (const player of players) {
        const btn = document.createElement("button");
        btn.className = "secondary";
        const n = (counts.get(player.app) || 0) + 1;
        counts.set(player.app, n);
        btn.textContent = player.app + (n > 1 ? " " + n : "");
        btn.onclick = () => {
          if (sending) return;
          selected = player.source;
          editing = null;
          error();
          draw();
        };
        tabs.append(btn);
      }
    }
    players.forEach((p, i) => {
      const button = tabs.children[i];
      button.setAttribute("aria-pressed", String(selected === p.source));
      button.classList.toggle("running", p.playing);
      button.title = [p.app, p.title, p.status].join(" · ");
      button.setAttribute("aria-label", button.title);
      if (changed && selected === p.source) tabs.scrollLeft = Math.max(0, button.offsetLeft - tabs.offsetLeft - 5);
      button.disabled = sending;
    });
  }

  function draw(unavailable = false, partial = false) {
    drawTabs();
    const item = current = players.find(p => p.source === selected);
    const count = players.length;
    $("#remote-count").textContent = (count === 1 ? "1 player" : count + " players") +
      (partial ? " · Some apps did not respond" : " · Updates automatically");
    track.hidden = !item;
    $("#remote-empty").hidden = Boolean(item);
    $("#remote-empty").textContent = unavailable ? "Media controls are unavailable on this host." :
      count ? "The selected player closed. Choose a player above." :
      "Start music or a video on your computer. Apps that share media controls will appear here.";
    artwork(item?.artwork || null);
    if (!item) { editing = null; return; }
    track.classList.toggle("is-playing", item.playing);
    $("#remote-status").textContent = [item.app, item.status, types[item.kind]].filter(Boolean).join(" · ");
    $("#remote-title").textContent = item.title;
    $("#remote-credit").textContent = [item.artist || item.subtitle, item.album].filter(Boolean).join(" · ");
    const controls = item.controls;
    if (editing && (editing.track !== item.track || editing.source !== item.source)) editing = null;
    $("#remote-timeline").hidden = !item.duration;
    if (!editing) {
      seek.min = item.minSeek || 0;
      seek.max = item.maxSeek || item.duration || 1;
      seek.value = item.position || 0;
      readTime();
    }
    $("#remote-duration").textContent = time(item.duration);
    seek.disabled = sending || !controls.seek;
    for (const button of buttons) {
      const cmd = button.dataset.command || "seek";
      button.disabled = sending || !controls[cmd];
      button.hidden = !controls[cmd] && !["previous", "playPause", "next"].includes(cmd);
      if (cmd === "playPause") button.setAttribute("aria-label", item.playing ? "Pause" : "Play");
      if (cmd === "shuffle") button.setAttribute("aria-pressed", String(Boolean(item.shuffle)));
      if (cmd === "repeat") {
        button.textContent = "Repeat " + (item.repeat || "off");
        button.setAttribute("aria-pressed", String(item.repeat !== "off"));
      }
    }
    speed.parentElement.hidden = !controls.rate;
    speed.disabled = sending || !controls.rate;
    if (controls.rate && document.activeElement !== speed) {
      const rates = [...new Set([.5, .75, 1, 1.25, 1.5, 1.75, 2, item.rate])]
        .filter(r => r >= (item.minRate ?? .25) && r <= (item.maxRate ?? 4)).sort((a,b) => a-b);
      if (speed.dataset.rates !== rates.join()) {
        speed.dataset.rates = rates.join();
        speed.replaceChildren(...rates.map(r => new Option(r + "×", r)));
      }
      speed.value = item.rate;
    }
  }

  async function sync() {
    if (!visible() || sending || fetching) return;
    const before = generation;
    fetching = true;
    try {
      const data = await api("/api/remote", null, false, 5500);
      if (before !== generation || !visible()) return;
      players = data.sessions;
      // Choose automatically only on first discovery. Never redirect a stale tap.
      if (!selected) selected = (players.find(p => p.playing) || players[0])?.source;
      draw(data.unavailable, data.partial);
    } catch (err) {
      if (before !== generation || !visible()) return;
      if (err.status === 401) lockBrowser();
      else {
        players = [];
        draw(true);
        $("#remote-count").textContent = "Reconnecting…";
      }
    } finally {
      fetching = false;
      if (before !== generation) sync();
    }
  }

  async function command(action, value, target = current) {
    if (!target || !visible() || sending || !target.controls[action]) return;
    sending = true;
    ++generation;
    error();
    draw();
    try {
      await api("/api/remote", {source:target.source, track:target.track, action, value}, false, 5500);
    } catch (err) {
      if (err.status === 401) lockBrowser();
      else error(err.status ? err.message : "Player did not respond. Check playback before retrying.");
    } finally {
      sending = false;
      draw();
      sync();
    }
  }

  function readTime() {
    $("#remote-time").textContent = time(seek.value);
    seek.setAttribute("aria-valuetext", time(seek.value) + " of " + time(current?.duration));
  }
  seek.oninput = () => { editing ??= current; readTime(); };
  seek.onchange = () => {
    const target = editing;
    editing = null;
    if (target) command("seek", Number(seek.value), target);
  };
  seek.onpointercancel = () => { editing = null; draw(); };
  speed.onchange = () => command("rate", Number(speed.value));
  for (const button of buttons) {
    button.onclick = () => {
      if (!current) return;
      const cmd = button.dataset.command;
      if (cmd === "shuffle") command(cmd, !current.shuffle);
      else if (cmd === "repeat") command(cmd, ({off:"all", all:"one", one:"off"})[current.repeat]);
      else if (button.dataset.step) command("seek", Math.max(Number(seek.min),
        Math.min(Number(seek.max), current.position + Number(button.dataset.step))));
      else command(cmd);
    };
  }

  // Share the mixer's endpoint checks, revision tracking and EQ routing.
  function output() {
    const out = state?.output, off = writing || out?.volume == null;
    const device = out?.devices.find(d => d.id === out.default);
    $("#remote-output").textContent = device?.name || "No output available";
    if (volumeEdit !== out?.default) volumeEdit = null;
    if (!volumeEdit) {
      volume.value = out?.volume ?? 0;
      $("#remote-value").textContent = out?.volume == null ? "—" : out.volume + "%";
    }
    volume.disabled = off;
    $("#remote-down").disabled = off || out.volume === 0;
    $("#remote-up").disabled = off || out.volume === 100;
    $("#remote-mute").disabled = writing || out?.muted == null;
    $("#remote-mute").textContent = out?.muted ? "Unmute" : "Mute";
    $("#remote-mute").setAttribute("aria-pressed", String(Boolean(out?.muted)));
  }
  volume.oninput = () => {
    volumeEdit = state?.output?.default;
    $("#remote-value").textContent = volume.value + "%";
  };
  volume.onchange = () => {
    const id = volumeEdit;
    volumeEdit = null;
    if (id) change("output", "volume", Number(volume.value), id);
  };
  volume.onpointercancel = () => { volumeEdit = null; output(); };
  for (const [selector, delta] of [["#remote-down",-5], ["#remote-up",5]]) {
    $(selector).onclick = () => change("output", "volume", clamp(state.output.volume + delta), state.output.default);
  }
  $("#remote-mute").onclick = () => change("output", "mute", !state.output.muted, state.output.default);
  $("#remote-refresh").onclick = () => { error(); sync(); refresh(); };
  $("#remote-search").onclick = () => { $("#show-music").click(); $("#music-query").focus(); };
  $("#remote-mixer").onclick = () => $("#show-mixer").click();
  $("#music-remote").onclick = () => $("#show-remote").click();

  document.addEventListener("sounddeck-output", output);
  document.addEventListener("sounddeck-locked", () => {
    ++generation;
    players = [];
    selected = null;
    error();
    draw();
  });
  document.addEventListener("sounddeck-view", () => {
    ++generation;
    if (!panel.hidden) {
      const button = $("#show-remote");
      const nav = button.parentElement;
      if (button.offsetLeft < nav.scrollLeft + nav.offsetLeft) nav.scrollLeft = 0;
    }
    output();
    sync();
  });
  for (const event of ["visibilitychange", "sounddeck-visibility", "sounddeck-paired"]) {
    document.addEventListener(event, sync);
  }
  setInterval(sync, 1500);
})();
