# Claude Code in dotfiles

`~/.claude` mixes files you write with state Claude Code generates, some of it secret. The pattern is: version only
what you author, deliver hooks and scripts as a plugin, and merge settings instead of symlinking them.

## What goes where

| In `~/.claude` | How | Why |
|---|---|---|
| `CLAUDE.md`, `agents/*.md`, `commands/*.md`, `output-styles/*.md`, `skills/<name>/` | **symlinked** from here, file by file | Authored config. Claude reads them but does not write them |
| hooks, helper scripts, CLIs Claude calls | **a plugin** in this directory (a local marketplace named `dotfiles`) | Paths resolve through `${CLAUDE_PLUGIN_ROOT}`, `bin/` is on Claude's PATH, and `/plugin` can toggle it. A local folder loads in place, so `git pull` updates it at the next session start or `/reload-plugins` |
| `settings.json` | **merged**: `settings.base.json` (portable keys) into the real file | Claude writes this file (`/config`, `/model`, `/plugin`, "always allow"). It also holds keys that must stay on the machine: `autoMode.environment` (read only from user or managed settings, and it describes your employer's infrastructure), per-machine permissions, and the marketplace's absolute path |
| `~/.claude.json`, `.credentials.json`, `projects/` (transcripts, auto memory), `history.jsonl`, `sessions/`, `session-env/`, `shell-snapshots/`, `file-history/`, `plans/`, `tasks/`, `todos/`, `backups/`, `cache/`, `plugins/` (installed state), `policy-limits*`, `remote-settings*`, `stats-cache.json`, `skills/synced/` | **never** | State, account data and secrets. Transcripts and history are plaintext and can contain anything you pasted |

This repo is public on GitHub. Before committing anything from `~/.claude`, check it for employer names, internal
hosts, file paths and tokens. Keep those in the machine's own `settings.json`, or in a `*.local` file that is never
committed.

## Install

`bootstrap.sh` runs `claude/install.sh`, which is safe to re-run. It:

1. links the authored files (any real file it replaces is kept as `*.bak`);
2. merges `settings.base.json` into `~/.claude/settings.json` (backup in `~/.claude/backups/`);
3. registers this directory as the plugin marketplace `dotfiles` and installs its plugins. If the clone has moved, it
   re-points the marketplace;
4. links `~/.local/bin/testgate`, writes `~/.config/testgate/config` from the template once, and suggests the
   zram/earlyoom script if the machine has no swap.
5. links `~/.local/bin/devclean`, writes `~/.config/devclean/config` from the template once, and enables its hourly
   systemd user timer. Set `DEVCLEAN_REPOS` in that file afterwards ([plugins/devclean](plugins/devclean/README.md#set-up-on-a-machine)).

## Add things

- **An agent, command or output style:** drop the `.md` file into `agents/`, `commands/` or `output-styles/` and
  re-run `install.sh`.
- **A skill:** add `skills/<name>/SKILL.md`.
- **A setting:** add the key to `settings.base.json`. Only portable keys belong there.
- **A hook or script:** add it to a plugin under `plugins/` and list the plugin in `.claude-plugin/marketplace.json`.
  Edits load at the next session start or `/reload-plugins`.

## Plugins

- [`plugins/testgate`](plugins/testgate/README.md): a machine-wide queue, memory cap and cleanup for heavy test and
  build commands across concurrent Claude Code sessions.
- [`plugins/devclean`](plugins/devclean/README.md): an hourly systemd user timer that deletes the build output of
  worktrees whose pull request merged, removes those worktrees a week later, and clears idle Claude scratchpads,
  unused docker volumes and oversized pip/npm caches.
