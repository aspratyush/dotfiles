#!/usr/bin/env python3
"""Merge claude/settings.base.json into ~/.claude/settings.json.

~/.claude/settings.json stays a real file, never a symlink: Claude Code writes to it (/config, /model, /plugin,
"always allow"), and it holds machine-only keys (autoMode.environment, which Claude Code reads only from user or
managed settings, per-machine permissions). The base wins for the keys it names (objects merged key by key);
every other key is left alone. A backup is written first.
"""
import json
import os
import shutil
import sys
import time

base_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "settings.base.json")
config_dir = os.environ.get("CLAUDE_CONFIG_DIR", os.path.expanduser("~/.claude"))
target = os.path.join(config_dir, "settings.json")


def merge(dst, src):
    for key, value in src.items():
        if isinstance(value, dict) and isinstance(dst.get(key), dict):
            merge(dst[key], value)
        else:
            dst[key] = value
    return dst


with open(base_path) as fh:
    base = json.load(fh)
current = {}
if os.path.exists(target):
    if os.path.islink(target):
        sys.exit(f"{target} is a symlink; make it a regular file first")
    with open(target) as fh:
        current = json.load(fh)
merged = merge(json.loads(json.dumps(current)), base)
if merged == current:
    print(f"{target}: already up to date")
    sys.exit(0)
os.makedirs(config_dir, exist_ok=True)
if os.path.exists(target):
    backup_dir = os.path.join(config_dir, "backups")
    os.makedirs(backup_dir, exist_ok=True)
    shutil.copy2(target, os.path.join(backup_dir, f"settings.json.pre-dotfiles-{time.strftime('%Y%m%d%H%M%S')}"))
tmp = target + ".tmp"
with open(tmp, "w") as fh:
    json.dump(merged, fh, indent=2)
    fh.write("\n")
os.replace(tmp, target)
print(f"{target}: merged {', '.join(sorted(base))}")
