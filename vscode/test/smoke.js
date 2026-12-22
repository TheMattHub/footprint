// Smoke test without VS Code: loads extension.js against a fake `vscode` module, writes the files the
// plugin writes, and checks the status bar and the panel react. Run: node vscode/test/smoke.js
const assert = require("assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const Module = require("module");

const dir = fs.mkdtempSync(path.join(os.tmpdir(), "footprint-vscode-"));
process.env.FOOTPRINT_HOME = dir;
const posted = [];
const infos = [];
const opened = [];
const commands = {};
const shown = [];
const notes = [];
const config = { home: "", statusBar: true, scenes: true };
let windowState = null;
const store = {};

const fake = {
  StatusBarAlignment: { Right: 2 },
  Uri: { joinPath: (u, ...p) => ({ fsPath: path.join(u.fsPath, ...p) }), parse: (u) => u },
  env: { openExternal: (u) => { opened.push(u); return Promise.resolve(true); } },
  window: {
    state: { focused: true },
    createStatusBarItem: () => ({ text: "", visible: false, show() { this.visible = true; }, hide() { this.visible = false; }, dispose() {} }),
    registerWebviewViewProvider: () => ({ dispose() {} }),
    onDidChangeWindowState: (f) => { windowState = f; return { dispose() {} }; },
    showInformationMessage: (text) => { notes.push(text); return Promise.resolve(undefined); },
  },
  workspace: {
    getConfiguration: () => ({ get: (k) => config[k] }),
    onDidChangeConfiguration: () => ({ dispose() {} }),
  },
  commands: { registerCommand: (id, f) => { commands[id] = f; return { dispose() {} }; }, executeCommand: async () => {} },
};
const load = Module._load;
Module._load = function (request, ...rest) {
  return request === "vscode" ? fake : load.call(this, request, ...rest);
};
const ext = require("../extension.js");

const p2 = (n) => String(n).padStart(2, "0");
function today() {
  const d = new Date();
  return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`;
}
function now(offsetS) {
  // Local time without zone, as Python's datetime.now().isoformat() writes it.
  const d = new Date(Date.now() + offsetS * 1000);
  return `${today()}T${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`;
}
function milestone(m) {
  fs.writeFileSync(path.join(dir, "last-milestone.json"), JSON.stringify(m));
}

// Before the plugin has run, the bar and the panel say so instead of hiding.
{
  const fresh = ext.activate({ extensionUri: { fsPath: dir }, subscriptions: [], globalState: { get: () => undefined, update: async () => {} } });
  assert.strictEqual(fresh.bar.text, "💧 set up");
  fs.writeFileSync(path.join(dir, "ledger.sqlite"), "");
  fresh.refreshBar();
  assert.strictEqual(fresh.bar.text, "💧 dry so far");
}

// An old milestone on disk at start-up is not played again.
milestone({ time: now(-3600), text: "old news", tier: 1, mode: "gentle", scene: "lake" });
fs.writeFileSync(path.join(dir, `statusline-${today()}.txt`), "Today: 💧 4.2 L of water · 🌳 310 g CO2 ▂▆ · A quip.");
const context = {
  subscriptions: [],
  extensionUri: { fsPath: path.join(__dirname, "..") },
  globalState: { get: (k) => store[k], update: (k, v) => { store[k] = v; return Promise.resolve(); } },
};
const api = ext.activate(context);
assert.strictEqual(api.bar.text, "💧 4.2 L of water · 🌳 310 g CO2 ▂▆");
assert.ok(api.bar.tooltip.includes("A quip."));

// A milestone before the panel was ever opened: a notification offers it, nothing steals focus,
// and the scene plays once the panel opens.
milestone({ time: now(-2), text: "First one.", tier: 1, mode: "gentle", scene: "squirrel" });
api.onMilestone();
assert.deepStrictEqual(notes, ["Thirsty Tokens: First one."]);
let onMessage = null;
const view = {
  webview: {
    cspSource: "vscode-resource:",
    asWebviewUri: (u) => ({ toString: () => "vscode-resource:" + u.fsPath.replace(/\\/g, "/") }),
    onDidReceiveMessage: (f) => { onMessage = f; },
    postMessage: (m) => { (m.info ? infos : posted).push(m.info || m); return Promise.resolve(true); },
  },
  show: (keep) => shown.push(keep),
  onDidDispose: () => {},
};
api.auditor.resolveWebviewView(view);
assert.strictEqual(posted.length, 0); // nothing is sent before the page listens
assert.match(view.webview.html, /default-src 'none'/);
assert.doesNotMatch(view.webview.html, /unsafe-(inline|eval)/);
onMessage({ ready: true });
assert.deepStrictEqual(posted.pop(), { scene: "squirrel", tier: 1, mode: "gentle", text: "First one.", play: true });

// With the status bar off, the panel still gets the numbers.
config.statusBar = false;
infos.length = 0;
api.refreshBar();
assert.strictEqual(infos.length, 1);
config.statusBar = true;
api.refreshBar();

// A scene asked for while the page loads is not replaced by the stored milestone.
api.auditor.resolveWebviewView(view);
api.auditor.preview();
assert.strictEqual(posted.length, 0);
onMessage({ ready: true });
assert.match(posted.pop().text, /preview/);
assert.strictEqual(posted.length, 0);

// The panel shows today's numbers, plays a scene on request, and links to the set-up steps.
assert.deepStrictEqual(infos.pop(), { line: "Today: 💧 4.2 L of water · 🌳 310 g CO2 ▂▆ · A quip.", setup: false });
onMessage({ preview: true });
const shownScene = posted.pop();
assert.ok(shownScene.play && fs.existsSync(path.join(__dirname, "..", "media", shownScene.scene + ".png")));
onMessage({ setup: true });
assert.match(opened.pop(), /^https:\/\/github\.com\/TheMattHub\/footprint/);

// A milestone while no window has focus waits, then plays when this window gets focus.
fake.window.state.focused = false;
milestone({ time: now(-1), text: "The bear moved out.", tier: 3, mode: "evil", scene: "bear" });
api.onMilestone();
assert.strictEqual(posted.length, 0);
fake.window.state.focused = true;
windowState({ focused: true });
assert.deepStrictEqual(posted.pop(), { scene: "bear", tier: 3, mode: "evil", text: "The bear moved out.", play: true });
assert.deepStrictEqual(shown, [true]); // revealed with the keyboard left where it was
assert.ok(api.bar.text.includes("The bear moved out."));
api.onMilestone(); // same file again: nothing new
windowState({ focused: true });
assert.strictEqual(posted.length, 0);

// The plugin's pop-up plays the scene: the panel is not pushed forward, it only shows the last frame.
milestone({ time: now(0) + ".5", text: "On stage.", tier: 2, mode: "gentle", scene: "lake", popup: true });
api.onMilestone();
assert.strictEqual(posted.pop().play, false);
assert.strictEqual(shown.length, 1);
assert.ok(api.bar.text.includes("On stage."));

// Another window already played it (shared state): this one stays quiet.
store.played = now(0); // read once: the clock may tick between two reads
milestone({ time: store.played, text: "Seen elsewhere.", tier: 2, mode: "gentle", scene: "glacier" });
api.onMilestone();
assert.strictEqual(posted.length, 0);

// The webview knows every scene the plugin can pick, and media/ has each scene and face.
const media = path.join(__dirname, "..", "media");
const manifest = JSON.parse(fs.readFileSync(path.join(media, "scenes.json"), "utf8"));
const picked = Object.keys(manifest.pixels).map((f) => f.replace(".png", "")).filter((f) => !/^(face|icon)/.test(f)).sort();
const known = JSON.parse(view.webview.html.match(/const SCENES = (\[[^\]]*\])/)[1]).sort();
assert.deepStrictEqual(known, picked);
for (const s of known) assert.ok(fs.existsSync(path.join(media, s + ".png")), s);
for (const m of ["gentle", "evil"]) for (const t of [1, 2, 3]) assert.ok(fs.existsSync(path.join(media, `face-${m}-${t}.png`)));

// Replaying works for an old milestone too, even while the panel is still loading.
(async () => {
milestone({ time: "2020-01-01T10:00:00", text: "Ancient.", tier: 1, mode: "gentle", scene: "lake" });
api.auditor.resolveWebviewView(view);
await commands["footprint.replay"]();
assert.strictEqual(posted.length, 0);
onMessage({ ready: true });
assert.deepStrictEqual(posted.pop(), { scene: "lake", tier: 1, mode: "gentle", text: "Ancient.", play: true });

context.subscriptions.forEach((s) => s.dispose());
fs.rmSync(dir, { recursive: true, force: true });
console.log("smoke ok");
process.exit(0); // the bar's 10-second flash timer would otherwise keep node alive
})().catch((e) => { console.error(e); process.exit(1); });
