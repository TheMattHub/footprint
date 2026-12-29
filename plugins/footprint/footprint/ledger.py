"""Local ledger: reads coding agents' own usage logs incrementally into SQLite.

Design notes:
- Only usage counters are stored (message id, day, model, four token counts). No prompts, no paths:
  a log file is remembered by a hash of its path, because the path holds the project's name.
- Claude Code can log a placeholder instead of an answer's output tokens. The length of each part of an
  answer is therefore kept too, under a hash of that part, and the totals estimate the output from it.
- Logs are append-only JSONL; we keep a byte offset per file and read only new bytes.
- Streamed responses repeat one message id on several lines; the upsert keeps the max of
  each counter, so re-reading or duplicates never double count.
- A source is a root folder plus a line parser. Every parser maps its tool's log line onto the same
  record, so the rest of Footprint AI never knows which tool the tokens came from. Parsers never raise.
"""
import hashlib
import json
import os
import re
import sqlite3
import time
from datetime import datetime, date, timedelta


def home():
    return os.environ.get("FOOTPRINT_HOME") or os.path.join(os.path.expanduser("~"), ".footprint")


def connect():
    os.makedirs(home(), exist_ok=True)
    db = sqlite3.connect(os.path.join(home(), "ledger.sqlite"), timeout=10)
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS msgs (id TEXT PRIMARY KEY, day TEXT, model TEXT,
            input INT, output INT, cache_write INT, cache_read INT);
        CREATE INDEX IF NOT EXISTS msgs_day ON msgs(day);
        CREATE TABLE IF NOT EXISTS billing (id TEXT PRIMARY KEY, cache_write_1h INT, fast INT);
        CREATE TABLE IF NOT EXISTS billing_files (path TEXT PRIMARY KEY, offset INT);
        CREATE TABLE IF NOT EXISTS visible (id TEXT, part INT, chars INT, PRIMARY KEY (id, part)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS visible_files (path TEXT PRIMARY KEY, offset INT);
        CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, offset INT, mtime REAL);
        CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
        """
    )
    # Not only once: a session still running 0.4.0 writes plain paths again after the clean-up.
    if (db.execute("PRAGMA user_version").fetchone()[0] < 1
            or db.execute("SELECT 1 FROM files WHERE instr(path, '/') OR instr(path, '\\') LIMIT 1").fetchone()):
        _hash_old_paths(db)
    return db


def path_key(path):
    return hashlib.sha256(path.encode("utf-8", "surrogatepass")).hexdigest()


def _hash_old_paths(db):
    """Ledgers written before 0.4.1 hold plain log paths. Replace them, keeping the read offsets."""
    is_key = re.compile(r"[0-9a-f]{64}").fullmatch
    db.execute("PRAGMA busy_timeout = 1000")  # a busy ledger can wait for the next run; the hook cannot
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")  # another hook may be migrating the same ledger
            db.execute("PRAGMA user_version = 0")  # so that a failed VACUUM is tried again
            for (p,) in db.execute("SELECT path FROM files").fetchall():
                if not is_key(p):
                    db.execute("UPDATE OR REPLACE files SET path=? WHERE path=?", (path_key(p), p))
            for (k,) in db.execute("SELECT k FROM kv WHERE k LIKE 'state:%'").fetchall():
                if not is_key(k[6:]):
                    db.execute("UPDATE OR REPLACE kv SET k=? WHERE k=?", ("state:" + path_key(k[6:]), k))
        db.execute("VACUUM")  # SQLite keeps replaced text in the file until it is rebuilt
        db.execute("PRAGMA user_version = 1")
    except sqlite3.OperationalError:
        pass  # the ledger is busy: the next run finishes the job
    finally:
        db.execute("PRAGMA busy_timeout = 10000")


def kv_get(db, k, default=None):
    row = db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return json.loads(row[0]) if row else default


def kv_set(db, k, v):
    db.execute("INSERT OR REPLACE INTO kv VALUES (?, ?)", (k, json.dumps(v)))


def _local_day(ts):
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().date().isoformat()
    except (AttributeError, ValueError):
        return date.today().isoformat()


def roots():
    """Where each tool keeps its logs, relocatable by the tool's own environment variable."""
    user = os.path.expanduser("~")
    return {
        "claude": os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(user, ".claude"), "projects"),
        "codex": os.path.join(os.environ.get("CODEX_HOME") or os.path.join(user, ".codex"), "sessions"),
        "gemini": os.path.join(os.environ.get("GEMINI_CLI_HOME") or user, ".gemini", "tmp"),
    }


def _claude(obj, _state):
    msg = obj.get("message") if isinstance(obj, dict) else None
    if obj.get("type") != "assistant" or not isinstance(msg, dict):
        return None
    u = msg.get("usage")
    if not isinstance(u, dict):
        return None
    mid = msg.get("id") or obj.get("uuid")
    if not mid:
        return None
    rid = obj.get("requestId") or ""
    return (
        f"{mid}:{rid}",
        _local_day(obj.get("timestamp")),
        msg.get("model") or "unknown",
        int(u.get("input_tokens") or 0),
        int(u.get("output_tokens") or 0),
        int(u.get("cache_creation_input_tokens") or 0),
        int(u.get("cache_read_input_tokens") or 0),
    )


def _codex(obj, state):
    """Codex CLI rollout line. Tokens are on event_msg/token_count; the model is on an earlier
    turn_context line, so it is carried in `state` (persisted per file between reads).
    OpenAI counts cached input and cache writes inside input_tokens, and reasoning inside output_tokens.
    Ids are the latest session_meta id plus the running total. A forked session's file starts with
    its own session_meta, then the parent's, then replays the parent's steps (same totals, new
    timestamps): keying on the parent's id counts those steps once."""
    t, p = obj.get("type"), obj.get("payload")
    if not isinstance(p, dict):
        return None
    if t == "session_meta":
        state["session"] = p.get("id") or state.get("session")
    elif t == "turn_context":
        state["model"] = p.get("model") or state.get("model")
    elif t == "event_msg" and p.get("type") == "token_count" and isinstance(p.get("info"), dict):
        total = (p["info"].get("total_token_usage") or {}).get("total_tokens")
        last = p["info"].get("last_token_usage") or {}
        if total is None or total == state.get("total"):
            return None  # Codex re-emits the same running total; count each step once
        state["total"] = total
        if not last.get("total_tokens"):
            return None
        inp, cached = int(last.get("input_tokens") or 0), int(last.get("cached_input_tokens") or 0)
        written = int(last.get("cache_write_input_tokens") or 0)  # since GPT-5.6; absent in older logs
        return (f"codex:{state.get('session') or state['file']}:{total}", _local_day(obj.get("timestamp")),
                state.get("model") or "unknown", max(0, inp - cached - written), int(last.get("output_tokens") or 0),
                written, cached)
    return None


def _gemini(obj, _state):
    """Gemini CLI chat line. A message line is re-appended when its tokens arrive, so ids repeat;
    the upsert keeps the max. Gemini counts cached tokens inside input and thoughts apart from
    output (they are billed as output); tool-use prompt tokens are extra input."""
    t = obj.get("tokens")
    if not isinstance(t, dict) or not obj.get("id"):
        return None
    inp, cached = int(t.get("input") or 0), int(t.get("cached") or 0)
    return (f"gemini:{obj['id']}", _local_day(obj.get("timestamp")), obj.get("model") or "unknown",
            max(0, inp - cached) + int(t.get("tool") or 0),
            int(t.get("output") or 0) + int(t.get("thoughts") or 0), 0, cached)


def _billing(obj):
    """What changes a Claude message's price but not its token counts: how much of the cache write is
    kept for an hour (dearer than five minutes), and fast mode. None for the usual case."""
    u = obj["message"]["usage"]
    split = u.get("cache_creation")
    hour = int(split.get("ephemeral_1h_input_tokens") or 0) if isinstance(split, dict) else 0
    fast = int(u.get("speed") == "fast")
    return (hour, fast) if hour or fast else None


def _visible(rid, msg):
    """[(record id, part, characters)] for what a Claude message shows: text, thinking and tool calls. An answer
    is spread over several log lines, and a line can be read again from a resumed chat's copy; `part`, a
    one-way hash, tells a new part from a repeated one. The id in it keeps equal texts in two answers apart."""
    content, out = msg.get("content"), []
    for b in content if isinstance(content, list) else [{"type": "text", "text": content}]:
        kind = b.get("type") if isinstance(b, dict) else None
        if kind in ("text", "thinking"):
            body = b.get(kind)
        elif kind in ("tool_use", "server_tool_use"):
            body = json.dumps(b.get("input") or {}, ensure_ascii=False)
        else:
            continue
        if body and isinstance(body, str):
            key = "\0".join((rid, kind, b.get("id") or body)).encode("utf-8", "surrogatepass")
            out.append((rid, int.from_bytes(hashlib.sha256(key).digest()[:8], "big", signed=True), len(body)))
    return out


def parse(obj, state):
    """Any tool's log line -> record or None. The line's own shape says which tool wrote it, so
    files need no classifying (Gemini subagent logs, for one, have no telltale name)."""
    if isinstance(obj.get("payload"), dict):
        return _codex(obj, state)
    if obj.get("type") == "gemini":
        return _gemini(obj, state)
    return _claude(obj, state)


UPSERT = """
INSERT INTO msgs VALUES (?,?,?,?,?,?,?)
ON CONFLICT(id) DO UPDATE SET
  input=MAX(input, excluded.input), output=MAX(output, excluded.output),
  cache_write=MAX(cache_write, excluded.cache_write), cache_read=MAX(cache_read, excluded.cache_read)
"""


# A table of its own, not columns of msgs: a session still running an older version keeps writing its
# seven columns there.
UPSERT_BILLING = """
INSERT INTO billing VALUES (?,?,?)
ON CONFLICT(id) DO UPDATE SET cache_write_1h=MAX(cache_write_1h, excluded.cache_write_1h), fast=MAX(fast, excluded.fast)
"""


UPSERT_VISIBLE = """
INSERT INTO visible VALUES (?,?,?) ON CONFLICT(id, part) DO UPDATE SET chars=MAX(chars, excluded.chars)
"""


def _new_lines(path, offset):
    """(complete lines after offset, the offset after them). A half-written last line waits for next time."""
    with open(path, "rb") as f:
        f.seek(offset)
        chunk = f.read()
    end = chunk.rfind(b"\n") + 1
    return chunk[:end].splitlines(), offset + end


def ingest_file(db, path):
    try:
        st = os.stat(path)
    except OSError:
        return 0
    pk = path_key(path)
    row = db.execute("SELECT offset, mtime FROM files WHERE path=?", (pk,)).fetchone()
    offset, mtime = row if row else (0, 0)
    if row and st.st_mtime == mtime and st.st_size == offset:
        return 0
    if st.st_size < offset:  # truncated or replaced: start over, the upsert dedupes
        offset = 0
    # Codex names the model once, before its token lines; keep that between incremental reads.
    key = "state:" + pk
    state = (kv_get(db, key, {}) if offset else {}) or {}
    state.setdefault("file", os.path.splitext(os.path.basename(path))[0])
    n = 0
    lines, offset = _new_lines(path, offset)
    for raw in lines:
        try:
            obj = json.loads(raw.decode("utf-8", "replace"))
            rec = parse(obj, state) if isinstance(obj, dict) else None
        except (ValueError, TypeError, AttributeError, KeyError):
            rec = None
        if rec:
            db.execute(UPSERT, rec)
            n += 1
    if len(state) > 1:  # only Codex files carry state beyond their name
        kv_set(db, key, state)
    db.execute("INSERT OR REPLACE INTO files VALUES (?,?,?)", (pk, offset, st.st_mtime))
    return n


def _ingest_extra(db, path, offsets, store):
    """Like ingest_file, but for what a table beside msgs needs from Claude Code logs, with read offsets of its own.
    So it catches up on logs that an older version, or a session still running one, has already counted,
    and it never touches msgs. store(obj, record) writes one line and says whether it did."""
    size, pk = os.path.getsize(path), path_key(path)
    row = db.execute(f"SELECT offset FROM {offsets} WHERE path=?", (pk,)).fetchone()
    offset = row[0] if row and row[0] <= size else 0
    if row and offset == size:
        return 0
    lines, offset = _new_lines(path, offset)
    n = 0
    with db:  # file by file: the first run reads a month of logs, and a hook may be waiting to write
        for raw in lines:
            try:
                obj = json.loads(raw.decode("utf-8", "replace"))
                rec = _claude(obj, None)
                n += bool(rec and store(obj, rec))
            except (ValueError, TypeError, AttributeError, KeyError):
                pass  # the tokens still count, as logged and at the usual price
        db.execute(f"INSERT OR REPLACE INTO {offsets} VALUES (?,?)", (pk, offset))
    return n


def ingest_billing(db, path):
    """What the prices need."""
    def store(obj, rec):
        extra = _billing(obj)
        if extra:
            db.execute(UPSERT_BILLING, (rec[0],) + extra)
        return extra
    return _ingest_extra(db, path, "billing_files", store)


def ingest_visible(db, path):
    """What it takes to notice a placeholder output count and to estimate the real one."""
    def store(obj, rec):
        parts = _visible(rec[0], obj["message"])
        db.executemany(UPSERT_VISIBLE, parts)
        return parts
    return _ingest_extra(db, path, "visible_files", store)


def scan(db, root, max_age_days=None, ingest=ingest_file):
    """Ingest every .jsonl under root (recursively), optionally only recently modified ones."""
    cutoff = time.time() - max_age_days * 86400 if max_age_days else 0
    n = 0
    for d, _, files in os.walk(root):
        for name in files:
            if name.endswith(".jsonl"):
                p = os.path.join(d, name)
                try:
                    if os.path.getmtime(p) >= cutoff:
                        n += ingest(db, p)
                except OSError:
                    pass
    return n


# msgs with the output corrected. A count below half of what the visible text needs is a placeholder; the
# estimate from the text replaces it. 3.5 characters per token is a rough average; half of it leaves room for
# text that packs more into a token. Thinking that the log does not show is missing, so the real output can
# be higher. Under 20 tokens it is not worth guessing. No prompt tokens at all means an error message or an
# answer restored from history, not a request. Worked out on reading, so the order in which lines arrive
# does not matter and msgs keeps what was logged.
CHARS_PER_TOKEN = 3.5
COUNTED = f"""
(SELECT id, day, model, input, cache_write, cache_read,
        CASE WHEN placeholder THEN CAST(ROUND(needed) AS INT) ELSE logged END AS output,
        CASE WHEN placeholder THEN CAST(ROUND(needed) AS INT) ELSE 0 END AS estimated
 FROM (SELECT *, needed > 20 AND logged < needed / 2 AND input + cache_write + cache_read > 0 AS placeholder
       FROM (SELECT id, day, model, input, output AS logged, cache_write, cache_read,
                    COALESCE((SELECT SUM(chars) FROM visible WHERE visible.id = msgs.id), 0) / {CHARS_PER_TOKEN} AS needed
             FROM msgs)))
"""


def totals(db, since_day, until_day=None):
    """Token totals per model for days in [since_day, until_day]. output_estimated, there only when it is not 0,
    is the part of output that was estimated from the text."""
    until_day = until_day or "9999-12-31"
    rows = db.execute(
        "SELECT model, SUM(input), SUM(output), SUM(cache_write), SUM(cache_read), SUM(estimated) "
        f"FROM {COUNTED} WHERE day >= ? AND day <= ? GROUP BY model",
        (since_day, until_day),
    ).fetchall()
    return {m: {"input": a or 0, "output": b or 0, "cache_write": c or 0, "cache_read": d or 0,
                **({"output_estimated": e} if e else {})}
            for m, a, b, c, d, e in rows}


def billed(db, since_day, thresholds):
    """Rows (model, day, over, fast, tokens) for pricing. Some prices depend on the size of each request's
    prompt; over is the highest of the thresholds it went past, or 0."""
    size = "(input + cache_write + cache_read)"
    over = "CASE " + "".join(f"WHEN {size} > {int(t)} THEN {int(t)} " for t in sorted(thresholds, reverse=True)) + "ELSE 0 END"
    rows = db.execute(
        f"SELECT model, day, {over if thresholds else 0} AS over_size, COALESCE(fast, 0) AS is_fast, SUM(input), SUM(output), "
        "SUM(cache_write), SUM(cache_read), SUM(COALESCE(cache_write_1h, 0)) "
        f"FROM {COUNTED} LEFT JOIN billing USING (id) WHERE day >= ? GROUP BY model, day, over_size, is_fast",
        (since_day,),
    ).fetchall()
    return [(m, day, o, bool(f), {"input": a, "output": b, "cache_write": c, "cache_read": d, "cache_write_1h": h})
            for m, day, o, f, a, b, c, d, h in rows]


def daily(db, days):
    start = (date.today() - timedelta(days=days - 1)).isoformat()
    rows = db.execute(
        f"SELECT day, model, SUM(input), SUM(output), SUM(cache_write), SUM(cache_read) FROM {COUNTED} "
        "WHERE day >= ? GROUP BY day, model ORDER BY day",
        (start,),
    ).fetchall()
    out = {}
    for day, m, a, b, c, d in rows:
        out.setdefault(day, {})[m] = {"input": a, "output": b, "cache_write": c, "cache_read": d}
    return out
