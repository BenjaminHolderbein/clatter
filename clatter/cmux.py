"""Thin wrapper around the `cmux rpc` CLI.

Every call shells out to `cmux rpc <method> <json-params>` and parses the
JSON response. No state, no caching.

RPC methods used: surface.list, surface.send_text, surface.send_key,
surface.read_text. read_text returns the rendered visible terminal text
(ANSI already stripped, line-wrapped to terminal width with trailing
spaces).
"""

from __future__ import annotations

import json
import os
import subprocess


class CmuxError(RuntimeError):
    pass


def _rpc(method: str, params: dict) -> dict:
    proc = subprocess.run(
        ["cmux", "rpc", method, json.dumps(params)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise CmuxError(f"{method} failed: {proc.stderr.strip() or proc.stdout.strip()}")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as e:
        raise CmuxError(f"{method} returned non-JSON: {proc.stdout!r}") from e


def list_surfaces(workspace_id: str | None = None, all_workspaces: bool = True) -> list[dict]:
    """Surfaces in cmux.

    By default returns surfaces across *all* workspaces (the common case for
    cross-window/peer discovery). Pass workspace_id="..." to scope to a single
    workspace, or all_workspaces=False to scope to the current workspace only.

    Each dict has at least: id (uuid), ref ("surface:N"), title (str),
    type ("terminal"/"browser"/...), focused (bool — global cmux focus,
    not "self"), requested_working_directory (str|None), plus a synthetic
    "workspace_id" field added by this function so callers know which
    workspace each surface lives in.
    """
    if workspace_id:
        out = _rpc("surface.list", {"workspace_id": workspace_id}).get("surfaces", [])
        for s in out:
            s.setdefault("workspace_id", workspace_id)
        return out

    if not all_workspaces:
        return _rpc("surface.list", {}).get("surfaces", [])

    workspaces = _rpc("workspace.list", {}).get("workspaces", [])
    out: list[dict] = []
    for w in workspaces:
        wid = w.get("id")
        if not wid:
            continue
        surfaces = _rpc("surface.list", {"workspace_id": wid}).get("surfaces", [])
        for s in surfaces:
            s.setdefault("workspace_id", wid)
            s.setdefault("workspace_ref", w.get("ref"))
            s.setdefault("workspace_title", w.get("title"))
        out.extend(surfaces)
    return out


def send_text(surface: str, text: str) -> None:
    """Type text into the surface (no trailing newline)."""
    _rpc("surface.send_text", {"surface_id": surface, "text": text})


def send_key(surface: str, key: str) -> None:
    """Press a named key in the surface (e.g. 'Enter', 'Escape')."""
    _rpc("surface.send_key", {"surface_id": surface, "key": key})


def send_enter(surface: str) -> None:
    send_key(surface, "Enter")


def send_line(surface: str, text: str) -> None:
    send_text(surface, text)
    send_enter(surface)


def read_text(surface: str) -> str:
    """Rendered visible text of the surface. ANSI stripped.

    Caveat: this is the viewport, not scrollback. Content that has scrolled
    off the top is gone. cmux pads short lines with trailing spaces to the
    terminal width — callers diffing snapshots should rstrip lines for
    equality checks.
    """
    return _rpc("surface.read_text", {"surface_id": surface}).get("text", "")


def current_surface_ref() -> str:
    """Ref ("surface:N") of the surface this process is running in.

    `cmux identify`'s caller field is unreliable from a plain subprocess,
    so we resolve via the CMUX_SURFACE_ID env var (set by cmux for
    processes it launches) and look up the matching ref. Raises
    CmuxError if neither is available.
    """
    uuid = os.environ.get("CMUX_SURFACE_ID")
    if not uuid:
        raise CmuxError("CMUX_SURFACE_ID not set; not running inside a cmux surface")
    for s in list_surfaces():
        if s.get("id") == uuid:
            return s["ref"]
    raise CmuxError(f"surface uuid {uuid} not found in surface.list")
