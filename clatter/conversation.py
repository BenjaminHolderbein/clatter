"""Send/wait/ask flow on top of cmux.read_text polling.

Reply detection is a quiescence heuristic: poll surface.read_text until the
visible terminal text stops changing for `idle_ms` (per-line-rstrip-normalized,
since cmux pads short lines with trailing spaces and a resize would otherwise
trigger spurious diffs), then return the text added after the pre-send snapshot.

Caveat: read_text returns the visible viewport, not scrollback. Replies longer
than the viewport will scroll the snapshot's anchor off-screen and the suffix-
diff will fall back to returning the whole current buffer. For now that is the
v1 behavior; a future --full flag could poll fast enough to capture content as
it scrolls.
"""
from __future__ import annotations

import time

from . import cmux


def _normalize(text: str) -> str:
    return "\n".join(line.rstrip() for line in text.splitlines())


def _suffix_after(haystack: str, marker: str) -> str:
    if not marker:
        return haystack
    idx = haystack.rfind(marker)
    if idx == -1:
        return ""
    return haystack[idx + len(marker):]


def _wait_until_quiescent(surface: str, idle_ms: int, timeout_s: float, poll_ms: int) -> str:
    """Poll surface text until it stops changing (in normalized form) for idle_ms.
    Returns the final raw (un-normalized) text. Bounded by timeout_s."""
    deadline = time.monotonic() + timeout_s
    last_text = cmux.read_text(surface)
    last_norm = _normalize(last_text)
    last_change = time.monotonic()

    while time.monotonic() < deadline:
        time.sleep(poll_ms / 1000.0)
        current = cmux.read_text(surface)
        current_norm = _normalize(current)
        if current_norm != last_norm:
            last_text = current
            last_norm = current_norm
            last_change = time.monotonic()
            continue
        if (time.monotonic() - last_change) * 1000 >= idle_ms:
            return current
    return last_text


def wait_for_reply(
    surface: str,
    since_text: str,
    idle_ms: int = 1500,
    timeout_s: float = 120.0,
    poll_ms: int = 250,
    anchor: str = "",
) -> str:
    """Block until output is stable, then return the new content.

    Two anchoring modes:
    - anchor: a string we expect to find verbatim in the post-stable buffer
      (e.g. the message we just sent). Returns everything after the last
      occurrence. Most reliable when caller controls a known marker.
    - since_text: a snapshot of the buffer taken before the triggering action.
      Used as fallback. Less reliable because repainting prompt-input lines
      can break exact substring matching.

    Returns the new text (normalized: trailing-space-stripped per line)."""
    final_raw = _wait_until_quiescent(surface, idle_ms, timeout_s, poll_ms)
    final_norm = _normalize(final_raw)

    if anchor:
        anchor_norm = _normalize(anchor)
        suffix = _suffix_after(final_norm, anchor_norm)
        if suffix:
            return suffix.lstrip("\n")

    since_norm = _normalize(since_text)
    suffix = _suffix_after(final_norm, since_norm)
    return suffix.lstrip("\n") if suffix else final_norm


def ask(
    surface: str,
    text: str,
    idle_ms: int = 1500,
    timeout_s: float = 120.0,
    double_submit: bool = True,
) -> str:
    """Send text to surface, submit, wait for reply, return new content.

    double_submit: Claude Code's prompt input treats multi-line pastes as a
    single block and needs a second Enter to actually submit. Defaults True.
    """
    snapshot = cmux.read_text(surface)
    cmux.send_line(surface, text)
    if double_submit:
        time.sleep(0.3)
        cmux.send_key(surface, "Enter")
    return wait_for_reply(
        surface, snapshot, idle_ms=idle_ms, timeout_s=timeout_s, anchor=text
    )
