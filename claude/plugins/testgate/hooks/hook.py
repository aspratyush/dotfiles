#!/usr/bin/env python3
"""Claude Code hooks for testgate (registered by hooks/hooks.json in this plugin).

  hook.py pretooluse   PreToolUse/Bash: a heavy test or build command not already under `testgate run` is blocked
                       (exit 2) with the exact command to use instead, so the normal permission flow still reviews
                       what actually runs. Nothing is auto-approved.
  hook.py start        SessionStart: reap leftovers of dead runs in the background; tell Claude about the gate.
  hook.py end          SessionEnd: once this Claude process has exited, reap what it left behind.

Fails open: any parse error or unexpected input lets the command through untouched.
Settings (~/.config/testgate/config or the environment):
  TESTGATE_HOOK=off                     stop blocking
  TESTGATE_HEAVY_SCRIPTS="a.sh b.sh"    project test runners to gate too (by file name)
  TESTGATE_LIGHT_SUBCOMMANDS="clean"    first arguments that make such a script light (default: clean help status)
"""
import json
import os
import re
import shlex
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
TG = os.path.join(ROOT, "bin", "testgate")

SEPARATORS = {"&&", "||", ";", "|", "|&", "&", "\n", "(", ")", "{", "}"}
PREFIXES = {"time", "nice", "ionice", "env", "command", "exec", "nohup", "stdbuf", "xvfb-run"}
PY = re.compile(r"^(python[0-9.]*|.*/python[0-9.]*)$")
HEAVY_BIN = {"pytest", "py.test", "vitest", "jest", "playwright", "tox", "nox"}
JS_RUNNERS = {"npm", "pnpm", "yarn", "bun"}
JS_HEAVY_SCRIPTS = {"test", "build", "typecheck", "e2e", "test:e2e", "test:ci", "check"}
NPX_HEAVY = {"vitest", "jest", "playwright", "tsc", "next"}
LIGHT_FLAGS = {"--version", "-V", "--help", "-h", "--collect-only", "--co"}


def config_value(name, default):
    if name in os.environ:
        return os.environ[name]
    path = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), "testgate", "config")
    value = default
    try:
        with open(path) as fh:
            for line in fh:
                m = re.match(rf"^\s*(?:export\s+)?{name}=(.*)$", line)
                if m:
                    try:
                        words = shlex.split(m.group(1), comments=True)
                    except ValueError:
                        continue
                    value = " ".join(words)
    except OSError:
        pass
    return value


HEAVY_SCRIPTS = set(config_value("TESTGATE_HEAVY_SCRIPTS", "").split())
LIGHT_SUBCOMMANDS = set(config_value("TESTGATE_LIGHT_SUBCOMMANDS", "clean help status").split())


def segments(command):
    lex = shlex.shlex(command, posix=True, punctuation_chars=";&|()")
    lex.whitespace_split = True
    lex.commenters = ""
    seg = []
    for tok in lex:
        if tok in SEPARATORS or set(tok) <= set(";&|"):
            if seg:
                yield seg
            seg = []
        else:
            seg.append(tok)
    if seg:
        yield seg


def strip_prefixes(words):
    i = 0
    while i < len(words):
        w = words[i]
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", w):  # FOO=bar cmd
            i += 1
        elif w in PREFIXES:
            i += 1
            while i < len(words) and words[i].startswith("-"):
                i += 1
            if w == "nice" and i < len(words) and re.match(r"^-?\d+$", words[i]):
                i += 1
        elif w == "timeout":
            i += 1
            while i < len(words) and words[i].startswith("-"):
                i += 1
            i += 1  # the duration
        elif w in {"uv", "poetry", "pipenv", "hatch"} and i + 1 < len(words) and words[i + 1] == "run":
            i += 2
        else:
            break
    return words[i:]


def heavy_script(name, args):
    if name not in HEAVY_SCRIPTS:
        return None
    return None if not args or args[0] in LIGHT_SUBCOMMANDS else name


def heavy(words, depth=0):
    """Return a short reason if this simple command is a heavy test/build command, else None."""
    words = strip_prefixes(words)
    if not words or any(w in LIGHT_FLAGS for w in words):
        return None
    cmd = os.path.basename(words[0])
    args = words[1:]
    if cmd == "testgate":
        return None
    if cmd in {"bash", "sh", "zsh"}:
        if "-c" in args and depth < 3:
            i = args.index("-c") + 1
            return heavy_command(args[i], depth + 1) if i < len(args) else None
        script = [a for a in args if not a.startswith("-")]
        return heavy_script(os.path.basename(script[0]), script[1:]) if script else None
    if cmd in HEAVY_SCRIPTS:
        return heavy_script(cmd, args)
    if cmd in HEAVY_BIN:
        return cmd
    if PY.match(words[0]) and len(args) >= 2 and args[0] == "-m" and args[1] in {"pytest", "tox", "nox"}:
        return f"python -m {args[1]}"
    if cmd in JS_RUNNERS and args:
        if args[0] in {"test", "t"}:
            return f"{cmd} test"
        if args[0] == "run" and len(args) > 1 and args[1] in JS_HEAVY_SCRIPTS:
            return f"{cmd} run {args[1]}"
        if args[0] in {"exec", "dlx", "x"} and len(args) > 1 and args[1] in NPX_HEAVY:
            return f"{cmd} {args[0]} {args[1]}"
        if cmd in {"pnpm", "yarn"} and args[0] in JS_HEAVY_SCRIPTS:
            return f"{cmd} {args[0]}"
    if cmd in {"npx", "bunx"} and args:
        tool = args[0]
        if tool in NPX_HEAVY and not (tool == "next" and args[1:2] != ["build"]):
            return f"npx {tool}"
    if cmd == "next" and args[:1] == ["build"]:
        return "next build"
    if cmd in {"cargo", "go"} and args[:1] in (["test"], ["build"]):
        return f"{cmd} {args[0]}"
    if cmd == "make" and any(a in {"test", "check", "e2e"} or a.startswith("test") for a in args):
        return "make test"
    return None


def heavy_command(command, depth=0):
    try:
        for seg in segments(command):
            reason = heavy(seg, depth)
            if reason:
                return reason
    except ValueError:  # unbalanced quotes, heredocs: fail open
        return None
    return None


def pretooluse(event):
    if config_value("TESTGATE_HOOK", "on") == "off" or event.get("tool_name") != "Bash":
        return 0
    command = (event.get("tool_input") or {}).get("command") or ""
    reason = heavy_command(command)
    if not reason:
        return 0
    sys.stderr.write(
        f"testgate: `{reason}` is a heavy test/build command, and several Claude sessions share this machine. "
        "Run it through the machine-wide queue instead: put `testgate run --` directly in front of the heavy "
        "command (keep any `cd`/env setup before it), for example\n"
        "  testgate run -- pytest -q tests/unit\n"
        "  cd web && testgate run -- npm test\n"
        "  testgate run -- bash -c 'cd api && make test'\n"
        "It waits for a free slot and enough memory, runs the command under a memory cap, and cleans up its "
        "processes and containers afterwards. Waiting can take minutes: set the Bash timeout to 600000, or use "
        "run_in_background for long suites. `testgate status` shows what is running and queued. Do not try to "
        "bypass the gate; if it seems stuck, tell the user.\n"
    )
    return 2


def detach(script):
    subprocess.Popen(["bash", "-c", script], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def start(_event):
    detach(f"'{TG}' reap >/dev/null 2>&1")
    if config_value("TESTGATE_HOOK", "on") != "off":
        extra = f", {', '.join(sorted(HEAVY_SCRIPTS))}" if HEAVY_SCRIPTS else ""
        print("This machine runs several Claude sessions at once. Heavy test/build commands (pytest, vitest, jest, "
              f"playwright, npm test/build/typecheck, next build, cargo/go test{extra}) must run as "
              "`testgate run -- <command>` (a machine-wide queue with memory caps and cleanup); `testgate status` "
              "shows the queue. Use a Bash timeout of 600000 or run_in_background, since the run may wait for a slot.")
    return 0


def claude_pid():
    """The Claude Code process running this hook: hooks may run under a shell, so walk up a few parents."""
    if os.environ.get("CLAUDE_PID", "").isdigit():
        return int(os.environ["CLAUDE_PID"])
    pid = os.getppid()
    for _ in range(5):
        try:
            out = subprocess.run(["ps", "-o", "ppid=,comm=", "-p", str(pid)], capture_output=True, text=True,
                                 timeout=2).stdout.split(None, 1)
        except Exception:
            break
        if len(out) < 2:
            break
        if "claude" in out[1].lower():
            return pid
        pid = int(out[0])
    return os.getppid()


def end(_event):
    detach(f"for i in $(seq 1 300); do kill -0 {claude_pid()} 2>/dev/null || break; sleep 1; done; "
           f"'{TG}' reap >/dev/null 2>&1")
    return 0


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        event = json.load(sys.stdin)
    except Exception:
        event = {}
    try:
        return {"pretooluse": pretooluse, "start": start, "end": end}.get(mode, lambda e: 0)(event)
    except Exception:
        return 0  # never break a session because of the gate


if __name__ == "__main__":
    sys.exit(main())
