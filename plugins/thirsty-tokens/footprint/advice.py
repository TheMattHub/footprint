"""The auditor's one useful habit: saying when a chat has grown so long that a fresh one is cheaper.

Every step of an agent re-reads the whole conversation, so a long chat multiplies the cost of
everything done in it. The Stop hook is the right moment to say so: a reply has just ended. No model is
involved; the two numbers come from the session's own log.
"""
import json
import os

from . import ledger, messages

LEVELS = (150_000, 300_000, 600_000)  # tokens re-read per step; one remark each per chat, at most
GROWN = 2.5                           # and only when that is this many times what the chat started with
TAIL, HEAD = 512 * 1024, 4 * 1024 * 1024


def context(line):
    """Tokens the model read for this log line's step, or None. Subagents have their own context."""
    try:
        obj = json.loads(line)
    except ValueError:
        return None
    if not isinstance(obj, dict) or obj.get("isSidechain"):
        return None
    rec = ledger._claude(obj, None)  # Claude Code only: other tools log usage differently
    return (rec[3] + rec[5] + rec[6]) or None if rec else None


def in_project(path):
    """Whether the session belongs to a Claude Code project (its main chat or a thread). Those chats are
    long-lived by design and Claude manages them, so "start a new chat" is no use there. Claude Code writes the
    marker into the log; it is undocumented, so without it a session counts as an ordinary one. The environment
    says so only in the cloud, not on the user's own computer."""
    if os.environ.get("CLAUDE_CODE_PROJECTS_SESSION") == "1":
        return True
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - TAIL))
        for line in f:
            if b"projectsSession" not in line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:  # the first line can be cut
                continue
            if isinstance(obj, dict) and obj.get("projectsSession") is True:
                return True
    return False


def sizes(path):
    """(first, latest) context size of a session, reading only the ends of its log."""
    first = latest = None
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - TAIL))
        for line in reversed(f.read().split(b"\n")):
            latest = context(line)
            if latest:
                break
        if not latest or latest < LEVELS[0]:
            return None, latest  # the usual case: nothing to say, nothing more to read
        f.seek(0)
        while first is None and f.tell() < HEAD:
            line = f.readline()
            if not line:
                break
            first = context(line)
    return first, latest


def advise(db, path, mode, bags, factors):
    """A line for this session if it just crossed a level, else None."""
    if not path or not os.path.exists(path):
        return None
    first, latest = sizes(path)
    if not first or latest < first * GROWN:
        return None
    level = sum(latest >= x for x in LEVELS)
    told = ledger.kv_get(db, "advice", {})
    session = os.path.basename(path)
    if level <= told.get(session, 0) or in_project(path):
        return None
    told.pop(session, None)
    told[session] = level
    ledger.kv_set(db, "advice", dict(list(told.items())[-50:]))  # old chats do not come back
    wh = latest * factors["energy_wh_per_mtok"]["cache_read"]["central"] / 1e6
    return messages.pick(f"{mode}/advice", bags, {
        "now_k": f"{latest / 1000:,.0f}k", "fresh_k": f"{first / 1000:,.0f}k", "times": f"{latest / first:.0f}",
        "step_ml": f"{wh * factors['water_l_per_kwh']['central']:,.0f}"})
