#!/usr/bin/env bash
# claude/install.sh: Claude Code part of the dotfiles (run by bootstrap.sh; safe to re-run).
#   1. symlink authored files (agents/*.md, commands/*.md, skills/*/, CLAUDE.md) into ~/.claude
#   2. merge settings.base.json into ~/.claude/settings.json (kept a real file: Claude writes to it)
#   3. register this directory as the local plugin marketplace "dotfiles" and install its plugins (loaded in place,
#      so a `git pull` here updates them at the next session start or /reload-plugins)
#   4. testgate: CLI on PATH for your terminals too, ~/.config/testgate/config from the template once
#   5. devclean: CLI on PATH, ~/.config/devclean/config from the template once, hourly systemd user timer (Linux)
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLAUDE_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
info() { echo -e "${GREEN}[dotfiles/claude]${NC} $*"; }
warn() { echo -e "${YELLOW}[dotfiles/claude]${NC} $*"; }

link() {  # source, target: back up a real file once, then symlink
  local src=$1 dst=$2
  mkdir -p "$(dirname "$dst")"
  if [[ -e $dst && ! -L $dst ]]; then mv "$dst" "$dst.bak"; warn "  $dst existed: moved to $dst.bak"; fi
  ln -sfn "$src" "$dst"
}

# 1. authored files
info "Linking authored Claude Code files into $CLAUDE_DIR..."
[[ -f $DIR/CLAUDE.md ]] && link "$DIR/CLAUDE.md" "$CLAUDE_DIR/CLAUDE.md"
for kind in agents commands output-styles; do
  for f in "$DIR/$kind"/*.md; do [[ -f $f ]] && link "$f" "$CLAUDE_DIR/$kind/$(basename "$f")"; done
done
for d in "$DIR/skills"/*/; do [[ -d $d ]] && link "${d%/}" "$CLAUDE_DIR/skills/$(basename "$d")"; done

# 2. settings
info "Merging settings.base.json into $CLAUDE_DIR/settings.json..."
python3 "$DIR/merge-settings.py"

# 3. plugins
if command -v claude >/dev/null; then
  registered=$(python3 -c 'import json,sys
try: print(json.load(open(sys.argv[1])).get("extraKnownMarketplaces",{}).get("dotfiles",{}).get("source",{}).get("path",""))
except Exception: print("")' "$CLAUDE_DIR/settings.json")
  if [[ -n $registered && $registered != "$DIR" ]]; then
    warn "Marketplace 'dotfiles' points at $registered (the clone moved): re-registering it here."
    claude plugin marketplace remove dotfiles >/dev/null 2>&1 || true
  fi
  if claude plugin marketplace list 2>/dev/null | grep -qF "($DIR)"; then
    info "Marketplace 'dotfiles' already registered."
  else
    info "Registering $DIR as the local plugin marketplace 'dotfiles'..."
    claude plugin marketplace add "$DIR"
  fi
  for p in $(python3 -c 'import json,sys; print(" ".join(p["name"] for p in json.load(open(sys.argv[1]))["plugins"]))' \
      "$DIR/.claude-plugin/marketplace.json"); do
    info "Installing plugin $p@dotfiles..."
    claude plugin install "$p@dotfiles" || warn "  could not install $p@dotfiles (already installed?)"
  done
else
  warn "claude not on PATH: install Claude Code, then re-run $DIR/install.sh"
fi

# 4. testgate
info "Linking ~/.local/bin/testgate..."
mkdir -p "$HOME/.local/bin"
ln -sfn "$DIR/plugins/testgate/bin/testgate" "$HOME/.local/bin/testgate"
conf="${XDG_CONFIG_HOME:-$HOME/.config}/testgate/config"
if [[ ! -f $conf ]]; then
  mkdir -p "$(dirname "$conf")"
  cp "$DIR/plugins/testgate/config.example" "$conf"
  info "  Wrote $conf from the template (defaults are sized from this machine; edit for project runners)."
fi
"$DIR/plugins/testgate/bin/testgate" config | sed 's/^/  /'
if [[ $(uname -s) == Linux ]] && ! swapon --show 2>/dev/null | grep -q . ; then
  warn "This machine has no swap: a memory spike freezes the desktop instead of killing one process. Review, then run:"
  warn "  sudo $DIR/plugins/testgate/system/install-system-guards.sh   (zram swap + earlyoom, Debian/Ubuntu)"
fi

# 5. devclean
info "Linking ~/.local/bin/devclean..."
ln -sfn "$DIR/plugins/devclean/bin/devclean" "$HOME/.local/bin/devclean"
conf="${XDG_CONFIG_HOME:-$HOME/.config}/devclean/config"
if [[ ! -f $conf ]]; then
  mkdir -p "$(dirname "$conf")"
  cp "$DIR/plugins/devclean/config.example" "$conf"
  warn "  Wrote $conf from the template: set DEVCLEAN_REPOS there, or devclean cleans no worktrees."
fi
if [[ $(uname -s) == Linux ]] && systemctl --user show-environment >/dev/null 2>&1; then
  units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
  mkdir -p "$units"
  for u in devclean.service devclean.timer; do ln -sfn "$DIR/plugins/devclean/system/$u" "$units/$u"; done
  systemctl --user daemon-reload
  systemctl --user enable --now devclean.timer >/dev/null 2>&1 && info "  devclean.timer enabled (hourly)." \
    || warn "  could not enable devclean.timer"
else
  warn "No systemd user session: run 'devclean' from cron or by hand."
fi
