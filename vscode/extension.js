// Thirsty Tokens, Footprint for VS Code: a display for what the Footprint plugin writes to ~/.footprint.
// It reads two files and never runs the plugin, so it adds no tokens and no network calls.
const vscode = require("vscode");
const fs = require("fs");
const os = require("os");
const path = require("path");

const VIEW = "footprint.auditor";
const MILESTONE = "last-milestone.json";

const FRESH_MS = 5 * 60 * 1000; // a milestone older than this is not played any more

function home() {
  const set = vscode.workspace.getConfiguration("footprint").get("home");
  // Local absolute folders only: a network path would make the extension reach out to that host.
  const ok = (p) => p && path.isAbsolute(p) && !/^[\\/]{2}/.test(p);
  if (ok(set)) return set;
  if (ok(process.env.FOOTPRINT_HOME)) return process.env.FOOTPRINT_HOME;
  return path.join(os.homedir(), ".footprint");
}

function today() {
  // Local date, as Python's date.today() names the plugin's file.
  const d = new Date();
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

function readText(file) {
  try {
    return fs.readFileSync(file, "utf8").trim();
  } catch (e) {
    return "";
  }
}

function readMilestone() {
  try {
    const m = JSON.parse(readText(path.join(home(), MILESTONE)));
    return m && typeof m.text === "string" ? m : null;
  } catch (e) {
    return null;
  }
}

class AuditorView {
  constructor(extensionUri) {
    this.extensionUri = extensionUri;
    this.view = null;
    this.pending = null;
  }

  resolveWebviewView(view) {
    this.view = view;
    const media = vscode.Uri.joinPath(this.extensionUri, "media");
    view.webview.options = { enableScripts: true, localResourceRoots: [media] };
    view.webview.html = html(view.webview, media);
    view.webview.onDidReceiveMessage((m) => {
      if (m && m.ready) {
        const first = this.pending || readMilestone();
        this.pending = null;
        if (first) this.post(first, !!first.play);
      }
    });
    view.onDidDispose(() => (this.view = null));
  }

  // Shows the milestone; `play` loads the scene under a new URL, so the animation starts again.
  post(m, play) {
    if (!this.view) {
      this.pending = Object.assign({}, m, { play });
      return false;
    }
    this.view.webview.postMessage({ scene: m.scene, tier: m.tier, mode: m.mode, text: m.text, play });
    return true;
  }

  play(m) {
    if (this.view) {
      this.view.show(true); // true: keep the keyboard where the user is typing
      return this.post(m, true);
    }
    // The panel has not been opened in this window, and opening it from here would take the
    // keyboard focus. Offer it instead; the scene waits and plays when the panel opens.
    this.pending = Object.assign({}, m, { play: true });
    vscode.window.showInformationMessage(`Thirsty Tokens: ${m.text}`, "Show the auditor").then((pick) => {
      if (pick) vscode.commands.executeCommand(VIEW + ".focus");
    });
    return false;
  }
}

function html(webview, media) {
  const nonce = Array.from({ length: 24 }, () => Math.floor(Math.random() * 36).toString(36)).join("");
  const base = webview.asWebviewUri(media).toString();
  const csp = [
    "default-src 'none'",
    `img-src ${webview.cspSource}`,
    `style-src 'nonce-${nonce}'`,
    `script-src 'nonce-${nonce}'`,
  ].join("; ");
  return `<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${csp}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style nonce="${nonce}">
  body { margin: 0; padding: 8px 12px; color: var(--vscode-foreground); font: var(--vscode-font-size) var(--vscode-font-family); }
  .wrap { display: flex; align-items: flex-end; gap: 12px; }
  /* As wide as leaves room for the line beside it, and no taller than the panel. */
  #scene { flex: none; width: min(360px, 100vw - 260px, 200vh - 32px); aspect-ratio: 2 / 1; image-rendering: pixelated; }
  .say { display: flex; align-items: flex-start; gap: 8px; flex: 1 1 220px; min-width: 220px; max-width: 520px; }
  @media (max-width: 420px) { .wrap { flex-direction: column; align-items: flex-start; } #scene { width: min(360px, 100%, max(80px, 200vh - 180px)); } .say { flex: none; min-width: 0; } }
  #face { width: 48px; height: 52px; image-rendering: pixelated; flex: none; }
  #text { background: var(--vscode-editorWidget-background); border: 1px solid var(--vscode-widget-border, transparent);
          border-radius: 6px; padding: 6px 10px; line-height: 1.4; }
  .idle #scene { visibility: hidden; height: 0; }
  [hidden] { display: none !important; }
</style></head>
<body class="idle"><div class="wrap">
  <img id="scene" alt="">
  <div class="say"><img id="face" alt="The auditor" hidden><div id="text">No milestone yet today. The auditor is watching the meter.</div></div>
</div>
<script nonce="${nonce}">
  const base = ${JSON.stringify(base)};
  const SCENES = ["papers", "tree", "lake", "glacier", "squirrel", "bear"];
  const scene = document.getElementById("scene"), face = document.getElementById("face"), text = document.getElementById("text");
  let n = 0;
  window.addEventListener("message", (e) => {
    const m = e.data || {};
    const tier = [1, 2, 3].includes(m.tier) ? m.tier : 1;
    const mode = m.mode === "evil" ? "evil" : "gentle";
    face.src = base + "/face-" + mode + "-" + tier + ".png";
    face.hidden = false;
    text.textContent = String(m.text || "");
    if (SCENES.includes(m.scene)) {
      // A new query string makes the webview load the image again, which restarts the animation.
      scene.src = base + "/" + m.scene + ".png" + (m.play ? "?play=" + (++n) : "");
      document.body.classList.remove("idle");
    }
  });
  acquireVsCodeApi().postMessage({ ready: true });
</script></body></html>`;
}

function activate(context) {
  const auditor = new AuditorView(context.extensionUri);
  context.subscriptions.push(vscode.window.registerWebviewViewProvider(VIEW, auditor, {
    webviewOptions: { retainContextWhenHidden: true },
  }));

  const bar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  bar.command = VIEW + ".focus";
  context.subscriptions.push(bar);
  let flash = null; // the milestone line shown in the bar for a few seconds

  function refreshBar() {
    const cfg = vscode.workspace.getConfiguration("footprint");
    if (!cfg.get("statusBar")) return bar.hide();
    const line = readText(path.join(home(), `statusline-${today()}.txt`));
    if (!line && !flash) return bar.hide();
    // "Today: 💧 4 L of water · 🌳 2 kg CO2 ▂▆ · quip": the numbers in the bar, everything in the tooltip.
    const parts = line.replace(/^Today:\s*/, "").split(" · ");
    bar.text = flash ? `$(megaphone) ${flash}` : parts.slice(0, 2).join(" · ");
    bar.tooltip = flash || line;
    bar.show();
  }

  let seen = (readMilestone() || {}).time; // what was there at start-up is old news
  let waiting = null; // a milestone that came while no VS Code window had focus
  function onMilestone() {
    const m = readMilestone();
    if (!m || m.time === seen) return;
    seen = m.time;
    waiting = m;
    if (vscode.window.state.focused) playWaiting();
  }

  // Every window sees the file; the first one in use plays it, and the shared state tells the rest.
  function playWaiting() {
    const m = waiting;
    waiting = null;
    if (!m || context.globalState.get("played") === m.time) return;
    const age = Date.now() - Date.parse(m.time);
    if (!(age < FRESH_MS)) return;
    context.globalState.update("played", m.time);
    // m.popup: the plugin's own pop-up is playing this scene, and once is enough.
    if (!m.popup && vscode.workspace.getConfiguration("footprint").get("scenes")) auditor.play(m);
    else auditor.post(m, false);
    flash = m.text.length > 70 ? m.text.slice(0, 67) + "..." : m.text;
    refreshBar();
    setTimeout(() => { flash = null; refreshBar(); }, 10000);
  }

  let timer = null;
  let watcher = null;
  function watch() {
    if (watcher) watcher.close();
    watcher = null;
    try {
      // The folder, not the file: the plugin replaces the file, which ends a watch on it.
      watcher = fs.watch(home(), (_event, name) => {
        if (name && String(name) !== MILESTONE && !String(name).startsWith("statusline-")) return;
        clearTimeout(timer);
        timer = setTimeout(() => { onMilestone(); refreshBar(); }, 150);
      });
    } catch (e) {
      // No ~/.footprint yet: the minute timer below picks it up once the plugin has run.
    }
  }

  watch();
  refreshBar();
  const minute = setInterval(() => { if (!watcher) watch(); refreshBar(); }, 60000);
  context.subscriptions.push(
    { dispose: () => { clearInterval(minute); clearTimeout(timer); if (watcher) watcher.close(); } },
    vscode.window.onDidChangeWindowState((st) => { if (st.focused) playWaiting(); }),
    vscode.workspace.onDidChangeConfiguration((e) => {
      if (e.affectsConfiguration("footprint")) { watch(); refreshBar(); }
    }),
    vscode.commands.registerCommand("footprint.replay", async () => {
      const m = readMilestone();
      if (!m) return vscode.window.showInformationMessage("Thirsty Tokens: no milestone yet.");
      await vscode.commands.executeCommand(VIEW + ".focus");
      auditor.play(m);
    }),
  );
  return { auditor, onMilestone, refreshBar, bar }; // for the smoke test
}

function deactivate() {}

module.exports = { activate, deactivate };
