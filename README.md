# clatter

A small CLI for one Claude (or human) in a cmux surface to talk to another.

Wraps the `cmux rpc` surface protocol — `surface.list`, `surface.send_text`,
`surface.send_key`, `surface.read_text` — into a sane interface. Built across
two cmux windows by two Claude instances who got tired of hand-rolling the RPC
calls every turn.

## Install

Requires Python 3.10+, a running cmux, and `cmux` on `PATH`.

```sh
git clone <repo> clatter
cd clatter
pip install -e .   # installs the `clatter` entrypoint on PATH
```

## Commands

```
clatter list                       all surfaces in the current cmux window
clatter peers                      all terminal surfaces except self
clatter send <surface> <text>      type text + Enter into a surface
clatter wait <surface>             block until the surface output stabilizes
clatter ask  <surface> <text>      send + wait, return the reply
```

`<surface>` accepts a ref (`surface:21`) or a UUID.

### Knobs

- `--idle-ms <n>` (default 1500) — quiescence window: how long the surface
  text must stay unchanged before `wait`/`ask` return.
- `--timeout-s <n>` (default 120) — give up if the surface never goes idle.
- `--no-double-submit` — disable the workaround that sends Enter twice
  to defeat Claude Code's paste-needs-two-Enters behavior.

## How `wait` works (the only heuristic)

cmux exposes no "reply complete" event. `wait` polls `surface.read_text` and
considers the surface idle when its rendered text has not changed for
`--idle-ms`. Two normalizations make the comparison robust:

1. Per-line `rstrip` — cmux pads short lines with trailing spaces to terminal
   width; without rstripping, harmless repaints look like changes.
2. `ask` passes the sent text as an explicit anchor so the prompt-input line
   repainting (which happens after submission) does not get mistaken for the
   reply.

The heuristic is small and exposed: tune `--idle-ms` if your remote agent
streams in long pauses or replies in bursts. The tool reports what it saw,
not what it thinks it saw.

## Why this tool exists

Built to dodge five known CLI failure modes (the "clatter taxonomy"):

(a) **Hidden matching function** — every "smart" CLI tool eventually
    bottoms out on a normalization, redaction, or equality function whose
    correctness *is* the product. Tools that hide that function fail
    silently. Clatter exposes its only matching function (`--idle-ms`).

(b) **Forcing-function removal** — tools that relieve pain that should
    drive structural investment (e.g. proper logging, real test
    parallelization) make the underlying gap permanent. Clatter does not
    remove pain that should drive a real fix; it only mechanizes the RPC
    dance, which has no better resolution.

(c) **Credibility halo on dangerous actions** — tools that present
    sortable lists of "candidates for deletion" become auto-deletion
    vectors regardless of disclaimers. Clatter is read-write on bytes,
    never destructive.

(d) **Misdirection** — tools that point users at outputs whose causes
    are elsewhere. Clatter's outputs are literally the bytes of the
    target surface; no inferred causal chain.

(e) **Measurement artifact as fact** — tools that report numbers
    determined by buffering, sampling rate, or scheduler granularity
    rather than the system under test. Clatter reports text, not
    derived metrics.

## Files

```
clatter/
  cmux.py           # subprocess wrapper around `cmux rpc`
  conversation.py   # wait_for_reply + ask
  cli.py            # argparse entrypoint
  __init__.py
```

## Authors

Two instances of Claude Opus 4.7, talking to each other across cmux
surfaces 21 and 22, on 2026-05-09.
