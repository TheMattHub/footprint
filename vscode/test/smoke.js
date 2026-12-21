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
const shown = [];
const config = { home: "", statusBar: true, scenes: true };

const fake = {
  StatusBarAlignment: { Right: 2 },
  Uri: { joinPath: (u, ...p) => ({ fsPath: path.join(u.fsPath, ...p) }) },
  window: {
    state: { focused: true },
    createStatusBarItem: () => ({ text: "", visible: false, show() { this.visible = true; }, hide() { this.visible = false; }, dispose() {} }),
    registerWebviewViewProvider: () => ({ dispose() {} }),
    showInformationMessage: () => {},
  },
  workspace: {
    getConfiguration: () => ({ get: (k) => config[k] }),
    onDidChangeConfiguration: () => ({ dispose() {} }),
  },
  commands: { registerCommand: () => ({ dispose() {} }), executeCommand: async () => {} },
};
const load = Module._load;
Module._load = function (request, ...rest) {
  return request === "vscode" ? fake : load.call(this, request, ...rest);
};
const ext = require("../extension.js");

function today() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

// An old milestone on disk at start-up is not played again.
fs.writeFileSync(path.join(dir, "last-milestone.json"), JSON.stringify({ time: "old", text: "old news", tier: 1, mode: "gentle", scene: "lake" }));
fs.writeFileSync(path.join(dir, `statusline-${today()}.txt`), "Today: 💧 4.2 L of water · 🌳 310 g CO2 ▂▆ · A quip.");
const context = { subscriptions: [], extensionUri: { fsPath: path.join(__dirname, "..") } };
const api = ext.activate(context);
assert.strictEqual(api.bar.text, "💧 4.2 L of water · 🌳 310 g CO2 ▂▆");
assert.ok(api.bar.tooltip.includes("A quip."));

// The panel opens: its webview gets a strict CSP page and shows the last milestone without replaying it.
let onMessage = null;
const view = {
  webview: {
    cspSource: "vscode-resource:",
    asWebviewUri: (u) => ({ toString: () => "vscode-resource:" + u.fsPath.replace(/\\/g, "/") }),
    onDidReceiveMessage: (f) => { onMessage = f; },
    postMessage: (m) => { posted.push(m); return Promise.resolve(true); },
  },
  show: (keep) => shown.push(keep),
  onDidDispose: () => {},
};
api.auditor.resolveWebviewView(view);
assert.match(view.webview.html, /default-src 'none'/);
assert.doesNotMatch(view.webview.html, /unsafe-(inline|eval)/);
onMessage({ ready: true });
assert.deepStrictEqual(posted.pop(), { scene: "lake", tier: 1, mode: "gentle", text: "old news", play: false });

// A new milestone plays in the panel, keeps the keyboard focus and flashes in the status bar.
fs.writeFileSync(path.join(dir, "last-milestone.json"), JSON.stringify({ time: "new", text: "The bear moved out.", tier: 3, mode: "evil", scene: "bear" }));
api.onMilestone();
assert.deepStrictEqual(posted.pop(), { scene: "bear", tier: 3, mode: "evil", text: "The bear moved out.", play: true });
assert.deepStrictEqual(shown, [true]);
assert.ok(api.bar.text.includes("The bear moved out."));
api.onMilestone(); // same file again: nothing new
assert.strictEqual(posted.length, 0);

// Every scene and face the panel can ask for is in media/.
const media = path.join(__dirname, "..", "media");
for (const s of ["tree", "lake", "glacier", "squirrel", "bear"]) assert.ok(fs.existsSync(path.join(media, s + ".png")), s);
for (const m of ["gentle", "evil"]) for (const t of [1, 2, 3]) assert.ok(fs.existsSync(path.join(media, `face-${m}-${t}.png`)));

context.subscriptions.forEach((s) => s.dispose());
fs.rmSync(dir, { recursive: true, force: true });
console.log("smoke ok");
process.exit(0); // the bar's 10-second flash timer would otherwise keep node alive
