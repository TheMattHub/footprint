"""The tokens of one ordinary chat, estimated from its steps and its length.

For chats that leave no token log and show no counter. Every step re-reads all that came before it,
so the tokens grow with steps times length, plus what is loaded before the first word."""

# Low, central and high. From a handful of measured chats, so the ranges are wide.
CHARS_PER_TOKEN = {"low": 3.5, "central": 2.8, "high": 2.2}
OUTPUT_SHARE = {"low": 0.15, "central": 0.25, "high": 0.4}  # of the chat's text, the part Claude wrote
START = {  # instructions, skills and tool descriptions, there from the first step
    "plain": {"low": 10_000, "central": 25_000, "high": 80_000},
    "project": {"low": 25_000, "central": 70_000, "high": 150_000},
    "tools": {"low": 70_000, "central": 130_000, "high": 220_000},
}


MOST_READ, MOST_WRITTEN = 1_000_000, 128_000  # tokens in one step: the largest context window and answer


def possible(tokens, steps):
    """Whether a chat of that many steps can hold these counts, to catch a slip of a digit or a mixed-up order."""
    read = sum(tokens.values()) - tokens["output"]
    return read > 0 and read <= steps * MOST_READ and tokens["output"] <= steps * MOST_WRITTEN


def estimate(kind, steps, chars):
    """{band: {token_type: count}}"""
    out = {}
    for band, start in START[kind].items():
        text = chars / CHARS_PER_TOKEN[band]
        out[band] = {"input": 0, "output": round(text * OUTPUT_SHARE[band]), "cache_write": round(start + text),
                     "cache_read": round((steps - 1) * (start + text / 2))}
    return out
