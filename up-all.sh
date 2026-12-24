#!/usr/bin/env bash
# Linux/macOS twin of up-all.bat: start or restart the whole stack from the repo folder.
#   ./up-all.sh            bring up stopped containers, then restart all (picks up code changes)
#   ./up-all.sh --build    full rebuild (dependencies changed); with service names, only those
#   ./up-all.sh oracle …   restart only these services
# First install, repair or update: install.sh (it also creates the .env files and checks health).
set -euo pipefail
cd "$(dirname "$0")"
COMPOSE=(docker compose -f docker-compose.global.yml)
# Messages in the computer's language when Hestia has a catalog for it (same file as install.sh), else English.
LANG_CODE="$(printf '%s' "${HESTIA_LANG:-${LC_ALL:-${LC_MESSAGES:-${LANG:-en}}}}" | cut -c1-2 | tr '[:upper:]' '[:lower:]')"
TEXTS="Hestia-Shared/hestia_common/locales/$LANG_CODE/installer.tsv"
say() {
  local text="$1" found=""
  [ -f "$TEXTS" ] && found="$(awk -F '\t' -v k="$1" '$1 == k { print $2; exit }' "$TEXTS" 2>/dev/null || true)"
  [ -n "$found" ] && text="$found"
  printf '[Hestia] %s%s\n' "$text" "${2:-}"
}

if ! docker info >/dev/null 2>&1; then
  say "Docker is not answering: start it (sudo systemctl start docker, or Docker Desktop) and run again."
  exit 1
fi
if ! docker network inspect hestia_net >/dev/null 2>&1; then
  say "Creating the shared Docker network: hestia_net"
  docker network create hestia_net >/dev/null
fi

# As it was installed: the same project name (the folder may not be called «Hestia») and, for a release, its ready-made
# images. Without them this script would build every module here, and under another name find the containers' names taken.
hub_has() { docker inspect -f "$1" hestia_hub 2>/dev/null || true; }
if [ "$(hub_has '{{ index .Config.Labels "com.docker.compose.project.working_dir" }}')" = "$PWD" ]; then
  PROJECT="$(hub_has '{{ index .Config.Labels "com.docker.compose.project" }}')"
  [ -z "$PROJECT" ] || COMPOSE+=(-p "$PROJECT")
  IMAGE="$(hub_has '{{ .Config.Image }}')"
  case "$IMAGE" in *:hub-*)
    export HESTIA_IMAGES="${IMAGE%:hub-*}" HESTIA_VERSION="${IMAGE##*:hub-}"
    COMPOSE+=(-f docker-compose.images.yml) ;;
  esac
fi

# The modules of this machine: a satellite or a central home has only some; Telegram without its token only crashes.
services() {
  local skip="none"
  grep -Eq '^TELEGRAM_BOT_TOKEN=.+' Hestia-Telegram/app/.env 2>/dev/null || skip="telegram"
  case "$(sed -n 's/.*"role": *"\([a-z]*\)".*/\1/p' .hestia-install/hardware.json 2>/dev/null || true)" in
    satellite) printf '%s\n' hub echo metis ;;
    central) "${COMPOSE[@]}" config --services | grep -vxE "echo|metis|$skip" ;;
    *) "${COMPOSE[@]}" config --services | grep -vxE "$skip" ;;
  esac
}
up() {   # up [--build]: without the other modules on a satellite
  local extra=()
  grep -q '"role": *"satellite"' .hestia-install/hardware.json 2>/dev/null && extra=(--no-deps)
  # shellcheck disable=SC2046
  "${COMPOSE[@]}" up -d ${extra[@]+"${extra[@]}"} "$@" $(services)
}

case "${1:-}" in
  --build)
    shift
    say "FULL REBUILD (dependencies changed)..."
    find . -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
    if [ $# -gt 0 ]; then                  # named services are rebuilt alone, the others keep running
      "${COMPOSE[@]}" up -d --build "$@"
    else
      "${COMPOSE[@]}" down
      up --build
    fi
    ;;
  "")
    say "Bringing up the stopped containers..."
    up
    say "Restarting ALL services to pick up the code changes..."
    # shellcheck disable=SC2046
    "${COMPOSE[@]}" restart $(services)
    ;;
  *)
    say "Restarting: " "$*"
    "${COMPOSE[@]}" restart "$@"
    ;;
esac
