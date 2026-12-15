#!/bin/bash
# RIS private research and inference server on this Mac: launchd services and Tailscale Serve (TS07, TS08).
#
#   deploy/ris-service.sh release              copy the committed code (git HEAD) into var/deploy/releases/<commit>
#                                              and make it current (the services run this copy, never the work tree)
#   deploy/ris-service.sh install              release if needed, write ~/Library/LaunchAgents/com.ris.{server,llm}.plist
#                                              and load both (they start now and at every login)
#   deploy/ris-service.sh uninstall            unload and remove both services (code, data and Tailscale stay)
#   deploy/ris-service.sh start|stop|restart [server|llm|all]
#   deploy/ris-service.sh status               services, listeners, Tailscale Serve
#   deploy/ris-service.sh health               HTTP checks of every listener, the model and PostgreSQL
#   deploy/ris-service.sh logs [server|llm]    the last 60 lines
#   deploy/ris-service.sh rollback             make the previous release current and restart the server
#   deploy/ris-service.sh check                the access-control regression tests, against the current release
#   deploy/ris-service.sh serve-on             check, then Tailscale Serve (never Funnel):
#                                                https://<mac>.<tailnet>.ts.net/      -> 127.0.0.1:8771 (research)
#                                                https://<mac>.<tailnet>.ts.net:8443/ -> 127.0.0.1:8780 (inference)
#   deploy/ris-service.sh serve-off            remove those two Serve entries only (other Serve entries stay)
#
# No credentials are written anywhere by this script. RIS reads its own keys from the project's .env (gitignored);
# gateway API keys are created with: python -m ris.llm.gateway add-key <client> --save <file>
set -euo pipefail

PROJECT="$(cd "$(dirname "$0")/.." && pwd)"
VENV_BIN="$(cd "$PROJECT/../.venv-grounding/bin" && pwd)"
PY="$VENV_BIN/python"
AGENTS="$HOME/Library/LaunchAgents"
DOMAIN="gui/$(id -u)"
TS="/Applications/Tailscale.app/Contents/MacOS/Tailscale"
export TERM="${TERM:-xterm}"  # the app bundle's binary acts as the command-line tool only when TERM is set
command -v tailscale >/dev/null 2>&1 && [ ! -x "$TS" ] && TS="$(command -v tailscale)"
DEPLOY="$PROJECT/var/deploy"
SERVICES="server llm"

say() { printf '%s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }
targets() { case "${1:-all}" in all) echo "$SERVICES" ;; server|llm) echo "$1" ;; *) die "unknown service '$1'" ;; esac; }
loaded() { launchctl print "$DOMAIN/com.ris.$1" >/dev/null 2>&1; }

swap_current() {  # atomically point var/deploy/current at releases/<name>
  "$PY" -c 'import os, sys
cur, target = sys.argv[1], sys.argv[2]
if os.path.lexists(cur + ".tmp"): os.unlink(cur + ".tmp")
os.symlink(target, cur + ".tmp"); os.replace(cur + ".tmp", cur)' "$DEPLOY/current" "$1"
}

cmd_release() {
  local sha dest cur
  sha="$(git -C "$PROJECT" rev-parse --short=12 HEAD)"
  dest="$DEPLOY/releases/$sha"
  if [ ! -d "$dest" ]; then
    rm -rf "$dest.tmp" && mkdir -p "$dest.tmp"
    git -C "$PROJECT" archive HEAD src | tar -x -C "$dest.tmp"
    mv "$dest.tmp" "$dest"
  fi
  cur="$(readlink "$DEPLOY/current" 2>/dev/null || true)"
  if [ "$cur" != "releases/$sha" ]; then
    [ -n "$cur" ] && echo "$cur" > "$DEPLOY/previous"
    swap_current "releases/$sha"
  fi
  say "current release: $sha ($(git -C "$PROJECT" log -1 --format=%s HEAD | cut -c1-70))"
  if ! git -C "$PROJECT" diff --quiet HEAD -- src; then
    say "note: the work tree has uncommitted changes under src/; they are not in this release"
  fi
}

cmd_install() {
  [ -e "$DEPLOY/current" ] || cmd_release
  mkdir -p "$PROJECT/var/logs" "$AGENTS"
  local svc plist
  for svc in $SERVICES; do
    plist="$AGENTS/com.ris.$svc.plist"
    sed -e "s|@PYTHON@|$PY|g" -e "s|@PROJECT@|$PROJECT|g" -e "s|@VENV_BIN@|$VENV_BIN|g" \
      "$PROJECT/deploy/launchd/com.ris.$svc.plist.in" > "$plist.tmp"
    plutil -lint "$plist.tmp" >/dev/null || die "invalid plist for $svc"
    mv "$plist.tmp" "$plist"
    loaded "$svc" && launchctl bootout "$DOMAIN/com.ris.$svc" 2>/dev/null || true
    launchctl bootstrap "$DOMAIN" "$plist"
    say "loaded com.ris.$svc"
  done
}

cmd_uninstall() {
  local svc
  for svc in $SERVICES; do
    loaded "$svc" && launchctl bootout "$DOMAIN/com.ris.$svc" || true
    rm -f "$AGENTS/com.ris.$svc.plist"
    say "removed com.ris.$svc"
  done
}

cmd_start() { local s; for s in $(targets "${1:-all}"); do launchctl kickstart "$DOMAIN/com.ris.$s" && say "started $s"; done; }
cmd_stop() { local s; for s in $(targets "${1:-all}"); do launchctl kill SIGTERM "$DOMAIN/com.ris.$s" 2>/dev/null && say "stopping $s (graceful)" || say "$s is not running"; done; }
cmd_restart() { local s; for s in $(targets "${1:-all}"); do launchctl kickstart -k "$DOMAIN/com.ris.$s" && say "restarted $s"; done; }

cmd_status() {
  local svc
  for svc in $SERVICES; do
    if loaded "$svc"; then
      say "com.ris.$svc: $(launchctl print "$DOMAIN/com.ris.$svc" | awk -F' = ' '/^\tstate =|^\tpid =|last exit code =/ {gsub(/^[ \t]+/,"",$1); printf "%s=%s  ", $1, $2}')"
    else
      say "com.ris.$svc: not installed"
    fi
  done
  say "release: $(readlink "$DEPLOY/current" 2>/dev/null || echo none)"
  say "listeners (all must be 127.0.0.1):"
  lsof -nP -iTCP:8770 -iTCP:8771 -iTCP:8780 -iTCP:8090 -iTCP:54329 -sTCP:LISTEN 2>/dev/null | awk 'NR>1 {print "  " $1, $2, $9}' | sort -u
  [ -x "$TS" ] && { say "tailscale serve:"; "$TS" serve status 2>&1 | sed 's/^/  /'; }
}

http() { curl -s -o /dev/null -m "${3:-5}" -w '%{http_code}' ${2:+-H "$2"} "$1" || true; }

cmd_health() {
  local name ok=0
  name="$("$TS" status --json 2>/dev/null | "$PY" -c 'import json,sys; print((json.load(sys.stdin).get("Self") or {}).get("DNSName","").rstrip("."))' 2>/dev/null || true)"
  say "app 8770:               HTTP $(http http://127.0.0.1:8770/)"
  say "research gateway 8771:  HTTP $(http http://127.0.0.1:8771/ "Host: ${name:-localhost}")"
  say "  studio from gateway:  HTTP $(http http://127.0.0.1:8771/studio/ "Host: ${name:-localhost}") (must be 404)"
  say "inference gateway 8780: $(curl -s -m 5 http://127.0.0.1:8780/health || echo unreachable)"
  say "model engine 8090:      HTTP $(http http://127.0.0.1:8090/v1/models)"
  PYTHONPATH="$DEPLOY/current/src" RIS_REPO_ROOT="$PROJECT" RIS_DATA_DIR="$PROJECT/var" \
    "$PY" -c 'from ris.scimem import server; print("postgresql 54329:       " + ("running" if server.running() else "STOPPED"))'
  if [ -n "$name" ]; then
    say "via tailnet https://$name/:      HTTP $(http "https://$name/" "" 15)"
    say "via tailnet https://$name:8443/: $(curl -s -m 15 "https://$name:8443/health" || echo unreachable)"
  fi
  return $ok
}

cmd_logs() { tail -n 60 "$PROJECT/var/logs/${1:-server}.log"; }

cmd_rollback() {
  [ -f "$DEPLOY/previous" ] || die "no previous release recorded"
  local prev cur
  prev="$(cat "$DEPLOY/previous")"; cur="$(readlink "$DEPLOY/current")"
  [ -d "$DEPLOY/$prev" ] || die "previous release $prev is missing"
  swap_current "$prev" && echo "$cur" > "$DEPLOY/previous"
  say "current release: $prev (was $cur)"
  loaded server && cmd_restart server || true
}

cmd_check() {
  [ -e "$DEPLOY/current" ] || die "no release yet: run release first"
  say "access-control regression tests against $(readlink "$DEPLOY/current")"
  (cd "$PROJECT" && PYTHONPATH="$DEPLOY/current/src:$PROJECT" "$PY" -m pytest -q -p no:cacheprovider \
      -W ignore tests/test_tailnet_server.py)
}

cmd_serve_on() {
  [ -x "$TS" ] || die "Tailscale is not installed"
  cmd_check || die "regression checks failed: Tailscale Serve was not turned on"
  [ "$(http http://127.0.0.1:8771/studio/ "Host: localhost")" = 404 ] || die "the research gateway is not running (or exposes the Studio)"
  "$TS" serve --bg --https=443 http://127.0.0.1:8771
  "$TS" serve --bg --https=8443 http://127.0.0.1:8780
  "$TS" serve status
}

cmd_serve_off() {
  [ -x "$TS" ] || die "Tailscale is not installed"
  "$TS" serve --https=443 off 2>/dev/null || true
  "$TS" serve --https=8443 off 2>/dev/null || true
  "$TS" serve status
}

case "${1:-}" in
  release) cmd_release ;;
  install) cmd_install ;;
  uninstall) cmd_uninstall ;;
  start) cmd_start "${2:-all}" ;;
  stop) cmd_stop "${2:-all}" ;;
  restart) cmd_restart "${2:-all}" ;;
  status) cmd_status ;;
  health) cmd_health ;;
  logs) cmd_logs "${2:-server}" ;;
  rollback) cmd_rollback ;;
  check) cmd_check ;;
  serve-on) cmd_serve_on ;;
  serve-off) cmd_serve_off ;;
  *) sed -n '2,24p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
