#!/usr/bin/env bash
# System-level freeze protection. testgate only contains commands that go through it; this protects everything.
# Run it yourself after reading it:   sudo <dotfiles>/claude/plugins/testgate/system/install-system-guards.sh
#
# Debian/Ubuntu (apt). Skip on machines that already have swap and an OOM daemon (Fedora: systemd-oomd + zram by default).
# 1. zram swap (compressed swap in RAM, zstd, up to 50% of RAM). Needs no disk (unlike a swap file, which also needs
#    special handling on btrfs). Cold pages get compressed (often 3:1), so the kernel has somewhere to put anonymous
#    memory instead of evicting the desktop's executable pages: without swap, a memory-hungry test run makes the
#    desktop thrash for minutes instead of one process being killed.
# 2. earlyoom: kills the largest process (preferring test runners, node, postgres; never the desktop, a terminal or
#    Claude) when available memory AND swap both fall below 5%, seconds before the kernel would start thrashing.
set -euo pipefail
[[ $EUID == 0 ]] || { echo "run with sudo" >&2; exit 1; }

apt-get update -qq
apt-get install -y zram-tools earlyoom

# zram-tools (Ubuntu 22.04) reads /etc/default/zramswap
cp -n /etc/default/zramswap /etc/default/zramswap.orig 2>/dev/null || true
cat >/etc/default/zramswap <<'EOF'
ALGO=zstd
PERCENT=50
PRIORITY=100
EOF
systemctl restart zramswap

# Use zram before evicting file pages, which is what keeps a desktop usable under pressure
cat >/etc/sysctl.d/99-zram-desktop.conf <<'EOF'
vm.swappiness=150
vm.page-cluster=0
EOF
sysctl --system >/dev/null

cp -n /etc/default/earlyoom /etc/default/earlyoom.orig 2>/dev/null || true
cat >/etc/default/earlyoom <<'EOF'
EARLYOOM_ARGS="-r 3600 -m 5 -s 5 -n --prefer '(^|/)(pytest|py\.test|python3?(\.[0-9]+)?|node|vitest|postgres|java)$' --avoid '(^|/)(init|systemd.*|Xorg|Xwayland|gnome-shell|gdm.*|gnome-terminal-|sshd|dockerd|containerd|claude)$'"
EOF
systemctl enable --now earlyoom
systemctl restart earlyoom

echo; swapon --show; echo; systemctl --no-pager --lines=3 status earlyoom | head -5
