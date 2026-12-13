"use strict";

const $ = (selector, root = document) => root.querySelector(selector);
const status = $("#status");
const notice = $("#notice");
const locked = $("#locked");
// A hidden WinForms WebView can still report document.hidden === false.
window.soundDeckIdle = false;
window.chrome?.webview?.addEventListener("message", event => {
  if (event.data !== "idle" && event.data !== "active") return;
  const idle = event.data === "idle";
  if (idle === window.soundDeckIdle) return;
  window.soundDeckIdle = idle;
  document.dispatchEvent(new Event("sounddeck-visibility"));
  if (!idle && !document.hidden) { refresh(); refreshMedia(); }
});
let key = "";
try { key = localStorage.getItem("sounddeck-key") || ""; } catch {}
const incoming = new URLSearchParams(location.hash.slice(1)).get("key");
if (incoming) {
  key = incoming;
  history.replaceState(null, "", location.pathname);
}

let state = null;
let writing = false;
let refreshActive = false;
let revision = 0;
let desktop = false;
const channels = {};
const wheelTargets = new Map();
const clamp = (volume) => Math.min(100, Math.max(0, Math.round(volume)));

function setStatus(text, online = false) {
  $("span", status).textContent = text;
  status.classList.toggle("online", online);
}

function message(text = "") {
  notice.textContent = text;
  notice.hidden = !text;
}

async function api(path, payload, binary = false, timeout = 4000) {
  const headers = { "X-SoundDeck": "1" };
  if (key) headers["X-SoundDeck-Key"] = key;
  const options = { headers, cache: "no-store", signal: AbortSignal.timeout(timeout) };
  if (payload) {
    options.method = "POST";
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(payload);
  }
  const response = await fetch(path, options);
  if (response.ok && binary) return response.blob();
  const body = await response.json();
  if (!response.ok) throw Object.assign(new Error(body.error), { status: response.status });
  return body;
}

function drawVolume(ui, value) {
  ui.range.value = value ?? 0;
  ui.readout.textContent = value ?? "–";
  ui.dial.style.setProperty("--rotation", `${(value ?? 0) * 2.7 - 135}deg`);
  ui.dial.setAttribute("aria-valuenow", value ?? 0);
  ui.dial.setAttribute("aria-valuetext", value === null ? "Unavailable" : `${value} percent`);
  ui.ticks.forEach((tick, index) => {
    tick.classList.toggle("lit", value > 0 && index <= ((ui.ticks.length - 1) * value) / 100);
  });
}

function render() {
  for (const [name, ui] of Object.entries(channels)) {
    const data = state?.[name];
    const disabled = writing || data?.volume == null;
    const muteDisabled = writing || data?.muted == null;
    ui.range.disabled = disabled;
    ui.dial.setAttribute("aria-disabled", String(disabled));
    ui.dial.tabIndex = disabled ? -1 : 0;
    ui.mute.disabled = muteDisabled;
    ui.mute.setAttribute("aria-pressed", String(data?.muted === true));
    ui.mute.textContent = data?.muted ? "Unmute" : name === "input" ? "Mute mic" : "Mute";
    const muteTarget = name === "input" ? "microphone" : "output";
    ui.mute.setAttribute("aria-label", `${data?.muted ? "Unmute" : "Mute"} ${muteTarget}`);

    const devices = data?.devices ?? [];
    const signature = JSON.stringify(devices);
    if (ui.devices !== signature) {
      ui.devices = signature;
      ui.select.replaceChildren(new Option(devices.length ? "Choose a device" : "No devices available", ""));
      ui.select.firstChild.disabled = true;
      for (const device of devices) ui.select.add(new Option(device.name, device.id));
    }
    ui.select.disabled = writing || !devices.length;
    ui.select.value = data?.default || "";

    if (ui.edit && ui.edit.device !== data?.default) ui.edit = null;
    if (wheelTargets.get(name)?.device !== data?.default || data?.volume == null) wheelTargets.delete(name);
    if (!ui.edit) drawVolume(ui, wheelTargets.get(name)?.value ?? data?.volume ?? null);
    const peak = clamp((data?.peak ?? 0) * 100);
    ui.meter.setAttribute("aria-valuenow", peak);
    ui.bars.forEach((bar, index) => bar.classList.toggle("lit", peak > index * 12));
  }
}

function lockBrowser() {
  wheelTargets.clear();
  key = "";
  try { localStorage.removeItem("sounddeck-key"); } catch {}
  $("#forget-button").hidden = true;
  state = null;
  render();
  mediaState = null;
  renderMedia();
  setStatus("Pairing required");
  if (!locked.open) locked.showModal();
}

async function refresh() {
  if (writing || refreshActive || locked.open) return;
  refreshActive = true;
  const started = revision;
  try {
    const data = await api("/api/state");
    if (started !== revision) return;
    state = data;
    setStatus("Connected", true);
    render();
  } catch (error) {
    if (started !== revision) return;
    if (error.status === 401) lockBrowser();
    else {
      state = null;
      setStatus("Unavailable");
      render();
    }
  } finally {
    refreshActive = false;
  }
}

async function change(channel, action, value, expectedDevice) {
  if (!state || writing) return;
  ++revision;
  writing = true;
  message();
  try {
    state = await api("/api/change", { channel, action, value, expectedDevice });
    setStatus("Connected", true);
  } catch (error) {
    if (error.status === 401) lockBrowser();
    else message(error.status ? error.message : "Could not reach SoundDeck. Check the connection and try again.");
  } finally {
    writing = false;
    render();
    flushWheel();
    if (!writing) refresh();
  }
}

// Keep the latest target for each device while an earlier change is in flight.
function flushWheel() {
  if (writing) return;
  for (const [name, target] of wheelTargets) {
    wheelTargets.delete(name);
    const data = state?.[name];
    if (data?.default !== target.device || data?.volume == null || data.volume === target.value) continue;
    change(name, "volume", target.value, target.device);
    break;
  }
}

function preview(ui, value, pointer = null) {
  ui.edit ??= { device: state?.[ui.name]?.default, pointer };
  ui.edit.value = clamp(value);
  drawVolume(ui, ui.edit.value);
}

function commit(ui) {
  const edit = ui.edit;
  ui.edit = null;
  if (!edit || edit.value === state?.[ui.name]?.volume) return;
  change(ui.name, "volume", edit.value, edit.device);
}

function pointerValue(dial, event) {
  const rect = dial.getBoundingClientRect();
  const dx = event.clientX - rect.left - rect.width / 2;
  const dy = event.clientY - rect.top - rect.height / 2;
  if (Math.hypot(dx, dy) < rect.width * 0.12) return null;
  let degrees = Math.atan2(dx, -dy) * 180 / Math.PI;
  if (Math.abs(degrees) > 135 && Math.abs(dx) < rect.width * .1) {
    degrees = Number(dial.getAttribute("aria-valuenow")) < 50 ? -135 : 135;
  }
  return (degrees + 135) / 2.7;
}

for (const name of ["output", "input"]) {
  const section = $(`[data-channel="${name}"]`);
  const ui = channels[name] = {
    name, dial: $(".dial", section), readout: $(".readout strong", section),
    range: $("input", section), mute: $(".mute", section), meter: $(".meter", section),
    select: $(`#${name}-device`), ticks: [], bars: [], edit: null,
  };
  const ring = $(".ticks", section);
  const count = name === "output" ? 25 : 17;
  for (let index = 0; index < count; index++) {
    const angle = (135 + index * 270 / (count - 1)) * Math.PI / 180;
    const tick = document.createElement("i");
    tick.style.left = `${50 - Math.sin(angle) * 47}%`;
    tick.style.top = `${50 - Math.cos(angle) * 47}%`;
    ui.ticks.push(ring.appendChild(tick));
  }
  for (let index = 0; index < 8; index++) {
    const bar = document.createElement("i");
    bar.style.height = `${36 + index * 9}%`;
    ui.bars.push(ui.meter.appendChild(bar));
  }

  ui.range.addEventListener("input", () => preview(ui, Number(ui.range.value)));
  ui.range.addEventListener("change", () => commit(ui));
  ui.range.addEventListener("pointercancel", () => { ui.edit = null; render(); });
  ui.mute.addEventListener("click", () => change(name, "mute", !state[name].muted, state[name].default));
  ui.select.addEventListener("change", () => change(name, "device", ui.select.value));
  ui.dial.title = name === "output" ? "Scroll to adjust speaker volume" : "Scroll to adjust microphone level";
  ui.dial.addEventListener("wheel", event => {
    const data = state?.[name];
    if (!event.deltaY || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey ||
        Math.abs(event.deltaX) > Math.abs(event.deltaY) || ui.edit || data?.volume == null || !data.default) return;
    event.preventDefault();
    const current = Number(ui.range.value);
    const value = clamp(current - 2 * Math.sign(event.deltaY));
    if (value === current) return;
    drawVolume(ui, value);
    wheelTargets.set(name, {device: data.default, value});
    flushWheel();
  }, {passive: false});
  ui.dial.addEventListener("pointerdown", (event) => {
    if (ui.range.disabled || !event.isPrimary || event.button !== 0) return;
    const value = pointerValue(ui.dial, event);
    if (value === null) return;
    ui.dial.setPointerCapture(event.pointerId);
    preview(ui, value, event.pointerId);
  });
  ui.dial.addEventListener("pointermove", (event) => {
    if (ui.edit?.pointer !== event.pointerId) return;
    const value = pointerValue(ui.dial, event);
    if (value !== null) preview(ui, value, event.pointerId);
  });
  ui.dial.addEventListener("pointerup", (event) => {
    if (ui.edit?.pointer === event.pointerId) commit(ui);
  });
  ui.dial.addEventListener("lostpointercapture", () => {
    if (ui.edit?.pointer != null) { ui.edit = null; render(); }
  });
  ui.dial.addEventListener("keydown", (event) => {
    if (ui.range.disabled) return;
    const current = Number(ui.range.value);
    const targets = { ArrowLeft: current - 1, ArrowDown: current - 1, ArrowUp: current + 1,
      ArrowRight: current + 1, PageUp: current + 10, PageDown: current - 10, Home: 0, End: 100 };
    if (!Object.hasOwn(targets, event.key)) return;
    event.preventDefault();
    preview(ui, targets[event.key]);
    commit(ui);
  });
}

const mediaPanel = $("#media");
const mediaButtons = [...mediaPanel.querySelectorAll("[data-action]")];
const trackArt = $("#track-art");
const types = { music: "Music", movie: "Movie", tv: "TV", video: "Video", media: "Media" };
let mediaState = null;
let mediaRequest = false;
let mediaWriting = false;
let mediaRevision = 0;
let currentArt = null;
let artworkUrl = null;
let artworkRequest = null;

function mediaMessage(text = "") {
  const label = $("#media-notice");
  label.textContent = text;
  label.hidden = !text;
}

async function setArtwork(token) {
  if (token === currentArt && (!token || artworkUrl || artworkRequest === token)) return;
  if (artworkUrl) URL.revokeObjectURL(artworkUrl);
  artworkUrl = null;
  currentArt = token;
  trackArt.hidden = true;
  trackArt.removeAttribute("src");
  if (!token) return;
  artworkRequest = token;
  try {
    const blob = await api(`/api/artwork/${token}`, null, true);
    if (currentArt === token) {
      artworkUrl = URL.createObjectURL(blob);
      trackArt.src = artworkUrl;
      trackArt.hidden = false;
    }
  } catch {
    // The player may change tracks before the artwork request finishes.
  } finally {
    if (artworkRequest === token) artworkRequest = null;
  }
}

function renderMedia(fallback = "Nothing playing") {
  const item = mediaState;
  mediaPanel.dataset.kind = item?.kind || "none";
  mediaPanel.classList.toggle("is-playing", Boolean(item?.playing));
  $("#media-state").textContent = item?.status || "";
  $("#media-title").textContent = item?.title || fallback;
  const detail = $("#media-detail");
  detail.textContent = item?.kind === "music"
    ? [item.artist, item.album].filter(Boolean).join(" · ")
    : item?.subtitle && item.subtitle !== item.title ? item.subtitle : "";
  detail.hidden = !detail.textContent;
  const source = $("#media-source");
  source.textContent = item ? [types[item.kind], item.app].filter(Boolean).join(" · ") : "";
  source.hidden = !source.textContent;
  for (const button of mediaButtons) {
    button.disabled = mediaWriting || !item?.controls[button.dataset.action];
    if (button.dataset.action === "playPause") {
      const playback = item?.playing ? "Pause" : "Play";
      button.title = playback;
      button.setAttribute("aria-label", playback);
    }
  }
  setArtwork(item?.artwork || null);
}

async function refreshMedia() {
  if (mediaRequest || mediaWriting || locked.open) return;
  mediaRequest = true;
  const started = mediaRevision;
  try {
    const data = await api("/api/media");
    if (started !== mediaRevision || locked.open) return;
    mediaState = data.session;
    renderMedia(data.unavailable ? "system media controls unavailable" : undefined);
  } catch (error) {
    if (started !== mediaRevision || locked.open) return;
    if (error.status === 401) lockBrowser();
    else {
      mediaState = null;
      renderMedia("system media temporarily unavailable");
    }
  } finally {
    mediaRequest = false;
  }
}

for (const button of mediaButtons) {
  button.addEventListener("click", async () => {
    if (!mediaState || mediaWriting) return;
    const source = mediaState.source;
    mediaWriting = true;
    ++mediaRevision;
    mediaMessage();
    renderMedia();
    try {
      await api("/api/media", { source, action: button.dataset.action });
    } catch (error) {
      if (error.status === 401) lockBrowser();
      else mediaMessage(error.status ? error.message : "Could not reach SoundDeck.");
    } finally {
      mediaWriting = false;
      renderMedia();
      refreshMedia();
    }
  });
}

async function session() {
  const access = await api("/api/access");
  desktop = access.desktop;
  if (!desktop) {
    try { localStorage.setItem("sounddeck-key", key); } catch {}
  }
  $("#pair-button").hidden = !desktop;
  $("#forget-button").hidden = desktop;
}

$("#pair-button").addEventListener("click", async () => {
  try {
    const access = await api("/api/access");
    const list = $("#pair-links");
    list.replaceChildren();
    $("#desktop-key").value = access.key;
    $("#copy-status").textContent = access.links.length ? "" : "No private network address is available.";
    for (const link of access.links) {
      const row = document.createElement("div");
      row.className = "pair-link";
      const address = document.createElement("code");
      address.textContent = new URL(link).origin;
      const copy = document.createElement("button");
      copy.type = "button";
      copy.className = "secondary";
      copy.textContent = "Copy pairing link";
      copy.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(link);
          $("#copy-status").textContent = "Pairing link copied.";
        } catch {
          $("#copy-status").textContent = "Open the address on your phone and enter the pairing key below.";
        }
      });
      row.append(address, copy);
      list.append(row);
    }
    $("#pairing").showModal();
  } catch (error) {
    message(error.message);
  }
});
$("#close-pairing").addEventListener("click", () => $("#pairing").close());
$("#forget-button").addEventListener("click", lockBrowser);
locked.addEventListener("cancel", (event) => event.preventDefault());
$("#unlock-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const errorLabel = $("#pair-error");
  const submit = $("button", event.currentTarget);
  submit.disabled = true;
  key = $("#unlock-key").value.trim();
  try {
    await session();
    locked.close();
    $("#unlock-key").value = "";
    errorLabel.hidden = true;
    await Promise.all([refresh(), refreshMedia()]);
  } catch (error) {
    key = "";
    errorLabel.textContent = error.status === 401 || error.status === 404
      ? "That pairing key did not match." : "Could not connect to SoundDeck.";
    errorLabel.hidden = false;
  } finally {
    submit.disabled = false;
  }
});

render();
(async function start() {
  try {
    await session();
  } catch {
    // Refresh handles authorization and reports availability.
  }
  await Promise.all([refresh(), refreshMedia()]);
  setInterval(() => { if (!document.hidden && !window.soundDeckIdle) refresh(); }, 650);
  setInterval(() => { if (!document.hidden && !window.soundDeckIdle) refreshMedia(); }, 1450);
})();
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && !window.soundDeckIdle) {
    refresh();
    refreshMedia();
  }
});
