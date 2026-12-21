"""Local ledger: reads Claude Code transcripts incrementally into SQLite.

Design notes:
- Only usage counters are stored (message id, day, model, four token counts). No prompts, no paths.
- Transcripts are append-only JSONL; we keep a byte offset per file and read only new bytes.
- Streamed responses repeat one message id on several lines; the upsert keeps the max of
  each counter, so re-reading or duplicates never double count.
"""
import json
import os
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
        CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, offset INT, mtime REAL);
        CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
        """
    )
    return db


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


def parse_line(line):
    """One transcript line -> (id, day, model, in, out, cw, cr) or None."""
    try:
        obj = json.loads(line)
    except ValueError:
        return None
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


UPSERT = """
INSERT INTO msgs VALUES (?,?,?,?,?,?,?)
ON CONFLICT(id) DO UPDATE SET
  input=MAX(input, excluded.input), output=MAX(output, excluded.output),
  cache_write=MAX(cache_write, excluded.cache_write), cache_read=MAX(cache_read, excluded.cache_read)
"""


def ingest_file(db, path):
    try:
        st = os.stat(path)
    except OSError:
        return 0
    row = db.execute("SELECT offset, mtime FROM files WHERE path=?", (path,)).fetchone()
    offset, mtime = row if row else (0, 0)
    if row and st.st_mtime == mtime and st.st_size == offset:
        return 0
    if st.st_size < offset:  # truncated or replaced: start over, the upsert dedupes
        offset = 0
    n = 0
    with open(path, "rb") as f:
        f.seek(offset)
        chunk = f.read()
    end = chunk.rfind(b"\n") + 1  # leave a half-written last line for next time
    for raw in chunk[:end].splitlines():
        rec = parse_line(raw.decode("utf-8", "replace"))
        if rec:
            db.execute(UPSERT, rec)
            n += 1
    db.execute("INSERT OR REPLACE INTO files VALUES (?,?,?)", (path, offset + end, st.st_mtime))
    return n


def scan(db, root, max_age_days=None):
    """Ingest every .jsonl under root (recursively), optionally only recently modified ones."""
    cutoff = time.time() - max_age_days * 86400 if max_age_days else 0
    n = 0
    for d, _, files in os.walk(root):
        for name in files:
            if name.endswith(".jsonl"):
                p = os.path.join(d, name)
                try:
                    if os.path.getmtime(p) >= cutoff:
                        n += ingest_file(db, p)
                except OSError:
                    pass
    return n


def totals(db, since_day, until_day=None):
    """Token totals per model for days in [since_day, until_day]."""
    until_day = until_day or "9999-12-31"
    rows = db.execute(
        "SELECT model, SUM(input), SUM(output), SUM(cache_write), SUM(cache_read) FROM msgs "
        "WHERE day >= ? AND day <= ? GROUP BY model",
        (since_day, until_day),
    ).fetchall()
    return {m: {"input": a or 0, "output": b or 0, "cache_write": c or 0, "cache_read": d or 0}
            for m, a, b, c, d in rows}


def daily(db, days):
    start = (date.today() - timedelta(days=days - 1)).isoformat()
    rows = db.execute(
        "SELECT day, model, SUM(input), SUM(output), SUM(cache_write), SUM(cache_read) FROM msgs "
        "WHERE day >= ? GROUP BY day, model ORDER BY day",
        (start,),
    ).fetchall()
    out = {}
    for day, m, a, b, c, d in rows:
        out.setdefault(day, {})[m] = {"input": a, "output": b, "cache_write": c, "cache_read": d}
    return out
