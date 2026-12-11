# testgate

A machine-wide queue for heavy test and build commands. Several Claude Code sessions (and you in a terminal) can
work at once without freezing the machine.

Why it exists: on a laptop with no swap and no OOM daemon, a few sessions running test suites at once made the
desktop thrash for minutes until a hard reboot. The kernel never killed anything; it kept evicting the desktop's
executable pages instead.

## What it does

`testgate run -- CMD...`

1. **Queues first in, first out.** At most `TESTGATE_SLOTS` gated commands run at once on the whole machine. The
   others wait their turn and print a status line every 30 s.
2. **Checks memory before starting.** A run waits until `TESTGATE_MIN_AVAIL_MB` of memory is free. If nothing else is
   gated and memory is still short after `TESTGATE_MEM_WAIT_S`, it starts anyway and prints a warning.
3. **Contains the run.**
   - **Linux with a systemd user session:** CMD and everything it spawns run in their own cgroup scope with
     `MemoryMax` (an over-limit run is OOM-killed with exit 137 and a message, instead of freezing the desktop) and
     `CPUWeight`/`IOWeight` 30 against the desktop's 100, plus `nice 10`.
   - **Elsewhere (macOS, WSL, containers):** CMD runs in its own process group under `nice`, with no memory cap.
4. **Caps and labels containers.** Inside a run, `docker run` goes through `shim/docker`. It adds the label
   `testgate.run=<id>` and `--memory` (`TESTGATE_DOCKER_MEM`).
5. **Cleans up.** When CMD ends, fails or is interrupted:
   - every process left behind gets SIGTERM, then SIGKILL after 20 s, so a runner's own EXIT trap still runs;
   - every container labelled with the run is removed;
   - the slot is released.
6. **Reaps leftovers of dead runs.** It runs at the start of every run, on `testgate status` and `testgate reap`, and
   from the SessionStart and SessionEnd hooks. It removes:
   - scopes and process groups left by a SIGKILLed testgate, a closed terminal or a crashed session;
   - their labelled containers;
   - containers that a project runner names after its own PID, once that runner has died (`TESTGATE_PID_CONTAINERS`);
   - stale queue tickets.

   A run is dead once its testgate process or the Claude process that started it (`CLAUDE_PID`) has gone. Other
   sessions' live runs are never touched.

Defaults are sized from the machine:
- per-run cap = RAM / 3, clamped to 3 to 8 GB;
- slots = (RAM - 6 GB) / (0.9 × cap), at most cores / 4, at least 1;
- start threshold = 70% of the cap.

A 15 GB, 12-core laptop gets 2 slots of 5 GB. Measured on that laptop: one Python test tier peaked at 1.9 GB; a
database tier (3 pytest files in parallel) at 1.35 GB plus 0.57 GB for its Postgres container.

## Claude Code integration (this plugin's `hooks/hooks.json`)

- **PreToolUse on Bash** blocks a heavy command that is not under `testgate run` (exit 2) and tells Claude the exact
  wrapped form; Claude retries with it.
  - It deliberately does not rewrite and auto-approve commands: the wrapped command goes through your normal
    permission and auto-mode review.
  - It looks only at command positions, so `git commit -m "fix pytest"` passes, and so do `--version`, `--help` and
    `--collect-only`.
  - Gated: pytest, `python -m pytest`, vitest, jest, playwright, tox, nox, `npm`/`pnpm`/`yarn`
    `test|build|typecheck|e2e`, `npx tsc|vitest|jest|next build`, `cargo`/`go test|build`, `make test`, and your
    project runners in `TESTGATE_HEAVY_SCRIPTS`.
- **SessionStart** reaps in the background and adds one line of context telling Claude about the gate.
- **SessionEnd** waits, detached, for that Claude process to exit, then reaps.
- `bin/testgate` is on Claude's PATH while the plugin is enabled. `claude/install.sh` also links it into
  `~/.local/bin` for your terminals.

## Commands and settings

```
testgate run [--label TEXT] -- CMD...   queue, contain, clean up
testgate status                         memory, running runs (memory used, cwd, command), the queue
testgate reap                           clean up leftovers of dead runs now
testgate config                         effective settings, and where they come from
```

- **Settings:** `~/.config/testgate/config`, from `config.example`. It is per machine and not committed; put project
  runners such as `TESTGATE_HEAVY_SCRIPTS` there. Environment variables of the same name win.
- **State:** locks, tickets and run files live in `$XDG_RUNTIME_DIR/testgate`, a tmpfs cleared by a reboot.
- **Requirements:** bash, python3 and `flock`. On macOS, `brew install flock`. The macOS path is untested.
- **Turn it off:** `TESTGATE_HOOK=off` in the config, or `/plugin` to disable the plugin.

## Not covered: system-level protection

testgate only contains commands that go through it. For everything else (dev stacks, browsers, `next dev`), give the
machine swap and an OOM daemon. On Debian/Ubuntu, read and run `sudo system/install-system-guards.sh` (zram swap and
earlyoom). `docker compose` stacks are never gated: dockerd runs them in its own cgroup.
