"""Run: python -m unittest discover tests   (from the repo root; standard library only)."""
import contextlib
import csv
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = os.path.join(ROOT, "plugins", "footprint")
sys.path.insert(0, PLUGIN)

from footprint import advice, chat, cli, core, ledger, messages, prices, report  # noqa: E402


def assistant_line(mid, out=500, inp=10, cw=1000, cr=20000, model="claude-opus-4-5-20251101", ts=None):
    ts = ts or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    return json.dumps({"type": "assistant", "timestamp": ts, "requestId": "req_" + mid,
                       "message": {"id": mid, "model": model, "usage": {
                           "input_tokens": inp, "output_tokens": out,
                           "cache_creation_input_tokens": cw, "cache_read_input_tokens": cr}}}) + "\n"


def codex_lines(session, steps, model="gpt-5.5"):
    """Codex rollout: steps are (input, cached, output) per model call, each followed by a
    re-emitted total like the real logs. Synthetic numbers, real field shapes."""
    ts = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    out = [{"type": "session_meta", "payload": {"id": session}},
           {"type": "turn_context", "payload": {"model": model}}]
    total = 0
    for inp, cached, o in steps:
        total += inp + o
        last = {"input_tokens": inp, "cached_input_tokens": cached, "output_tokens": o,
                "reasoning_output_tokens": 0, "total_tokens": inp + o}
        ev = {"type": "event_msg", "timestamp": ts, "payload": {"type": "token_count", "info": {
            "last_token_usage": last, "total_token_usage": dict(last, total_tokens=total)}}}
        out += [ev, ev]
    return [json.dumps(x) + "\n" for x in out]


def gemini_line(mid, tokens=None, model="gemini-3.1-pro-preview"):
    ts = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    msg = {"id": mid, "timestamp": ts, "type": "gemini", "content": "", "model": model}
    if tokens:
        msg["tokens"] = dict(zip(("input", "output", "cached", "thoughts", "tool"), tokens))
    return json.dumps(msg) + "\n"


class Env(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)  # cleanups run LIFO, after any the test registers
        # Every tool folder points into the temp dir, so no test ever reads the real ~/.claude etc.
        env = mock.patch.dict(os.environ, {
            "CLAUDE_CODE_REMOTE": "",  # set in every cloud chat
            "CLAUDE_CODE_PROJECTS_SESSION": "",  # set when the tests run in a Claude Code project's thread
            "FOOTPRINT_HOME": os.path.join(self.tmp.name, "fp"),
            "FOOTPRINT_SCENES": "off",  # no welcome scene on the screen of whoever runs the tests
            "CLAUDE_CONFIG_DIR": os.path.join(self.tmp.name, "claude"),
            "CODEX_HOME": os.path.join(self.tmp.name, "codex"),
            "GEMINI_CLI_HOME": os.path.join(self.tmp.name, "gemhome")})
        env.start()
        self.addCleanup(env.stop)
        self.projects = os.path.join(self.tmp.name, "claude", "projects", "proj")
        os.makedirs(self.projects)
        self.transcript = os.path.join(self.projects, "session.jsonl")


class TestLedger(Env):
    def test_dedupe_and_incremental(self):
        with open(self.transcript, "w") as f:
            f.write(assistant_line("m1", out=100))
            f.write(assistant_line("m1", out=500))  # streamed repeat, larger count wins
            f.write('{"type":"user","message":{"content":"hi"}}\n')
            f.write(assistant_line("m2")[:-20])  # half-written line: must wait
        db = ledger.connect()
        self.addCleanup(db.close)  # Windows cannot delete an open SQLite file
        ledger.scan(db, self.projects)
        t = ledger.totals(db, "0000-01-01")
        self.assertEqual(t["claude-opus-4-5-20251101"]["output"], 500)
        with open(self.transcript, "a") as f:
            f.write(assistant_line("m2")[-20:])  # line completes
            f.write(assistant_line("m3", out=7))
        ledger.scan(db, self.projects)
        ledger.scan(db, self.projects)  # rescans never double count
        self.assertEqual(ledger.totals(db, "0000-01-01")["claude-opus-4-5-20251101"]["output"], 1007)


class TestPlaceholderOutput(Env):
    """Claude Code can log output_tokens: 2 for a long answer. Made-up logs, real field shapes."""
    M = "claude-opus-5-6"

    @classmethod
    def line(cls, mid, *content, out=2, **kw):
        obj = json.loads(assistant_line(mid, out=out, model=cls.M, **kw))
        obj["message"]["content"] = [{"type": "text", "text": b} if isinstance(b, str) else b for b in content]
        return json.dumps(obj) + "\n"

    def write(self, *lines, mode="w", name="session.jsonl"):
        with open(os.path.join(self.projects, name), mode, encoding="utf-8") as f:
            f.writelines(lines)

    def outputs(self):
        """The output in totals, billed and daily, after a refresh; they must agree."""
        with contextlib.closing(ledger.connect()) as db:
            with db:
                cli.refresh(db)
            found = {ledger.totals(db, "0000-01-01")[self.M]["output"],
                     sum(row[4]["output"] for row in ledger.billed(db, "0000-01-01", [])),
                     sum(day[self.M]["output"] for day in ledger.daily(db, 7).values())}
        self.assertEqual(len(found), 1, found)
        return found.pop()

    def test_placeholder_is_corrected_everywhere(self):
        self.write(self.line("a", "x" * 7000))
        self.assertEqual(self.outputs(), 2000)
        text = cli.captured({}, ["today"])
        self.assertRegex(text, r"output +2,000\n")
        self.assertIn(" 2,000 output tokens estimated\n", text)
        with contextlib.closing(ledger.connect()) as db:
            self.assertEqual(db.execute("SELECT output FROM msgs").fetchall(), [(2,)])  # as logged

    def test_normal_counts_are_left_alone(self):
        self.write(self.line("a", "x" * 7000, out=1000),  # half of what the text needs: still plausible
                   self.line("b", "x" * 7000, out=9000),  # more than the text: hidden thinking
                   self.line("c", "ok", out=1),
                   self.line("d", "x" * 7000, out=0, inp=0, cw=0, cr=0))  # an error message, not a request
        self.assertEqual(self.outputs(), 10_001)
        self.assertNotIn("estimated\n", cli.captured({}, ["today"]))

    def test_split_answer_in_two_reads_is_the_same_as_in_one(self):
        edit = {"type": "tool_use", "id": "toolu_1", "name": "Edit", "input": {"new_string": "z" * 3482}}  # 3,500 as JSON
        parts = [self.line("a", {"type": "thinking", "thinking": "t" * 3500, "signature": "s" * 900}),
                 self.line("a", "x" * 3500), self.line("a", edit)]
        self.write(*parts[:2])
        self.assertEqual(self.outputs(), 2000)
        self.write(parts[2], mode="a")
        self.assertEqual(self.outputs(), 3000)
        shutil.rmtree(ledger.home())
        self.assertEqual(self.outputs(), 3000)

    def test_real_count_arriving_later_wins(self):
        self.write(self.line("a", "x" * 7000))
        self.assertEqual(self.outputs(), 2000)
        self.write(self.line("a", "x" * 7000, out=2345), mode="a")
        self.assertEqual(self.outputs(), 2345)

    def test_reading_again_changes_nothing(self):
        lines = [self.line("a", "x" * 3500), self.line("a", "y" * 3500), self.line("b", "x" * 3500)]
        self.write(*lines)
        self.assertEqual(self.outputs(), 3000)  # the same text in another answer counts
        self.assertEqual(self.outputs(), 3000)
        self.write(*lines, name="resumed.jsonl")  # a resumed chat copies the earlier lines
        self.assertEqual(self.outputs(), 3000)
        self.write(*lines[:2])  # shorter than before: read from the start
        self.assertEqual(self.outputs(), 3000)

    def test_logs_an_older_version_counted(self):
        self.write(self.line("a", "x" * 7000))
        with contextlib.closing(ledger.connect()) as db, db:
            ledger.scan(db, self.projects)  # all that older versions do
        self.assertEqual(self.outputs(), 2000)

    def test_no_text_in_the_ledger(self):
        words = ("private words " * 50, "secret thought " * 50, "hidden command " * 50)
        self.write(self.line("a", words[0], {"type": "thinking", "thinking": words[1]},
                             {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": words[2]}}))
        self.assertGreater(self.outputs(), 100)
        for name in os.listdir(ledger.home()):
            with open(os.path.join(ledger.home(), name), "rb") as f:
                data = f.read()
            for w in words:
                self.assertNotIn(w.split()[0].encode(), data, name)
                self.assertNotIn(w.split()[1].encode(), data, name)

    def test_odd_content_does_not_stop_the_count(self):
        self.write(self.line("a", {"type": "text"}, {"type": "text", "text": 5}, {"type": "new_kind"}, "x" * 7000),
                   self.line("b", "\ud800" * 7000))
        obj = json.loads(self.line("c"))
        obj["message"]["content"] = None
        self.write(json.dumps(obj) + "\n", mode="a")
        self.assertEqual(self.outputs(), 4002)


class TestNoPathsStored(Env):
    def ledger_bytes(self):
        with open(os.path.join(ledger.home(), "ledger.sqlite"), "rb") as f:
            return f.read()

    def test_log_paths_are_hashed(self):
        path = os.path.join(self.tmp.name, "secret-client", "rollout-a.jsonl")
        os.makedirs(os.path.dirname(path))
        with open(path, "w") as f:
            f.writelines(codex_lines("s", [(1000, 0, 10)]))
        db = ledger.connect()
        with db:
            self.assertEqual(ledger.ingest_file(db, path), 1)
        db.close()
        self.assertNotIn(b"secret-client", self.ledger_bytes())

    def test_old_ledger_is_cleaned_and_keeps_its_place(self):
        path = os.path.join(self.tmp.name, "secret-client", "rollout-a.jsonl")
        os.makedirs(os.path.dirname(path))
        lines = codex_lines("s", [(1000, 0, 10)])
        with open(path, "w") as f:
            f.writelines(lines)
        with mock.patch.object(ledger, "path_key", lambda p: p):  # as 0.4.0 wrote it
            db = ledger.connect()
            with db:
                ledger.ingest_file(db, path)
            db.execute("PRAGMA user_version = 0")
            db.close()
        self.assertIn(b"secret-client", self.ledger_bytes())

        db = ledger.connect()
        self.assertEqual(ledger.ingest_file(db, path), 0)  # nothing is read twice
        with open(path, "a") as f:  # the model name came earlier: the per-file state must survive
            f.writelines(codex_lines("s", [(1000, 0, 10), (500, 0, 5)])[-2:])
        with db:
            ledger.ingest_file(db, path)
        self.assertEqual(ledger.totals(db, "0000-01-01")["gpt-5.5"]["output"], 15)
        db.close()
        self.assertNotIn(b"secret-client", self.ledger_bytes())

        # A session still running 0.4.0 writes the plain path again: the next run cleans that too.
        with mock.patch.object(ledger, "path_key", lambda p: p):
            db = sqlite3.connect(os.path.join(ledger.home(), "ledger.sqlite"))
            with db:
                ledger.ingest_file(db, path)
            db.close()
        self.assertIn(b"secret-client", self.ledger_bytes())
        db = ledger.connect()
        self.assertEqual(ledger.totals(db, "0000-01-01")["gpt-5.5"]["output"], 15)
        db.close()
        self.assertNotIn(b"secret-client", self.ledger_bytes())

    def test_busy_ledger_does_not_hold_up_the_hook(self):
        ledger.connect().close()
        path = os.path.join(ledger.home(), "ledger.sqlite")
        db = sqlite3.connect(path)
        with db:
            db.execute("INSERT INTO files VALUES ('/secret-client/a.jsonl', 1, 1)")
        db.execute("BEGIN IMMEDIATE")
        start = time.monotonic()
        ledger.connect().close()
        self.assertLess(time.monotonic() - start, 5)
        db.close()
        ledger.connect().close()
        self.assertNotIn(b"secret-client", self.ledger_bytes())


class TestManifests(unittest.TestCase):
    def test_every_tool_gets_the_same_name_and_version(self):
        # Claude Code, Codex and Gemini CLI each read their own file, and update only when its version changes.
        root = os.path.dirname(os.path.dirname(PLUGIN))
        seen = set()
        for path in (os.path.join(PLUGIN, ".claude-plugin", "plugin.json"), os.path.join(PLUGIN, ".codex-plugin", "plugin.json"),
                     os.path.join(root, "gemini-extension.json")):
            with open(path, encoding="utf-8") as f:
                m = json.load(f)
            seen.add((m["name"], m["version"]))
        self.assertEqual(len(seen), 1, seen)

    def test_the_plugin_asks_for_no_more_access_than_it_uses(self):
        self.assertEqual(sorted(os.listdir(os.path.join(PLUGIN, "commands"))), sorted(f"{name}.md" for name in cli.SLASH))
        for name, argv in cli.SLASH.items():
            with open(os.path.join(PLUGIN, "commands", f"{name}.md"), encoding="utf-8") as f:
                text = f.read()
            self.assertEqual(re.findall("^allowed-tools:.*", text, re.M),
                             ['allowed-tools: Bash(bash "${CLAUDE_PLUGIN_ROOT}/scripts/fp" *)'])
            self.assertIn("disable-model-invocation: true", text)
            # Without the hooks, the command runs the same thing as with them.
            self.assertIn(f'!`{" ".join(["bash", chr(34) + "${CLAUDE_PLUGIN_ROOT}/scripts/fp" + chr(34), *argv, "$ARGUMENTS"])}`', text)
            # The Claude app shows these as they are: short, and no < > that it would escape.
            hint = "".join(re.findall("^argument-hint: (.*)", text, re.M))
            self.assertLess(len(hint), 80)
            self.assertNotRegex(hint + re.search("^description: (.*)", text, re.M).group(1), "[<>]")
        # No hook of ours may sit between Claude and its tools.
        with open(os.path.join(PLUGIN, "hooks", "hooks.json"), encoding="utf-8") as f:
            hooks = json.load(f)
        self.assertEqual(set(hooks["hooks"]), {"Stop", "UserPromptExpansion"})
        self.assertEqual(hooks["modules"], ["./register.js"])
        ours = ["footprint:" + name for name in cli.SLASH]
        matcher = hooks["hooks"]["UserPromptExpansion"][0]["matcher"]
        for command in ours:
            self.assertRegex(command, matcher)
        for command in ("footprint:other", "other:team", "my-footprint:team", "footprint:teams"):
            self.assertNotRegex(command, matcher)
        with open(os.path.join(PLUGIN, "hooks", "register.js"), encoding="utf-8") as f:
            code = f.read()
        self.assertEqual(set(re.findall(r"\bon\(\s*['\"`]([^'\"`]+)", code)), {"turn.complete", "ui.render", "command.run"})
        # Of all typed commands, only our own.
        self.assertEqual(re.findall(r"['\"`]command\.run['\"`],([^}]*})", code), [" { command: COMMANDS }"])
        self.assertEqual(re.findall("'([^']+)'", re.search(r"const COMMANDS = \[([^\]]*)\]\n", code).group(1)), ours)

    def test_the_skills(self):
        with open(os.path.join(PLUGIN, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
            folder = json.load(f)["skills"]
        # Not skills/, which Codex would load too: its description costs tokens and is no use there.
        self.assertFalse(os.path.exists(os.path.join(PLUGIN, "skills")))
        self.assertEqual(sorted(os.listdir(os.path.join(PLUGIN, folder))), ["chat", "project"])
        for skill in ("chat", "project"):
            with self.subTest(skill):
                self.check_skill(os.path.join(PLUGIN, folder, skill, "SKILL.md"))

    def check_skill(self, path):
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(re.findall("^allowed-tools:.*", text, re.M),
                         ['allowed-tools: Bash(bash "${CLAUDE_PLUGIN_ROOT}/scripts/fp" *)'])
        self.assertLess(len(re.search("^description: (.*)", text, re.M).group(1)), 200)  # sent with every chat

    def test_gemini_has_the_same_commands(self):
        root = os.path.join(os.path.dirname(os.path.dirname(PLUGIN)), "commands")
        self.assertEqual(sorted(os.listdir(os.path.join(root, "footprint"))), sorted(f"{n}.toml" for n in cli.SLASH if n != "footprint"))
        for name, argv in cli.SLASH.items():
            with open(os.path.join(root, *(["footprint.toml"] if name == "footprint" else ["footprint", f"{name}.toml"])), encoding="utf-8") as f:
                self.assertIn(f'prompt = "{" ".join(["/footprint", *argv, "{{args}}"])}"', f.read())


class TestSources(Env):
    def ingest_in_two_halves(self, path, lines):
        db = ledger.connect()
        self.addCleanup(db.close)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        half = len(lines) // 2
        with open(path, "w") as f:
            f.writelines(lines[:half])
        ledger.ingest_file(db, path)
        with open(path, "a") as f:
            f.writelines(lines[half:])
        ledger.ingest_file(db, path)
        ledger.ingest_file(db, path)
        return ledger.totals(db, "0000-01-01")

    def test_codex(self):
        steps = [(1000, 800, 50), (2000, 1900, 70), (3000, 2500, 90)]
        lines = codex_lines("parent", steps)
        zero = json.loads(lines[-1])  # a context-window event with no new usage
        zero["payload"]["info"]["total_token_usage"]["total_tokens"] = 258400
        zero["payload"]["info"]["last_token_usage"] = {"total_tokens": 0}
        lines.append(json.dumps(zero) + "\n")
        t = self.ingest_in_two_halves(os.path.join(self.tmp.name, "rollout-a.jsonl"), lines)
        self.assertEqual(t["gpt-5.5"], {"input": 800, "output": 210, "cache_write": 0, "cache_read": 5200})

    def test_codex_cache_writes_are_not_fresh_input(self):
        line = json.loads(codex_lines("s", [(1000, 600, 10)])[-1])
        line["payload"]["info"]["last_token_usage"]["cache_write_input_tokens"] = 300
        rec = ledger.parse(line, {"file": "f"})
        self.assertEqual(rec[3:], (100, 10, 300, 600))  # input, output, cache write, cache read

    def test_codex_fork_counts_replayed_steps_once(self):
        # A fork's file: its own session_meta, then the parent's, a replay of the parent's steps,
        # then its own new step.
        steps = [(1000, 0, 10)]
        fork = codex_lines("fork", steps)[:1] + codex_lines("parent", steps + [(500, 0, 5)])
        db = ledger.connect()
        self.addCleanup(db.close)
        for name, lines in (("rollout-p.jsonl", codex_lines("parent", steps)), ("rollout-f.jsonl", fork)):
            with open(os.path.join(self.tmp.name, name), "w") as f:
                f.writelines(lines)
            ledger.ingest_file(db, os.path.join(self.tmp.name, name))
        self.assertEqual(ledger.totals(db, "0000-01-01")["gpt-5.5"]["output"], 15)

    def test_gemini(self):
        lines = [json.dumps({"sessionId": "s", "startTime": "2026-12-21T09:00:00Z"}) + "\n",
                 json.dumps({"id": "u1", "type": "user", "content": "x"}) + "\n",
                 gemini_line("g1"),  # written before its tokens arrive
                 gemini_line("g1", (1200, 40, 1000, 60, 5)),  # input, output, cached, thoughts, tool
                 json.dumps({"$patch": {"removeIds": ["u1"]}}) + "\n",
                 gemini_line("g2", (300, 10, 0, 0, 0))]
        path = os.path.join(self.tmp.name, "gemhome", ".gemini", "tmp", "p", "chats", "session-x.jsonl")
        t = self.ingest_in_two_halves(path, lines)
        self.assertEqual(t["gemini-3.1-pro-preview"], {"input": 505, "output": 110, "cache_write": 0, "cache_read": 1000})


class TestImpact(unittest.TestCase):
    def test_arithmetic(self):
        f = core.load_factors()
        e = core.energy_wh({"output": 1_000_000}, "opus", f)
        self.assertAlmostEqual(e["central"], 990)
        imp = core.impact(e, f)
        self.assertAlmostEqual(imp["co2_g"]["central"], 990 * 0.287)
        self.assertAlmostEqual(imp["water_l"]["central"], 0.990 * 5.27)
        self.assertLess(imp["water_l"]["low"], imp["water_l"]["central"])
        self.assertLess(imp["water_l"]["central"], imp["water_l"]["high"])

    def test_unknown_model_not_estimated(self):
        f = core.load_factors()
        s = report.summarize({"llama-9": {"output": 1000}, "claude-haiku-4-5": {"output": 1000}}, f)
        self.assertEqual(s["unknown_tokens"], 1000)
        self.assertAlmostEqual(s["impact"]["wh"]["central"], 0.2 * 990 / 1000)

    def test_families(self):
        f = core.load_factors()
        names = {"claude-opus-4-5-20251101": "opus", "gpt-5.2-codex": "gpt-codex", "gpt-6.3-astra": "gpt-astra",
                 "gpt-6-sol": "gpt-6-sol", "gpt-6.1-terra": "gpt-6-terra", "gpt-6-luna": "gpt-6-luna", "gpt-5.6-sol": "gpt", "codex-auto-review": "gpt-codex",
                 "gpt-5.5": "gpt", "gpt-5.6-luna": "gpt-small", "gpt-5-mini": "gpt-small",
                 "gemini-3.1-pro-preview": "gemini-pro", "gemini-3.8-flash": "gemini-flash", "llama3.1:8b": None,
                 "gpt-oss:20b": None, "openai/gpt-oss-120b": None}
        for model, fam in names.items():
            self.assertEqual(core.model_family(model), fam, model)
        for fam, _ in core.FAMILIES:
            self.assertIn(fam, f["family_multiplier"])

    def test_worked_example_median_day(self):
        # Couch's median Claude Code day, 1.3 kWh at the high band, from the design doc.
        f = core.load_factors()
        imp = core.impact({"low": 0, "central": 0, "high": 1300}, f)
        self.assertAlmostEqual(imp["co2_g"]["high"], 1300 * 0.4)
        v = core.values(core.impact({"low": 1300, "central": 1300, "high": 1300}, f), f)
        self.assertEqual(v["tree_days"], "2.3")


class TestPrices(Env):
    P = prices.load_prices()

    def bill(self, *lines):
        with open(self.transcript, "w") as f:
            f.writelines(lines)
        db = ledger.connect()
        self.addCleanup(db.close)
        with db:
            ledger.scan(db, self.projects)
        ledger.scan(db, self.projects, ingest=ledger.ingest_billing)
        return prices.bill(ledger.billed(db, "0000-01-01", prices.thresholds(self.P)), self.P)

    @staticmethod
    def line(mid, hour=0, speed="standard", **kw):
        obj = json.loads(assistant_line(mid, **kw))
        u = obj["message"]["usage"]
        u["speed"] = speed
        u["cache_creation"] = {"ephemeral_5m_input_tokens": u["cache_creation_input_tokens"] - hour,
                               "ephemeral_1h_input_tokens": hour}
        return json.dumps(obj) + "\n"

    def test_every_token_type_has_its_own_price(self):
        m = "claude-opus-5-6"
        b = self.bill(self.line("a", model=m, inp=1_000_000, out=1_000_000, cw=2_000_000, cr=1_000_000, hour=1_000_000))
        self.assertAlmostEqual(b["total"], 4 + 20 + 5 + 8 + 0.2)
        self.assertEqual(b["models"], [(m, b["total"])])

    def test_repeated_line_and_fast_mode(self):
        a = self.line("a", model="claude-opus-5-6", inp=0, out=1_000_000, cw=0, cr=0, speed="fast")
        self.assertAlmostEqual(self.bill(a, a)["total"], 40)

    def test_no_split_means_five_minutes(self):
        b = self.bill(assistant_line("a", model="claude-opus-5-6", inp=0, out=0, cw=1_000_000, cr=0))
        self.assertAlmostEqual(b["total"], 5)

    def test_long_prompts_are_judged_one_request_at_a_time(self):
        kw = dict(model="claude-haiku-5-5", inp=0, out=0, cw=0)
        b = self.bill(self.line("a", cr=100_000, **kw), self.line("b", cr=100_000, **kw), self.line("c", cr=100_001, **kw))
        self.assertAlmostEqual(b["total"], (200_000 * 0.01 + 100_001 * 0.05) / 1e6)

    def test_unlisted_model_gets_no_price(self):
        b = self.bill(assistant_line("a", model="claude-opus-5-6"), assistant_line("b", model="gpt-oss:20b"),
                      assistant_line("c", model="<synthetic>", inp=0, out=0, cw=0, cr=0))
        self.assertEqual([m for m, _ in b["models"]], ["claude-opus-5-6", "gpt-oss:20b"])
        self.assertIsNone(b["models"][1][1])
        self.assertGreater(b["total"], 0)

    def test_names(self):
        day = "2026-12-22"
        same = {"claude-opus-4-20250514": "claude-opus-4", "claude-opus-4-5-20251101": "claude-opus-4-5",
                "claude-opus-5-6[1m]": "claude-opus-5-6", "anthropic/claude-opus-5.6": "claude-opus-5-6",
                "us.anthropic.claude-sonnet-4-5-20250929-v1:0": "claude-sonnet-4-5",
                "claude-haiku-4-5@20251001": "claude-haiku-4-5", "gemini-3.1-pro-preview": "gemini-3.1-pro",
                "gpt-5.4-mini": "gpt-5.4-mini"}
        for name, key in same.items():
            self.assertIs(prices.price_of(name, day, self.P), self.P["models"][key], name)
        for name in ("claude-opus-4-9", "claude-opus-6", "gpt-5.5-max", "gpt-6-terra", "gpt-oss-120b", "llama3.1:8b", "", None):
            self.assertIsNone(prices.price_of(name, day, self.P), name)

    def test_announced_price_change(self):
        cost = [prices.price_of("gemini-3.8-flash", d, self.P)["input"] for d in ("2026-12-31", "2027-01-01")]
        self.assertEqual(cost, [0.75, 1.5])

    def test_price_list_is_complete(self):
        for model, entry in self.P["models"].items():
            for p in entry if isinstance(entry, list) else [entry]:
                self.assertTrue({"input", "output"} <= set(p), model)
                self.assertLess(p.get("cache_read", 0), p["input"], model)
                self.assertLess(p["input"], p["output"], model)

    def test_logs_an_older_version_counted(self):
        """The hour split arrives, and no token count moves: before 0.5.0 Codex cache writes were in input."""
        with open(self.transcript, "w") as f:
            f.write(self.line("a", model="claude-opus-5-6", inp=0, out=0, cw=1_000_000, cr=0, hour=1_000_000))
        rollout = os.path.join(self.tmp.name, "codex", "sessions", "rollout-a.jsonl")
        os.makedirs(os.path.dirname(rollout))
        lines = [json.loads(x) for x in codex_lines("s", [(100_000, 0, 10)], model="gpt-5.6-sol")]
        for x in lines[2:]:
            x["payload"]["info"]["last_token_usage"]["cache_write_input_tokens"] = 90_000
        with open(rollout, "w") as f:
            f.writelines(json.dumps(x) + "\n" for x in lines)
        db = ledger.connect()
        self.addCleanup(db.close)
        with db:
            cli.refresh(db)
            db.execute("UPDATE msgs SET input=100000, cache_write=0 WHERE model='gpt-5.6-sol'")  # as 0.4.1 wrote it
            db.execute("DROP TABLE billing")
            db.execute("DROP TABLE billing_files")
        text = cli.captured({}, ["today"])
        self.assertRegex(text, r"claude-opus-5-6 +\$8\.00")
        self.assertRegex(text, r"input +100,000\n")
        self.assertRegex(text, r"cache write +1,000,000\n")
        with open(self.transcript, "a") as f:
            f.write(self.line("b", model="claude-opus-5-6", inp=0, out=0, cw=1_000_000, cr=0, hour=1_000_000))
        with db:
            cli.refresh(db)  # a hook, of any version, reads the new line first
        self.assertRegex(cli.captured({}, ["today"]), r"claude-opus-5-6 +\$16\.00")

    def test_nothing_priced(self):
        with open(self.transcript, "w") as f:
            f.write(assistant_line("a", model="mystery"))
        self.assertRegex(cli.captured({}, ["today"]), r"API price +no price")
        cli.captured({}, ["report"])
        with open(os.path.join(ledger.home(), "report.html"), encoding="utf-8") as f:
            self.assertIn("<b>no price</b>", f.read())

    def test_receipt_and_report_show_total_and_models(self):
        with open(self.transcript, "w") as f:
            f.write(self.line("a", model="claude-opus-5-6", inp=0, out=1_000_000, cw=0, cr=0))
            f.write(self.line("b", model="claude-haiku-4-5", inp=0, out=1_000_000, cw=0, cr=0))
            f.write(self.line("c", model="mystery<1>", inp=0, out=5, cw=0, cr=0))
        text = cli.captured({}, ["today"])
        self.assertRegex(text, r"API price +\$25\.00\n  claude-opus-5-6 +\$20\.00\n  claude-haiku-4-5 +\$5\.00\n  mystery<1> +no price")
        self.assertIn("not your bill if you have a subscription", text)
        cli.captured({}, ["report"])
        with open(os.path.join(ledger.home(), "report.html"), encoding="utf-8") as f:
            page = f.read()
        self.assertIn("<b>$25.00</b>", page)
        self.assertIn("<td>$20.00</td>", page)
        self.assertNotIn("mystery<1>", page)

    def test_receipt_lines(self):
        bill = {"total": 0.001, "models": [("m" * 60, 0.001)]}
        self.assertEqual([len(r) for r in report.price_rows(bill, 46)], [46, 46])
        self.assertTrue(report.price_rows(bill, 46)[0].endswith(" <$0.01"))
        self.assertTrue(report.price_rows({"total": None, "models": [("x", None)]}, 46)[0].endswith("no price"))


class TestPacks(unittest.TestCase):
    SAMPLE = None

    def setUp(self):
        f = core.load_factors()
        self.vals = core.values(core.impact({"low": 500, "central": 900, "high": 2000}, f), f, 3_400_000)
        self.vals["period"] = "2026-12"

    def test_every_line_renders_and_sizes(self):
        targets = {"gentle/milestone": 100, "evil/milestone": 100, "gentle/quip": 40,
                   "evil/quip": 40, "gentle/signoff": 12, "gentle/project": 12, "evil/signoff": 12, "team/gentle": 60, "team/roast": 60}
        for name, n in targets.items():
            lines = messages.load(name)
            self.assertGreaterEqual(len(lines), n, name)
            for tier, text in lines:
                text.format(**self.vals)  # raises on an unknown placeholder
                self.assertIn(tier, (1, 2, 3))
                self.assertNotRegex(text.lower(), r"\b(die|dead|suicide|kill yourself)\b", text)

    def test_shuffle_bag_no_repeat(self):
        state = {}
        seen = [messages.pick("gentle/milestone", state, self.vals) for _ in range(100)]
        self.assertEqual(len(set(seen)), 100)

    def test_evil_tiers_exist(self):
        tiers = {t for t, _ in messages.load("evil/milestone")}
        self.assertEqual(tiers, {1, 2, 3})


class TestFaces(unittest.TestCase):
    def test_faces_escalate_by_tier(self):
        self.assertEqual([cli.face("gentle", t) for t in (1, 2, 3)], ["🧐", "🤨", "😤"])
        self.assertEqual([cli.face("evil", t) for t in (1, 2, 3)], ["😠", "😡", "😈"])
        self.assertEqual(cli.face("unknown-mode", 1), "🧐")


class TestHook(Env):
    def run_fp(self, *args, stdin=""):
        env = dict(os.environ, CLAUDE_CONFIG_DIR=os.path.join(self.tmp.name, "claude"))
        # On Windows, CreateProcess searches System32 (WSL bash) before PATH; which() follows PATH.
        return subprocess.run([shutil.which("bash") or "bash", os.path.join(PLUGIN, "scripts", "fp"), *args], input=stdin,
                              capture_output=True, encoding="utf-8", env=env, timeout=60)

    def test_hook_milestone_and_statusline(self):
        with open(self.transcript, "w") as f:
            for i in range(3):  # ~3 x 0.52 Wh... make it big enough to cross 200 Wh
                f.write(assistant_line(f"m{i}", out=100_000, cr=500_000))
        r = self.run_fp("hook", stdin=json.dumps({"transcript_path": self.transcript}))
        self.assertEqual(r.returncode, 0, r.stderr)
        msg = json.loads(r.stdout)["systemMessage"]
        self.assertIn(msg[0], cli.FACES["gentle"])
        self.assertEqual(msg[1], " ")
        status = [n for n in os.listdir(os.environ["FOOTPRINT_HOME"]) if n.startswith("statusline-")]
        self.assertEqual(len(status), 1)
        with open(os.path.join(os.environ["FOOTPRINT_HOME"], status[0]), encoding="utf-8") as f:
            line = f.read()
        self.assertRegex(line, r"^Today: 💧 [\d.,]+ L of water · 🌳 [\d.,]+ (g|kg) CO2 ")
        self.assertNotIn("tree-days", line)
        # same usage again: no new milestone, no output
        r2 = self.run_fp("hook", stdin=json.dumps({"transcript_path": self.transcript}))
        self.assertEqual(r2.stdout.strip(), "")

    def test_first_run_mentions_the_extras_once(self):
        r = self.run_fp("hook", stdin=json.dumps({"transcript_path": self.transcript}))
        msg = json.loads(r.stdout)["systemMessage"]
        self.assertIn("roast on", msg)
        self.assertIn("1,300 tokens", msg)
        self.assertEqual(r.stdout.count("\n"), 1)  # still exactly one JSON line
        self.assertEqual(self.run_fp("hook", stdin="{}").stdout.strip(), "")

    def test_cloud_chats_without_logs_stay_quiet(self):
        # Each one is a new machine, so the first message would come in every chat.
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_REMOTE": "true"}):
            r = self.run_fp("hook", stdin=json.dumps({"transcript_path": os.path.join(self.projects, "missing.jsonl")}))
            self.assertEqual((r.returncode, r.stdout), (0, ""))
            self.assertIn("ask Claude for the project's footprint", self.run_fp().stdout)
            with open(self.transcript, "w") as f:
                f.write(assistant_line("m1", out=100_000, cr=500_000))
            self.assertIn("systemMessage", self.run_fp("hook", stdin="{}").stdout)

    def test_project_total(self):
        chats = "claude-opus-5-6 20 5000 100000 800000\n\nclaude-opus-5-6[1m] 10 5000 100000 800000\n"
        r = self.run_fp("project", stdin=chats)
        first, second, line = r.stdout.splitlines()
        self.assertRegex(first, r"^This project so far: 💧 [\d.,]+ mL \(range .*\) of water · 🌳 [\d.,]+ g \(range .*\) CO2$")
        self.assertEqual(second, "2 chats, 1.8 million tokens. Estimates, not measurements.")
        self.assertEqual(line[0], "🧐")
        # The same tokens cost the same, however they are split over chats.
        self.assertEqual(self.run_fp("project", stdin="claude-opus-5-6 30 10000 200000 1600000").stdout.splitlines()[0], first)
        self.assertFalse(os.path.exists(os.environ["FOOTPRINT_HOME"]))  # nothing is stored

    def test_small_project_does_not_round_to_nothing(self):
        for _ in range(5):
            out = self.run_fp("project", stdin="claude-haiku-5-5 10 500 2000 9000").stdout
            self.assertNotRegex(out, r"\b0(\.0+)? (mL|L|g|kg|bottles|espressos)\b")
            self.assertRegex(out.splitlines()[0], "mL .* g ")
            self.assertNotRegex(out.splitlines()[2], r"\d")

    def test_project_total_with_unknown_models_and_bad_lines(self):
        self.assertEqual(self.run_fp("project", stdin="mystery-1 1 2 3 4").stdout,
                         "1 chat, 0.0 million tokens, 10 of them from models we cannot estimate. Estimates, not measurements.\n")
        for bad in ("", "claude-opus-5-6 1 2 3", "claude-opus-5-6 1 2 3 x", "claude-opus-5-6 1 2 3 -4"):
            r = self.run_fp("project", stdin=bad)
            self.assertEqual((r.returncode, r.stdout), (1, ""), bad)

    def test_measured_chat(self):
        r = self.run_fp("chat", stdin="measured claude-opus-5-6 20 4957 48411 1031306 6\n")
        first, same, second, price, tip = r.stdout.splitlines()
        self.assertEqual(first.replace("This chat", "This project"),
                         self.run_fp("project", stdin="claude-opus-5-6 20 4957 48411 1031306").stdout.splitlines()[0])
        self.assertEqual(second, "Measured: 1,084,694 tokens in 6 steps. Water and CO2 are estimates, not measurements.")
        self.assertEqual(same, "About the same as 6.6 espressos of water · 5.4 km on an e-bike · 2 phone charges")
        self.assertTrue(price.startswith("At API prices: $0.55 to $0.69."), price)
        self.assertIn("about 180,000 tokens", tip)
        self.assertFalse(os.path.exists(os.environ["FOOTPRINT_HOME"]))  # nothing is stored, so nothing counts twice

    def test_comparisons_have_readable_numbers(self):
        f = core.load_factors()
        for wh in (0.1, 1, 8, 38, 400, 1500, 60_000, 3_000_000):
            same = core.comparisons(core.impact({"low": wh / 2, "central": wh, "high": wh * 2}, f), f)
            self.assertLessEqual(len(same), 3)
            self.assertGreaterEqual(len(same), {0.1: 0, 1: 1}.get(wh, 2 if wh < 1e6 else 0), wh)
            for phrase in same:
                self.assertTrue(1 <= float(phrase.split()[0]) <= 1000, phrase)
            self.assertLessEqual(sum("car" in phrase.split() for phrase in same), 1)
        self.assertEqual(core.comparisons(core.impact({"low": 7, "central": 7, "high": 7}, f), f),
                         ["13 seconds of an electric oven", "1.2 espressos of water", "1 km on an e-bike"])

    def test_estimated_chat(self):
        out = self.run_fp("chat", stdin="estimated claude-opus-5-6 tools 6 48000").stdout
        self.assertIn("Estimated: about 1,144,286 (range 830,057–1,525,090) tokens in 6 steps.", out)
        self.assertNotIn("Measured", out)
        plain = self.run_fp("chat", stdin="estimated claude-opus-5-6 plain 1 100").stdout
        self.assertIn("in 1 step.", plain)
        self.assertNotIn("Each step", plain)

    def test_estimate_of_a_chat_with_many_tools(self):
        # Measured chats, numbers only: steps and characters by eye, then the real tokens and those written to the cache.
        for steps, chars, real, written in ((10, 60_000, 1_762_792, 60_418), (13, 95_000, 2_674_664, 71_121), (6, 48_000, 1_084_694, 48_411)):
            e = chat.estimate("tools", steps, chars)
            total = {b: sum(t.values()) for b, t in e.items()}
            self.assertLess(abs(total["central"] / real - 1), 0.15)
            self.assertTrue(total["low"] < real < total["high"])
            self.assertLess(abs(e["central"]["cache_write"] / written - 1), 0.15)
        self.assertEqual(chat.estimate("plain", 1, 0)["central"], {"input": 0, "output": 0, "cache_write": 25_000, "cache_read": 0})

    def test_long_estimate_says_it_is_weak(self):
        weak = "the estimate is weak"
        self.assertIn(weak, self.run_fp("chat", stdin="estimated claude-opus-5-6 tools 100 600000").stdout)
        self.assertNotIn(weak, self.run_fp("chat", stdin="estimated claude-opus-5-6 tools 99 600000").stdout)
        self.assertGreater(sum(chat.estimate("tools", 110, 700_000)["high"].values()), 64_673_290)  # what that chat really used
        self.assertNotIn(weak, self.run_fp("chat", stdin="measured claude-opus-5-6 20 50000 400000 20000000 120").stdout)

    def test_chat_with_an_unknown_model(self):
        out = self.run_fp("chat", stdin="measured mystery-1 1 2 3 4 1").stdout
        self.assertEqual(out, "Measured: 10 tokens in 1 step. Water and CO2 cannot be estimated for this model.\n"
                              "No API price known for mystery-1.\n")
        out = self.run_fp("chat", stdin="measured claude-opus-5-6 1 2 3 4 1\nmeasured mystery-1 1 2 3 4 1").stdout
        self.assertIn("20 tokens in 2 steps, 10 of them from models we cannot estimate. Water and CO2 are estimates", out)

    def test_chat_price_of_long_prompts(self):
        # Haiku 5.5 costs five times as much per request over 100,000 tokens.
        short = self.run_fp("chat", stdin="measured claude-haiku-5-5 0 20000 0 9000000 100").stdout
        long = self.run_fp("chat", stdin="measured claude-haiku-5-5 0 20000 0 9000000 50").stdout
        self.assertIn("At API prices: $0.10.", short)
        self.assertIn("At API prices: $0.50.", long)

    def test_chat_with_bad_numbers(self):
        ok = "estimated claude-opus-5-6 plain 3 500"
        for bad in ("", "claude-opus-5-6 1 2 3 4", "measured claude-opus-5-6 1 2 3 4", "measured claude-opus-5-6 1 2 3 4 0",
                    "measured claude-opus-5-6 1 2 3 -4 1", "estimated claude-opus-5-6 huge 3 500", "estimated claude-opus-5-6 plain 0 500",
                    "estimated claude-opus-5-6 plain 3 many", "measured claude-opus-5-6 0 0 0 0 1", "measured claude-opus-5-6 0 0 0 1000001 1",
                    "measured claude-opus-5-6 9 128001 9 9 1", "estimated claude-opus-5-6 plain 5 100000000", ok + "\n" + ok, "measured claude-opus-5-6 1 2 3 4 1\n" + ok):
            r = self.run_fp("chat", stdin=bad)
            self.assertEqual((r.returncode, r.stdout), (1, ""), bad)
            self.assertNotIn("Traceback", r.stderr)
            self.assertTrue(r.stderr.strip())

    def test_first_run_names_each_tools_own_command(self):
        for tool, cmd in (("codex", "\n  footprint scenes preview"), ("gemini", "\n  /footprint:scenes preview")):
            with mock.patch.dict(os.environ, {"FOOTPRINT_HOME": os.path.join(self.tmp.name, tool)}):
                self.assertIn(cmd, json.loads(self.run_fp("hook", tool, stdin="{}").stdout)["systemMessage"])

    def prompt(self, text, tool="codex"):
        r = self.run_fp("prompt", tool, stdin=json.dumps({"prompt": text, "cwd": self.tmp.name}))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout) if r.stdout else None

    def test_typed_command_is_answered_without_the_model(self):
        out = self.prompt("footprint week")
        self.assertEqual(out["decision"], "block")
        self.assertIn("last 7 days", out["reason"])
        self.assertIn("last 7 days", self.prompt("Footprint Week")["reason"])
        self.assertIn("Evil mode on", self.prompt("/footprint evil", "gemini")["reason"])
        self.assertIn("There is no 'what' command", self.prompt("/footprint what", "gemini")["reason"])
        self.assertIn("There is no 'what's' command", self.prompt("/footprint what's", "gemini")["reason"])
        self.assertIn("scenes must be", self.prompt("/footprint fancy tree", "gemini")["reason"])
        self.assertIn("missing.csv", self.prompt("footprint team missing.csv")["reason"])

    def test_prompts_are_read_as_utf8(self):
        with mock.patch.dict(os.environ, {"PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}):
            r = subprocess.run([sys.executable, PLUGIN, "prompt", "codex"], capture_output=True, timeout=60, input=json.dumps(
                {"prompt": "footprint week", "cwd": "/home/\u00c1lvaro"}, ensure_ascii=False).encode("utf-8"))
        self.assertIn(b"last 7 days", r.stdout)

    def test_statusline_elsewhere_leaves_claude_settings_alone(self):
        self.assertIn("Codex has no status line", self.prompt("footprint statusline")["reason"])
        self.assertIn("Codex has no status line", self.prompt("footprint display statusline")["reason"])
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "claude", "settings.json")))

    def test_other_prompts_go_through(self):
        for text in ("", "hello", "footprint report shows the wrong total, fix it", "footprint team page is broken",
                     "footprints", "/footprint is a folder, list it", "footprint fancy tree", "/footprints", "footprint hook", "footprint scenes look wrong", "footprint display bug", "footprint auditor.py", "what is my footprint today", "reduce my footprint", "footprint of this refactor"):
            self.assertIsNone(self.prompt(text), text)
        self.assertEqual(self.run_fp("prompt", "codex", stdin="not json").stdout, "")

    def test_typed_grammar(self):
        for text in ("footprint", "Footprint today", "footprint report --open", "footprint mute --week", "footprint mode evil",
                     "footprint fancy glass", "footprint fancy off", "footprint popup bear --stage", "footprint tips off",
                     "footprint team --api --days 30", "footprint team spend.csv --roast", 'footprint team "my spend.csv"',
                     "footprint watch", "footprint watch stop", "footprint auditor", "footprint auditor evil",
                     "footprint auditor mute --week", "footprint auditor tips off", "footprint scenes", "footprint scenes glass", "footprint scenes often", "footprint scenes rare", "footprint scenes normal", "footprint scenes screen", "footprint scenes screen app", "footprint scenes screen 2",
                     "footprint scenes preview bear stage", "footprint scenes preview bear --stage", "footprint team", "footprint display watch stop", "footprint display"):
            self.assertTrue(cli.TYPED_COMMAND.fullmatch(text), text)

    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_node_launcher_leaves_no_files_behind(self):
        # Gemini CLI drops an extension whose folder changed since the install.
        copy = os.path.join(self.tmp.name, "ext")
        shutil.copytree(PLUGIN, copy, ignore=shutil.ignore_patterns("__pycache__"))
        r = subprocess.run(["node", os.path.join(copy, "scripts", "fp.js"), "hook", "gemini"], input="{}",
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertIn("systemMessage", r.stdout, r.stderr)
        self.assertEqual([d for d, _, _ in os.walk(copy) if d.endswith("__pycache__")], [])

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_codex_command_works_in_powershell_and_cmd(self):
        copy = os.path.join(self.tmp.name, "with space", "footprint")
        shutil.copytree(PLUGIN, copy)
        with open(os.path.join(PLUGIN, "hooks", "codex.json"), encoding="utf-8") as f:
            line = json.load(f)["hooks"]["UserPromptSubmit"][0]["hooks"][0]["commandWindows"].replace("${PLUGIN_ROOT}", copy)
        for shell in (["powershell", "-NoProfile", "-Command", line], f"cmd /c {line}"):
            r = subprocess.run(shell, input='{"prompt": "footprint"}', capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertIn('"decision": "block"', r.stdout, (shell, r.stderr))

    @unittest.skipUnless(os.name == "nt", "Windows looks for programs in the current folder first")
    def test_launchers_ignore_a_python_in_the_project_folder(self):
        for name in ("py.bat", "python.bat"):
            with open(os.path.join(self.tmp.name, name), "w") as f:
                f.write("@echo HIJACKED\n")
        for name in ("py.exe", "python.exe", "python3.exe"):
            shutil.copy(os.path.join(os.environ["SystemRoot"], "System32", "whoami.exe"), os.path.join(self.tmp.name, name))
        for cmd in (f'"{os.path.join(PLUGIN, "scripts", "fp.cmd")}" prompt codex',
                    f'node "{os.path.join(PLUGIN, "scripts", "fp.js")}" prompt gemini'):
            r = subprocess.run(cmd, input='{"prompt": "footprint"}', shell=True, cwd=self.tmp.name,
                               capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertIn('"decision": "block"', r.stdout, r.stderr)

    def test_hook_never_fails(self):
        r = self.run_fp("hook", stdin="not json")
        self.assertEqual(r.returncode, 0)

    def test_mute_and_receipt(self):
        self.assertEqual(self.run_fp("mute").returncode, 0)
        with open(self.transcript, "w") as f:
            f.write(assistant_line("m1", out=1_000_000))
        r = self.run_fp("hook", stdin=json.dumps({"transcript_path": self.transcript}))
        self.assertEqual(r.stdout.strip(), "")
        rec = self.run_fp("receipt", "today")
        self.assertIn("FOOTPRINT AI", rec.stdout)
        self.assertIn("1,000,000", rec.stdout)


class TestAllTools(Env):
    def test_receipt_counts_every_tool_without_bash(self):
        with open(self.transcript, "w") as f:
            f.write(assistant_line("m1", out=1000))
        codex = os.path.join(self.tmp.name, "codex", "sessions", "2026", "12", "21", "rollout-x.jsonl")
        gem = os.path.join(self.tmp.name, "gemhome", ".gemini", "tmp", "p", "chats", "session-x.jsonl")
        for path, lines in ((codex, codex_lines("s", [(0, 0, 200)])), (gem, [gemini_line("g", (0, 30, 0, 0, 0))])):
            os.makedirs(os.path.dirname(path))
            with open(path, "w") as f:
                f.writelines(lines)
        r = subprocess.run([sys.executable, PLUGIN, "receipt", "today"], capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout.decode("utf-8", "replace"), r"output\s+1,230\b")

    def test_output_is_utf8_whatever_the_console(self):
        with open(self.transcript, "w") as f:
            f.write(assistant_line("m1", out=1000))
        env = dict(os.environ, PYTHONIOENCODING="cp1252")  # what a Windows pipe gets by default
        r = subprocess.run([sys.executable, PLUGIN, "receipt", "today"], capture_output=True, timeout=60, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("estimates (low\u2013high), not measurements", r.stdout.decode("utf-8"))

    def test_receipt_is_narrow_and_an_empty_one_says_so(self):
        self.assertIn("Nothing on the tab", cli.captured({}, ["today"]))
        with open(self.transcript, "w") as f:
            f.write(assistant_line("m1", out=900_000_000) + assistant_line("m2", model="mystery", out=900_000_000))
        text = cli.captured({}, ["month"])
        self.assertLessEqual(max(map(len, text.splitlines())), 46)
        self.assertLess(text.index("water"), text.index("input"))  # what it is about comes first

    def test_a_broken_pack_does_not_cost_the_receipt(self):
        os.makedirs(os.path.join(ledger.home(), "packs", "gentle"))
        with open(os.path.join(ledger.home(), "packs", "gentle", "signoff.txt"), "wb") as f:
            f.write(b"\xff\xfe")
        with open(self.transcript, "w") as f:
            f.write(assistant_line("m1", out=1000))
        self.assertIn("THANK YOU, COME AGAIN", cli.captured({}, ["today"]))

    def test_month_reads_files_older_than_a_week(self):
        old = os.path.join(self.tmp.name, "codex", "sessions", "rollout-old.jsonl")
        os.makedirs(os.path.dirname(old))
        with open(old, "w") as f:
            f.writelines(codex_lines("s", [(0, 0, 200)]))
        t = datetime.now().timestamp() - 20 * 86400
        os.utime(old, (t, t))
        db = ledger.connect()
        self.addCleanup(db.close)
        cli.refresh(db)  # the hook: last 7 days only
        self.assertEqual(ledger.totals(db, "0000-01-01"), {})
        cli.refresh(db, days=30)  # receipt month, report
        self.assertEqual(ledger.totals(db, "0000-01-01")["gpt-5.5"]["output"], 200)


class TestFancy(Env):
    def test_scenes_draw_full_frames_that_change(self):
        from footprint import popup
        for scene in popup.SCENES:
            first, last = popup.frame(scene, 0.0), popup.frame(scene, 1.0, 75)
            for f in (first, last, popup.frame(scene, 0.5, 37)):
                self.assertEqual((len(f), len(f[0])), (popup.H, popup.W), scene)
                self.assertTrue(all(re.fullmatch(r"#[0-9a-f]{6}", c) for row in f for c in row), scene)
            self.assertNotEqual(first, last, scene)
            floating = popup.frame(scene, 0.5, 37, floating=True)
            self.assertEqual(floating[0][0], popup.KEY, scene)  # no sky: the corner is see-through
            self.assertGreater(sum(c != popup.KEY for row in floating for c in row), 50, scene)

    def test_every_scene_has_a_tier(self):
        from footprint import popup
        self.assertEqual(set(popup.SCENES), {sc for v in popup.BY_TIER.values() for sc in v})
        self.assertTrue(set(popup.SCENES) <= set(popup.DRAW))

    def first_hook(self, *lines):
        """The hook with a screen to draw on. Returns (message, launches)."""
        from footprint import popup
        with open(self.transcript, "a") as f:
            f.writelines(lines)
        with mock.patch("sys.stdin", io.StringIO(json.dumps({"transcript_path": self.transcript}))), \
                mock.patch("sys.stdout", io.StringIO()) as out, mock.patch.object(popup, "can_play", return_value=True), \
                mock.patch.object(popup, "launch", return_value=True) as launch:
            cli.main(["hook"])
        return json.loads(out.getvalue())["systemMessage"] if out.getvalue() else "", launch.call_args_list

    def test_a_new_user_gets_a_welcome_scene_then_one_at_each_milestone(self):
        from footprint import popup
        msg, plays = self.first_hook()
        self.assertIn("/footprint:scenes off", msg)
        self.assertEqual(len(plays), 1)
        self.assertIn("/footprint:scenes off", plays[0][0][0])
        self.assertEqual(plays[0][0][4], popup.best_style())
        for name, count in (("m", 3), ("n", 9), ("o", 15), ("p", 20), ("q", 30), ("r", 40)):  # no limit
            msg, plays = self.first_hook(*(assistant_line(f"{name}{i}", out=100_000, cr=500_000) for i in range(count)))
            self.assertTrue(msg)
            self.assertEqual(len(plays), 1)
        self.assertEqual(self.first_hook(), ("", []))  # nothing new, nothing played

    def test_one_scene_when_the_welcome_meets_a_milestone(self):
        msg, plays = self.first_hook(*(assistant_line(f"m{i}", out=100_000, cr=500_000) for i in range(3)))
        self.assertEqual(len(plays), 1)
        with open(os.path.join(ledger.home(), "last-milestone.json"), encoding="utf-8") as f:
            self.assertTrue(json.load(f)["popup"])  # nor does another display play a second one

    def test_scenes_stay_off_for_who_said_no_and_for_existing_users(self):
        cli.captured({}, ["scenes", "off"])
        msg, plays = self.first_hook()
        self.assertEqual(plays, [])
        self.assertIn("scenes preview", msg)
        self.assertIn("scenes: off", cli.captured({}, ["scenes"]))
        os.remove(os.path.join(ledger.home(), "ledger.sqlite"))
        db = ledger.connect()
        with db:
            ledger.kv_set(db, "intro_shown", "2026-12-01")  # here before scenes were on by default
        db.close()
        self.assertEqual(self.first_hook(), ("", []))
        self.assertIn("scenes: off", cli.captured({}, ["scenes"]))

    def test_users_from_before_the_intro_are_not_new(self):
        for key, value in (("config", {"mode": "evil", "muted_until": None, "step_wh": 200}),
                           ("milestone", {"day": "2026-12-21", "n": 2})):
            with mock.patch.dict(os.environ, FOOTPRINT_HOME=os.path.join(self.tmp.name, key)):
                db = ledger.connect()
                with db:
                    ledger.kv_set(db, key, value)
                db.close()
                self.assertEqual(self.first_hook()[1], [])
                self.assertIn("scenes: off", cli.captured({}, ["scenes"]))

    def test_full_screen_at_the_first_reply_only_delays_scenes(self):
        from footprint import popup
        with mock.patch.object(popup, "presenting", return_value=True):
            msg, plays = self.first_hook()
        self.assertEqual(plays, [])
        self.assertIn("The first comes at a milestone", msg)
        self.assertNotIn("scenes: off", cli.captured({}, ["scenes"]))

    def test_no_default_scenes_over_ssh(self):
        from footprint import popup
        with mock.patch.dict(os.environ, FOOTPRINT_SCENES="", SSH_CONNECTION="x"), \
                mock.patch.object(popup, "can_show", return_value=True), mock.patch.object(popup, "has_tk", return_value=True):
            self.assertFalse(popup.can_play())
            del os.environ["SSH_CONNECTION"]
            self.assertTrue(popup.can_play())

    def test_the_companion_plays_each_milestone_too(self):
        from footprint import popup, watch
        self.first_hook()  # the welcome scene
        w = watch.Watch()
        with mock.patch.object(popup, "can_play", return_value=True):
            for name, count in (("w", 3), ("x", 9), ("y", 20)):
                with open(self.transcript, "a") as f:
                    f.writelines(assistant_line(f"{name}{i}", out=100_000, cr=500_000) for i in range(count))
                self.assertTrue(w.look())

    def test_pace_changes_how_many_scenes_come(self):
        lines = [assistant_line("a", out=100_000, cr=500_000)]
        self.first_hook()
        self.assertEqual(self.first_hook(*lines), ("", []))  # below the first milestone
        self.assertIn("50 Wh, 125 Wh, 250 Wh, 500 Wh, 875 Wh, 1.375 kWh", cli.captured({}, ["scenes", "often"]))
        self.assertIn("Pace: often", cli.captured({}, ["scenes"]))
        msg, plays = self.first_hook(*(assistant_line(f"b{i}", out=100_000, cr=500_000) for i in range(2)))
        self.assertEqual(len(plays), 1)
        self.assertEqual(plays[0][0][1], 1)  # more messages, but the day is no heavier for it
        self.assertIn("800 Wh, 2 kWh", cli.captured({}, ["scenes", "rare"]))
        self.assertEqual(self.first_hook(), ("", []))
        cli.captured({}, ["scenes", "off"])
        self.assertIn("scenes are off", cli.captured({}, ["scenes", "normal"]))
        self.assertIn("scenes: off. Pace: normal", cli.captured({}, ["scenes"]))

    def test_a_new_pace_neither_repeats_nor_skips_a_milestone(self):
        from footprint import watch
        w, real, wh = watch.Watch(), cli.today_summary, [1900]

        def at_wh(*args):
            s = real(*args)
            s["impact"]["wh"]["central"] = wh[0]
            return s
        with mock.patch.object(cli, "today_summary", at_wh):
            self.assertEqual(len(self.first_hook()[1]), 1)
            w.look()
            for pace in ("often", "rare", "normal"):
                cli.captured({}, ["scenes", pace])
                self.assertEqual(self.first_hook(), ("", []))
                self.assertIsNone(w.look())
            cli.captured({}, ["scenes", "rare"])
            wh[0] = 2100
            self.assertTrue(w.look())
            self.assertEqual(len(self.first_hook()[1]), 1)

    def test_choosing_a_pace_first_does_not_decide_about_scenes(self):
        cli.captured({}, ["scenes", "rare"])
        self.assertEqual(len(self.first_hook()[1]), 1)

    def test_a_new_user_with_the_companion_open_has_scenes_on(self):
        from footprint import watch
        with mock.patch.object(watch, "running", return_value=True):
            msg, plays = self.first_hook()
        self.assertEqual(plays, [])
        self.assertIn("The first comes at a milestone", msg)
        self.assertNotIn("scenes: off", cli.captured({}, ["scenes"]))

    def test_the_hook_does_not_use_up_the_companions_scene(self):
        from footprint import watch
        db = ledger.connect()
        with db:
            ledger.kv_set(db, "intro_shown", "2026-12-01")
            ledger.kv_set(db, "config", {"fancy": "auto"})
        db.close()
        with mock.patch.object(watch, "running", return_value=True):
            msg, plays = self.first_hook(*(assistant_line(f"m{i}", out=100_000, cr=500_000) for i in range(3)))
        self.assertTrue(msg)
        self.assertEqual(plays, [])
        self.assertTrue(watch.Watch().look())

    def test_mute_takes_the_joke_away_at_once(self):
        self.first_hook()
        path = os.path.join(ledger.home(), f"statusline-{cli.date.today().isoformat()}.txt")
        def text():
            with open(path, encoding="utf-8") as f:
                return f.read()
        self.assertEqual(text().count(" · "), 2)
        cli.captured({}, ["mute"])
        self.assertEqual(text().count(" · "), 1)
        cli.captured({}, ["unmute"])
        self.assertEqual(text().count(" · "), 2)

    def test_choosing_a_tone_first_does_not_decide_about_scenes(self):
        cli.captured({}, ["auditor", "evil"])
        self.assertEqual(len(self.first_hook()[1]), 1)

    def test_muted_keeps_the_numbers_and_nothing_else(self):
        cli.captured({}, ["mute"])
        self.assertEqual(self.first_hook(*(assistant_line(f"m{i}", out=100_000, cr=500_000) for i in range(3))), ("", []))
        name = next(n for n in os.listdir(ledger.home()) if n.startswith("statusline-"))
        with open(os.path.join(ledger.home(), name), encoding="utf-8") as f:
            self.assertRegex(f.read(), r"^Today: 💧 [\d.]+ L of water · 🌳 [\d.,]+ k?g CO2 \S+$")

    def test_preview_uses_your_style_and_tone(self):
        from footprint import popup
        cli.captured({}, ["scenes", "float"])
        cli.captured({}, ["auditor", "evil"])
        with mock.patch.object(popup, "launch", return_value=True) as launch:
            cli.captured({}, ["scenes", "preview", "duck"])
        self.assertEqual(launch.call_args[0][2:], ("evil", "duck", "float", None))

    def test_auditor_face_sours(self):
        from footprint import popup
        faces = [popup.face_rows(t, "gentle") for t in (1, 2, 3)]
        self.assertEqual(len({tuple(f) for f in faces}), 3)
        self.assertTrue(all(len(r) == len(popup.FACE[0]) for f in faces for r in f))
        self.assertIn("k", popup.face_rows(3, "evil")[0])  # horns, evil mode only

    def test_hook_starts_popup_only_in_fancy_mode(self):
        with open(self.transcript, "w") as f:
            for i in range(3):
                f.write(assistant_line(f"m{i}", out=100_000, cr=500_000))
        from footprint import popup
        for fancy in (False, "scene"):  # "editor" would also make no Tk window
            db = ledger.connect()
            with db:
                ledger.kv_set(db, "config", dict(cli.DEFAULT_CONFIG, fancy=fancy))
                ledger.kv_set(db, "milestone", {})
            db.close()
            calls = []
            stdin = mock.patch("sys.stdin", io.StringIO(json.dumps({"transcript_path": self.transcript})))
            with stdin, mock.patch.object(popup, "launch", lambda *a, **k: calls.append(a) or True), \
                    mock.patch("sys.stdout", io.StringIO()) as out:
                cli.main(["hook"])
            self.assertIn("systemMessage", out.getvalue())
            self.assertEqual(len(calls), 1 if fancy else 0)
            with open(os.path.join(os.environ["FOOTPRINT_HOME"], "last-milestone.json"), encoding="utf-8") as f:
                last = json.load(f)  # written either way, for the VS Code extension
            self.assertIn(last["scene"], popup.SCENES)
            self.assertEqual(last["popup"], bool(fancy))  # tells the extension not to play it again
            self.assertEqual(last["style"], fancy or None)
            self.assertIn(last["text"], json.loads(out.getvalue())["systemMessage"])

    @unittest.skipUnless(sys.platform.startswith("win"), "Windows screens")
    def test_windows_and_screens_can_be_found(self):
        from footprint import gdi, popup
        found = gdi.screens()
        for left, top, right, bottom in found + [gdi.area("screen"), gdi.area("screen:1"), gdi.area("screen:99"), gdi.area("window:1")]:
            self.assertGreater(right - left, 400)
            self.assertGreater(bottom - top, 300)
        self.assertEqual(gdi.area("screen:1"), found[0])
        gdi.app_window([1, 1])  # a window that is gone: looks for the Claude app without failing
        hwnd = gdi.user32.CreateWindowExW(0, "Static", "Test", 0x90000000, 40, 30, 600, 400, None, None, None, None)
        self.addCleanup(gdi.user32.DestroyWindow, hwnd)
        self.assertEqual(gdi.app_window([hwnd, os.getpid()]), hwnd)
        self.assertNotEqual(gdi.app_window([hwnd, 1]), hwnd)  # now someone else's window
        self.assertEqual(gdi.area(f"window:{hwnd}"), [40, 30, 640, 430])
        self.assertEqual(popup.placement(f"window:{hwnd}", 364, 254, 1920, 1080), (640, 252, 152))
        with mock.patch("sys.stdout", io.StringIO()) as out:
            cli.main(["scenes", "screen", "1"])
        self.assertIn("Screen 1 (main)", out.getvalue())

    def launched(self, *args, win=True):
        from footprint import popup
        with mock.patch.object(popup.subprocess, "Popen") as started, mock.patch.object(popup, "can_show", return_value=True), \
                mock.patch.object(popup, "has_tk", return_value=True), mock.patch.object(popup, "presenting", return_value=False), \
                mock.patch.object(popup, "ide_window", return_value=77), mock.patch.object(popup.sys, "platform", "win32" if win else "linux"):
            self.assertTrue(popup.launch("A line.", 1, "gentle", "bear", *args))
        spec = json.loads(started.call_args[0][0][-1])
        return spec["style"], spec["anchor"], spec["hwnd"]

    def test_scenes_go_to_the_app_or_the_chosen_screen(self):
        from footprint import popup
        self.assertEqual(self.launched("stage"), ("stage", "window:77", 77))
        self.assertEqual(self.launched("float"), ("float", "window:77", None))
        self.assertEqual(self.launched("glass", "screen:2"), ("float", "screen:2", None))
        self.assertEqual(self.launched("scene", win=False), ("scene", None, None))
        with mock.patch.object(popup, "from_gdi", return_value=[1920, 0, 3840, 1040]):
            self.assertEqual(popup.placement("screen:2", 364, 254, 1920, 1080), (3840, 3452, 762))

    def test_choosing_a_screen(self):
        from footprint import popup
        found = [[0, 0, 1920, 1040], [-1920, 0, 0, 1040], [0, -1080, 1920, 0], [1920, 0, 3840, 1040]]
        self.assertEqual(popup.screen_names(found), ["Screen 1 (main)", "Screen 2 (left)", "Screen 3 (above)", "Screen 4 (right)"])
        with mock.patch.object(popup, "from_gdi", return_value=found):
            self.assertIn("Screen 2 (left)", cli.captured({}, ["scenes", "screen", "2"]))
            self.assertEqual(cli.read_config()["screen"], 2)
            self.assertIn("There is no screen '9'", cli.captured({}, ["scenes", "screen", "9"]))
            self.assertIn("Scenes play on screen 2.", cli.captured({}, ["scenes", "screen"]))
            cli.captured({}, ["scenes", "screen", "app"])
            self.assertEqual(cli.read_config()["screen"], "app")
        with mock.patch.object(popup, "from_gdi", return_value=None):
            self.assertIn("Windows for now", cli.captured({}, ["scenes", "screen", "2"]))
            self.assertEqual(cli.read_config()["screen"], "app")

    def test_popup_follows_the_ide_window(self):
        from footprint import popup
        # IDE on a second screen to the left of the main one: bottom-right corner of the IDE.
        with mock.patch.object(popup, "from_gdi", return_value=[-1920, 0, 0, 1040]):
            self.assertEqual(popup.placement("window:77", 364, 254, 1920, 1080), (0, -388, 762))
        # No anchor, or a window too small to hold it: bottom right of the main screen.
        self.assertEqual(popup.placement(None, 364, 254, 1920, 1080), (1920, 1532, 754))
        with mock.patch.object(popup, "from_gdi", return_value=[0, 0, 300, 200]):
            self.assertEqual(popup.placement("window:77", 364, 254, 1920, 1080), (1920, 1532, 754))

    def test_stage_scenes_fill_the_window_and_move(self):
        from footprint import popup, stage
        self.assertEqual(set(stage.DRAW), set(popup.SCENES) | {popup.ADVICE})
        for scene in stage.DRAW:
            for w, u in ((1920, 1.0), (2880, 1.5), (500, 1.0)):
                frames = [stage.ops(scene, s, w, int(420 * u), u, "A line.", 3, "evil", (300, 80)) for s in (0, 2, 5, 9)]
                for name, x, y, ow, oh, alpha in (o for f in frames for o in f):
                    self.assertTrue(ow > 0 and oh > 0 and 0 < alpha <= 1, (scene, name))
                    if name != "bubble":
                        sw, sh, data = stage.pixels(name)
                        self.assertEqual(len(data), sw * sh * 4)
                self.assertNotEqual(frames[1], frames[2], scene)
                self.assertGreater(max(o[1] + o[3] for o in frames[1]), w * 0.8, scene)

    def test_glass_bends_only_on_request(self):
        from footprint import stage
        args = (3.4, 1920, 420, 1.0, "A line.", 3, "evil", (300, 80))
        for scene in ("lake", "bear", "tree"):
            plain = stage.ops(scene, *args)
            glass = stage.ops(scene, *args, glass=True)
            lens = [o for o in glass if o[0].startswith("lens:")]
            self.assertTrue(lens, scene)
            self.assertEqual([o for o in glass if o not in lens], plain, scene)
            self.assertTrue(any(o[0] != "lens:0:0" for o in lens), scene)

    def test_stage_says_the_whole_line_before_leaving(self):
        from footprint import stage
        text = "word " * 40
        self.assertEqual(stage.typed(text, 0.5), 0)
        self.assertEqual(stage.typed(text, stage.duration(text) - 3), len(text))

    def test_stage_finds_its_window_behind_another_app(self):
        from footprint.stage import pick_window
        # As measured on Windows 11: the app (10) owns the window, Claude Code (12) runs inside it.
        procs = {1: (0, "explorer.exe"), 10: (1, "Claude.exe"), 11: (10, "Claude.exe"), 12: (11, "claude.exe"),
                 13: (12, "bash.exe"), 14: (13, "python.exe"), 20: (1, "Code.exe"), 21: (20, "bash.exe"),
                 22: (21, "python.exe"), 30: (999, "bash.exe"), 31: (30, "python.exe"), 50: (1, "claude.exe")}
        chrome = "Chrome_WidgetWin_1"
        windows = [("browser", 40, "News", chrome), ("other", 20, "notes - Code", chrome),
                   ("code", 20, "footprint - Code", chrome), ("console", 50, "footprint", "ConsoleWindowClass"),
                   ("claude", 10, "Fix a bug - Claude", chrome), ("desktop", 1, "Program Manager", "Progman")]
        no_claude = [w for w in windows if w[0] != "claude"]
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_ENTRYPOINT": "claude-desktop"}):
            self.assertEqual(pick_window(windows, procs, 14, "footprint"), "claude")
            self.assertEqual(pick_window(windows, procs, 31, "footprint"), "claude")  # Git Bash cut the chain
            self.assertEqual(pick_window(windows, procs, 22, "footprint"), "code")  # VS Code opened from the app
            self.assertIsNone(pick_window(no_claude, procs, 14, "footprint"))  # app hidden: not the desktop
            nested = {**procs, 20: (12, "Code.exe")}  # both own windows: the nearest parent wins
            self.assertEqual(pick_window([("claude", 10, "footprint - Claude", chrome),
                                          ("code", 20, "notes - Code", chrome)], nested, 22, "footprint"), "code")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_ENTRYPOINT": "cli"}):
            self.assertEqual(pick_window(windows, procs, 22, "footprint"), "code")
            self.assertEqual(pick_window(windows, procs, 22), "other")  # no project name: the front one
            self.assertIsNone(pick_window(windows, procs, 31, "footprint"))  # not in the app: no guess

    def test_only_the_newest_popup_stays(self):
        from footprint import popup
        os.makedirs(os.environ["FOOTPRINT_HOME"], exist_ok=True)
        current = popup.claim()
        self.assertTrue(current())
        with open(os.path.join(os.environ["FOOTPRINT_HOME"], "popup.pid"), "w") as f:
            f.write("1")
        self.assertFalse(current())

    @unittest.skipUnless(sys.platform.startswith("win"), "Windows drawing")
    def test_gdi_blends_with_real_transparency(self):
        from footprint import gdi
        gdi.host_window("no such project")  # walks processes and windows without failing
        back = gdi.Bitmap(4, 4)
        dot = gdi.Bitmap(1, 1, bytes((0, 0, 200, 200)))
        self.addCleanup(back.free)
        self.addCleanup(dot.free)
        self.assertTrue(gdi.msimg32.AlphaBlend(back.dc, 0, 0, 2, 4, dot.dc, 0, 0, 1, 1, gdi.BlendFunction(0, 0, 128, 1)))
        gdi.gdi32.GdiFlush()
        px = gdi.ctypes.string_at(back.bits, 16)
        self.assertAlmostEqual(px[3], 100, delta=2)
        self.assertEqual(px[12:], b"\0" * 4)

    @unittest.skipUnless(sys.platform == "darwin", "macOS drawing")
    def test_quartz_draws_a_scene_in_a_real_window(self):
        from footprint import quartz, stage
        quartz.host_window()  # walks processes and windows without failing
        area = quartz.Rect(100, 100, 900, 600)
        with mock.patch.object(quartz.Overlay, "bounds", lambda self: area), \
                mock.patch.object(quartz.Overlay, "look", lambda self: (True, True)):
            overlay = quartz.Overlay(0, stage.HEIGHT)
            self.addCleanup(overlay.close)
            text = "A line for the auditor to say."
            overlay.say(text)
            self.assertGreater(overlay.bubble[0], 100)
            for s in (2.0, 2.1, 4.0):
                ops = stage.ops("bear", s, overlay.w, overlay.h, overlay.u, text, 3, "evil", overlay.bubble)
                overlay.draw(ops, stage.typed(text, s), 1.0)
            px, w = overlay.pixels(), overlay.w

            def at(x, y):
                return tuple(px[(y * w + x) * 4:(y * w + x) * 4 + 4])
            self.assertEqual(at(w // 2, 2), (0, 0, 0, 0))  # sky: see-through
            b, g, r, a = at(w // 4, overlay.h - 4)         # sea at the bottom, not at the top: right way up
            self.assertTrue(b > r and 100 < a < 255, (b, g, r, a))
            bubble = next(o for o in ops if o[0] == "bubble")
            inside = [at(x, y) for y in range(bubble[2] + 8, bubble[2] + bubble[4] - 8)
                      for x in range(bubble[1] + 8, bubble[1] + bubble[3] - 30)]
            self.assertGreater(sum(p[2] > 180 for p in inside), 50)  # the text is there
            self.assertTrue(quartz.send(overlay.window, "isVisible", result=quartz.c_bool))

    @unittest.skipUnless(sys.platform == "darwin", "macOS drawing")
    def test_quartz_plays_start_to_end(self):
        from footprint import quartz, stage
        area = quartz.Rect(100, 100, 900, 600)
        with mock.patch.object(quartz.Overlay, "bounds", lambda self: area), \
                mock.patch.object(quartz.Overlay, "look", lambda self: (True, True)), \
                mock.patch.object(stage, "duration", lambda text: 1.5):
            stage.play("A line.", 1, "gentle", "squirrel", 0)

    def test_no_display_no_popup(self):
        from footprint import popup
        with mock.patch.object(popup, "can_show", lambda: False):
            self.assertFalse(popup.launch("x", 1, "gentle"))


class TestWatch(Env):
    def write(self, day, count):
        with open(self.transcript, "a") as f:
            for i in range(count):
                f.write(assistant_line(f"{day}-{i}-{os.urandom(4).hex()}", out=100_000, cr=500_000))

    def look(self, w):
        with mock.patch.object(cli, "write_status", side_effect=cli.write_status) as wrote:
            return w.look(), wrote.call_count

    def test_plays_each_milestone_once_even_across_a_restart(self):
        from footprint import watch
        w = watch.Watch()
        self.assertEqual(self.look(w), (None, 1))  # nothing used yet today
        self.assertEqual(self.look(w), (None, 0))  # nothing new, nothing written
        self.write("a", 3)
        line, wrote = self.look(w)
        self.assertTrue(line)
        self.assertEqual(wrote, 1)
        self.assertIsNone(self.look(w)[0])
        self.assertIsNone(self.look(watch.Watch())[0])  # restarted: not again
        self.write("b", 40)  # passed while no companion ran
        w = watch.Watch()
        self.assertTrue(self.look(w)[0])
        self.assertIsNone(self.look(w)[0])
        with ledger.connect() as db:
            ledger.kv_set(db, "watch_milestone", {"day": "2000-01-01", "n": 99})
        db.close()
        self.assertTrue(self.look(w)[0])  # a new day counts from zero

    def test_quiet_when_muted_and_never_takes_the_hooks_milestone(self):
        from footprint import watch
        w = watch.Watch()
        w.look()
        with mock.patch("sys.stdout", io.StringIO()):
            cli.main(["mute"])
        self.write("a", 40)
        self.assertIsNone(w.look())
        self.assertTrue(w.muted)
        db = ledger.connect()
        self.addCleanup(db.close)
        self.assertIsNone(ledger.kv_get(db, "milestone"))

    def test_a_count_from_older_rules_does_not_silence_the_hook(self):
        def hook():
            stdin = mock.patch("sys.stdin", io.StringIO(json.dumps({"transcript_path": self.transcript})))
            with stdin, mock.patch("sys.stdout", io.StringIO()) as out:
                cli.main(["hook"])
            return out.getvalue()

        self.write("a", 3)
        with ledger.connect() as db:
            ledger.kv_set(db, "intro_shown", "2000-01-01")
            ledger.kv_set(db, "milestone", {"day": cli.date.today().isoformat(), "n": 99})
        db.close()
        self.assertEqual(hook(), "")
        self.write("b", 40)
        self.assertIn("systemMessage", hook())

    def test_companion_does_not_repeat_the_hooks_own_scene(self):
        from footprint import popup, watch
        self.write("a", 3)
        with ledger.connect() as db:
            ledger.kv_set(db, "config", dict(cli.DEFAULT_CONFIG, fancy="float"))
        db.close()
        stdin = mock.patch("sys.stdin", io.StringIO(json.dumps({"transcript_path": self.transcript})))
        with stdin, mock.patch.object(watch, "running", return_value=False), \
                mock.patch.object(popup, "launch", return_value=True) as launch, mock.patch("sys.stdout", io.StringIO()):
            cli.main(["hook"])
        launch.assert_called_once()
        self.assertIsNone(watch.Watch().look())

    def test_scene_waits_until_someone_is_there(self):
        from footprint import popup
        with mock.patch.object(popup, "idle_seconds", side_effect=[300, 301, 302, 0, 0]), \
                mock.patch.object(popup, "user_state", side_effect=[1, 5, 5]), \
                mock.patch.object(popup.time, "sleep") as sleep, mock.patch.object(popup, "show") as show:
            popup.main(['{"anchor": "window:77"}'])
        # Two seconds of idling, one more behind the lock screen, then a moment to look up.
        self.assertEqual([c[0][0] for c in sleep.call_args_list], [1, 1, 1, 2])
        show.assert_called_once_with(anchor="window:77")

    def test_scene_plays_at_once_when_someone_is_there(self):
        from footprint import popup
        with mock.patch.object(popup, "idle_seconds", return_value=5), \
                mock.patch.object(popup, "user_state", return_value=5), \
                mock.patch.object(popup.time, "sleep") as sleep, mock.patch.object(popup, "show") as show:
            popup.main(['{"anchor": "window:77"}'])
        sleep.assert_not_called()
        show.assert_called_once_with(anchor="window:77")

    def test_waiting_scene_gives_way_to_a_newer_one(self):
        from footprint import popup

        def newer(_):
            with open(os.path.join(os.environ["FOOTPRINT_HOME"], "popup.pid"), "w") as f:
                f.write("another")
        with mock.patch.object(popup, "idle_seconds", return_value=300), \
                mock.patch.object(popup.time, "sleep", side_effect=newer), mock.patch.object(popup, "show") as show:
            popup.main(["{}"])
        show.assert_not_called()

    @unittest.skipUnless(sys.platform.startswith("win"), "Windows only")
    def test_idle_time_can_be_read(self):
        from footprint import popup
        import ctypes
        before = popup.idle_seconds()
        ctypes.windll.user32.mouse_event(1, 1, 0, 0, 0)  # the mouse moves by one pixel
        time.sleep(0.2)
        self.assertLess(popup.idle_seconds(), 10)
        self.assertGreaterEqual(before, 0)

    def test_a_popup_that_fails_says_why_in_the_log(self):
        from footprint import popup
        with mock.patch.object(popup, "show", side_effect=OSError("no window")), \
                mock.patch.object(popup, "away", return_value=False):
            popup.main(["{}"])
        with open(os.path.join(os.environ["FOOTPRINT_HOME"], "error.log"), encoding="utf-8") as f:
            self.assertIn("no window", f.read())

    def test_companion_plays_where_the_agent_replied(self):
        from footprint import popup, watch
        stdin = mock.patch("sys.stdin", io.StringIO(json.dumps({"transcript_path": self.transcript})))
        self.write("a", 1)
        with stdin, mock.patch.object(watch, "running", return_value=True), mock.patch("sys.stdout", io.StringIO()), \
                mock.patch.object(popup, "from_gdi", return_value=[4242, 7]) as gdi:
            cli.main(["hook"])
        self.assertEqual(gdi.call_args[0][0], "agent_window")
        w = watch.Watch()
        for found, screen, anchor in ((4242, "app", "window:4242"), (None, "app", "screen"), (4242, 2, "screen:2")):
            cli._set_config(screen=screen)
            with mock.patch.object(popup, "from_gdi", return_value=found) as gdi, mock.patch.object(popup, "launch") as launch, \
                    mock.patch.object(popup.sys, "platform", "win32"):
                w.play("A line.")
            self.assertEqual(launch.call_args[0][-1], anchor)
            if screen == "app":
                gdi.assert_called_once_with("app_window", [4242, 7])

    def test_hook_leaves_the_scene_to_a_running_companion(self):
        from footprint import popup, watch
        self.write("a", 40)
        with ledger.connect() as db:
            ledger.kv_set(db, "config", dict(cli.DEFAULT_CONFIG, fancy="float"))
        db.close()
        stdin = mock.patch("sys.stdin", io.StringIO(json.dumps({"transcript_path": self.transcript})))
        with stdin, mock.patch.object(watch, "running", return_value=True), \
                mock.patch.object(popup, "launch") as launch, mock.patch("sys.stdout", io.StringIO()) as out:
            cli.main(["hook"])
        launch.assert_not_called()
        self.assertIn("systemMessage", out.getvalue())
        with open(os.path.join(os.environ["FOOTPRINT_HOME"], "last-milestone.json"), encoding="utf-8") as f:
            self.assertTrue(json.load(f)["popup"])

    @unittest.skipIf(sys.platform.startswith("win"), "Windows has the companion")
    def test_elsewhere_it_says_so(self):
        from footprint import watch
        self.assertFalse(watch.running())
        with self.assertRaises(SystemExit) as e:
            cli.main(["watch"])
        self.assertIn("Windows", e.exception.code)

    @unittest.skipUnless(sys.platform.startswith("win"), "Windows tray")
    def test_tray_icon_and_window(self):
        from footprint import tray, watch
        for tier in (1, 2, 3):
            icon = tray.face_icon(tier, "evil")
            self.assertTrue(tray.user32.DestroyIcon(icon))
        self.assertEqual(tray.cut("a🌳b", 2), "a")
        self.write("a", 3)
        t = tray.Tray(watch.Watch(), watch.name())
        self.assertTrue(watch.running())
        with self.assertRaises(SystemExit):
            tray.Tray(watch.Watch(), watch.name())
        self.assertTrue(watch.running())  # the second one did not take the first one's lock
        t.tick()
        self.assertTrue(t.added)  # Windows took the icon
        self.assertTrue(t.greeted)  # and the notification
        with mock.patch.object(t, "greet") as again:
            t.tick()
        again.assert_not_called()
        self.assertTrue(t.state.text.startswith("Today:"))
        self.assertTrue(t.data().tip.startswith("Footprint AI\nToday:"))
        with mock.patch("sys.stdout", io.StringIO()):
            t.choose(tray.EVIL)
            t.choose(tray.MUTE)
        self.assertEqual((t.state.mode, t.state.muted), ("evil", True))
        with mock.patch("sys.stdout", io.StringIO()), mock.patch.object(t.state, "play") as play:
            t.choose(tray.ON_APP + 1)
            self.assertEqual(cli.read_config()["screen"], 1)
            t.choose(tray.ON_APP)
        self.assertEqual((cli.read_config()["screen"], play.call_count), ("app", 2))
        with mock.patch.object(tray.user32, "TrackPopupMenu", return_value=0) as shown:
            t.menu()  # built and closed without a choice
        shown.assert_called_once()
        self.assertTrue(tray.stop(watch.name()))
        t.run()  # sees the close message, removes the icon and returns
        self.assertFalse(watch.running())

    @unittest.skipUnless(sys.platform.startswith("win"), "Windows tray")
    def test_companion_starts_and_stops_as_its_own_process(self):
        from footprint import tray, watch

        def window():
            end = time.time() + 20
            while not tray.user32.FindWindowW(watch.name(), None) and time.time() < end:
                time.sleep(0.2)
            return tray.user32.FindWindowW(watch.name(), None)

        def wait(want):
            end = time.time() + 20
            while watch.running() != want and time.time() < end:
                time.sleep(0.2)
            return watch.running() == want

        with mock.patch("sys.stdout", io.StringIO()) as out:
            cli.main(["watch"])
            self.assertTrue(wait(True))
            first = window()
            cli.main(["watch"])
            self.assertIn("already running", out.getvalue())
            self.assertNotEqual(window(), first)
            end = time.time() + 20  # the window comes just after the lock
            while "closed" not in out.getvalue() and time.time() < end:
                cli.main(["watch", "stop"])
                time.sleep(0.2)
        self.assertIn("closed", out.getvalue())
        self.assertTrue(wait(False))
        home, end = os.environ["FOOTPRINT_HOME"], time.time() + 20
        while time.time() < end:  # its working folder stays busy until the process is really gone
            try:
                os.rename(home, home + "-moved")
                os.rename(home + "-moved", home)
                break
            except OSError:
                time.sleep(0.2)
        log = os.path.join(os.environ["FOOTPRINT_HOME"], "error.log")
        if os.path.exists(log):
            with open(log, encoding="utf-8") as f:
                self.fail(f.read())


class TestAdvice(Env):
    def hook(self, *contexts):
        """Run the hook on a session whose steps read these many tokens; returns the messages."""
        with open(self.transcript, "w") as f:
            for i, c in enumerate(contexts):
                f.write(assistant_line(f"a{i}", out=1, inp=0, cw=0, cr=c))
            side = json.loads(assistant_line("side", out=1, cr=900_000))
            f.write(json.dumps(dict(side, isSidechain=True)) + "\n")  # a subagent's context is not the chat's
        stdin = mock.patch("sys.stdin", io.StringIO(json.dumps({"transcript_path": self.transcript})))
        with stdin, mock.patch("sys.stdout", io.StringIO()) as out:
            cli.main(["hook"])
        return json.loads(out.getvalue())["systemMessage"] if out.getvalue() else ""

    def test_long_chat_gets_one_remark_per_level(self):
        self.hook(50_000)  # first run: the intro
        self.assertEqual(self.hook(50_000, 140_000), "")
        self.assertIn("/clear", self.hook(50_000, 160_000))
        self.assertEqual(self.hook(50_000, 160_000, 170_000), "")
        self.assertIn("/clear", self.hook(50_000, 160_000, 310_000))
        with open(os.path.join(os.environ["FOOTPRINT_HOME"], "last-milestone.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["scene"], "papers")

    def test_no_remark_when_a_fresh_chat_would_be_as_big_or_tips_are_off(self):
        self.hook(100_000)
        self.assertEqual(self.hook(100_000, 200_000), "")
        cli._set_config(tips=False)
        self.assertEqual(self.hook(50_000, 400_000), "")

    def test_no_remark_in_a_project_chat(self):
        self.hook(50_000)
        with open(self.transcript, "w") as f:
            for i, c in enumerate((50_000, 160_000)):
                f.write(json.dumps(dict(json.loads(assistant_line(f"a{i}", out=1, inp=0, cw=0, cr=c)),
                                        projectsSession=True)) + "\n")
        self.assertTrue(advice.in_project(self.transcript))
        stdin = mock.patch("sys.stdin", io.StringIO(json.dumps({"transcript_path": self.transcript})))
        with stdin, mock.patch("sys.stdout", io.StringIO()) as out:
            cli.main(["hook"])
        self.assertEqual(out.getvalue(), "")
        self.assertFalse(os.path.exists(os.path.join(os.environ["FOOTPRINT_HOME"], "last-milestone.json")))  # no scene
        with mock.patch.dict(os.environ, CLAUDE_CODE_PROJECTS_SESSION="1"):
            self.assertEqual(self.hook(50_000, 160_000), "")
        # Only the log's own marker counts, not a chat that talks about it.
        self.assertIn("/clear", self.hook(50_000, 160_000))
        with open(self.transcript, "a") as f:
            f.write(json.dumps({"type": "user", "message": {"content": '"projectsSession": true'}}) + "\n")
        self.assertFalse(advice.in_project(self.transcript))

    def test_every_line_says_what_to_do(self):
        from footprint import messages
        vals = {"now_k": "1", "fresh_k": "1", "times": "1", "step_ml": "1"}
        for mode in ("gentle", "evil"):
            lines = messages.load(f"{mode}/advice")
            self.assertGreater(len(lines), 4)
            for _, line in lines:
                self.assertIn("/clear", line.format(**vals))

    def test_milestones_thin_out(self):
        def counts(pace):
            cfg = dict(cli.DEFAULT_CONFIG, pace=pace)
            return [cli.milestone_count(kwh * 1000, cfg) for kwh in (0, 0.19, 0.2, 0.5, 1, 1.9, 2, 4, 8, 21)]
        self.assertEqual(counts("normal"), [0, 0, 1, 2, 3, 3, 4, 5, 7, 10])
        self.assertEqual(counts("often"), [0, 2, 2, 4, 5, 6, 7, 9, 12, 19])
        self.assertEqual(counts("rare"), [0, 0, 0, 0, 1, 1, 2, 3, 4, 5])
        self.assertEqual([cli.day_tier(wh) for wh in (999, 1000, 3999, 4000)], [1, 2, 2, 3])


class TestAnswer(Env):
    def answer(self, **data):
        with mock.patch("sys.stdin", io.StringIO(json.dumps(data))), mock.patch("sys.stdout", io.StringIO()) as out:
            cli.main(["answer"])
        return out.getvalue()

    def test_command_is_answered_without_the_model(self):
        out = json.loads(self.answer(command_name="footprint:footprint", command_args="week"))
        self.assertEqual(out["decision"], "block")
        self.assertIn("last 7 days", out["reason"])
        out = json.loads(self.answer(command_name="footprint:footprint", command_args="mode loud"))
        self.assertIn("gentle", out["reason"])  # a usage error is an answer too

    def test_each_category_has_its_command(self):
        def ask(name, args=""):
            return json.loads(self.answer(command_name="footprint:" + name, command_args=args))["reason"]
        self.assertIn("Evil mode on", ask("auditor", "evil"))
        self.assertIn("The auditor is evil", ask("auditor"))  # typed alone it shows the options and changes nothing
        self.assertIn("There is no option 'loud'", ask("auditor", "loud"))
        self.assertIn("Live roasts: off", ask("auditor", "roast"))  # which would cost tokens
        self.assertIn("must be on or off", ask("auditor", "roast maybe"))
        self.assertIn("There is no scene or style 'foo'", ask("scenes", "preview foo"))
        self.assertIn("nope.csv", ask("team", "nope.csv"))
        self.assertIn("There is no option", ask("auditor", "it's"))
        self.assertIn("Gentle mode", ask("auditor", "Gentle"))
        ask("auditor", "mute --week")
        self.assertIn("muted until", ask("auditor"))
        self.assertIn("Scenes on", ask("scenes", "float"))
        self.assertIn("Milestone scenes: float", ask("scenes"))
        with mock.patch("footprint.popup.launch", return_value=True) as launch:
            self.assertIn("Playing 'bear' (scene)", ask("scenes", "preview bear scene"))
        self.assertEqual(launch.call_args[0][3:], ("bear", "scene", None))
        with mock.patch("footprint.watch.main") as watch:
            ask("display", "watch stop")
        watch.assert_called_once_with(["stop"])
        self.assertIn("statusline", ask("display"))
        self.assertIn("spend.csv", ask("team"))
        with mock.patch("webbrowser.open") as browser:
            self.assertIn("report.html", ask("report"))
        browser.assert_called_once()

    def test_other_commands_and_errors_pass_through(self):
        self.assertEqual(self.answer(command_name="other:thing", command_args=""), "")
        self.assertEqual(self.answer(command_name="other:team", command_args=""), "")
        self.assertEqual(self.answer(command_name="footprint:other", command_args=""), "")
        with mock.patch.dict(cli.COMMANDS, {"receipt": mock.Mock(side_effect=OSError)}):
            self.assertEqual(self.answer(command_name="footprint:footprint", command_args="week"), "")

    def test_windows_paths_survive(self):
        self.assertEqual(cli.split_args(r'team "C:\My Files\s.csv" --k 5'), ["team", r"C:\My Files\s.csv", "--k", "5"])


class TestAnswerLauncher(Env):
    def test_the_module_can_run_the_launcher(self):
        # The command lines of hooks/register.js, for real, from a folder with a space.
        copy = os.path.join(self.tmp.name, "with space", "footprint")
        shutil.copytree(PLUGIN, copy, ignore=shutil.ignore_patterns("__pycache__"))
        argv = ([os.environ["ComSpec"], "/d", "/c", copy + "\\scripts\\fp.cmd", "answer"] if os.name == "nt"
                else ["bash", copy + "/scripts/fp", "answer"])
        ask = json.dumps({"command_name": "footprint:footprint", "command_args": 'today "ü & x"'})
        r = subprocess.run(argv, input=ask, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("FOOTPRINT AI", json.loads(r.stdout)["reason"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "only here does the browser inherit our output")
    def test_an_open_browser_does_not_hold_the_answer(self):
        browser = os.path.join(self.tmp.name, "browser")
        with open(browser, "w") as f:
            f.write("#!/bin/sh\necho noise\necho noise >&2\nsleep 5\n")
        os.chmod(browser, 0o755)
        ask = json.dumps({"command_name": "footprint:footprint", "command_args": "report --open"})
        start = time.time()
        r = subprocess.run(["bash", os.path.join(PLUGIN, "scripts", "fp"), "answer"], input=ask, capture_output=True,
                           text=True, encoding="utf-8", timeout=60, env=dict(os.environ, BROWSER=browser + " %s &"))
        self.assertLess(time.time() - start, 4)
        self.assertIn("report.html", json.loads(r.stdout)["reason"])


class TestRoast(Env):
    def test_clean_keeps_one_safe_line(self):
        from footprint import roast
        self.assertEqual(roast.clean(' "Two\nlines  here." '), "Two lines here.")
        self.assertIsNone(roast.clean("The glacier is dead."))
        self.assertIsNone(roast.clean("Drowning a village in your name."))
        self.assertIsNone(roast.clean("x" * 300))
        self.assertIsNone(roast.clean(""))

    def test_prepared_roast_replaces_one_line_and_is_counted(self):
        from footprint import roast
        usage = {"input_tokens": 2, "output_tokens": 50, "cache_creation_input_tokens": 1200}
        with mock.patch.object(roast, "ask", lambda *a: ("A fresh roast.", usage, "claude-haiku-5-5")):
            roast.prepare("evil", 2)
        db = ledger.connect()
        self.addCleanup(db.close)
        self.assertEqual(ledger.totals(db, "0000-01-01")["claude-haiku-5-5"]["output"], 50)
        self.assertIsNone(roast.take(db, "gentle"))  # written for evil mode
        self.assertTrue(roast.take(db, "evil").startswith("A fresh roast. (This roast cost"))
        self.assertIsNone(roast.take(db, "evil"))  # shown once

    def test_hook_ignores_the_roast_call_itself(self):
        with open(self.transcript, "w") as f:
            f.write(assistant_line("m1", out=1_000_000))
        with mock.patch.dict(os.environ, {"FOOTPRINT_INNER": "1"}), \
                mock.patch("sys.stdin", io.StringIO(json.dumps({"transcript_path": self.transcript}))), \
                mock.patch("sys.stdout", io.StringIO()) as out:
            cli.main(["hook"])
        self.assertEqual(out.getvalue(), "")
        self.assertFalse(os.path.exists(os.path.join(os.environ["FOOTPRINT_HOME"], "ledger.sqlite")))


class TestTeam(Env):
    def write_csv(self, users):
        path = os.path.join(self.tmp.name, "spend.csv")
        with open(path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["user_email", "account_uuid", "product", "model", "model_family", "total_requests",
                        "total_prompt_tokens", "total_completion_tokens", "total_net_spend_usd"])
            for i in range(users):
                w.writerow([f"person{i}@example.com", f"uuid-{i}", "Claude Code", "claude-opus-4-5", "opus",
                            100, 5_000_000, 200_000, 12.5])
                w.writerow([f"person{i}@example.com", f"uuid-{i}", "Chat", "claude-sonnet-4-5", "sonnet",
                            20, 50_000, 20_000, 0.3])
        return path

    def test_team_page_has_no_identifiers(self):
        path = self.write_csv(6)
        out = os.path.join(self.tmp.name, "out")
        sys.argv = ["fp"]
        from footprint import team
        team.main([path, "--out", out, "--period", "2026-11"])
        for name in os.listdir(out):
            with open(os.path.join(out, name), encoding="utf-8") as f:
                text = f.read()
            self.assertNotRegex(text, r"person\d|uuid-\d|example\.com", name)
        with open(os.path.join(out, "team.html"), encoding="utf-8") as f:
            self.assertIn("By product", f.read())

    def api_rows(self, people, day="2026-12-10"):
        """Synthetic /v1/organizations/analytics/usage rows (real field shapes, fake numbers)."""
        rows = []
        for i in range(people):
            for product, model in (("claude_code", "claude-opus-5-5"), ("chat", "claude-sonnet-5-5")):
                rows.append({"starting_at": f"{day}T00:00:00Z", "ending_at": f"{day}T23:59:59Z",
                             "group": {"actor": {"type": "user_actor", "user_id": f"user_{i:04d}",
                                                 "email_address": f"person{i}@example.com", "name": f"Person {i}"},
                                       "product": product, "model": model},
                             "usage": {"uncached_input_tokens": 1000, "output_tokens": 500,
                                       "cache_read_input_tokens": 20000,
                                       "cache_creation": {"ephemeral_5m_input_tokens": 300, "ephemeral_1h_input_tokens": 200},
                                       "requests": 3, "total_tokens": 22000}})
        return rows

    def fake_api(self, pages):
        seen = []

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def opener(req, timeout=None):
            seen.append(req)
            i = len(seen) - 1
            body = {"data": pages[i], "has_more": i < len(pages) - 1, "next_page": f"cursor{i}" if i < len(pages) - 1 else None}
            return Resp(json.dumps(body).encode())
        return opener, seen

    def test_api_page_is_live_exact_and_anonymous(self):
        from footprint import team
        rows = self.api_rows(6) + self.api_rows(2, day="2026-12-11")  # a quiet day: 2 people
        lone = json.loads(json.dumps(rows[0]))  # one person tries Haiku on a busy day
        lone["group"]["model"] = "claude-haiku-5-5"
        rows.append(lone)
        opener, seen = self.fake_api([rows[:7], rows[7:]])
        out = os.path.join(self.tmp.name, "out")
        with mock.patch.dict(os.environ, {"FOOTPRINT_ANALYTICS_KEY": "test-key"}), \
                mock.patch("urllib.request.urlopen", opener), mock.patch("sys.stdout", io.StringIO()):
            team.main(["--api", "--days", "14", "--out", out])
        self.assertEqual(len(seen), 2)  # followed the cursor
        self.assertEqual(seen[0].get_header("X-api-key"), "test-key")
        self.assertIn("group_by%5B%5D=actor", seen[0].full_url)
        self.assertIn("page=cursor0", seen[1].full_url)
        for name in os.listdir(out):
            with open(os.path.join(out, name), encoding="utf-8") as f:
                text = f.read()
            self.assertNotRegex(text, r"person\d|user_\d|example\.com|test-key", name)
        with open(os.path.join(out, "team.html"), encoding="utf-8") as f:
            page = f.read()
        self.assertIn("Water per day", page)
        self.assertIn("2026-12-10", page)
        self.assertNotIn("2026-12-11", page)  # a day of 2 people is left out of everything
        self.assertNotIn("Haiku", page)
        self.assertIn("By product", page)
        groups, users, everyone, days = team.read_api(rows, 5)
        self.assertNotIn(("claude code", "haiku"), groups)  # a group of one, dropped before summing
        from footprint import core as c
        f = c.load_factors()
        total = sum(c.impact(team.energy(p, fam, g, f), f)["water_l"]["central"] for (p, fam), g in groups.items())
        self.assertAlmostEqual(sum(p[2] for p in team.daily_points(days, f)), total)  # bars add up to the total
        self.assertEqual(len(everyone), 6)
        self.assertEqual(groups[("claude code", "opus")]["exact"],
                         {"input": 6000, "output": 3000, "cache_write": 3000, "cache_read": 120000})

    def test_api_needs_a_key(self):
        from footprint import team
        with mock.patch.dict(os.environ, {"FOOTPRINT_ANALYTICS_KEY": ""}), self.assertRaises(SystemExit) as e:
            team.main(["--api"])
        self.assertIn("FOOTPRINT_ANALYTICS_KEY", str(e.exception))

    def test_privacy_floor(self):
        path = self.write_csv(3)
        from footprint import team
        with self.assertRaises(SystemExit):
            team.main([path, "--out", os.path.join(self.tmp.name, "out")])
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "out", "team.html")))



class TestBanner(unittest.TestCase):
    def test_banner_matches_generator(self):
        """docs/banner.svg must be what tools/banner.py builds, so edits go through the script."""
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "banner.svg")
            subprocess.run([sys.executable, os.path.join(ROOT, "tools", "banner.py"), out],
                           check=True, capture_output=True)
            with open(out, encoding="utf-8") as f:
                built = f.read()
        with open(os.path.join(ROOT, "docs", "banner.svg"), encoding="utf-8") as f:
            self.assertEqual(f.read(), built, "run: python tools/banner.py")
        self.assertNotIn("<script", built)

    def test_extension_scenes_match_popup(self):
        """Both media folders must be what tools/scenes.py renders from popup.py, so the art has one source."""
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "scenes.py"), "--check"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class TestApp(unittest.TestCase):
    def test_mod(self):
        """hooks/register.js against a fake host: the line above the prompt, one play per milestone."""
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        r = subprocess.run([node, os.path.join(ROOT, "tests", "app_mod.mjs")], capture_output=True, text=True,
                           encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class TestExtension(unittest.TestCase):
    def test_smoke(self):
        """extension.js against a fake vscode module: status bar, panel, CSP, one play per milestone."""
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        r = subprocess.run([node, os.path.join(ROOT, "vscode", "test", "smoke.js")], capture_output=True, text=True,
                           timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_license_copies_match(self):
        """vsce packs vscode/LICENSE and the plugin ships its own; both must stay the repo's licence."""
        with open(os.path.join(ROOT, "LICENSE"), encoding="utf-8") as f:
            want = f.read()
        for folder in (os.path.join(ROOT, "vscode"), PLUGIN):
            with open(os.path.join(folder, "LICENSE"), encoding="utf-8") as f:
                self.assertEqual(f.read(), want, folder)


if __name__ == "__main__":
    unittest.main()
