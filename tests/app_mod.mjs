// Runs hooks/register.js, the display in the Claude app, against a fake host: node tests/app_mod.mjs
import assert from "node:assert";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const PLUGIN = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "plugins", "footprint");
const SOURCE = fs.readFileSync(path.join(PLUGIN, "hooks", "register.js"), "utf8");
const NOW = new Date(2026, 11, 22, 10, 0, 0).getTime();
const TODAY = "statusline-2026-12-22.txt", MILESTONE = "last-milestone.json";
const LINE = "Today: 💧 11.6 L of water · 🌳 620 g CO2 ▂▃▅▇ · The glaciers are watching.";
const milestone = (more) => JSON.stringify({ time: "2026-12-22T10:00:01", text: "The bear has notes.", tier: 2,
  mode: "gentle", scene: "bear", popup: false, style: "editor", ...more });

let loads = 0;
async function host(files, store = {}) {
  // A new query gives a fresh copy of the module, as each session has. From text, so any Node reads it as a module.
  const mod = await import("data:text/javascript," + encodeURIComponent(SOURCE + `\n// ${++loads}`));
  const hooks = {}, timers = [];
  let now = NOW, redraws = 0;
  const timer = (ms, fn, every) => {
    const t = { at: now + ms, fn, every, cancel: () => timers.splice(timers.indexOf(t), 1) };
    timers.push(t);
    return t;
  };
  const element = (type) => (props) => ({ type, props });
  const $ = {
    plugin: { root: PLUGIN },
    env: { get: async (k) => ({ HOME: "/home/me" })[k] },
    store: { get: async (k) => store[k], set: async (k, v) => { store[k] = v; } },
    fs: { read: async (p) => {
      if (p.startsWith(PLUGIN)) return fs.readFileSync(p, "utf8");
      const name = p.replace("/home/me/.footprint/", "");
      if (!(name in files)) throw new Error("ENOENT");
      return files[name];
    } },
    clock: { now: async () => now, after: (ms, fn) => timer(ms, fn), every: (ms, fn) => timer(ms, fn, ms) },
    ui: { invalidate: () => { redraws++; }, resolve: () => ({ Box: element("Box"), Text: element("Text"), Svg: element("Svg") }) },
  };
  mod.register((event, a, b) => { hooks[event] = b || a; });
  const flat = (n) => (n && n.type ? [n, ...(n.props.children || []).flatMap(flat)] : []);
  return {
    store,
    redraws: () => redraws,
    async draw(surface = "desktop", props = {}) {
      const nodes = flat(await hooks["ui.render"]($, { surface, props }, async () => null));
      return { texts: nodes.filter((n) => n.type === "Text").map((n) => n.props.children.join("")),
        svgs: nodes.filter((n) => n.type === "Svg").map((n) => n.props) };
    },
    turn: (e = {}) => hooks["turn.complete"]($, e, async () => ({ text: "" })),
    async advance(ms) {
      const end = now + ms;
      for (;;) {
        const due = timers.filter((t) => t.at <= end).sort((x, y) => x.at - y.at)[0];
        if (!due) break;
        now = due.at;
        if (due.every) due.at += due.every; else due.cancel();
        await due.fn();
      }
      now = end;
    },
  };
}

// Today's line, in the app only.
let h = await host({ [TODAY]: LINE });
assert.deepEqual((await h.draw()).texts, [LINE]);
assert.deepEqual((await h.draw("terminal")).texts, []);
assert.deepEqual((await h.draw("vscode")).texts, []);
assert.deepEqual((await h.draw("desktop", { hasSurvey: true })).texts, []);

// Yesterday's line is not today's; a muted Footprint shows nothing; nothing redraws while nothing changes.
let files = { "statusline-2026-12-21.txt": LINE };
h = await host(files);
assert.deepEqual((await h.draw()).texts, []);
files[TODAY] = "🌍 footprint: muted";
await h.advance(60000);
assert.deepEqual((await h.draw()).texts, []);
assert.equal(h.redraws(), 0);
files[TODAY] = LINE;
await h.advance(60000);
assert.deepEqual((await h.draw()).texts, [LINE]);

// Plays a new milestone once, then goes back to the line.
files = { [TODAY]: LINE };
h = await host(files);
await h.draw();
files[MILESTONE] = milestone();
await h.turn();
await h.advance(1000);
let seen = await h.draw();
assert.deepEqual(seen.texts, ["The bear has notes.", LINE]);
assert.equal(seen.svgs.length, 2);
for (const s of seen.svgs) assert.ok(s.source.startsWith("<svg") && s.source.length <= 131072 && s.alt);
await h.advance(12000);
assert.equal((await h.draw()).svgs.length, 0);
await h.advance(120000);
assert.equal((await h.draw()).svgs.length, 0);

// Not in a second chat, not from before the start, not when a pop-up has it, not stale, not made up.
async function quiet(before, after, store) {
  const f = { [TODAY]: LINE, ...(before && { [MILESTONE]: before }) };
  const q = await host(f, store);
  await q.draw();
  if (after) f[MILESTONE] = after;
  await q.turn();
  await q.advance(1000);
  const d = await q.draw();
  assert.equal(d.svgs.length, 0);
  assert.deepEqual(d.texts, [LINE]);
}
await quiet(null, milestone(), h.store);
await quiet(milestone(), null);
await quiet(null, milestone({ popup: true }));
await quiet(null, milestone({ style: null }));
await quiet(null, milestone({ style: "stage" }));
await quiet(null, milestone({ time: "2026-12-22T09:00:00" }));
await quiet(null, milestone({ scene: "../secret" }));
await quiet(null, "{half a fi");

console.log("ok");
