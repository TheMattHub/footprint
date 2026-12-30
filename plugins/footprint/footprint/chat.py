"""The tokens of one ordinary chat, estimated from its steps and its length.

For chats that leave no token log and show no counter. Every step re-reads all that came before it,
so the tokens grow with steps times length, plus what is loaded before the first word."""

# Low, central and high. From a handful of measured chats, so the ranges are wide.
CHARS_PER_TOKEN = {"low": 3.5, "central": 2.8, "high": 2.2}
OUTPUT_SHARE = {"low": 0.15, "central": 0.25, "high": 0.4}  # of the chat's text, the part Claude wrote
START = {  # instructions, skills and tool descriptions, there from the first step
    "plain": {"low": 10_000, "central": 25_000, "high": 80_000},
    "project": {"low": 25_000, "central": 70_000, "high": 150_000},
    "tools": {"low": 130_000, "central": 180_000, "high": 240_000},  # chosen on 4 measured chats, tried on 6 others
}
# The part of START that the first step writes to the cache. The rest is there already, kept from other chats, and is
# read: measured chats with many tools wrote about 15 to 25% of it. High is a cold start. The other kinds are not measured.
FIRST_WRITE = {"tools": {"low": 0.15, "central": 0.2, "high": 1}}
LONG = 100  # from about this many steps they are easy to undercount by eye (110 for 189 in one measured chat), and the
# chat reloads its cache or is summarised, which its length does not show. So the high end doubles the steps.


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
        n = steps * 2 if band == "high" and steps >= LONG else steps
        written = start * FIRST_WRITE.get(kind, {}).get(band, 1)
        out[band] = {"input": 0, "output": round(text * OUTPUT_SHARE[band]), "cache_write": round(written + text),
                     "cache_read": round(start - written + (n - 1) * (start + text / 2))}
    return out
