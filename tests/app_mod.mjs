// Runs hooks/register.js, the display in the Claude app, against a fake host: node tests/app_mod.mjs
import assert from "node:assert";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const PLUGIN = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "plugins", "thirsty-tokens");
const SOURCE = fs.readFileSync(path.join(PLUGIN, "hooks", "register.js"), "utf8");
const NOW = new Date(2026, 11, 22, 10, 0, 0).getTime();
const TODAY = "statusline-2026-12-22.txt", MILESTONE = "last-milestone.json";
const LINE = "Today: 💧 11.6 L of water · 🌳 620 g CO2 ▂▃▅▇ · The glaciers are watching.";
const milestone = (more) => JSON.stringify({ time: "2026-12-22T10:00:01", text: "The bear has notes.", tier: 2,
  mode: "gentle", scene: "bear", popup: false, style: "editor", ...more });

let loads = 0;
async function host(files, store = {}, env = { HOME: "/home/me" }, home = "/home/me/.footprint/") {
  // A new query gives a fresh copy of the module, as each session has. From text, so any Node reads it as a module.
  const mod = await import("data:text/javascript," + encodeURIComponent(SOURCE + `\n// ${++loads}`));
  const this_ = { version: "2.1.355", ran: [], result: { exitCode: 0, stdout: JSON.stringify({ reason: "Done." }) } };
  const hooks = {}, timers = [], reads = [];
  let now = NOW, redraws = 0;
  const timer = (ms, fn, every) => {
    const t = { at: now + ms, fn, every, cancel: () => timers.splice(timers.indexOf(t), 1) };
    timers.push(t);
    return t;
  };
  const element = (type) => (props) => ({ type, props });
  const $ = {
    plugin: { root: PLUGIN },
    env: { get: async (k) => env[k] },
    session: { version: async () => ({ version: this_.version }) },
    process: { run: async (argv, init) => { this_.ran.push({ argv, ...init }); return this_.result; } },
    store: { get: async (k) => store[k], set: async (k, v) => { store[k] = v; } },
    fs: { read: async (p) => {
      reads.push(p);
      if (p.startsWith(PLUGIN)) return fs.readFileSync(p, "utf8");
      const name = p.replace(home, "");
      if (!(name in files)) throw new Error("ENOENT");
      return files[name];
    } },
    clock: { now: async () => now, after: (ms, fn) => timer(ms, fn), every: (ms, fn) => timer(ms, fn, ms) },
    ui: { invalidate: () => { redraws++; }, resolve: () => ({ Box: element("Box"), Text: element("Text"), Svg: element("Svg") }) },
  };
  mod.register((event, a, b) => { hooks[event] = b || a; });
  const flat = (n) => (n && n.type ? [n, ...(n.props.children || []).flatMap(flat)] : []);
  return {
    host: this_,
    command: (args, command = "thirsty-tokens:thirsty") => hooks["command.run"]($, { command, args }, async () => "the hook answers"),
    store,
    reads,
    timers,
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

// Yesterday's line is not today's; a text that is not today's numbers shows nothing; nothing redraws while nothing changes.
let files = { "statusline-2026-12-21.txt": LINE };
h = await host(files);
assert.deepEqual((await h.draw()).texts, []);
files[TODAY] = "🌍 thirsty tokens: muted";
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
  return q;
}
await quiet(null, milestone(), h.store);
await quiet(milestone(), null);
await quiet(null, milestone({ popup: true }));
await quiet(null, milestone({ style: null }));
await quiet(null, milestone({ style: "stage" }));
await quiet(null, milestone({ time: "2026-12-22T09:00:00" }));
h = await quiet(null, milestone({ scene: "../secret" }));
assert.ok(!h.reads.some((p) => p.includes("secret")));
await quiet(null, "{half a fi");

// The scene belongs to the chat whose reply reached the milestone: another chat's minute look leaves it alone.
files = { [TODAY]: LINE };
const store = {}, active = await host(files, store), other = await host(files, store);
await active.draw();
await other.draw();
files[MILESTONE] = milestone();
await other.advance(60000);
assert.equal((await other.draw()).svgs.length, 0);
await active.turn();
await active.advance(1000);
assert.equal((await active.draw()).svgs.length, 2);

// A slow hook is caught by the later looks, 4 and 12 s after the reply.
for (const [before, more] of [[3000, 1000], [11000, 1000]]) {
  files = { [TODAY]: LINE };
  h = await host(files);
  await h.draw();
  await h.turn();
  await h.advance(before);
  files[MILESTONE] = milestone();
  await h.advance(more);
  assert.equal((await h.draw()).svgs.length, 2);
}

// A newer scene is not cut short by the end of the one it replaced.
files = { [TODAY]: LINE, [MILESTONE]: milestone({ time: "2026-12-22T09:59:00" }) };
h = await host(files);
await h.draw();
for (const [time, text] of [["2026-12-22T10:00:01", "First."], ["2026-12-22T10:00:09", "Second."]]) {
  files[MILESTONE] = milestone({ time, text });
  await h.turn();
  await h.advance(8000);
}
assert.deepEqual((await h.draw()).texts, ["Second.", LINE]);

// A file caught while the hook writes it does not blank the line.
files = { [TODAY]: LINE };
h = await host(files);
await h.draw();
files[TODAY] = "";
await h.advance(60000);
assert.deepEqual((await h.draw()).texts, [LINE]);

// No timers in the terminal or VS Code, nor for a subagent's reply.
h = await host({ [TODAY]: LINE });
await h.draw("terminal");
await h.turn();
assert.equal(h.timers.length, 0);
await h.draw();
const idle = h.timers.length;
await h.turn({ agentId: "a1" });
assert.equal(h.timers.length, idle);

// Where the files are: Windows, then the override.
h = await host({ [TODAY]: LINE }, {}, { USERPROFILE: "C:\\Users\\me", HOME: "/c/me" }, "C:\\Users\\me/.footprint/");
assert.deepEqual((await h.draw()).texts, [LINE]);
h = await host({ [TODAY]: LINE }, {}, { FOOTPRINT_HOME: "/data", USERPROFILE: "C:\\Users\\me" }, "/data/");
assert.deepEqual((await h.draw()).texts, [LINE]);

// The typed command is answered here, for the user's eyes only; its arguments never reach a command line.
h = await host({});
assert.deepEqual(await h.command('team "ü & calc.csv"'), { text: "Done.", isTextDisplayOnly: true });
let [ran] = h.host.ran;
assert.deepEqual(ran.argv, ["bash", PLUGIN + "/scripts/fp", "answer"]);
assert.deepEqual(JSON.parse(ran.stdin), { command_name: "thirsty-tokens:thirsty", command_args: 'team "ü & calc.csv"' });
assert.ok(/^[\x20-\x7e]*$/.test(ran.stdin));
await h.command("stage", "thirsty-tokens:scenes");
assert.deepEqual(JSON.parse(h.host.ran[1].stdin), { command_name: "thirsty-tokens:scenes", command_args: "stage" });
h = await host({}, {}, { ComSpec: "C:\\Windows\\system32\\cmd.exe" });
await h.command("");
assert.deepEqual(h.host.ran[0].argv, ["C:\\Windows\\system32\\cmd.exe", "/d", "/c", PLUGIN + "\\scripts\\fp.cmd", "answer"]);
for (const reason of ["RECEIPT\n  water   1 L", "C:\\Users\\me\\.footprint\\report.html"]) {
  h.host.result = { exitCode: 0, stdout: JSON.stringify({ reason }) };
  assert.equal((await h.command("")).text, "```\n" + reason + "\n```");
}

// Anything else goes on to the hook in hooks.json: an older Claude Code, no Python, a crash.
for (const change of [{ version: "2.1.325" }, { version: "2.0.900" }, { result: { exitCode: 1, stdout: "" } },
  { result: { exitCode: 0, stdout: "" } }, { result: null }]) {
  h = await host({});
  Object.assign(h.host, change);
  assert.equal(await h.command("week"), "the hook answers");
}
for (const version of ["2.1.326", "2.2.0", "3.0.1"]) {
  h = await host({});
  h.host.version = version;
  assert.equal((await h.command("week")).text, "Done.");
}

console.log("ok");
