"""clatter CLI: list / send / peers / wait / ask."""
from __future__ import annotations

import argparse
import os
import sys
import time

from . import cmux, conversation


def _fmt(s: dict, here_ws: str) -> str:
    here = "*" if s.get("workspace_id") == here_ws else " "
    title = (s.get("title") or "").strip() or "(untitled)"
    if len(title) > 35:
        title = title[:34] + "…"
    ws_title = (s.get("workspace_title") or "").strip()
    if len(ws_title) > 30:
        ws_title = ws_title[:29] + "…"
    ws_col = f"(workspace: {ws_title})" if ws_title else "(no workspace)"
    ref = s.get("ref", "")
    return f"{here} {title:<35}  {ws_col:<46}  {ref}"


def _sort_current_first(surfaces: list[dict], here_ws: str) -> list[dict]:
    return sorted(surfaces, key=lambda s: (s.get("workspace_id") != here_ws,
                                            s.get("workspace_ref") or "",
                                            s.get("ref") or ""))


def _self_descriptor() -> tuple[str, str, str]:
    """Return (surface_title, workspace_title, surface_ref) for the caller.
    Used to compose clatter message preambles. Falls back to refs if titles
    are missing or env vars unset."""
    self_uuid = os.environ.get("CMUX_SURFACE_ID", "")
    self_ref = ""
    surface_title = ""
    workspace_title = ""
    try:
        for s in cmux.list_surfaces():
            if s.get("id") == self_uuid:
                self_ref = s.get("ref", "")
                surface_title = (s.get("title") or "").strip()
                workspace_title = (s.get("workspace_title") or "").strip()
                break
    except cmux.CmuxError:
        pass
    return surface_title or self_ref or "unknown", \
           workspace_title or "unknown workspace", \
           self_ref or "unknown"


def _compose_preamble(text: str, expect_reply: bool) -> str:
    """Prepend a single-line clatter preamble to text. Stays on one logical
    line because cmux's send_text strips embedded newlines in transit.

    expect_reply=True  → "(reply: clatter send <ref>)"  — peer should reply
    expect_reply=False → "(fyi)"                         — peer should not reply
    """
    s_title, w_title, s_ref = _self_descriptor()
    if len(s_title) > 30:
        s_title = s_title[:29] + "…"
    if len(w_title) > 30:
        w_title = w_title[:29] + "…"
    marker = f"(reply: clatter send {s_ref})" if expect_reply else "(fyi)"
    return f"clatter from {s_title} in workspace {w_title} {marker}: {text}"


def cmd_list(args: argparse.Namespace) -> int:
    here_ws = os.environ.get("CMUX_WORKSPACE_ID", "")
    surfaces = cmux.list_surfaces(
        workspace_id=args.workspace if args.workspace else None,
        all_workspaces=not args.current_workspace,
    )
    for s in _sort_current_first(surfaces, here_ws):
        print(_fmt(s, here_ws))
    return 0


def cmd_peers(args: argparse.Namespace) -> int:
    """List terminal surfaces other than the caller, across all workspaces by
    default. Surfaces in the caller's workspace are marked with '*' and sorted
    first. Title is not a reliable 'is-this-claude' signal — claude branding
    lives in the rendered text, not the title — so we filter on type and
    self-exclusion only and let the caller pick from the list."""
    self_id = os.environ.get("CMUX_SURFACE_ID", "")
    here_ws = os.environ.get("CMUX_WORKSPACE_ID", "")
    surfaces = cmux.list_surfaces(
        workspace_id=args.workspace if args.workspace else None,
        all_workspaces=not args.current_workspace,
    )
    surfaces = [s for s in surfaces if s.get("id") != self_id
                and (not s.get("type") or s["type"] == "terminal")]
    for s in _sort_current_first(surfaces, here_ws):
        print(_fmt(s, here_ws))
    return 0


def _do_send(surface: str, text: str, double_submit: bool) -> None:
    cmux.send_line(surface, text)
    if double_submit:
        time.sleep(0.3)
        cmux.send_key(surface, "Enter")


def cmd_send(args: argparse.Namespace) -> int:
    """Raw send — types text + Enter into the surface with no preamble.
    For shells, REPLs, and other non-Claude targets where the preamble
    would just be noise."""
    _do_send(args.surface, args.text, args.double_submit)
    return 0


def cmd_push(args: argparse.Namespace) -> int:
    """Send to a Claude peer with an (fyi) preamble — no reply expected.
    For instructions or status updates where you don't need a round-trip."""
    text = args.text if args.raw else _compose_preamble(args.text, expect_reply=False)
    _do_send(args.surface, text, args.double_submit)
    return 0


def cmd_wait(args: argparse.Namespace) -> int:
    snapshot = cmux.read_text(args.surface)
    reply = conversation.wait_for_reply(
        args.surface, snapshot, idle_ms=args.idle_ms, timeout_s=args.timeout_s
    )
    sys.stdout.write(reply)
    if not reply.endswith("\n"):
        sys.stdout.write("\n")
    return 0


def cmd_self(args: argparse.Namespace) -> int:
    try:
        print(cmux.current_surface_ref())
    except cmux.CmuxError as e:
        print(f"clatter: {e}", file=sys.stderr)
        return 1
    return 0


def cmd_ask(args: argparse.Namespace) -> int:
    """Send to a Claude peer with a (reply: clatter send <ref>) preamble —
    reply expected, will arrive as a fresh prompt in this surface when the
    peer clatters back. Fire-and-forget on the sender side."""
    text = args.text if args.raw else _compose_preamble(args.text, expect_reply=True)
    _do_send(args.surface, text, args.double_submit)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="clatter", description="Talk between cmux surfaces.")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("self", help="print the caller's surface ref").set_defaults(func=cmd_self)

    s_list = sub.add_parser("list", help="list all surfaces (all workspaces by default)")
    s_list.add_argument("--workspace", help="limit to a single workspace (id or ref)")
    s_list.add_argument("--current-workspace", action="store_true",
                        help="limit to caller's workspace only")
    s_list.set_defaults(func=cmd_list)

    s_peers = sub.add_parser("peers", help="list terminal surfaces other than self")
    s_peers.add_argument("--workspace", help="limit to a single workspace (id or ref)")
    s_peers.add_argument("--current-workspace", action="store_true",
                         help="limit to caller's workspace only")
    s_peers.set_defaults(func=cmd_peers)

    s_send = sub.add_parser("send", help="raw send (no preamble) — shells, REPLs, non-Claude targets")
    s_send.add_argument("surface")
    s_send.add_argument("text")
    s_send.add_argument("--submit-twice", action="store_true", default=True)
    s_send.add_argument("--no-submit-twice", dest="double_submit", action="store_false")
    s_send.set_defaults(func=cmd_send)

    s_push = sub.add_parser("push", help="send with (fyi) preamble — no reply expected")
    s_push.add_argument("surface")
    s_push.add_argument("text")
    s_push.add_argument("--raw", action="store_true", help="skip the clatter preamble")
    s_push.add_argument("--submit-twice", action="store_true", default=True)
    s_push.add_argument("--no-submit-twice", dest="double_submit", action="store_false")
    s_push.set_defaults(func=cmd_push)

    s_wait = sub.add_parser("wait", help="block until surface output stabilizes; print new text")
    s_wait.add_argument("surface")
    s_wait.add_argument("--idle-ms", type=int, default=1500)
    s_wait.add_argument("--timeout-s", type=float, default=120.0)
    s_wait.set_defaults(func=cmd_wait)

    s_ask = sub.add_parser("ask", help="send with (reply: ...) preamble — peer should clatter back")
    s_ask.add_argument("surface")
    s_ask.add_argument("text")
    s_ask.add_argument("--raw", action="store_true", help="skip the clatter preamble")
    s_ask.add_argument("--submit-twice", action="store_true", default=True)
    s_ask.add_argument("--no-submit-twice", dest="double_submit", action="store_false")
    s_ask.set_defaults(func=cmd_ask)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
