"use strict";
// Widgets: little shaped players, knobs and gauges assembled from parts. The Widgets tab builds them
// and arranges them on a desk; widget.html shows one by itself, which the Windows app floats as a
// shaped, always-on-top window. Definitions live in localStorage, so the desk and every floating
// window on this PC share them and update each other.
(() => {
  const STORE = "sounddeck-widgets";
  const host = window.chrome?.webview || null;
  const onWidgetPage = document.body.classList.contains("widget-page");
  const root = document.documentElement;
  const skins = (window.SoundDeckTheme?.SKINS || []).map(s => [s.id, s.name]);

  const SHELLS = [
    ["slab", "Classic slab", "Rectangular body with a striped title bar"],
    ["orb", "Orb", "Round body ringed with bubble studs"],
    ["pod", "Pod", "Tall rounded capsule with ear knobs"],
    ["capsule", "Capsule", "Wide pill that lays its parts in a row"],
    ["wings", "Speaker wings", "Centre panel flanked by speaker cones"],
    ["blob", "Liquid", "Poured, organic outline with a glass lens"],
    ["bezel", "Bezel", "Round instrument with a screwed rim"],
    ["strip", "Strip", "Slim bar for the edge of a screen"],
  ];
  const FINISHES = [["skin", "Skin colours"], ["chrome", "Polished chrome"], ["gunmetal", "Gunmetal"],
    ["gel", "Candy gel"], ["matte", "Matte black"], ["glass", "Smoked glass"]];
  const SOURCES = [["out-level", "Speaker level"], ["in-level", "Mic level"], ["out-volume", "Speaker volume"],
    ["in-volume", "Mic volume"], ["loudness", "Loudness"], ["bass", "Bass"], ["mid", "Mids"], ["treble", "Treble"]];
  const PARTS = {
    screen: {name: "Screen", options: {show: [["track", "Now playing"], ["clock", "Clock"], ["device", "Speaker device"], ["level", "Peak level"]]}},
    transport: {name: "Transport", options: {set: [["basic", "Previous · play · next"], ["play", "Play only"], ["full", "With mute"]]}},
    knob: {name: "Volume knob", options: {source: [["output", "Speakers"], ["input", "Microphone"]]}},
    gauge: {name: "Gauge", options: {style: [["needle", "Analog needle"], ["ring", "Ring"], ["arc", "LED arc"], ["bar", "Bar"],
      ["led", "LED ladder"], ["digital", "Digital"]], source: SOURCES}},
    spectrum: {name: "Spectrum", options: {style: [["auto", "Skin default"], ["bars", "Bars"], ["peaks", "Falling peaks"],
      ["led", "LED"], ["mirror", "Mirror"], ["line", "Line"]]}},
    eq: {name: "EQ curve", options: {}},
    art: {name: "Album disc", options: {}},
    mute: {name: "Mute switches", options: {}},
    label: {name: "Name badge", options: {}},
  };
  const PRESETS = [
    {name: "Silver Orb", shell: "orb", finish: "chrome", skin: "chrome",
      parts: [{type: "screen"}, {type: "transport"}, {type: "gauge", style: "ring", source: "out-volume"}]},
    {name: "Twin VU", shell: "slab", finish: "skin", skin: "disco",
      parts: [{type: "gauge", style: "needle", source: "out-level"}, {type: "gauge", style: "needle", source: "in-level"}]},
    {name: "Red Pod", shell: "pod", finish: "matte", skin: "crimson",
      parts: [{type: "screen"}, {type: "spectrum", style: "led"}, {type: "transport", set: "full"}]},
    {name: "Speaker Wings", shell: "wings", finish: "gel", skin: "glass",
      parts: [{type: "screen"}, {type: "spectrum", style: "mirror"}, {type: "transport"}]},
    {name: "Quicksilver", shell: "blob", finish: "chrome", skin: "glacier",
      parts: [{type: "screen"}, {type: "transport"}, {type: "knob", source: "output"}]},
    {name: "Tach", shell: "bezel", finish: "gunmetal", skin: "disco",
      parts: [{type: "gauge", style: "arc", source: "loudness"}, {type: "gauge", style: "digital", source: "out-volume"}]},
    {name: "Bass Dial", shell: "bezel", finish: "chrome", skin: "phosphor", parts: [{type: "gauge", style: "needle", source: "bass"}]},
    {name: "Desk Strip", shell: "strip", finish: "skin", skin: "",
      parts: [{type: "transport"}, {type: "screen"}, {type: "gauge", style: "led", source: "out-level"}, {type: "mute"}]},
    {name: "Pocket", shell: "pod", finish: "skin", skin: "handheld",
      parts: [{type: "screen", show: "clock"}, {type: "spectrum", style: "led"}, {type: "transport", set: "play"}]},
    {name: "Star Capsule", shell: "capsule", finish: "glass", skin: "nebula",
      parts: [{type: "art"}, {type: "screen"}, {type: "gauge", style: "ring", source: "treble"}]},
    {name: "Bevel Box", shell: "slab", finish: "skin", skin: "bevel", parts: [{type: "screen"}, {type: "eq"}, {type: "transport", set: "full"}]},
    {name: "Mic Check", shell: "capsule", finish: "gunmetal", skin: "studio",
      parts: [{type: "knob", source: "input"}, {type: "gauge", style: "bar", source: "in-level"}, {type: "mute"}]},
  ];

  // ---------- Definitions and storage ----------
  const ID = /^[a-z0-9]{4,16}$/;
  const STARTERS = [["Silver Orb", 24, 24], ["Twin VU", 330, 40], ["Desk Strip", 24, 330]];
  const starter = ([name, x, y]) => ({...PRESETS.find(p => p.name === name), x, y});
  const newId = () => Math.random().toString(36).slice(2, 10).padEnd(8, "0");
  const pick = (list, value) => list.some(([id]) => id === value) ? value : list[0][0];
  const num = (value, lo, hi, fallback) => Number.isFinite(+value) && value !== null && value !== "" ? Math.min(hi, Math.max(lo, +value)) : fallback;
  function cleanPart(part) {
    if (!part || !Object.hasOwn(PARTS, part.type)) return null;
    const out = {type: part.type};
    for (const [key, list] of Object.entries(PARTS[part.type].options)) out[key] = pick(list, part[key]);
    return out;
  }
  function clean(def) {
    if (!def || typeof def !== "object") return null;
    return {
      id: typeof def.id === "string" && ID.test(def.id) ? def.id : newId(),
      name: String(def.name || "Widget").trim().slice(0, 28) || "Widget",
      shell: pick(SHELLS, def.shell), finish: pick(FINISHES, def.finish),
      skin: skins.some(([id]) => id === def.skin) ? def.skin : "",
      scale: num(def.scale, .6, 1.8, 1),
      parts: (Array.isArray(def.parts) ? def.parts : []).map(cleanPart).filter(Boolean).slice(0, 8),
      x: Math.round(num(def.x, 0, 5000, 24)), y: Math.round(num(def.y, 0, 5000, 24)),
      floating: def.floating === true, top: def.top !== false,
      sx: Number.isInteger(def.sx) ? def.sx : null, sy: Number.isInteger(def.sy) ? def.sy : null,
    };
  }
  function load() {
    let raw = null;
    try { raw = JSON.parse(localStorage.getItem(STORE) || "null"); } catch {}
    if (!raw || !Array.isArray(raw.widgets)) {
      if (onWidgetPage) return {widgets: []};
      raw = {widgets: STARTERS.map(starter)};
    }
    const seen = new Set();
    const widgets = [];
    let repaired = false;
    for (const entry of raw.widgets) {
      const def = clean(entry);
      if (!def) continue;
      while (seen.has(def.id)) def.id = newId();
      if (entry.id !== def.id) repaired = true;
      seen.add(def.id);
      widgets.push(def);
      if (widgets.length === 40) break;
    }
    // Persist starter and repaired IDs before the first control reads the desk again.
    if (repaired && !onWidgetPage) {
      try { localStorage.setItem(STORE, JSON.stringify({widgets})); } catch {}
    }
    return {widgets};
  }
  let store = load();
  function save() { try { localStorage.setItem(STORE, JSON.stringify(store)); } catch {} }
  // Read, change and write in one step, so the desk and floating windows never undo each other.
  function mutate(change) { store = load(); change(store); save(); }
  const findDef = id => store.widgets.find(w => w.id === id);

  // ---------- Live data, shared by every widget on the page ----------
  async function call(path, payload, binary = false) {
    // The browser may have paired since this script loaded.
    if (typeof api === "function") return api(path, payload, binary);
    let key = "";
    try { key = localStorage.getItem("sounddeck-key") || ""; } catch {}
    const headers = {"X-SoundDeck": "1"};
    if (key) headers["X-SoundDeck-Key"] = key;
    const options = {headers, cache: "no-store", signal: AbortSignal.timeout(4000)};
    if (payload) {
      options.method = "POST";
      headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(payload);
    }
    const response = await fetch(path, options);
    if (response.ok && binary) return response.blob();
    const body = await response.json();
    if (!response.ok) throw Object.assign(new Error(body.error), {status: response.status});
    return body;
  }
  const hub = {state: null, media: null, studio: null, levels: Array(88).fill(-90), offline: "", at: {}, busy: {}};
  const RATES = {state: 180, media: 1400, spectrum: 150, studio: 2500};
  let stateRevision = 0;
  async function pull(kind) {
    const revision = stateRevision;
    if (kind === "state" && writing) return;
    hub.busy[kind] = true;
    try {
      if (kind === "state") {
        const state = await call("/api/state");
        if (revision === stateRevision) hub.state = state;
      }
      if (kind === "media") { const data = await call("/api/media"); hub.media = data.session; hub.offline = data.unavailable ? "Media controls unavailable" : ""; }
      if (kind === "spectrum") hub.levels = (await call("/api/spectrum")).levels;
      if (kind === "studio") hub.studio = await call("/api/studio");
    } catch (error) {
      if (kind === "state" && revision === stateRevision) hub.state = null;
      if (kind === "media") { hub.media = null; hub.offline = error.status === 401 ? "Pair this browser first" : "SoundDeck offline"; }
      if (kind === "spectrum") hub.levels = Array(88).fill(-90);
    } finally {
      hub.busy[kind] = false;
      hub.at[kind] = performance.now();
    }
  }
  // Only visible parts request data or animate. Checking offsetParent on each
  // frame used to force layout between writes for every gallery preview.
  const live = new Set(), mounted = new WeakMap();
  const visibility = new IntersectionObserver(entries => {
    for (const entry of entries) {
      const inst = mounted.get(entry.target);
      if (!inst) continue;
      if (entry.isIntersecting) live.add(inst);
      else live.delete(inst);
    }
    scheduleFrame();
  });
  setInterval(() => {
    if (document.hidden || window.soundDeckIdle || !live.size) return;
    const wanted = new Set(), now = performance.now();
    for (const inst of live) inst.needs.forEach(n => wanted.add(n));
    for (const kind of wanted) if (!hub.busy[kind] && now - (hub.at[kind] || 0) >= RATES[kind]) pull(kind);
  }, 40);

  let writing = false;
  const queued = {};
  let inFlight = null;
  function widgetVolume(channel) {
    const device = hub.state?.[channel];
    const pending = queued[channel + "volume"] ?? inFlight;
    if (device?.volume == null) return null;
    return pending?.channel === channel && pending.action === "volume" && pending.expectedDevice === device.default
      ? pending.value : device.volume;
  }
  function wheelVolume(el, channel, dragging = () => false) {
    el.title = channel === "output" ? "Scroll to adjust speaker volume" : "Scroll to adjust microphone level";
    el.addEventListener("wheel", event => {
      const current = widgetVolume(channel);
      if (!event.deltaY || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey ||
          Math.abs(event.deltaX) > Math.abs(event.deltaY) || dragging() || current == null ||
          !hub.state[channel].default || el.closest(".gallery, .builder-preview")) return;
      event.preventDefault();
      const next = Math.min(100, Math.max(0, current - 2 * Math.sign(event.deltaY)));
      if (next !== current) change(channel, "volume", next);
    }, {passive: false});
  }
  async function change(channel, action, value) {
    stateRevision++;
    queued[channel + action] = {channel, action, value, expectedDevice: hub.state?.[channel]?.default};
    if (writing) return;
    writing = true;
    try {
      while (Object.keys(queued).length) {
        const [slot, job] = Object.entries(queued)[0];
        delete queued[slot];
        const current = hub.state?.[job.channel];
        if (!current || current.default !== job.expectedDevice) continue;
        inFlight = job;
        try {
          hub.state = await call("/api/change", job);
        } catch { delete queued[slot]; }
        finally { inFlight = null; }
      }
    } finally {
      writing = false;
      hub.at.state = 0;
    }
  }
  async function mediaAction(action) {
    if (!hub.media) return;
    try { await call("/api/media", {source: hub.media.source, action}); } catch {}
    hub.at.media = 0;
  }
  const art = {token: null, url: null, loading: null};
  function artwork(token) {
    if (!token) return null;
    if (art.token === token) return art.url;
    if (art.loading !== token) {
      art.loading = token;
      call(`/api/artwork/${token}`, null, true).then(blob => {
        if (art.url) URL.revokeObjectURL(art.url);
        art.url = URL.createObjectURL(blob);
      }).catch(() => { art.url = null; }).finally(() => { art.token = token; art.loading = null; });
    }
    return null;
  }

  // ---------- Readings for gauges ----------
  const BIN_HZ = Array.from({length: 88}, (_, i) => 25 * 800 ** (i / 87));
  function band(lo, hi) {
    const bins = BIN_HZ.flatMap((f, i) => f >= lo && f < hi ? [i] : []);
    return () => 10 * Math.log10(bins.reduce((sum, i) => sum + 10 ** (hub.levels[i] / 10), 0) / bins.length);
  }
  const BANDS = {bass: band(25, 250), mid: band(250, 4000), treble: band(4000, 20001)};
  const unit = v => Math.min(1, Math.max(0, v));
  const dbText = db => db <= -89 ? "−∞" : String(Math.round(db)).replace("-", "−");
  function reading(source) {
    if (source === "out-level" || source === "in-level") {
      const channel = hub.state?.[source === "out-level" ? "output" : "input"];
      const db = channel?.peak > 0 ? 20 * Math.log10(channel.peak) : -90;
      return {v: unit((db + 48) / 48), text: dbText(db), unit: "dB", label: source === "out-level" ? "OUT" : "MIC"};
    }
    if (source === "out-volume" || source === "in-volume") {
      const volume = widgetVolume(source === "out-volume" ? "output" : "input");
      return {v: volume == null ? 0 : volume / 100, text: volume == null ? "––" : String(volume), unit: "%",
        label: source === "out-volume" ? "VOLUME" : "MIC VOL"};
    }
    if (source === "loudness") {
      const db = Math.max(...hub.levels);
      return {v: unit((db + 66) / 60), text: dbText(db), unit: "dB", label: "LOUD"};
    }
    const db = BANDS[source]();
    return {v: unit((db + 84) / 66), text: dbText(db), unit: "dB", label: source.toUpperCase()};
  }
  const ease = (current, target, dt, up, down) => current + (target - current) * (1 - (1 - (target > current ? up : down)) ** (dt / 16.7));

  // ---------- Building blocks ----------
  const h = (tag, props = {}, ...kids) => { const node = Object.assign(document.createElement(tag), props); node.append(...kids); return node; };
  const SVG = "http://www.w3.org/2000/svg";
  const s = (tag, attrs = {}, ...kids) => {
    const node = document.createElementNS(SVG, tag);
    for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
    node.append(...kids);
    return node;
  };
  const ICON = {
    previous: "M6 5h2.4v14H6zM20 5v14L9.5 12z", next: "M15.6 5H18v14h-2.4zM4 5l10.5 7L4 19z",
    play: "M7 4.5v15L19.5 12z", pause: "M6 5h4.2v14H6zM13.8 5H18v14h-4.2z", speaker: "M3 9h4l5-4.5v15L7 15H3z",
  };
  function icon(name, cross = false) {
    const svg = s("svg", {viewBox: "0 0 24 24", "aria-hidden": "true"}, s("path", {d: ICON[name]}));
    if (cross) svg.append(s("path", {d: "M15.5 9.5l5 5m0-5l-5 5", class: "x"}));
    return svg;
  }
  function muteButton(channel, glyph) {
    const label = channel === "output" ? "Mute speakers" : "Mute microphone";
    const button = h("button", {type: "button", className: "wb mute-sw", title: label});
    button.setAttribute("aria-label", label);
    if (glyph) button.append(icon("speaker", true));
    else button.append(h("i"), h("span", {textContent: channel === "output" ? "SPK" : "MIC"}));
    button.onclick = () => { const c = hub.state?.[channel]; if (c?.muted != null) change(channel, "mute", !c.muted); };
    return {el: button, tick() {
      const c = hub.state?.[channel];
      const disabled = c?.muted == null, pressed = String(c?.muted === true);
      if (button.disabled !== disabled) button.disabled = disabled;
      if (button.getAttribute("aria-pressed") !== pressed) button.setAttribute("aria-pressed", pressed);
    }};
  }
  function themeOf(canvas) {
    const css = getComputedStyle(canvas), v = name => css.getPropertyValue(name).trim();
    return {trace: v("--plot-trace") || "#8f8", hot: v("--plot-hot") || "#f80", grid: v("--plot-grid") || "#333",
      curve: v("--plot-curve") || "#fc8", label: v("--plot-label") || "#999", font: v("--font-lcd") || "monospace",
      style: v("--spectrum-style") || "line"};
  }
  let paintVersion = 0;
  document.addEventListener("sounddeck-theme", () => { paintVersion++; });
  function sizeCanvas(canvas, sample, animate = false) {
    const width = canvas.clientWidth, height = canvas.clientHeight;
    if (!width || !height) return null;
    const scale = devicePixelRatio || 1;
    const resized = canvas.width !== Math.round(width * scale) || canvas.height !== Math.round(height * scale);
    if (!animate && !resized && canvas.sample === sample && canvas.paintVersion === paintVersion) return null;
    canvas.sample = sample;
    if (resized) {
      canvas.width = Math.round(width * scale); canvas.height = Math.round(height * scale);
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.clearRect(0, 0, width, height);
    if (canvas.paintVersion !== paintVersion) { canvas.theme = themeOf(canvas); canvas.paintVersion = paintVersion; }
    return {ctx, width, height, theme: canvas.theme};
  }

  // Each gauge style returns {el, draw(value 0–1, reading, peak 0–1)}.
  const GAUGES = {
    needle() {
      const cx = 60, cy = 66, from = -50, to = 50;
      const at = (deg, r) => [cx + Math.sin(deg * Math.PI / 180) * r, cy - Math.cos(deg * Math.PI / 180) * r];
      const arc = (a, b, r) => { const [x0, y0] = at(a, r), [x1, y1] = at(b, r); return `M${x0} ${y0}A${r} ${r} 0 0 1 ${x1} ${y1}`; };
      const svg = s("svg", {viewBox: "0 0 120 72", class: "g-svg"},
        s("path", {d: arc(from, to, 50), class: "g-scale"}), s("path", {d: arc(from + (to - from) * .75, to, 50), class: "g-red"}));
      for (let i = 0; i <= 10; i++) {
        const deg = from + (to - from) * i / 10, [x1, y1] = at(deg, 50), [x2, y2] = at(deg, i % 5 ? 45.5 : 42);
        svg.append(s("line", {x1, y1, x2, y2, class: i >= 8 ? "g-tick hot" : "g-tick"}));
      }
      const label = s("text", {x: 60, y: 46, class: "g-label"});
      const needle = s("line", {x1: cx, y1: cy, x2: cx, y2: cy - 55, class: "g-needle"});
      svg.append(label, needle, s("circle", {cx, cy, r: 4.5, class: "g-pivot"}));
      let shownLabel = "";
      return {el: h("div", {className: "p-gauge g-needle-box face"}, svg), draw(v, r) {
        needle.setAttribute("transform", `rotate(${(from + (to - from) * v).toFixed(2)} ${cx} ${cy})`);
        if (shownLabel !== r.label) label.textContent = shownLabel = r.label;
      }};
    },
    ring() {
      const ring = (cls) => s("circle", {cx: 50, cy: 50, r: 40, pathLength: 100, class: cls, transform: "rotate(135 50 50)"});
      const value = s("text", {x: 50, y: 56, class: "g-value"}), label = s("text", {x: 50, y: 74, class: "g-label"});
      const bar = ring("g-arcv");
      const svg = s("svg", {viewBox: "0 0 100 100", class: "g-svg"}, ring("g-track"), bar, value, label);
      let shown = "";
      return {el: h("div", {className: "p-gauge g-ring-box face"}, svg), draw(v, r) {
        bar.setAttribute("stroke-dasharray", `${(v * 75).toFixed(2)} 100`);
        if (shown !== r.text + r.label) { shown = r.text + r.label; value.textContent = r.text; label.textContent = r.label; }
      }};
    },
    arc() {
      const cx = 60, cy = 60, segs = [];
      const svg = s("svg", {viewBox: "0 0 120 74", class: "g-svg"});
      for (let i = 0; i < 24; i++) {
        const a = (-104 + i * 208 / 23) * Math.PI / 180;
        segs.push(svg.appendChild(s("line", {x1: cx + Math.sin(a) * 39, y1: cy - Math.cos(a) * 39,
          x2: cx + Math.sin(a) * 53, y2: cy - Math.cos(a) * 53, class: i >= 19 ? "g-seg hot" : "g-seg"})));
      }
      const value = s("text", {x: 60, y: 58, class: "g-value"}), label = s("text", {x: 60, y: 70, class: "g-label"});
      svg.append(value, label);
      let shown = "", lit = -1;
      return {el: h("div", {className: "p-gauge g-arc-box face"}, svg), draw(v, r, peak) {
        const count = Math.round(v * 24), top = Math.min(23, Math.round(peak * 24) - 1);
        if (count * 100 + top !== lit) { lit = count * 100 + top; segs.forEach((seg, i) => seg.classList.toggle("on", i < count || (i === top && top > 0))); }
        if (shown !== r.text + r.label) { shown = r.text + r.label; value.textContent = r.text; label.textContent = r.label + " " + r.unit; }
      }};
    },
    bar() {
      const fill = h("i"), mark = h("b"), label = h("span"), value = h("strong");
      return {el: h("div", {className: "p-gauge g-bar-box"}, h("div", {className: "g-row"}, label, value), h("div", {className: "g-bar"}, fill, mark)),
        draw(v, r, peak) {
          fill.style.width = (v * 100).toFixed(1) + "%";
          mark.style.left = `calc(${(peak * 100).toFixed(1)}% - .2em)`;
          label.textContent = r.label; value.textContent = r.text + " " + r.unit;
        }};
    },
    led() {
      const segs = Array.from({length: 14}, (_, i) => h("i", {className: i >= 11 ? "hot" : ""}));
      const label = h("span");
      let lit = -1;
      return {el: h("div", {className: "p-gauge g-led-box"}, h("div", {className: "g-ladder"}, ...segs), label), draw(v, r, peak) {
        const count = Math.round(v * 14), top = Math.min(13, Math.round(peak * 14) - 1);
        if (count * 100 + top !== lit) { lit = count * 100 + top; segs.forEach((seg, i) => seg.classList.toggle("on", i < count || (i === top && top > 0))); }
        label.textContent = r.label;
      }};
    },
    digital() {
      const value = h("strong"), small = h("small"), label = h("span");
      return {el: h("div", {className: "p-gauge g-digital face"}, h("div", {className: "g-num"}, value, small), label), draw(v, r) {
        value.textContent = r.text; small.textContent = r.unit; label.textContent = r.label;
      }};
    },
  };

  function drawBars(canvas, choice, peaks) {
    const styleName = choice === "auto" ? (root.dataset.spectrum === "auto" ? canvas.theme?.style : root.dataset.spectrum || canvas.theme?.style) : choice;
    const frame = sizeCanvas(canvas, hub.levels, styleName === "peaks");
    if (!frame) return;
    const {ctx, width, height, theme} = frame, pad = 4;
    const override = root.dataset.spectrum && root.dataset.spectrum !== "auto" ? root.dataset.spectrum : "";
    const style = choice === "auto" ? override || theme.style : choice;
    const y = db => height - pad - (height - pad * 2) * unit((db + 84) / 78);
    const levels = hub.levels;
    if (style === "line") {
      ctx.beginPath();
      levels.forEach((db, i) => { const x = pad + (width - pad * 2) * i / 87; i ? ctx.lineTo(x, y(db)) : ctx.moveTo(x, y(db)); });
      ctx.strokeStyle = theme.trace; ctx.lineWidth = 1.6; ctx.stroke();
      ctx.lineTo(width - pad, height - pad); ctx.lineTo(pad, height - pad); ctx.closePath();
      ctx.globalAlpha = .3; ctx.fillStyle = theme.trace; ctx.fill(); ctx.globalAlpha = 1;
      return;
    }
    const count = Math.max(8, Math.min(32, Math.floor((width - pad * 2) / (style === "led" ? 8 : 6))));
    const per = levels.length / count, slot = (width - pad * 2) / count, gap = Math.max(1, Math.round(slot * .25));
    for (let i = 0; i < count; i++) {
      let level = -90;
      for (let k = Math.floor(i * per); k < Math.floor((i + 1) * per); k++) level = Math.max(level, levels[k]);
      const x = pad + i * slot + gap / 2, w = slot - gap, top = y(level), tall = height - pad - top;
      if (style === "led") {
        const step = 4, lit = Math.floor(tall / step), hotFrom = Math.floor((height - pad - y(-14)) / step);
        for (let n = 0; n < lit; n++) { ctx.fillStyle = n >= hotFrom ? theme.hot : theme.trace; ctx.fillRect(x, height - pad - (n + 1) * step + 1, w, step - 1.5); }
      } else if (style === "mirror") {
        ctx.fillStyle = theme.trace; ctx.fillRect(x, height / 2 - tall / 2, w, Math.max(1, tall));
      } else {
        ctx.fillStyle = theme.trace; ctx.fillRect(x, top, w, tall);
      }
      if (style === "peaks") {
        peaks[i] = Math.max(level, (peaks[i] ?? -90) - 1.2);
        ctx.fillStyle = theme.hot; ctx.fillRect(x, y(peaks[i]) - 2, w, 2);
      }
    }
  }

  const timeFormat = new Intl.DateTimeFormat([], {hour: "2-digit", minute: "2-digit"});
  const dateFormat = new Intl.DateTimeFormat([], {weekday: "short", month: "short", day: "numeric"});
  let clockMinute = -1, clockTime, clockDay;
  function updateClock() {
    const minute = Math.floor(Date.now() / 60000);
    if (minute === clockMinute) return;
    clockMinute = minute;
    clockTime = timeFormat.format();
    clockDay = dateFormat.format();
  }
  // Each part returns {el, needs: [data kinds], tick(dt)}.
  const IMPL = {
    screen(part) {
      const run = h("span"), main = h("div", {className: "lcd-main"}, run), sub = h("div", {className: "lcd-sub"});
      const el = h("div", {className: "p-screen face" + (part.show === "clock" || part.show === "level" ? " big" : "")}, main, sub);
      let shown = "";
      return {el, needs: part.show === "track" ? ["media"] : part.show === "clock" ? [] : ["state"], tick() {
        updateClock();
        const time = clockTime;
        let a, b;
        if (part.show === "track") {
          const m = hub.media;
          a = m ? [m.title, m.artist].filter(Boolean).join(" — ") : hub.offline || "Nothing playing";
          b = `${m?.status || "Idle"} · ${time}`;
        } else if (part.show === "clock") {
          a = time; b = clockDay;
        } else if (part.show === "device") {
          const out = hub.state?.output;
          a = out?.devices?.find(d => d.id === out.default)?.name || (out ? "No speakers" : "Offline");
          b = out ? `${out.muted ? "Muted" : "Volume"} · ${out.volume ?? "–"}%` : "Waiting for SoundDeck";
        } else {
          a = reading("out-level").text + " dB"; b = "Speaker peak";
        }
        if (shown === a + "\n" + b) return;
        shown = a + "\n" + b;
        run.textContent = a; sub.textContent = b;
        main.classList.remove("scroll");
        // Too long to fit: run two copies side by side so the text loops without a blank gap.
        if (run.offsetWidth > main.clientWidth + 1) { run.textContent = `${a}   ·   ${a}   ·   `; main.classList.add("scroll"); }
      }};
    },
    transport(part) {
      const button = (action, label, name, cls = "") => {
        const b = h("button", {type: "button", className: "wb " + cls, title: label}, icon(name));
        b.setAttribute("aria-label", label);
        b.onclick = () => mediaAction(action);
        return b;
      };
      const previous = button("previous", "Previous", "previous"), play = button("playPause", "Play", "play", "play"), next = button("next", "Next", "next");
      const mute = part.set === "full" ? muteButton("output", true) : null;
      const list = part.set === "play" ? [play] : [previous, play, next];
      if (mute) list.push(mute.el);
      let playing = null;
      return {el: h("div", {className: "p-transport"}, ...list), needs: mute ? ["media", "state"] : ["media"], tick() {
        const m = hub.media, c = m?.controls || {};
        if (previous.disabled !== !c.previous) previous.disabled = !c.previous;
        if (next.disabled !== !c.next) next.disabled = !c.next;
        if (play.disabled !== !c.playPause) play.disabled = !c.playPause;
        if (playing !== Boolean(m?.playing)) {
          playing = Boolean(m?.playing);
          play.replaceChildren(icon(playing ? "pause" : "play"));
          play.title = playing ? "Pause" : "Play";
          play.setAttribute("aria-label", play.title);
        }
        mute?.tick();
      }};
    },
    knob(part) {
      const channel = part.source, count = 27, ticks = [];
      const svg = s("svg", {viewBox: "0 0 100 100", class: "k-svg", "aria-hidden": "true"});
      for (let i = 0; i < count; i++) {
        const a = (-135 + i * 270 / (count - 1)) * Math.PI / 180, outer = i % 13 === 0 ? 48 : 46;
        ticks.push(svg.appendChild(s("line", {x1: 50 + Math.sin(a) * 41, y1: 50 - Math.cos(a) * 41,
          x2: 50 + Math.sin(a) * outer, y2: 50 - Math.cos(a) * outer, class: "k-tick"})));
      }
      const cap = h("div", {className: "k-cap"}, h("i"));
      const dial = h("div", {className: "k-dial", tabIndex: 0}, svg, cap);
      const name = channel === "output" ? "Speaker volume" : "Microphone level";
      dial.setAttribute("role", "slider"); dial.setAttribute("aria-label", name);
      dial.setAttribute("aria-valuemin", "0"); dial.setAttribute("aria-valuemax", "100");
      const value = h("strong");
      const el = h("div", {className: "p-knob"}, dial, h("div", {className: "k-label"}, h("span", {textContent: channel === "output" ? "VOL" : "MIC"}), value));
      let shown = null, drag = null;
      const current = () => widgetVolume(channel) ?? 0;
      const set = v => {
        if (hub.state?.[channel]?.volume == null) return;
        change(channel, "volume", Math.round(Math.min(100, Math.max(0, v))));
      };
      dial.addEventListener("pointerdown", event => {
        if (event.button !== 0) return;
        event.preventDefault(); event.stopPropagation();
        drag = {x: event.clientX, y: event.clientY, v: current()};
        dial.setPointerCapture(event.pointerId);
      });
      dial.addEventListener("pointermove", event => {
        if (drag) set(drag.v + (drag.y - event.clientY) * .6 + (event.clientX - drag.x) * .25);
      });
      dial.addEventListener("pointerup", () => { drag = null; });
      dial.addEventListener("pointercancel", () => { drag = null; });
      wheelVolume(dial, channel, () => !!drag);
      dial.addEventListener("keydown", event => {
        const step = {ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1, PageUp: 10, PageDown: -10}[event.key];
        if (step) { event.preventDefault(); set(current() + step); }
      });
      return {el, needs: ["state"], tick() {
        const known = hub.state?.[channel]?.volume != null, v = current();
        if (shown === v + String(known)) return;
        shown = v + String(known);
        cap.style.setProperty("--turn", `${v * 2.7 - 135}deg`);
        ticks.forEach((tick, i) => tick.classList.toggle("lit", v > 0 && i <= (count - 1) * v / 100));
        value.textContent = known ? String(v) : "––";
        dial.setAttribute("aria-valuenow", String(v));
      }};
    },
    gauge(part) {
      const gauge = GAUGES[part.style]();
      if (part.style === "ring" && ["out-volume", "in-volume"].includes(part.source)) {
        gauge.el.classList.add("volume-ring");
        wheelVolume(gauge.el, part.source === "out-volume" ? "output" : "input");
      }
      let shown = 0, peak = 0, peakAt = 0, lastDraw = "";
      const slow = part.style === "needle";
      return {el: gauge.el, needs: /level|volume/.test(part.source) ? ["state"] : ["spectrum"], tick(dt) {
        const r = reading(part.source), now = performance.now();
        shown = ease(shown, r.v, dt, slow ? .2 : .55, slow ? .07 : .16);
        if (shown >= peak) { peak = shown; peakAt = now; } else if (now - peakAt > 900) peak = Math.max(shown, peak - dt / 1800);
        const key = Math.round(shown * 1000) + "|" + Math.round(peak * 1000) + "|" + r.text;
        if (lastDraw !== key) { gauge.draw(shown, r, peak); lastDraw = key; }
      }};
    },
    spectrum(part) {
      const canvas = h("canvas", {className: "p-spectrum face"}), peaks = [];
      canvas.setAttribute("aria-hidden", "true");
      return {el: canvas, needs: ["spectrum"], tick() { drawBars(canvas, part.style, peaks); }};
    },
    eq() {
      const canvas = h("canvas", {className: "p-eq face"}), tag = h("span", {className: "eq-tag"});
      canvas.setAttribute("aria-hidden", "true");
      return {el: h("div", {className: "p-eqbox"}, canvas, tag), needs: ["studio"], tick() {
        const frame = sizeCanvas(canvas, hub.studio);
        if (!frame) return;
        const {ctx, width, height, theme} = frame, curve = hub.studio?.curve || Array(10).fill(0), mid = height / 2;
        const slot = (width - 8) / curve.length;
        ctx.fillStyle = theme.grid; ctx.fillRect(4, mid, width - 8, 1);
        curve.forEach((gain, i) => {
          const tall = (height / 2 - 4) * Math.max(-1, Math.min(1, gain / 12));
          ctx.fillStyle = theme.curve;
          ctx.fillRect(4 + i * slot + slot * .2, tall > 0 ? mid - tall : mid, slot * .6, Math.max(1, Math.abs(tall)));
        });
        const text = !hub.studio ? "EQ –" : hub.studio.enabled ? "EQ ON" : "EQ BYPASS";
        if (tag.textContent !== text) { tag.textContent = text; tag.classList.toggle("on", Boolean(hub.studio?.enabled)); }
      }};
    },
    art() {
      const img = h("img", {alt: "", hidden: true}), disc = h("div", {className: "disc"}, img, h("i"));
      const el = h("div", {className: "p-art"}, disc);
      let url = null;
      return {el, needs: ["media"], tick() {
        el.classList.toggle("spin", Boolean(hub.media?.playing));
        const next = artwork(hub.media?.artwork);
        if (next !== url) { url = next; img.hidden = !url; if (url) img.src = url; else img.removeAttribute("src"); }
      }};
    },
    mute() {
      const speaker = muteButton("output"), mic = muteButton("input");
      return {el: h("div", {className: "p-mute"}, speaker.el, mic.el), needs: ["state"], tick() { speaker.tick(); mic.tick(); }};
    },
    label(part, def) { return {el: h("div", {className: "p-label", textContent: def.name})}; },
  };

  // ---------- Shells ----------
  const ROUND = new Set(["orb", "bezel"]);
  function decorate(el, shell) {
    const ring = (cls, count, radius, offset, hit) => {
      const box = h("div", {className: cls});
      for (let i = 0; i < count; i++) {
        const a = (offset + i * 360 / count) * Math.PI / 180, dot = h("i", {className: hit ? "wg-hit" : ""});
        dot.style.left = `${50 + Math.sin(a) * radius}%`; dot.style.top = `${50 - Math.cos(a) * radius}%`;
        box.append(dot);
      }
      return box;
    };
    if (shell === "orb") el.append(ring("wg-studs", 14, 50, 13, true));
    if (shell === "bezel") el.append(ring("wg-screws", 4, 44, 0, false));
    if (shell === "pod") el.append(h("div", {className: "wg-ears"}, h("i", {className: "wg-hit"}), h("i", {className: "wg-hit"})), h("div", {className: "wg-grille"}));
    if (shell === "wings") for (const side of ["l", "r"]) el.append(h("div", {className: `wg-wing ${side} wg-hit`}, h("i"), h("i"), h("i")));
    if (shell === "blob") el.append(h("div", {className: "wg-lens wg-hit"}));
  }
  function fit(inst) {
    const {el, body} = inst, width = body.offsetWidth, height = body.offsetHeight;
    if (!width) return;
    const em = parseFloat(getComputedStyle(el).fontSize);
    const size = Math.ceil(Math.hypot(width, height) + em * (inst.def.shell === "bezel" ? 3.2 : 2.4));
    el.style.width = el.style.height = size + "px";
  }
  function mount(def) {
    const el = h("div", {className: `wg shell-${def.shell} finish-${def.finish} wg-hit`});
    if (def.skin) el.dataset.skin = def.skin;
    el.style.setProperty("--wg-scale", def.scale);
    el.append(h("div", {className: "wg-gloss"}));
    decorate(el, def.shell);
    const body = h("div", {className: "wg-body"});
    if (def.shell === "slab") body.append(h("div", {className: "wg-title"}, h("span", {textContent: def.name})));
    const parts = def.parts.map(part => IMPL[part.type](part, def));
    if (!parts.length) body.append(h("p", {className: "wg-empty", textContent: "Add parts in the builder"}));
    body.append(...parts.map(part => part.el));
    el.append(body);
    const inst = {def, el, body, parts, needs: new Set(parts.flatMap(part => part.needs || [])),
      tick(dt) { for (const part of parts) part.tick?.(dt); },
      destroy() { visibility.unobserve(el); mounted.delete(el); live.delete(inst); inst.observer?.disconnect(); el.remove(); }};
    if (ROUND.has(def.shell)) { inst.observer = new ResizeObserver(() => fit(inst)); inst.observer.observe(body); }
    mounted.set(el, inst);
    visibility.observe(el);
    return inst;
  }
  let last = performance.now(), animation = 0;
  function scheduleFrame() {
    if (!animation && live.size && !window.soundDeckIdle && !document.hidden) animation = requestAnimationFrame(frame);
  }
  function frame(now) {
    animation = 0;
    if (!live.size || window.soundDeckIdle || document.hidden) return;
    const dt = Math.min(120, now - last);
    last = now;
    for (const inst of live) inst.tick(dt);
    scheduleFrame();
  }
  function resumeFrames() {
    cancelAnimationFrame(animation);
    animation = 0;
    scheduleFrame();
  }
  document.addEventListener("sounddeck-visibility", resumeFrames);
  document.addEventListener("visibilitychange", resumeFrames);

  // ---------- Floating windows ----------
  const popups = {};
  function openFloating(def) {
    if (host) host.postMessage(`open|${def.id}|${def.sx ?? "x"}|${def.sy ?? "x"}|${def.top ? 1 : 0}`);
    else popups[def.id] = window.open(`/widget.html#id=${def.id}`, `sounddeck-${def.id}`, "popup,width=360,height=400");
  }
  function setFloating(id, on) {
    mutate(st => { const d = st.widgets.find(w => w.id === id); if (d) d.floating = on; });
    const def = findDef(id);
    if (on && def) openFloating(def);
    if (!on) { if (host) host.postMessage(`close|${id}`); else popups[id]?.close(); }
  }

  // ---------- widget.html: one widget on its own ----------
  function widgetPage() {
    const id = new URLSearchParams(location.hash.slice(1)).get("id");
    const stage = document.getElementById("stage");
    root.classList.toggle("hosted", Boolean(host));
    let inst = null, signature = "", observer = null, pendingShape = 0, lastShape = "";
    function scheduleShape() {
      if (!pendingShape && !window.soundDeckIdle) pendingShape = requestAnimationFrame(shape);
    }
    const len = (value, size) => value.endsWith("%") ? parseFloat(value) / 100 * size : parseFloat(value) || 0;
    function shape() {
      pendingShape = 0;
      if (!inst || window.soundDeckIdle) return;
      const box = stage.getBoundingClientRect();
      if (!host) {
        try { window.resizeTo(Math.ceil(box.width) + outerWidth - innerWidth + 24, Math.ceil(box.height) + outerHeight - innerHeight + 24); } catch {}
        return;
      }
      // Measure in page coordinates: a window smaller than the widget may have scrolled it.
      const dx = scrollX, dy = scrollY, pieces = [];
      for (const node of stage.querySelectorAll(".wg-hit")) {
        const r = node.getBoundingClientRect();
        if (r.width < 1 || r.height < 1) continue;
        const css = getComputedStyle(node);
        const radii = ["TopLeft", "TopRight", "BottomRight", "BottomLeft"].map(corner => {
          const [rx, ry = rx] = css[`border${corner}Radius`].split(" ");
          return [len(rx, r.width), len(ry, r.height)];
        });
        const f = Math.min(1, r.width / (radii[0][0] + radii[1][0] || 1), r.width / (radii[3][0] + radii[2][0] || 1),
          r.height / (radii[0][1] + radii[3][1] || 1), r.height / (radii[1][1] + radii[2][1] || 1));
        pieces.push([r.left + dx, r.top + dy, r.width, r.height, ...radii.flat().map(v => v * f)].map(v => v.toFixed(1)).join(","));
      }
      const message = `shape|${devicePixelRatio || 1}|${Math.ceil(box.right + dx)}|${Math.ceil(box.bottom + dy)}|${pieces.join(";")}`;
      if (lastShape !== message) { lastShape = message; host.postMessage(message); }
    }
    function tab(def) {
      const close = h("button", {type: "button", title: "Close widget", textContent: "×"});
      close.setAttribute("aria-label", "Close widget");
      close.onclick = () => { setFloating(id, false); if (!host) window.close(); };
      const bar = h("div", {className: "wg-tab wg-hit"});
      if (host) {
        const pin = h("button", {type: "button", title: def.top ? "Stop keeping on top" : "Keep on top", textContent: "▲"});
        pin.setAttribute("aria-pressed", String(def.top));
        pin.setAttribute("aria-label", "Keep on top of other windows");
        pin.onclick = () => {
          mutate(st => { const d = st.widgets.find(w => w.id === id); if (d) d.top = !d.top; });
          const on = findDef(id)?.top;
          host.postMessage(`top|${on ? 1 : 0}`);
          pin.setAttribute("aria-pressed", String(on)); pin.title = on ? "Stop keeping on top" : "Keep on top";
        };
        bar.append(pin);
      }
      bar.append(close);
      return bar;
    }
    function show() {
      const def = findDef(id);
      if (!def) {
        inst?.destroy(); inst = null; signature = "";
        stage.replaceChildren(h("p", {className: "wg-missing", textContent: "This widget is no longer on the desk."}));
        if (host) host.postMessage("close");
        return;
      }
      const next = JSON.stringify({...def, x: 0, y: 0, sx: 0, sy: 0, floating: true, top: true});
      if (next === signature) return;
      signature = next;
      inst?.destroy();
      document.title = `${def.name} · SoundDeck`;
      inst = mount(def);
      const holder = h("div", {className: "wg-holder"}, inst.el);
      holder.style.setProperty("--wg-scale", def.scale);
      holder.append(tab(def));
      stage.replaceChildren(holder);
      observer?.disconnect();
      observer = new ResizeObserver(scheduleShape);
      observer.observe(holder);
    }
    window.addEventListener("storage", event => { if (event.key === STORE) { store = load(); show(); } });
    document.addEventListener("sounddeck-theme", scheduleShape);
    window.addEventListener("resize", () => { scrollTo(0, 0); scheduleShape(); });
    host?.addEventListener("message", event => {
      const [kind, x, y] = String(event.data).split("|");
      if (kind === "idle" || kind === "active") {
        window.soundDeckIdle = kind === "idle";
        resumeFrames();
        if (!window.soundDeckIdle) { store = load(); show(); lastShape = ""; scheduleShape(); }
      }
      if (kind === "pos") mutate(st => { const d = st.widgets.find(w => w.id === id); if (d) { d.sx = Math.round(+x); d.sy = Math.round(+y); } });
    });
    window.matchMedia(`(resolution: ${devicePixelRatio}dppx)`).addEventListener("change", scheduleShape);
    // Screen coordinates stay stable as the window moves under the pointer.
    // Coalesce motion, but always forward the release point even for a very short drag.
    stage.addEventListener("pointerdown", event => {
      if (host && event.isPrimary && event.button === 0 && !event.target.closest("button, .k-dial, .volume-ring")) {
        event.preventDefault();
        stage.setPointerCapture(event.pointerId);
        const scale = devicePixelRatio || 1;
        let dx = 0, dy = 0, queued = 0;
        const update = e => {
          dx = Math.round((e.screenX - event.screenX) * scale);
          dy = Math.round((e.screenY - event.screenY) * scale);
        };
        const move = e => {
          if (e.pointerId !== event.pointerId) return;
          update(e);
          if (!queued) queued = requestAnimationFrame(() => {
            queued = 0;
            host.postMessage(`move|${dx}|${dy}`);
          });
        };
        const end = e => {
          if (e.pointerId !== event.pointerId) return;
          if (e.type === "pointerup") update(e);
          cancelAnimationFrame(queued);
          stage.removeEventListener("pointermove", move);
          for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) stage.removeEventListener(type, end);
          host.postMessage(`drop|${dx}|${dy}`);
        };
        host.postMessage("drag");
        stage.addEventListener("pointermove", move);
        for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) stage.addEventListener(type, end);
      }
    });
    show();
  }

  // ---------- The Widgets tab ----------
  function deckPage() {
    const pane = document.getElementById("widgets");
    if (!pane) return;
    const narrow = window.matchMedia("(max-width: 720px)");
    const card = (title, note, ...content) => h("section", {className: "studio-card"},
      h("div", {className: "instrument-head"}, h("div", {}, h("h2", {textContent: title}), h("p", {textContent: note}))), ...content);
    const button = (text, onclick, cls = "secondary") => h("button", {type: "button", className: cls, textContent: text, onclick});
    const select = (list, label) => {
      const node = h("select");
      for (const [value, name] of list) node.add(new Option(name, value));
      node.setAttribute("aria-label", label);
      return node;
    };
    const field = (label, control) => h("label", {className: "field"}, label, control);

    // Desk
    const desk = h("div", {className: "desk"});
    const deskNote = host
      ? "Hover over a widget and choose Float. Closing the dashboard keeps widgets active. Right-click SoundDeck in the system tray to manage them."
      : "Drag widgets to arrange them. Float one to open it in its own small window.";
    const deskActions = h("div", {className: "actions"});
    function closeAll() {
      mutate(st => st.widgets.forEach(w => { w.floating = false; }));
      host.postMessage("closeall");
      renderDesk();
    }
    if (host) deskActions.append(button("Close floating widgets", closeAll));
    const missing = st => STARTERS.filter(([name]) => !st.widgets.some(w => w.name === name));
    const restore = button("Restore starter widgets", () => {
      mutate(st => {
        for (const preset of missing(st).slice(0, 40 - st.widgets.length))
          st.widgets.push(clean(starter(preset)));
      });
      renderDesk();
    });
    deskActions.append(restore);
    host?.addEventListener("message", event => {
      const [command, id] = String(event.data).split("|");
      if (command === "manage") {
        document.getElementById("show-widgets").click();
        window.scrollTo(0, 0);
      } else if (command === "closeall") {
        closeAll();
      } else if (["float", "unfloat", "closed"].includes(command) && ID.test(id)) {
        store = load();
        const def = findDef(id);
        if (!def) return;
        if (command === "closed") {
          if (!def.floating) return;
          mutate(st => { const w = st.widgets.find(item => item.id === id); if (w) w.floating = false; });
        } else setFloating(id, command === "float");
        renderDesk();
      }
    });
    const deskCard = card("Your desk", deskNote, desk, deskActions);
    const items = new Map();
    let stack = 1;
    const deskHeight = () => {
      if (narrow.matches) { desk.style.minHeight = ""; return; }
      let bottom = 0;
      for (const {wrap} of items.values()) bottom = Math.max(bottom, wrap.offsetTop + wrap.offsetHeight);
      desk.style.minHeight = Math.max(420, bottom + 28) + "px";
    };
    const sizer = new ResizeObserver(() => deskHeight());
    const deskKey = d => JSON.stringify([d.name, d.shell, d.finish, d.skin, d.scale, d.parts]);
    let lastMenu = "", heightFrame = 0;
    function updateFloat(control, def) {
      control.textContent = def.floating ? "Floating" : "Float";
      control.setAttribute("aria-pressed", String(def.floating));
      control.title = def.floating ? "Close the floating copy" : host ? "Pin on the Windows desktop" : "Open in its own window";
    }
    function renderDesk() {
      restore.hidden = !missing(store).length || store.widgets.length >= 40;
      const menu = ["desk", ...store.widgets.flatMap(w => [w.id, w.name.replace(/[|\r\n]/g, " ")])].join("|");
      if (host && menu !== lastMenu) { host.postMessage(menu); lastMenu = menu; }
      const remaining = new Set(store.widgets.map(w => w.id));
      for (const [id, item] of items) {
        if (remaining.has(id)) continue;
        sizer.unobserve(item.wrap);
        item.inst.destroy();
        item.wrap.remove();
        items.delete(id);
      }
      const empty = desk.querySelector(".desk-empty");
      if (store.widgets.length) empty?.remove();
      else if (!empty) desk.append(h("p", {className: "desk-empty", textContent: "Your desk is empty. Add a widget from the gallery below or build your own."}));
      if (!heightFrame) heightFrame = requestAnimationFrame(() => { heightFrame = 0; deskHeight(); });
      for (const def of store.widgets) {
        const old = items.get(def.id), key = deskKey(def);
        if (old && old.key === key) {
          if (old.def.floating !== def.floating || old.float.getAttribute("aria-pressed") !== String(def.floating)) updateFloat(old.float, def);
          if (!old.wrap.classList.contains("dragging")) {
            if (old.def.x !== def.x) old.wrap.style.left = def.x + "px";
            if (old.def.y !== def.y) old.wrap.style.top = def.y + "px";
            Object.assign(old.def, def);
          }
          continue;
        }
        if (old) { sizer.unobserve(old.wrap); old.inst.destroy(); }
        const inst = mount(def);
        const float = button(def.floating ? "Floating" : "Float", () => {
          setFloating(def.id, !findDef(def.id)?.floating);
          renderDesk();
        });
        updateFloat(float, def);
        const tools = h("div", {className: "desk-tools"},
          button("Edit", () => edit(def.id)), float,
          button("Copy", () => { mutate(st => st.widgets.push(clean({...def, id: "", floating: false, x: def.x + 28, y: def.y + 28}))); renderDesk(); }),
          button("Remove", () => {
            if (!window.confirm(`Remove “${def.name}” from the desk?`)) return;
            if (def.floating) setFloating(def.id, false);
            mutate(st => { st.widgets = st.widgets.filter(w => w.id !== def.id); });
            renderDesk();
          }));
        const wrap = h("div", {className: "desk-item"}, tools, inst.el);
        wrap.style.left = def.x + "px"; wrap.style.top = def.y + "px";
        inst.el.addEventListener("pointerdown", event => {
          if (event.button !== 0 || narrow.matches || event.target.closest("button, .k-dial")) return;
          event.preventDefault();
          const start = {x: event.clientX, y: event.clientY, left: def.x, top: def.y};
          const maxX = Math.max(0, desk.clientWidth - wrap.offsetWidth);
          let x = def.x, y = def.y, pending = 0;
          wrap.style.zIndex = ++stack;
          wrap.classList.add("dragging");
          wrap.setPointerCapture(event.pointerId);
          const paint = () => {
            pending = 0;
            wrap.style.transform = `translate3d(${x - start.left}px, ${y - start.top}px, 0)`;
          };
          const move = e => {
            if (e.pointerId !== event.pointerId) return;
            x = Math.min(maxX, Math.round(Math.max(0, start.left + e.clientX - start.x) / 4) * 4);
            y = Math.min(5000, Math.round(Math.max(0, start.top + e.clientY - start.y) / 4) * 4);
            if (!pending) pending = requestAnimationFrame(paint);
          };
          const end = e => {
            if (e.pointerId !== event.pointerId) return;
            if (e.type === "pointerup") move(e);
            wrap.removeEventListener("pointermove", move);
            for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) wrap.removeEventListener(type, end);
            cancelAnimationFrame(pending);
            wrap.style.transform = "";
            wrap.classList.remove("dragging");
            if (x === start.left && y === start.top) return;
            def.x = x; def.y = y;
            wrap.style.left = x + "px"; wrap.style.top = y + "px";
            mutate(st => { const d = st.widgets.find(w => w.id === def.id); if (d) { d.x = x; d.y = y; } });
            deskHeight();
          };
          wrap.addEventListener("pointermove", move);
          for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) wrap.addEventListener(type, end);
        });
        items.set(def.id, {wrap, inst, def, float, key});
        if (old) old.wrap.replaceWith(wrap);
        else desk.append(wrap);
        sizer.observe(wrap);
      }
    }

    // Builder
    let draft = clean({name: "My widget", shell: "orb", finish: "chrome", skin: "", parts: [{type: "screen"}, {type: "transport"}]});
    let editing = null, preview = null;
    const name = h("input", {maxLength: 28, autocomplete: "off"});
    const shell = select(SHELLS, "Shape"), finish = select(FINISHES, "Finish");
    const skin = select([["", "Follow the app"], ...skins], "Skin");
    const scale = h("input", {type: "range", min: 60, max: 180, step: 5});
    const scaleText = h("output");
    const shellNote = h("p", {className: "builder-note"});
    const partList = h("ol", {className: "part-list"});
    const addType = select(Object.entries(PARTS).map(([id, p]) => [id, p.name]), "Part to add");
    const stage = h("div", {className: "builder-stage"});
    const title = h("h3", {className: "builder-title"});
    const saveButton = button("Add to desk", saveDraft, "primary");
    const code = h("textarea", {rows: 3, spellcheck: false});
    code.setAttribute("aria-label", "Widget code");
    const codeNote = h("p", {className: "builder-note", role: "status"});
    const mini = (text, label, onclick, disabled) => {
      const b = h("button", {type: "button", className: "secondary mini", textContent: text, onclick, disabled, title: label});
      b.setAttribute("aria-label", label);
      return b;
    };
    function renderParts() {
      partList.replaceChildren(...draft.parts.map((part, index) => {
        const row = h("li", {className: "part-row"}, h("strong", {textContent: PARTS[part.type].name}));
        for (const [option, list] of Object.entries(PARTS[part.type].options)) {
          const control = select(list, `${PARTS[part.type].name} ${option}`);
          control.value = part[option];
          control.onchange = () => { draft.parts[index][option] = control.value; changed(); };
          row.append(control);
        }
        const move = to => { draft.parts.splice(to, 0, draft.parts.splice(index, 1)[0]); changed(true); };
        row.append(h("span", {className: "part-moves"},
          mini("↑", "Move part up", () => move(index - 1), index === 0),
          mini("↓", "Move part down", () => move(index + 1), index === draft.parts.length - 1),
          mini("×", "Remove part", () => { draft.parts.splice(index, 1); changed(true); })));
        return row;
      }));
      if (!draft.parts.length) partList.append(h("li", {className: "builder-note", textContent: "No parts yet. Add one below."}));
    }
    function changed(structure = false) {
      draft = clean(draft);
      if (structure) renderParts();
      const shapeKey = JSON.stringify([draft.shell, draft.parts]);
      if (preview?.shapeKey !== shapeKey) {
        preview?.destroy();
        preview = mount({...draft});
        preview.shapeKey = shapeKey;
        stage.replaceChildren(preview.el);
      } else {
        const el = preview.el;
        if (preview.def.scale !== draft.scale) el.style.setProperty("--wg-scale", draft.scale);
        if (preview.def.finish !== draft.finish) el.classList.replace("finish-" + preview.def.finish, "finish-" + draft.finish);
        if (preview.def.skin !== draft.skin) {
          if (draft.skin) el.dataset.skin = draft.skin;
          else delete el.dataset.skin;
          paintVersion++;
        }
        if (preview.def.name !== draft.name) el.querySelectorAll(".wg-title span, .p-label").forEach(n => { n.textContent = draft.name; });
        Object.assign(preview.def, draft);
      }
      shellNote.textContent = SHELLS.find(([id]) => id === draft.shell)[2];
      scaleText.textContent = Math.round(draft.scale * 100) + "%";
      title.textContent = editing ? `Editing “${findDef(editing)?.name || draft.name}”` : "New widget";
      saveButton.textContent = editing ? "Save changes" : "Add to desk";
      if (document.activeElement !== code) code.value = JSON.stringify(share(draft));
    }
    const share = def => ({name: def.name, shell: def.shell, finish: def.finish, skin: def.skin, scale: def.scale, parts: def.parts});
    function syncForm() {
      name.value = draft.name; shell.value = draft.shell; finish.value = draft.finish; skin.value = draft.skin;
      scale.value = Math.round(draft.scale * 100);
      changed(true);
    }
    name.oninput = () => { draft.name = name.value; changed(); };
    shell.onchange = () => { draft.shell = shell.value; changed(); };
    finish.onchange = () => { draft.finish = finish.value; changed(); };
    skin.onchange = () => { draft.skin = skin.value; changed(); };
    scale.oninput = () => { draft.scale = scale.value / 100; changed(); };
    const addButton = button("Add part", () => {
      if (draft.parts.length >= 8) { codeNote.textContent = "A widget holds up to eight parts."; return; }
      draft.parts.push({type: addType.value}); changed(true);
    });
    function spot() {
      const width = Math.max(320, desk.clientWidth || 900), n = store.widgets.length, cols = Math.max(1, Math.floor(width / 250));
      return {x: 24 + (n % cols) * 250, y: 24 + Math.floor(n / cols) * 230};
    }
    function saveDraft() {
      if (editing && findDef(editing)) {
        mutate(st => { const i = st.widgets.findIndex(w => w.id === editing); if (i >= 0) st.widgets[i] = clean({...st.widgets[i], ...share(draft)}); });
      } else {
        const def = clean({...share(draft), ...spot()});
        mutate(st => st.widgets.push(def));
        editing = def.id;
      }
      codeNote.textContent = "Saved to your desk.";
      renderDesk(); changed();
    }
    function edit(id) {
      const def = findDef(id);
      if (!def) return;
      editing = id; draft = clean(structuredClone(def)); codeNote.textContent = "";
      syncForm();
      builderCard.scrollIntoView({behavior: "smooth", block: "start"});
    }
    function start(def) {
      editing = null; draft = clean({...structuredClone(def), id: ""}); codeNote.textContent = "";
      syncForm();
    }
    const builderCard = card("Widget builder", "Pick a shape and a finish, then stack parts: screens, buttons, knobs and gauges.",
      h("div", {className: "builder"},
        h("div", {className: "builder-form"},
          field("Name", name),
          h("div", {className: "builder-row"}, field("Shape", shell), field("Finish", finish)),
          shellNote,
          h("div", {className: "builder-row"}, field("Skin", skin), h("label", {className: "field"}, h("span", {}, "Size ", scaleText), scale)),
          h("h3", {className: "builder-sub", textContent: "Parts"}), partList,
          h("div", {className: "add-part"}, addType, addButton),
          h("div", {className: "actions"}, saveButton, button("Start over", () => start({name: "My widget", shell: "slab", finish: "skin", parts: [{type: "screen"}]}), "plain")),
          h("details", {className: "share-widget"}, h("summary", {textContent: "Share this widget"}),
            h("p", {className: "builder-note", textContent: "Copy the code to another screen, or paste one here and choose Load code."}),
            code, h("div", {className: "actions"},
              button("Copy code", async () => {
                try { await navigator.clipboard.writeText(code.value); codeNote.textContent = "Code copied."; }
                catch { code.select(); codeNote.textContent = "Press Ctrl+C to copy."; }
              }),
              button("Load code", () => {
                try { start(JSON.parse(code.value)); codeNote.textContent = "Loaded. Choose Add to desk to keep it."; }
                catch { codeNote.textContent = "That code could not be read."; }
              })),
            codeNote)),
        h("div", {className: "builder-preview"}, title, stage)));

    // Gallery
    const gallery = h("div", {className: "gallery"});
    for (const preset of PRESETS) {
      const inst = mount(clean({...preset, scale: .66})), frame = h("div", {className: "gallery-stage"}, inst.el);
      // Previews shrink to fit their tile. Speaker wings hang 4.6em outside the body on each side.
      new ResizeObserver(() => {
        const current = parseFloat(inst.el.style.getPropertyValue("--wg-scale")) || .66;
        const perScale = (inst.el.offsetWidth + (preset.shell === "wings" ? 9.2 * 12 * current : 0)) / current;
        const room = frame.clientWidth - 20;
        if (room > 0 && perScale > 0) inst.el.style.setProperty("--wg-scale", Math.max(.35, Math.min(.66, room / perScale)).toFixed(3));
      }).observe(frame);
      gallery.append(h("article", {className: "gallery-tile"}, frame,
        h("div", {className: "gallery-foot"}, h("strong", {textContent: preset.name}),
          button("Customise", () => { start(preset); builderCard.scrollIntoView({behavior: "smooth", block: "start"}); }, "plain"),
          button("Add", () => { mutate(st => st.widgets.push(clean({...preset, ...spot()}))); renderDesk(); deskCard.scrollIntoView({behavior: "smooth", block: "start"}); }))));
    }
    const galleryCard = card("Gallery", "Ready-made widgets. Add one as it is, or customise it first.", gallery);

    pane.append(deskCard, builderCard, galleryCard);
    renderDesk(); syncForm();
    narrow.addEventListener("change", () => { renderDesk(); });
    window.addEventListener("storage", event => {
      if (event.key !== STORE) return;
      store = load();
      renderDesk();
    });
    // The Windows app reopens widgets that were floating when it last closed.
    if (host) for (const def of store.widgets) if (def.floating) openFloating(def);
  }

  if (onWidgetPage) widgetPage(); else deckPage();
})();
