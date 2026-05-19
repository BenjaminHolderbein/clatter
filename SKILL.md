---
name: clatter
description: Talk to a Claude session running in another cmux surface. Use when the user references another window/pane/surface ("ask window 1...", "ping the other claude", "tell right that...", "what does the left window say about..."). Sends a prompt to that surface and returns the reply.
---

# clatter

`clatter` is a CLI that lets this Claude session send a message to another cmux surface and read the reply. Installed at `/Library/Frameworks/Python.framework/Versions/3.11/bin/clatter`. Use it whenever the user wants to communicate with a Claude (or any prompt-driven process) running in a different cmux surface.

## When this skill applies

The user treats "clatter" as a verb meaning "send via clatter to another surface." Trigger on phrases that reference another window, pane, surface, or named peer:

**Outbound (you send to a peer):**
- "ask window 1 for X" / "ping the other claude" / "tell right to do Y"
- "clatter that to right" / "send this to <name>" / "throw that over to surface:N"
- "what does the left window think about Z"

**Inbound (you instruct a peer to send back to you):**
- "have right clatter those keys to me" / "ask <name> to send X back"
- "tell the other claude to paste its env vars here"
- "get <name> to clatter its diff over"

Both directions go through `clatter`; the inbound case is just a prompt-compose-and-send where the prompt instructs the *peer* to run `clatter ask surface:<your-ref> "..."`.

## Commands

```bash
clatter self                              # print the caller's surface ref (e.g. "surface:21")
clatter list                              # every surface across all workspaces
clatter peers                             # every terminal surface except this one, across all workspaces
clatter send <surface> <text>             # raw send, no preamble — shells, REPLs, non-Claude targets
clatter push <surface> <text>             # send with (fyi) preamble — no reply expected
clatter ask  <surface> <text>             # send with (reply: ...) preamble — peer should clatter back
```

All three of `send`/`push`/`ask` are fire-and-forget on the sender side. The difference is in the preamble that travels to the peer and steers receiver behavior.

## Preamble — automatic on push/ask

`push` and `ask` prepend a single-line preamble. `send` does not (it's the raw mode).

- **ask** preamble — *reply expected*:
  ```
  clatter from <surface> in workspace <ws> (reply: clatter send <ref>): <body>
  ```
- **push** preamble — *no reply expected*:
  ```
  clatter from <surface> in workspace <ws> (fyi): <body>
  ```

Everything is one logical line because cmux's `send_text` strips embedded newlines in transit. Pass `--raw` on `push`/`ask` to suppress the preamble entirely (rare; mostly for debugging).

## Picking the right command

- **`ask`** when you want a reply: "what's your working directory?" / "show me your env." Peer reads the `(reply: ...)` hint and clatters back; the reply arrives as a fresh prompt in your surface.
- **`push`** when you want to inform without round-trip: "stop the dev server" / "FYI I'm pulling main." Peer reads `(fyi)` and acts (or doesn't); no clatter back.
- **`send`** when the target is not a Claude (a plain shell, a REPL, a TUI). No preamble — just types the bytes.

## Receiving a clatter

If a user prompt in *your* surface starts with `clatter from <name> in workspace <ws>`, it's an automated peer message, not a human typing. The marker tells you what the sender expects:

- **`(reply: clatter send <ref>)`** — sender wants a reply. Do whatever you'd do with the question, then **run `clatter ask <ref> "<your reply>"`** to clatter the answer back. (`ask` because *you're* now the one expecting the conversation to continue; if you only want to deliver the answer with no further round-trip, use `push` or even `send` to that ref — but `ask` is the natural default for back-and-forth.) The auto-preamble on your send will wrap the reply correctly. **Do not type the reply into your own viewport — that won't reach the asker.**
- **`(fyi)`** — sender is informing you, not asking. Acknowledge, act on it if needed, but do not clatter back unless there's a real reason (e.g. an error you need to flag).

The body of the message is everything after the `): ` separator on the same line.

Scope flags on `list` and `peers`:
- `--workspace <id|ref>`: only list surfaces in that workspace.
- `--current-workspace`: only list surfaces in the caller's workspace.
- (default): all workspaces.

Knobs on `wait` and `ask`:
- `--idle-ms <n>` (default 1500): how long output must be unchanged before treating reply as complete. Bump to 3000-5000 for long replies.
- `--timeout-s <n>` (default 120): give up after N seconds.
- `--no-double-submit`: disable the second-Enter-after-paste behavior. Default-on works for Claude Code's prompt input; turn off when targeting a plain shell.

## Resolving "window 1" / "the other claude" / etc.

The user's vocabulary won't match clatter's. Translation steps:

1. Run `clatter list` to see all surfaces. Output columns: `*`/` ` marker, surface title, `(workspace: <title>)`, surface ref. The `*` marks surfaces in the caller's workspace; those are sorted first and are usually what the user means when they say "the other window" without further qualification.

   **User-facing rule:** in any text shown to the user, refer to peers by their title ("right", "the claude in prod"), never by their `surface:N` / `workspace:N` ref. Refs are PKs for the tool — pass them to `clatter ask`/`send`/`wait`, but don't quote them at the user. The user does not see refs anywhere in cmux's UI.
2. Match the user's reference:
   - **By surface title**: "left"/"right"/"main" — match the third column directly.
   - **By workspace name**: "the peer in the prod workspace" / "the claude in <name>" — match against the second column's workspace title (case-insensitive substring is fine). If multiple terminal surfaces in that workspace, pick the one that doesn't look like a shell-only pane (title containing a Claude branding glyph: ✳, ⏺, ✻) or ask.
   - **By position**: "window 1" / "the first" — fall back to `cmux list-windows` and `cmux list-pane-surfaces --window window:N`.
   - **By implication**: "the peer" / "the other claude" with no qualifier usually means "the only `*`-marked peer in `clatter peers`." If exactly one, use it. If multiple, ask.
3. Lingo:
   - **peer** = same-workspace terminal surface other than self (the `*` rows in `clatter peers`). The user's default mental model.
   - **self** = this surface (`clatter self` returns its ref).
   - **surface** / **tab** = any surface anywhere; used when crossing workspaces or referring to non-terminals.
   - "Peer in the X workspace" stretches the term across workspaces — accept it pragmatically and resolve via workspace title.
4. If ambiguous after all of the above, ask the user which surface rather than guessing.

## Spawning a new Claude instance in a peer surface

If the user asks you to start a new Claude session in another surface (e.g. "have right launch claude", "open a fresh claude in the empty pane"), the new instance will block on the "Do you trust this folder?" prompt for any directory not already trusted. The `--dangerously-skip-permissions` flag does NOT suppress this prompt — it only affects per-tool permission prompts. Auto-answer it instead:

```bash
clatter send surface:N "claude"
output=$(clatter wait surface:N --idle-ms 2000 --timeout-s 30)
if echo "$output" | grep -qi "trust this folder"; then
  clatter send surface:N "1"
fi
```

The `wait` step gates the answer on the prompt actually appearing — if the folder is already trusted, no stray `1` gets typed into Claude's prompt input. Option 1 ("Yes, I trust this folder") is pre-selected, so sending `"1"` selects it and submits via clatter's default double-submit.

## Common patterns

**"Ask the peer X" / "what does <name> say about Y":**

User wants a reply. Use `ask` — the preamble's `(reply: ...)` marker tells the peer to clatter back:

```bash
clatter ask surface:22 "what's your cwd?"
```

Reply arrives as a fresh prompt in your surface when the peer obliges; continue the conversation naturally.

**"Clatter that to right" / "tell <name> Y":**

User wants the peer informed, no reply expected. Use `push`:

```bash
clatter push surface:22 "<the content>"
```

If "that" is ambiguous (multiple recent candidates in scope), ask the user which one before sending.

**Discover and route:**

```bash
clatter peers                                 # surfaces other than self; * = same workspace
clatter ask  surface:22 "what's your cwd?"    # reply expected
clatter push surface:22 "stop the dev server" # no reply expected
```

## Notes

- `clatter ask` returns *just the new content* the target surface produced — the reply, not the whole viewport. It anchors on the sent text to find the cut point.
- The reply detection is a quiescence heuristic (output stable for `idle_ms`). For very long replies that pause mid-stream, pass a larger `--idle-ms`.
- The target surface must be a cmux surface in the same cmux app on the same machine. clatter does not cross machines.
- The visible viewport (not scrollback) is what clatter reads, so replies longer than the target's terminal height may have their top scrolled off. Pass `--idle-ms` low enough that you catch content as it streams, or trust the anchor to find the boundary.
