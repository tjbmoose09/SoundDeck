"use strict";
(() => {
  const studio = $("#studio"), mixer = $("#mixer"), scope = $("#spectrum"), equalizer = $("#eq-plot");
  const frequencies = [31.5, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000];
  const scopeFrequencies = Array.from({length: 88}, (_, i) => 25 * (20000 / 25) ** (i / 87));
  let model = null, gains = Array(10).fill(0), selected = 5, drag = null;
  let levels = Array(88).fill(-90), writingStudio = false, fetching = false, scoping = false, epoch = 0;
  let connectionError = "";
  const band = $("#band"), profiles = $("#profiles");
  const hzText = hz => hz >= 1000 ? (hz / 1000) + "k" : String(hz);
  const gainText = n => (n > 0 ? "+" : "") + n.toFixed(1) + " dB";
  frequencies.forEach((f, i) => band.add(new Option(hzText(f) + " Hz", i)));
  band.value = selected;

  function graph(canvas, scopeMode) {
    const width = canvas.clientWidth, height = canvas.clientHeight;
    if (!width || !height) return;
    const scale = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(width * scale) || canvas.height !== Math.round(height * scale)) {
      canvas.width = Math.round(width * scale); canvas.height = Math.round(height * scale);
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.clearRect(0, 0, width, height);
    const left = 37, right = width - 17, top = 14, bottom = height - 26;
    const x = f => left + (right - left) * Math.log(f / 25) / Math.log(800);
    const y = n => bottom - (bottom - top) * (scopeMode ? (n + 90) / 90 : (n + 12) / 24);
    ctx.font = "11px 'Segoe UI', sans-serif";
    ctx.lineWidth = 1;
    for (const db of scopeMode ? [0, -20, -40, -60, -80] : [12, 6, 0, -6, -12]) {
      ctx.beginPath(); ctx.moveTo(left, y(db)); ctx.lineTo(right, y(db));
      ctx.strokeStyle = !scopeMode && db === 0 ? "#516057" : "#29352f"; ctx.stroke();
      ctx.textAlign = "right"; ctx.fillStyle = "#98a99e"; ctx.fillText(db > 0 ? "+" + db : db, left - 8, y(db) + 4);
    }
    const ticks = width < 420 ? [32, 100, 500, 2000, 8000, 16000] : [32, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000];
    for (const f of ticks) {
      ctx.beginPath(); ctx.moveTo(x(f), top); ctx.lineTo(x(f), bottom); ctx.strokeStyle = "#26332c"; ctx.stroke();
      ctx.textAlign = "center"; ctx.fillStyle = "#98a99e"; ctx.fillText(hzText(f), x(f), height - 8);
    }
    function trace(freqs, values, color, fill) {
      ctx.beginPath();
      freqs.forEach((f, i) => i === 0 ? ctx.moveTo(x(f), y(values[i])) : ctx.lineTo(x(f), y(values[i])));
      ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.stroke();
      if (fill) {
        ctx.lineTo(x(freqs.at(-1)), bottom); ctx.lineTo(x(freqs[0]), bottom); ctx.closePath();
        const wash = ctx.createLinearGradient(0, top, 0, bottom);
        wash.addColorStop(0, "#79e7b994"); wash.addColorStop(1, "#79e7b90a");
        ctx.fillStyle = wash; ctx.fill();
      }
    }
    if (scopeMode) { trace(scopeFrequencies, levels, "#a5edbd", true); return; }
    trace([25, ...frequencies, 20000], [gains[0], ...gains, gains.at(-1)], "#f2c583");
    if (model?.calibration.phase === "review") {
      const measured = model.calibration.response;
      if (measured) {
        ctx.beginPath(); let continuous = false;
        measured.forEach((value, i) => {
          if (value === null) { continuous = false; return; }
          const px = x(frequencies[i]), py = y(Math.min(12, Math.max(-12, value)));
          if (continuous) ctx.lineTo(px, py); else ctx.moveTo(px, py);
          continuous = true;
        });
        ctx.strokeStyle = "#90bde9"; ctx.lineWidth = 2; ctx.stroke();
      }
      ctx.setLineDash([5, 4]); trace(frequencies, model.calibration.curve, "#94e7b2"); ctx.setLineDash([]);
    }
    frequencies.forEach((f, i) => {
      ctx.beginPath(); ctx.arc(x(f), y(gains[i]), i === selected ? 6 : 4, 0, 2 * Math.PI);
      ctx.fillStyle = i === selected ? "#f4ce95" : "#18221b"; ctx.fill();
      ctx.strokeStyle = "#f4ce95"; ctx.lineWidth = 2; ctx.stroke();
    });
  }
  function drawEQ() {
    graph(equalizer, false);
    band.value = selected; $("#band-gain").textContent = gainText(gains[selected]);
    $("#headroom").textContent = "Auto headroom · " + Math.max(0, ...gains).toFixed(1) + " dB";
  }
  function renderStudio() {
    if (!model) return;
    const cal = model.calibration, measuring = cal.phase === "running", busy = writingStudio || measuring;
    $("#eq-switch").disabled = busy || (!model.enabled && !state?.output.default); $("#eq-switch").setAttribute("aria-pressed", model.enabled);
    $("#eq-switch span").textContent = model.enabled ? "Bypass EQ" : "Enable EQ";
    $("#eq-description").textContent = model.enabled ? "Processing playback through " + model.bus + "." : "Drag to shape the curve. Enable EQ to route playback through " + model.bus + ".";
    $("#curve-name").textContent = model.profile || (gains.some(n => n !== 0) ? "Custom curve" : "Flat response");
    if (profiles.dataset.list !== JSON.stringify(model.profiles)) {
      const value = profiles.value;
      profiles.replaceChildren(new Option(model.profiles.length ? "Choose a profile" : "No saved profiles", ""));
      for (const name of model.profiles) profiles.add(new Option(name, name));
      profiles.value = model.profiles.includes(value) ? value : model.profile;
      profiles.dataset.list = JSON.stringify(model.profiles);
    }
    for (const id of ["band","gain-down","gain-up","flatten","profiles","profile-name","save-profile"]) $("#" + id).disabled = busy;
    $("#recall").disabled = $("#remove-profile").disabled = busy || !profiles.value;
    $("#measure").hidden = measuring || cal.phase === "review";
    $("#measure").disabled = writingStudio || !state?.input.default || !state?.output.default;
    $("#use-cal").hidden = cal.phase !== "review"; $("#cancel-cal").hidden = !measuring && cal.phase !== "review";
    $("#cancel-cal").textContent = measuring ? "Cancel" : "Discard";
    $("#cal-progress").hidden = !measuring; $("#cal-progress").value = cal.progress || 0;
    for (const key of ["output", "input"]) {
      const selectedDevice = state?.[key]?.devices.find(d => d.id === state[key].default);
      $("#cal-" + key).textContent = selectedDevice?.name || "Choose a device in Mixer";
    }
    $("#cal-info").textContent = cal.phase === "review" ? cal.measured + " bands measured. Blue shows the room response relative to its median. Dashed green shows the suggested correction. Use it to replace the current curve." :
        measuring ? "Measuring the room. Keep the microphone still." : cal.message || "";
    if (model.error && !$("#studio-feedback").textContent) $("#studio-feedback").textContent = model.error;
    drawEQ();
  }
  async function sync() {
    if (studio.hidden || document.hidden || locked.open || fetching || writingStudio || drag) return;
    const before = epoch; fetching = true;
    try {
      const next = await api("/api/studio");
      if (before !== epoch || drag || writingStudio) return;
      if (connectionError && $("#studio-feedback").textContent === connectionError) $("#studio-feedback").textContent = "";
      connectionError = "";
      model = next; gains = next.curve.slice(); renderStudio();
    } catch (err) {
      if (err.status !== 401) {
        connectionError = "Waiting for SoundDeck to reconnect.";
        $("#studio-feedback").textContent = connectionError;
      }
    } finally { fetching = false; }
  }
  async function command(action, fields = {}, feedback = "#studio-feedback") {
    if (!model || writingStudio) return false;
    epoch++; writingStudio = true; $(feedback).textContent = ""; renderStudio();
    try {
      model = await api("/api/studio", {action, revision: model.revision, ...fields});
      gains = model.curve.slice(); return true;
    } catch (err) {
      $(feedback).textContent = err.message; gains = model.curve.slice();
      return false;
    } finally { writingStudio = false; renderStudio(); }
  }
  async function scopeTick() {
    if (studio.hidden || document.hidden || locked.open || scoping) return;
    scoping = true;
    try {
      const data = await api("/api/spectrum");
      levels = data.levels;
      const peak = Math.max(...levels), signal = peak > -89;
      $("#scope-source").textContent = data.error || data.device || "Opening system playback…";
      $("#scope-status").textContent = !data.ready ? (data.error ? "Unavailable" : "Starting") : signal ? "Live" : "Silence";
      $(".scope-indicator").classList.toggle("live", data.ready && signal);
      $("#peak-label").textContent = "Peak " + (signal ? peak.toFixed(1) : "≤ −90") + " dBFS";
      graph(scope, true);
    } catch {
      levels = Array(88).fill(-90); graph(scope, true);
      $("#scope-status").textContent = "Offline"; $("#scope-source").textContent = "Waiting for the audio server";
      $(".scope-indicator").classList.remove("live"); $("#peak-label").textContent = "Peak — dBFS";
    } finally { scoping = false; }
  }
  function view(name) {
    for (const pane of ["studio", "mixer", "music", "youtube"]) {
      $("#" + pane).hidden = pane !== name;
      $("#show-" + pane).setAttribute("aria-pressed", pane === name);
    }
    if (name === "music") $("#music-player").append($("#media"));
    if (name === "mixer") mixer.prepend($("#media"));
    if (name === "studio") { sync(); scopeTick(); drawEQ(); }
    document.dispatchEvent(new CustomEvent("sounddeck-view", {detail: name}));
  }
  for (const name of ["studio", "mixer", "music", "youtube"]) $("#show-" + name).onclick = () => view(name);
  function point(event) {
    const rect = equalizer.getBoundingClientRect();
    const fraction = (event.clientX - rect.left - 37) / (rect.width - 54);
    const y = (event.clientY - rect.top - 14) / (rect.height - 40);
    const index = frequencies.map(f => Math.abs(Math.log(f / 25) / Math.log(800) - fraction));
    return {index: index.indexOf(Math.min(...index)), gain: Math.min(12, Math.max(-12, Math.round((12 - y * 24) * 2) / 2))};
  }
  equalizer.onpointerdown = event => {
    if (!model || writingStudio || drag || model.calibration.phase === "running") return;
    const hit = point(event); selected = hit.index; epoch++; drag = event.pointerId;
    equalizer.setPointerCapture(drag); gains[selected] = hit.gain; drawEQ();
  };
  equalizer.onpointermove = event => { if (event.pointerId === drag) { gains[selected] = point(event).gain; drawEQ(); } };
  equalizer.onpointerup = event => { if (event.pointerId === drag) { drag = null; command("curve", {curve: gains}); } };
  equalizer.onpointercancel = () => { drag = null; if (model) { gains = model.curve.slice(); drawEQ(); } };
  band.onchange = () => { selected = Number(band.value); drawEQ(); };
  function adjust(delta) {
    if (!model || writingStudio) return;
    gains[selected] = Math.min(12, Math.max(-12, gains[selected] + delta)); command("curve", {curve: gains});
  }
  $("#gain-down").onclick = () => adjust(-.5); $("#gain-up").onclick = () => adjust(.5);
  $("#flatten").onclick = () => command("curve", {curve: Array(10).fill(0)});
  $("#eq-switch").onclick = () => command(model.enabled ? "bypass" : "enable", {output: state?.output.default});
  profiles.onchange = () => { $("#profile-name").value = profiles.value; renderStudio(); };
  $("#save-profile").onclick = async () => {
    const name = $("#profile-name").value.trim();
    if (model.profiles.includes(name) && !window.confirm("Replace the saved curve for “" + name + "”?")) return;
    if (await command("save", {name}, "#profile-feedback")) {
      profiles.value = name; $("#profile-feedback").textContent = "Saved “" + name + "”."; renderStudio();
    }
  };
  $("#recall").onclick = async () => {
    if (await command("recall", {name: profiles.value}, "#profile-feedback")) $("#profile-feedback").textContent = "Loaded “" + model.profile + "”.";
  };
  $("#remove-profile").onclick = () => { if (window.confirm("Delete “" + profiles.value + "”?")) command("delete", {name: profiles.value}, "#profile-feedback"); };
  $("#measure").onclick = async () => {
    const ok = await command("measure", {output: state?.output.default, input: state?.input.default}, "#studio-cal-error");
    if (ok) $("#studio-cal-error").textContent = "";
  };
  $("#cancel-cal").onclick = () => command("cancel", {}, "#studio-cal-error");
  $("#use-cal").onclick = () => command("use", {}, "#studio-cal-error");
  new ResizeObserver(() => { graph(scope, true); drawEQ(); }).observe(studio);
  setInterval(sync, 1000); setInterval(scopeTick, 160); view(location.hash === "#youtube" ? "youtube" : "studio");
})();
