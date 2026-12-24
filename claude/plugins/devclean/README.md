# devclean

Gives back the disk that finished work leaves behind. Every git worktree carries its own `node_modules`, `.venv`
and `.next` (about 1 GB each), and Claude Code sessions keep repository copies in their scratchpads. With several
concurrent sessions and a worktree per pull request, a laptop disk fills up within weeks.

A systemd user timer runs `devclean` every hour. A pull request merged since the last pass is cleaned up within the
hour.

## What one pass does

1. **Worktrees whose pull request is merged** (only the checkouts listed in `DEVCLEAN_REPOS`; the GitHub
   repositories come from their remotes, through `gh`):
   - their **build output** (`DEVCLEAN_ARTIFACTS`, and only directories git ignores) is deleted as soon as the merge
     is seen;
   - the **worktree itself** is removed with `git worktree remove` `DEVCLEAN_REMOVE_AFTER_DAYS` (7) after the merge.
     Its branch is kept.

   A worktree counts as merged only when what it has checked out was merged. On a branch, it must be the pull
   request's own branch, at the merged head or behind it. Detached, it must be at the merged head or the merge
   commit, or be named `pr-<N>` after that pull request. A worktree is left alone when:
   - it has commits that were never in a merged pull request;
   - it has uncommitted changes (it is never removed; git refuses as well);
   - a process has it as its working directory;
   - it was committed to, checked out or rebuilt in the last `DEVCLEAN_QUIET_HOURS` (6);
   - it is locked (`git worktree lock`);
   - it is named `pr-<N>` but its HEAD is not what that pull request merged. Then only its build output goes.
2. **Claude Code scratchpads** (`<tmp>/claude-<uid>/s/<session>`) with no file changed for
   `DEVCLEAN_SCRATCH_IDLE_DAYS` (3).
3. **Temp paths** you list in `DEVCLEAN_TMP_GLOBS`, owned by you and older than `DEVCLEAN_TMP_AGE_DAYS`.
4. **Docker:** anonymous volumes no container uses, once they are a day old, and dangling images. Named volumes and
   containers are never touched.
5. **pip and npm caches** once one is above `DEVCLEAN_CACHE_MAX_GB` (5), unless pip or npm is running.

## Set up on a machine

**Needs:** `python3` (3.8+), `git`, and for the worktree step `gh` signed in to github.com with an account that can
read the repositories' pull requests (`gh auth status`). Docker is optional. The timer needs Linux with a systemd user
session; elsewhere, see the last step.

1. **Install.** It comes with the rest of the dotfiles:

   ```bash
   cd ~/dotfiles && ./bootstrap.sh       # a new machine: everything, devclean included
   ./claude/install.sh                   # a machine that already has the dotfiles: after `git pull`
   ```

   `claude/install.sh` links `~/.local/bin/devclean`, copies `config.example` to `~/.config/devclean/config` (once;
   an existing file is kept), links `devclean.service` and `devclean.timer` into `~/.config/systemd/user/` and enables
   the timer. It is safe to re-run.

2. **Point it at your checkouts.** Until `DEVCLEAN_REPOS` is set it cleans no worktrees (it still clears scratchpads,
   docker leftovers and oversized caches). In `~/.config/devclean/config`:

   ```bash
   DEVCLEAN_REPOS="~/src/project-a ~/src/project-b"    # main checkouts; their worktrees can live anywhere
   DEVCLEAN_TMP_GLOBS="/tmp/project-a-evidence.*"      # optional: a project's own temp folders
   ```

   Machine paths and project names go in that file, never in this repository (it is public).

3. **Check what it would do,** then let the timer run:

   ```bash
   devclean status                              # deletes nothing; lists every deletion and why things are kept
   systemctl --user list-timers devclean.timer  # next run
   ```

4. **No systemd user session** (macOS, WSL without systemd, a container): run it from cron instead, e.g.
   `crontab -e` and add `17 * * * * $HOME/.local/bin/devclean >> $HOME/.local/state/devclean/log 2>&1`.

5. **Remove it:** `systemctl --user disable --now devclean.timer`, then delete `~/.local/bin/devclean`,
   `~/.config/systemd/user/devclean.*` and `~/.config/devclean/`.

## Use

```bash
devclean status            # what a pass would delete now; deletes nothing
devclean                   # one pass now
devclean config            # effective settings
journalctl --user -u devclean -n 50    # what the timer did
systemctl --user list-timers devclean.timer
```

To keep a worktree past the cut-off: `git worktree lock <path>`. To stop the timer:
`systemctl --user disable --now devclean.timer`.

Settings live in `~/.config/devclean/config` (see `config.example`). Machine paths and project names belong there,
not in this repository.

The timer runs only while you are logged in (the user manager is not lingering), and catches up at the next login
(`Persistent=true`).
