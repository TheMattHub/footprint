// Thirsty Tokens for VS Code: a display for what the plugin of the same name writes to ~/.footprint.
// It reads two files and never runs the plugin, so it adds no tokens and no network calls.
const vscode = require("vscode");
const fs = require("fs");
const os = require("os");
const path = require("path");

const VIEW = "footprint.auditor";
const MILESTONE = "last-milestone.json";

const SETUP = "https://github.com/TheMattHub/footprint#install-personal";
const PREVIEWS = ["tree", "lake", "glacier", "squirrel", "bear", "duck"];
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

// What the panel says about today, and whether the plugin has ever run on this machine.
function status() {
  const line = readText(path.join(home(), `statusline-${today()}.txt`));
  return { line, setup: !line && !fs.existsSync(path.join(home(), "ledger.sqlite")) };
}

class AuditorView {
  constructor(extensionUri) {
    this.extensionUri = extensionUri;
    this.view = null;
    this.pending = null;
    this.ready = false; // the page has loaded and listens
  }

  resolveWebviewView(view) {
    this.view = view;
    this.ready = false;
    const media = vscode.Uri.joinPath(this.extensionUri, "media");
    view.webview.options = { enableScripts: true, localResourceRoots: [media] };
    view.webview.html = html(view.webview, media);
    view.webview.onDidReceiveMessage((m) => {
      if (m && m.ready) {
        this.ready = true;
        this.info();
        const last = readMilestone();
        // Yesterday's line says "today" too, so an old one is not shown as if it were news.
        const first = [this.pending, last].find((x) => x && (!x.time || String(x.time).startsWith(today())));
        this.pending = null;
        if (first) this.post(first, !!first.play);
      } else if (m && m.preview) this.preview();
      else if (m && m.setup) vscode.env.openExternal(vscode.Uri.parse(SETUP));
    });
    view.onDidDispose(() => (this.view = null));
  }

  // Today's numbers under the scene, or how to start when the plugin has not run yet.
  info() {
    if (this.view) this.view.webview.postMessage({ info: status() });
  }

  // A scene on request, so nobody has to burn tokens to see one.
  preview() {
    const others = PREVIEWS.filter((s) => s !== this.last);
    this.last = others[Math.floor(Math.random() * others.length)];
    this.post({ scene: this.last, tier: 2, mode: (readMilestone() || {}).mode,
      text: "Just a preview. No lake was harmed. This time." }, true);
  }

  // Shows the milestone; `play` loads the scene under a new URL, so the animation starts again.
  post(m, play) {
    if (!this.view || !this.ready) {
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
  #scene { flex: none; width: min(360px, 100vw - 260px, 200vh - 104px); aspect-ratio: 2 / 1; image-rendering: pixelated; }
  /* Bears, baths and steam are white: on a light theme they need a sky behind them. */
  .vscode-light #scene, .vscode-high-contrast-light #scene { background: linear-gradient(#8fcbff, #d8efff); }
  .say { display: flex; align-items: flex-start; gap: 8px; flex: 1 1 220px; min-width: 220px; max-width: 520px; }
  @media (max-width: 420px) { .wrap { flex-direction: column; align-items: flex-start; } #scene { width: min(360px, 100%, max(80px, 200vh - 270px)); } .say { flex: none; min-width: 0; } }
  #face { width: 48px; height: 52px; image-rendering: pixelated; flex: none; }
  #text { background: var(--vscode-editorWidget-background); border: 1px solid var(--vscode-widget-border, transparent);
          border-radius: 6px; padding: 6px 10px; line-height: 1.4; }
  .idle #scene { display: none; }
  #more { display: flex; align-items: center; gap: 6px 12px; margin-top: 8px; }
  #today { color: var(--vscode-descriptionForeground); min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  @media (max-width: 420px) { #more { flex-wrap: wrap; } #today { white-space: normal; } }
  button { flex: none; font: inherit; padding: 3px 10px; border: 1px solid var(--vscode-button-border, transparent); border-radius: 3px; cursor: pointer;
           color: var(--vscode-button-secondaryForeground); background: var(--vscode-button-secondaryBackground); }
  button:hover { background: var(--vscode-button-secondaryHoverBackground); }
  button:focus-visible { outline: 1px solid var(--vscode-focusBorder); outline-offset: 2px; }
  #setup { color: var(--vscode-button-foreground); background: var(--vscode-button-background); }
  #setup:hover { background: var(--vscode-button-hoverBackground); }
  [hidden] { display: none !important; }
</style></head>
<body class="idle"><div class="wrap">
  <img id="scene" alt="">
  <div class="say"><img id="face" alt="The auditor" src="${base}/face-gentle-1.png"><div id="text" role="status">No milestone yet today. The auditor is watching the meter.</div></div>
</div>
<div id="more"><button id="setup" hidden>Set up the plugin</button><button id="preview">Play a scene</button><span id="today"></span></div>
<script nonce="${nonce}">
  const base = ${JSON.stringify(base)};
  const SCENES = ["papers", "tree", "lake", "glacier", "squirrel", "bear", "duck"];
  const scene = document.getElementById("scene"), face = document.getElementById("face"), text = document.getElementById("text");
  const vs = acquireVsCodeApi(), setup = document.getElementById("setup"), today = document.getElementById("today");
  document.getElementById("preview").addEventListener("click", () => vs.postMessage({ preview: true }));
  setup.addEventListener("click", () => vs.postMessage({ setup: true }));
  let n = 0, spoke = false;
  function info(i) {
    today.textContent = today.title = i.line;
    setup.hidden = !i.setup;
    if (!spoke) text.textContent = i.setup
      ? "The auditor has a desk but no meter. This extension shows what the free Thirsty Tokens plugin counts, so install that first."
      : i.line ? "No milestone yet today. The auditor is watching the meter."
      : "Nothing counted yet today. The numbers come after your first AI reply.";
  }
  window.addEventListener("message", (e) => {
    const m = e.data || {};
    if (m.info) return info(m.info);
    spoke = true;
    const tier = [1, 2, 3].includes(m.tier) ? m.tier : 1;
    const mode = m.mode === "evil" ? "evil" : "gentle";
    face.src = base + "/face-" + mode + "-" + tier + ".png";
    text.textContent = String(m.text || "");
    if (SCENES.includes(m.scene)) {
      // A new query string makes the webview load the image again, which restarts the animation.
      scene.src = base + "/" + m.scene + ".png" + (m.play ? "?play=" + (++n) : "");
      document.body.classList.remove("idle");
    }
  });
  vs.postMessage({ ready: true });
</script></body></html>`;
}

function activate(context) {
  const auditor = new AuditorView(context.extensionUri);
  context.subscriptions.push(vscode.window.registerWebviewViewProvider(VIEW, auditor, {
    webviewOptions: { retainContextWhenHidden: true },
  }));

  const bar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  bar.name = "Thirsty Tokens";
  bar.command = VIEW + ".focus";
  context.subscriptions.push(bar);
  let flash = null; // the milestone line shown in the bar for a few seconds

  function refreshBar() {
    const cfg = vscode.workspace.getConfiguration("footprint");
    auditor.info(); // the panel has the numbers even when the bar is off
    if (!cfg.get("statusBar")) return bar.hide();
    const { line, setup } = status();
    // "Today: 💧 4 L of water · 🌳 2 kg CO2 ▂▆ · quip": the numbers in the bar, everything in the tooltip.
    const parts = line.replace(/^Today:\s*/, "").split(" · ");
    bar.text = flash ? `$(megaphone) ${flash}` : line ? parts.slice(0, 2).join(" · ") : setup ? "💧 set up" : "💧 dry so far";
    bar.tooltip = `Thirsty Tokens\n${flash || line || (setup ? "The plugin that does the counting has not run yet."
      : "Nothing counted yet today.")}\nClick for the auditor.`;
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
    vscode.commands.registerCommand("footprint.preview", async () => {
      await vscode.commands.executeCommand(VIEW + ".focus");
      auditor.preview();
    }),
    vscode.commands.registerCommand("footprint.replay", async () => {
      const m = readMilestone();
      if (!m) return vscode.window.showInformationMessage("Thirsty Tokens: no milestone yet.");
      await vscode.commands.executeCommand(VIEW + ".focus");
      auditor.play({ ...m, time: null }); // asked for, so an old one is fine
    }),
  );
  return { auditor, onMilestone, refreshBar, bar }; // for the smoke test
}

function deactivate() {}

module.exports = { activate, deactivate };
