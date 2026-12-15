#!/bin/bash
# Bring the RIS server back by itself after a power cut (Mac mini).
#
#   deploy/power-recovery.sh status            what happens after a power cut, step by step (no password needed)
#   sudo deploy/power-recovery.sh enable       turn on what is missing (asks for this user's login password once)
#   sudo deploy/power-recovery.sh disable      turn automatic login off again (power settings stay)
#
# The chain after power returns:
#   1. the Mac starts by itself                      pmset autorestart 1
#   2. this user is logged in automatically          sysadminctl -autologin (needs FileVault off)
#   3. at login: Tailscale (login item), com.ris.server and com.ris.llm (launchd agents, RunAtLoad), and the
#      Expansion drive is mounted
#   4. the Mac stays awake to serve                   pmset sleep 0, disksleep 0 (display sleep is unaffected)
#   5. Tailscale Serve keeps its configuration across restarts; the services restart after any crash
#
# Security: automatic login means anyone with physical access to the Mac gets this user's session after a restart.
# Keep the Mac somewhere physically secure, or leave automatic login off and log in after a power cut yourself.
set -uo pipefail

USER_NAME="${SUDO_USER:-$(id -un)}"
USER_ID="$(id -u "$USER_NAME")"
TS="/Applications/Tailscale.app/Contents/MacOS/Tailscale"
ok() { printf '  [ok]   %s\n' "$*"; }
no() { printf '  [MISS] %s\n' "$*"; MISSING=1; }

status() {
  MISSING=0
  echo "After a power cut, for user $USER_NAME:"
  [ "$(pmset -g | awk '$1=="autorestart"{print $2}')" = 1 ] && ok "1. the Mac starts by itself (autorestart)" \
    || no "1. the Mac does not start by itself after a power failure"
  if fdesetup status | grep -q "On"; then
    no "2. FileVault is on: automatic login is impossible; someone must unlock the Mac after each power cut"
  elif [ "$(defaults read /Library/Preferences/com.apple.loginwindow autoLoginUser 2>/dev/null)" = "$USER_NAME" ]; then
    ok "2. $USER_NAME is logged in automatically"
  else
    no "2. no automatic login: the Mac waits at the login screen, so nothing below starts"
  fi
  for svc in server llm; do
    if [ -f "/Users/$USER_NAME/Library/LaunchAgents/com.ris.$svc.plist" ]; then
      ok "3. com.ris.$svc starts at login and restarts after a crash"
    else
      no "3. com.ris.$svc is not installed (deploy/ris-service.sh install)"
    fi
  done
  defaults read "/Users/$USER_NAME/Library/Preferences/io.tailscale.ipn.macsys" TailscaleStartOnLogin 2>/dev/null | grep -q 1 \
    && ok "3. Tailscale starts at login" || no "3. Tailscale does not start at login (Tailscale menu: Settings, Start on login)"
  [ "$(pmset -g | awk '$1=="sleep"{print $2}')" = 0 ] && ok "4. the Mac never sleeps" \
    || no "4. the Mac may sleep after $(pmset -g | awk '$1=="sleep"{print $2}') minute(s) idle and drop off the tailnet"
  if [ -x "$TS" ] && TERM=xterm "$TS" serve status 2>/dev/null | grep -q "127.0.0.1:8771"; then
    ok "5. Tailscale Serve forwards https 443 and 8443 (kept across restarts)"
  else
    no "5. Tailscale Serve is not configured (deploy/ris-service.sh serve-on)"
  fi
  [ "$MISSING" = 0 ] && echo "Everything is in place." || echo "Missing steps above: run  sudo $0 enable  (and the commands named)."
}

need_root() { [ "$(id -u)" = 0 ] || { echo "run with sudo: sudo $0 $1"; exit 1; }; }

enable() {
  need_root enable
  pmset -a autorestart 1 sleep 0 disksleep 0 womp 1
  echo "power: starts after a power failure, never sleeps, wakes for network access"
  if fdesetup status | grep -q "On"; then
    echo "FileVault is on: automatic login is not possible. Turn FileVault off first, or log in after power cuts."
  else
    echo "automatic login for $USER_NAME: enter $USER_NAME's login password when asked"
    sysadminctl -autologin set -userName "$USER_NAME" -password - || echo "automatic login was not changed"
  fi
  status
}

disable() {
  need_root disable
  sysadminctl -autologin off && echo "automatic login is off (power settings unchanged)"
  status
}

case "${1:-status}" in
  status) status ;;
  enable) enable ;;
  disable) disable ;;
  *) sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
