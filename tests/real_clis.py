"""Installs Thirsty Tokens in the real Codex CLI and Gemini CLI and talks to them, with a fake model server
on localhost: no account, no network, no real tokens. Not part of the unit tests, because it needs both
tools: `npm install -g @openai/codex @google/gemini-cli`, then `python3 tests/real_clis.py`.
"""
import http.server
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
asked = []  # one entry per model call the tools make


class FakeModels(http.server.BaseHTTPRequestHandler):
    """Just enough of the OpenAI Responses API and the Gemini API: every answer is "done", with fixed usage."""

    def log_message(self, *_):
        pass

    def reply(self, text, kind):
        body = text.encode()
        self.send_response(200)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.reply('{"models": [], "data": []}', "application/json")

    def do_POST(self):
        self.rfile.read(int(self.headers.get("content-length") or 0))
        if self.path.endswith("/responses"):
            asked.append("codex")
            item = {"type": "message", "role": "assistant", "id": "m", "status": "completed",
                    "content": [{"type": "output_text", "text": "done", "annotations": []}]}
            usage = {"input_tokens": 500000, "input_tokens_details": {"cached_tokens": 100000, "cache_write_tokens": 50000},
                     "output_tokens": 300000, "output_tokens_details": {"reasoning_tokens": 1000}, "total_tokens": 800000}
            events = [{"type": "response.created", "response": {"id": "r"}},
                      {"type": "response.output_item.done", "output_index": 0, "item": item},
                      {"type": "response.completed", "response": {"id": "r", "usage": usage}}]
            self.reply("".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events), "text/event-stream")
        elif "enerateContent" in self.path:
            asked.append("gemini")
            answer = json.dumps({
                "candidates": [{"content": {"role": "model", "parts": [{"text": "done"}]}, "finishReason": "STOP", "index": 0}],
                "usageMetadata": {"promptTokenCount": 500000, "cachedContentTokenCount": 100000,
                                  "candidatesTokenCount": 300000, "thoughtsTokenCount": 1000, "totalTokenCount": 801000}})
            if "stream" in self.path:
                self.reply(f"data: {answer}\n\n", "text/event-stream")
            else:
                self.reply(answer, "application/json")
        else:
            self.reply("{}", "application/json")


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeModels)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    # In the home folder, because Codex refuses to work from the system's temporary one; with a space, like many Windows homes.
    base = tempfile.mkdtemp(prefix="thirsty tokens test ", dir=os.path.expanduser("~"))
    try:
        check(url, base)
    finally:
        server.shutdown()
        shutil.rmtree(base, ignore_errors=True)


def check(url, base):
    project, codex_home, fp = (os.path.join(base, d) for d in ("project", "codex", "ledger"))
    gemini_dir = os.path.join(base, "gemini", ".gemini")
    for d in (project, codex_home, gemini_dir):
        os.makedirs(d)
    # On GitHub's runners Gemini CLI hides most variables from hooks, FOOTPRINT_HOME included. People's machines don't.
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_SHA", "SURFACE")}
    env = {**env, "CODEX_HOME": codex_home, "GEMINI_CLI_HOME": os.path.dirname(gemini_dir), "FOOTPRINT_HOME": fp, "FOOTPRINT_SCENES": "off",
           "CLAUDE_CONFIG_DIR": os.path.join(base, "claude"), "FAKE_KEY": "x", "GEMINI_API_KEY": "x",
           "GOOGLE_GEMINI_BASE_URL": url, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}

    def run(tool, *args, stdin=""):
        r = subprocess.run([shutil.which(tool) or tool, *args], cwd=project, env=env, input=stdin,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        print(f"$ {tool} {' '.join(args)}\n{r.stdout}{r.stderr}", flush=True)
        return r.stdout + r.stderr

    def ledger(prefix):
        db = sqlite3.connect(os.path.join(fp, "ledger.sqlite"))
        try:
            return db.execute("SELECT input, output, cache_write, cache_read FROM msgs WHERE id LIKE ?", (prefix + ":%",)).fetchall()
        finally:
            db.close()

    def expect(what, ok):
        print(("ok: " if ok else "FAILED: ") + what, flush=True)
        if not ok:
            log = os.path.join(fp, "error.log")
            if os.path.exists(log):
                with open(log, encoding="utf-8") as f:
                    print(f.read())
            sys.exit(1)

    with open(os.path.join(codex_home, "config.toml"), "w", encoding="utf-8") as f:
        f.write('model = "gpt-6.2-sol"\nmodel_provider = "fake"\n[model_providers.fake]\nname = "fake"\n'
                f'base_url = "{url}/v1"\nwire_api = "responses"\nenv_key = "FAKE_KEY"\n')
    run("codex", "plugin", "marketplace", "add", REPO)
    run("codex", "plugin", "add", "thirsty-tokens@thirsty-tokens")
    talk = ("exec", "--skip-git-repo-check", "--dangerously-bypass-hook-trust")
    run("codex", *talk, "hello")
    expect("Codex: the hook ran and counted the reply", os.path.exists(fp) and ledger("codex") == [(350000, 300000, 50000, 100000)])
    calls = len(asked)
    out = run("codex", *talk, "thirsty week")  # `exec` hides the receipt itself; the interactive tool shows it
    expect("Codex: a typed command costs no model call", len(asked) == calls and "UserPromptSubmit Blocked" in out)

    with open(os.path.join(gemini_dir, "settings.json"), "w", encoding="utf-8") as f:
        json.dump({"security": {"auth": {"selectedType": "gemini-api-key"}}}, f)
    run("gemini", "extensions", "install", "--consent", REPO, stdin="y\n" * 5)
    talk = ("--skip-trust", "-m", "gemini-3.1-pro-preview", "-p")
    run("gemini", *talk, "hello")
    expect("Gemini: the hook ran and counted the reply", ledger("gemini") == [(400000, 301000, 0, 100000)])
    calls = len(asked)
    out = run("gemini", *talk, "/thirsty week")
    expect("Gemini: a typed command costs no model call", len(asked) == calls)
    expect("Gemini: the receipt is shown", "last 7 days" in out)
    out = run("gemini", *talk, "/thirsty:auditor evil")
    expect("Gemini: a category command is answered, with no model call", len(asked) == calls and "Evil mode on" in out)


if __name__ == "__main__":
    main()
