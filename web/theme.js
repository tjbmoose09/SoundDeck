"use strict";
// Appearance: skins, colour mode, accents and per-section skins. Settings are kept per browser,
// so the desktop window and each paired phone can wear their own look.
(() => {
  const KEY = "sounddeck-appearance";
  const root = document.documentElement;
  const SKINS = [
    {id: "studio", name: "Studio", note: "The original deck. Follows the colour mode and accent below."},
    {id: "bevel", name: "Bevel 98", note: "Grey bevelled chassis, striped title bars and a green LCD."},
    {id: "phosphor", name: "Phosphor", note: "Green CRT terminal with scanlines and glow."},
    {id: "chrome", name: "Chrome Orb", note: "Bubbly brushed silver around blue-grey LCD glass."},
    {id: "glacier", name: "Glacier", note: "Blue anodised metal with silver gel buttons."},
    {id: "disco", name: "Neon Disco", note: "Black chassis, amber LEDs and red title strips."},
    {id: "glass", name: "Glasswave", note: "Glossy smoked glass with lime visualiser bars."},
    {id: "nebula", name: "Nebula", note: "Deep-space starfield with cyan glow."},
    {id: "crimson", name: "Crimson Pod", note: "Rounded black pod with a red scanline LCD."},
    {id: "handheld", name: "Handheld", note: "Four-shade green pocket-console screen."},
  ];
  const ACCENTS = [
    {id: "mint", name: "Mint", dark: "#a5edbd", light: "#1f8a50"},
    {id: "clay", name: "Clay", dark: "#e5947a", light: "#c15f3c"},
    {id: "sky", name: "Sky", dark: "#8cc8ff", light: "#2a74c9"},
    {id: "iris", name: "Iris", dark: "#b9a8ff", light: "#6247d6"},
    {id: "amber", name: "Amber", dark: "#f4c76b", light: "#a86f0c"},
    {id: "rose", name: "Rose", dark: "#ff9cb9", light: "#c23a66"},
    {id: "graphite", name: "Graphite", dark: "#d7dcd9", light: "#3b4341"},
  ];
  const SECTIONS = [
    {id: "header", name: "Header & tabs", note: "Brand, status and the view switcher"},
    {id: "studio", name: "Sound studio", note: "Spectrum, EQ, profiles and calibration"},
    {id: "remote", name: "Remote", note: "Player tabs, transport and PC volume"},
    {id: "mixer", name: "Mixer & media", note: "Now playing, volume dials and devices"},
    {id: "music", name: "Music", note: "Search, results and the player card"},
    {id: "widgets", name: "Widgets", note: "Desk, builder and gallery (widgets can wear their own skin too)"},
    {id: "appearance", name: "Appearance", note: "This tab"},
  ];
  const SPECTRUMS = [["auto", "Skin default"], ["line", "Filled line"], ["bars", "Bars"], ["peaks", "Bars with falling peaks"],
    ["led", "LED segments"], ["mirror", "Mirrored bars"]];
  const DEFAULTS = {skin: "studio", mode: "dark", accent: "mint", custom: "#a5edbd", sections: {}, spectrum: "auto", effects: true};
  const skinIds = SKINS.map(s => s.id), hex = /^#[0-9a-f]{6}$/i;
  const media = window.matchMedia("(prefers-color-scheme: dark)");

  function clean(value) {
    const v = value && typeof value === "object" ? value : {};
    const sections = {};
    for (const {id} of SECTIONS) if (skinIds.includes(v.sections?.[id])) sections[id] = v.sections[id];
    return {
      skin: skinIds.includes(v.skin) ? v.skin : DEFAULTS.skin,
      mode: ["light", "dark", "system"].includes(v.mode) ? v.mode : DEFAULTS.mode,
      accent: [...ACCENTS.map(a => a.id), "custom"].includes(v.accent) ? v.accent : DEFAULTS.accent,
      custom: hex.test(v.custom) ? v.custom.toLowerCase() : DEFAULTS.custom,
      sections,
      spectrum: SPECTRUMS.some(([id]) => id === v.spectrum) ? v.spectrum : DEFAULTS.spectrum,
      effects: v.effects !== false,
    };
  }
  let settings = DEFAULTS;
  try { settings = clean(JSON.parse(localStorage.getItem(KEY) || "{}")); } catch { settings = clean({}); }

  const resolvedMode = () => settings.mode === "system" ? (media.matches ? "dark" : "light") : settings.mode;
  function ink(color) {
    const [r, g, b] = [1, 3, 5].map(i => parseInt(color.slice(i, i + 2), 16) / 255)
      .map(c => c <= .03928 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4);
    return .2126 * r + .7152 * g + .0722 * b > .32 ? "#10231b" : "#ffffff";
  }
  function accentColor() {
    if (settings.accent === "custom") return settings.custom;
    return ACCENTS.find(a => a.id === settings.accent)[resolvedMode()];
  }

  function apply() {
    root.dataset.skin = settings.skin;
    root.dataset.mode = resolvedMode();
    root.dataset.effects = settings.effects ? "on" : "off";
    root.dataset.spectrum = settings.spectrum;
    const accent = accentColor();
    root.style.setProperty("--user-accent", accent);
    root.style.setProperty("--user-accent-ink", ink(accent));
    for (const {id} of SECTIONS) {
      for (const el of document.querySelectorAll(`[data-section="${id}"]`)) {
        if (settings.sections[id]) el.dataset.skin = settings.sections[id];
        else el.removeAttribute("data-skin");
      }
    }
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = getComputedStyle(root).getPropertyValue("--bg").trim() || "#111416";
    document.dispatchEvent(new CustomEvent("sounddeck-theme"));
  }
  function update(changes) {
    settings = clean({...settings, ...changes});
    try { localStorage.setItem(KEY, JSON.stringify(settings)); } catch {}
    apply();
    render();
  }
  media.addEventListener("change", () => { if (settings.mode === "system") { apply(); render(); } });
  // Floating widget windows and other tabs follow appearance changes made elsewhere on this PC.
  window.addEventListener("storage", event => {
    if (event.key !== KEY) return;
    try { settings = clean(JSON.parse(event.newValue || "{}")); } catch { settings = clean({}); }
    apply(); render();
  });
  window.SoundDeckTheme = {SKINS};
  apply();  // Runs in <head> so the page never flashes the wrong skin.

  const el = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };
  let ui = null;

  function build() {
    const pane = document.getElementById("appearance");
    if (!pane) return;
    const grid = el("div", {className: "skin-grid", role: "group"});
    grid.setAttribute("aria-label", "Skins");
    const tiles = SKINS.map(skin => {
      const screen = el("span", {className: "skin-screen"});
      [38, 62, 84, 70, 52, 92, 76, 58, 40, 66, 48, 30].forEach(h => {
        const bar = el("i"); bar.style.height = h + "%"; screen.append(bar);
      });
      screen.append(el("b", {textContent: "01:23"}));
      const tile = el("button", {type: "button", className: "skin-tile"}, screen,
        el("span", {className: "skin-meta"}, el("span", {className: "skin-knob"}),
          el("span", {}, el("span", {className: "skin-name", textContent: skin.name}),
            el("small", {className: "skin-note", textContent: skin.note}))));
      tile.dataset.skin = skin.id;
      tile.onclick = () => update({skin: skin.id});
      grid.append(tile);
      return tile;
    });

    const modes = el("div", {className: "seg", role: "group"});
    modes.setAttribute("aria-label", "Colour mode");
    const modeButtons = [["light", "Light"], ["dark", "Dark"], ["system", "Match system"]].map(([id, label]) => {
      const button = el("button", {type: "button", textContent: label});
      button.onclick = () => update({mode: id});
      modes.append(button);
      return [id, button];
    });
    const swatches = el("div", {className: "swatches", role: "group"});
    swatches.setAttribute("aria-label", "Accent colour");
    const swatchButtons = ACCENTS.map(a => {
      const button = el("button", {type: "button", className: "swatch", title: a.name}, el("span"), a.name);
      button.onclick = () => update({accent: a.id});
      swatches.append(button);
      return [a, button];
    });
    const picker = el("input", {type: "color", value: settings.custom, title: "Custom accent"});
    picker.setAttribute("aria-label", "Custom accent colour");
    picker.oninput = () => update({accent: "custom", custom: picker.value});
    const custom = el("label", {className: "swatch custom"}, picker, el("span"), "Custom");
    swatches.append(custom);

    const rows = SECTIONS.map(section => {
      const select = el("select");
      select.add(new Option("Follow overall skin", ""));
      for (const skin of SKINS) select.add(new Option(skin.name, skin.id));
      select.setAttribute("aria-label", section.name + " skin");
      select.onchange = () => update({sections: {...settings.sections, [section.id]: select.value}});
      return [section, select, el("label", {className: "section-row"},
        el("span", {}, section.name, el("small", {textContent: section.note})), select)];
    });
    const spectrum = el("select");
    for (const [id, label] of SPECTRUMS) spectrum.add(new Option(label, id));
    spectrum.onchange = () => update({spectrum: spectrum.value});
    const effects = el("input", {type: "checkbox"});
    effects.onchange = () => update({effects: effects.checked});
    const code = el("textarea", {id: "theme-code", spellcheck: false});
    code.setAttribute("aria-label", "Theme code");
    const codeStatus = el("p", {className: "appearance-note", role: "status"});
    const copy = el("button", {type: "button", className: "secondary", textContent: "Copy code"});
    copy.onclick = async () => {
      code.value = JSON.stringify(settings);
      try { await navigator.clipboard.writeText(code.value); codeStatus.textContent = "Theme code copied."; }
      catch { code.select(); codeStatus.textContent = "Select the code above and copy it."; }
    };
    const paste = el("button", {type: "button", className: "secondary", textContent: "Apply code"});
    paste.onclick = () => {
      try { update(clean(JSON.parse(code.value))); codeStatus.textContent = "Theme applied."; }
      catch { codeStatus.textContent = "That theme code could not be read."; }
    };
    const reset = el("button", {type: "button", className: "plain", textContent: "Reset appearance"});
    reset.onclick = () => { if (window.confirm("Reset every appearance setting on this screen?")) update(DEFAULTS); };

    const head = (title, text) => el("div", {className: "instrument-head"},
      el("div", {}, el("h2", {textContent: title}), el("p", {textContent: text})));
    pane.append(
      el("div", {className: "studio-card"}, head("Skins", "Choose the overall look of this screen. Give individual sections their own skin further down."), grid),
      el("div", {className: "studio-pair"},
        el("section", {className: "studio-card appearance-card"}, head("Colour", "Light, dark and accent themes for the Studio skin."),
          el("p", {className: "appearance-sub", textContent: "Mode"}), modes,
          el("p", {className: "appearance-sub", textContent: "Accent"}), swatches,
          el("p", {className: "appearance-note", textContent: "Retro skins keep their own palettes. Set a section to Studio to use these colours there."})),
        el("section", {className: "studio-card appearance-card"}, head("Section skins", "Mix skins across the deck."),
          el("div", {className: "section-rows"}, ...rows.map(r => r[2])),
          el("label", {className: "field"}, "Spectrum style", spectrum),
          el("label", {className: "check"}, effects, "Scanlines, glow and motion"))),
      el("div", {className: "studio-card"}, head("Share a theme", "Copy this screen's appearance to another screen, or paste a code you saved."),
        el("label", {className: "field"}, "Theme code", code),
        el("div", {className: "actions"}, copy, paste, reset), codeStatus));
    ui = {tiles, modeButtons, swatchButtons, custom, picker, rows, spectrum, effects, code};
    render();
  }

  function render() {
    if (!ui) return;
    ui.tiles.forEach(tile => tile.setAttribute("aria-pressed", tile.dataset.skin === settings.skin));
    ui.modeButtons.forEach(([id, button]) => button.setAttribute("aria-pressed", id === settings.mode));
    const mode = resolvedMode();
    ui.swatchButtons.forEach(([a, button]) => {
      button.style.setProperty("--sw", a[mode]);
      button.setAttribute("aria-pressed", a.id === settings.accent);
    });
    ui.custom.style.setProperty("--sw", settings.custom);
    ui.custom.setAttribute("aria-pressed", settings.accent === "custom");
    if (ui.picker.value !== settings.custom) ui.picker.value = settings.custom;
    ui.rows.forEach(([section, select]) => { select.value = settings.sections[section.id] || ""; });
    ui.spectrum.value = settings.spectrum;
    ui.effects.checked = settings.effects;
    if (document.activeElement !== ui.code) ui.code.value = JSON.stringify(settings);
  }

  document.addEventListener("DOMContentLoaded", () => { apply(); build(); });
})();
