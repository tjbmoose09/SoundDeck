// Run with Node and jsdom installed. No browser, hardware or network required.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {JSDOM} = require("jsdom");
const read = file => fs.readFileSync(path.join(__dirname, "../web", file), "utf8");
const tick = () => new Promise(resolve => setImmediate(resolve));
const key = "sd2." + "a".repeat(43);

async function fixture(desktop) {
  const dom = new JSDOM(read("index.html"), {
    url: desktop ? "http://127.0.0.1:8765/" : "http://192.168.0.2:8765/#pair=abc",
    runScripts:"outside-only", pretendToBeVisual:true
  });
  const w = dom.window, doc = w.document, get = sel => doc.querySelector(sel);
  const errors = [], calls = [], intervals = [];
  w.addEventListener("error", event => errors.push(event.error));
  w.matchMedia = () => ({matches:false, addEventListener(){}});
  w.IntersectionObserver = w.ResizeObserver = class {observe(){} disconnect(){} unobserve(){}};
  w.setInterval = (fn, ms) => intervals.push({fn, ms});
  w.HTMLDialogElement.prototype.showModal = function() { this.open = true; };
  w.HTMLDialogElement.prototype.close = function() { this.open = false; };
  w.URL.createObjectURL = () => "blob:test";
  w.URL.revokeObjectURL = () => {};
  w.confirm = () => true;
  w.prompt = () => "Office";
  const mock = {
    paired:desktop, devices:[], players:[
      {source:"a", app:"Music", track:"1", title:"Album", playing:false, controls:{playPause:true}},
      {source:"b", app:"Video", track:"2", title:"Episode", playing:true, position:30, duration:120,
        rate:1, shuffle:false, repeat:"off", controls:{playPause:true, seek:true, rate:true, shuffle:true, repeat:true}}
    ]
  };
  w.fetch = async (url, options) => {
    const body = JSON.parse(options.body || "null");
    calls.push({url, body});
    const reply = (data, status=200) => ({status, ok:status===200, json:async () => data});
    if (url === "/api/pair") {
      if (body.code !== "abc") return reply({error:"Invalid code"},401);
      mock.paired = true;
      return reply({key});
    }
    if (!desktop && (!mock.paired || options.headers["X-SoundDeck-Key"] !== key)) return reply({error:"Pair"},401);
    if (url === "/api/access") return reply({desktop});
    if (url === "/api/devices") {
      if (body?.action === "invite") return reply({code:"abc", images:["data:image/png;base64,AA=="], links:["http://192.168.0.2:8765/#pair=abc"],remaining:300});
      if (body?.action === "revoke") mock.devices = mock.devices.filter(d => d.id !== body.id);
      if (body?.action === "rename") mock.devices.find(d => d.id === body.id).name = body.name;
      return reply({devices:mock.devices,activity:[],remaining:0});
    }
    if (url === "/api/remote") return reply(body ? {ok:true} : {sessions:mock.players});
    if (url === "/api/state" || url === "/api/change") return reply({
      output:{volume:50,default:"evo",devices:[{id:"evo",name:"EVO 4"}],muted:false},input:{devices:[]}});
    if (url === "/api/media") return reply({session:null});
    if (url === "/api/music") return reply({players:[], count:0});
    return reply({error:"Stub"},503);
  };
  for (const s of doc.scripts) vm.runInContext(read(s.getAttribute("src").slice(1)), dom.getInternalVMContext());
  await tick();
  const click = async selector => { get(selector).click(); await tick(); };
  const poll = async ms => { for (const entry of intervals) if (entry.ms === ms) entry.fn(); await tick(); };
  const finish = () => { w.close(); assert.deepEqual(errors, []); };
  return {mock, w, get, calls, click, poll, finish};
}

async function phone() {
  const {w, get, mock, calls, click, poll, finish} = await fixture(false);
  assert.equal(w.location.hash, "");
  assert(get("#locked").open);
  assert.equal(get("#unlock-key").value,"abc");
  assert(get("#pair-button").hidden);
  get("#unlock-form").dispatchEvent(new w.Event("submit", {cancelable:true}));
  await tick();
  assert.equal(w.localStorage.getItem("sounddeck-key"), key);
  assert(!get("#locked").open && !get("#remote").hidden);
  assert.equal(get("#remote-title").textContent, "Episode");
  const last = url => calls.filter(c => c.url === url && c.body).at(-1)?.body;
  await click('[data-step="10"]');
  assert.deepEqual(last("/api/remote"), {source:"b", track:"2", action:"seek", value:40});
  await click('[data-command="shuffle"]');
  assert.equal(last("/api/remote").value,true);
  await click("#remote-down");
  assert.deepEqual(last("/api/change"), {channel:"output", action:"volume",value:45,expectedDevice:"evo"});
  await click("#remote-tabs button");
  await click('[data-command="playPause"]');
  assert.equal(last("/api/remote").source,"a");
  assert(get('[data-command="next"]').disabled);
  assert(get("#remote-timeline").hidden);
  mock.players.shift();
  await poll(1500);
  assert(get("#remote-track").hidden);
  assert.equal(get("#remote-tabs").children.length,1);
  await click("#remote-tabs button");
  assert.equal(get("#remote-title").textContent, "Episode");
  await click("#remote-search");
  assert(!get("#music").hidden);
  await click("#music-remote");
  assert(!get("#remote").hidden);
  mock.paired = false;
  await poll(1500);
  assert(get("#locked").open);
  assert.equal(w.localStorage.getItem("sounddeck-key"),null);
  finish();
}

async function host() {
  const {get, mock, click, poll, finish} = await fixture(true);
  assert(!get("#studio").hidden);
  await click("#pair-button");
  await click("#invite");
  assert.equal(get("#desktop-key").value,"abc");
  mock.devices.push({name:"Phone",id:"id",active:true,paired:100,last:200,address:"192.168.0.3"});
  await poll(2500);
  assert(get("#invite-panel").hidden);
  assert.equal(get("#device-list strong").textContent, "Phone");
  await click("#device-list button");
  assert.equal(get("#device-list strong").textContent, "Office");
  await click("#device-list button:last-child");
  assert.equal(get("#device-list").children.length,0);
  finish();
}
(async () => { await phone(); await host(); console.log("Phone remote and host management DOM checks passed."); })()
  .catch(e => { console.error(e); process.exit(1); });
