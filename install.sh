#!/usr/bin/env bash
# Hestia installer for Linux (main target) and macOS (only the simple path: Homebrew + Docker Desktop).
# Written for bash 3.2 too (macOS): no mapfile, no ${var,,}, empty arrays expanded with ${a[@]+"${a[@]}"}, and
# ${VAR} in braces before a non-ASCII character (3.2 glues the first UTF-8 byte to the name).
#
#   curl -fsSL https://raw.githubusercontent.com/SaibboRiginal/Hestia/main/install.sh | bash
#   bash install.sh [--dir PATH] [--channel stable|latest] [--update] [--uninstall [--purge]] [--dry-run]
#   bash install.sh --join CODE --central IP        this machine becomes a satellite of the central one
#   bash install.sh --role all|central|satellite
#
# Launched by a person it opens a page (installer/page.html, served by installer/server.py) that asks everything and runs
# this same script again with the answers; the terminal asks only the password. Options, --no-browser, or no terminal:
# the questions are not asked and everything is told here (SPEC docs/work/2027-01-01-everything-from-the-page 3.2).
#
# Every step checks before acting, retries (2/4/8 s), has a fallback, and records where it got to: running the same
# command again resumes or repairs. When it truly cannot go on it stops with one sentence saying what to do.
# It never prints or logs secrets, never overwrites an existing .env value (only the machine link keys HUB_UPSTREAM_URL,
# HUB_NODE_TOKEN, HUB_NODE_ADDRESS, on --join or a role change), never deletes data without --purge.
# SPEC: docs/work/2026-10-30-one-click-setup
set -Eeuo pipefail

HESTIA_REPO_URL="${HESTIA_REPO_URL:-https://github.com/SaibboRiginal/Hestia.git}"
HESTIA_RAW_URL="${HESTIA_RAW_URL:-https://raw.githubusercontent.com/SaibboRiginal/Hestia/main}"   # language catalogs
HESTIA_TARBALL_URL="${HESTIA_TARBALL_URL:-https://codeload.github.com/SaibboRiginal/Hestia/tar.gz/refs/heads/main}"
# Folder: where it is launched. A Hestia folder (it has docker-compose.global.yml) is used as it is, otherwise Hestia
# goes in a «Hestia» folder inside it; from / or a system folder, ~/Hestia instead. --dir / HESTIA_DIR win.
default_dir() {
  local here; here="$(pwd -P 2>/dev/null || pwd)"
  if [ -f "$here/docker-compose.global.yml" ]; then printf '%s' "$here"; return; fi
  case "$here" in /|/bin*|/sbin*|/usr*|/etc*|/var*|/opt*|/System*|/Library*|/private*|/tmp|/root) [ "$here" = "$HOME" ] || { printf '%s' "$HOME/Hestia"; return; } ;; esac
  printf '%s' "$here/Hestia"
}
HESTIA_DIR="${HESTIA_DIR:-$(default_dir)}"
CHANNEL="${HESTIA_CHANNEL:-}"   # empty = as the folder is now (resolve_channel), stable for a new one
ACTION="install"
RAM_GB=0
FREE_GB=0
PURGE=0
WIPE_DOWNLOADS=0   # --downloads, with --uninstall --purge: also what was downloaded
DRY_RUN=0
OPEN_BROWSER=1
WEBUI_URL="http://localhost:19015"
SETUP_URL="$WEBUI_URL/setup"
HUB_URL="http://localhost:19001"
PROJECT="hestia"
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/hestia-install"
LOG_FILE="$STATE_DIR/install.log"
NOW_FILE="$STATE_DIR/now"          # the step on the screen, read by still_there
PULL_FILE="$STATE_DIR/pull"        # what the download of the modules has said so far
# Linux: the one folder of what Hestia downloads (Ollama's models, voices, the newer Claude program). It is outside
# Hestia's folder on purpose: removing Hestia keeps it, and the next install finds everything there.
DOWNLOADS_DIR="${HESTIA_DOWNLOADS_DIR:-/var/lib/hestia-downloads}"
STATE_FILE="$STATE_DIR/state"
SUDO=""
DOCKER=(docker)
OS=""
PKG=""
VERSION_TAG=""
PAGE=auto          # the page that asks and tells; no = everything in the terminal
PAGE_DIR="${HESTIA_PAGE_DIR:-}"   # set by the page for the run it launches: what happens is written there (tell)
PAGE_PORT="${HESTIA_PAGE_PORT:-19099}"
MODELS=""          # none = no program for local models on this computer
CORE_SERVICES="archive hub themis oracle hermes hephaestus mcp webui hecate echo telegram"   # enough to talk and to finish the setup
GPU=auto           # --gpu yes|no: decides instead of looking for a graphics card
TEST_REF=""         # --test: the branch of a version still being tried; its images are <service>-test
NOTES=()
ROLE=""            # all (one machine) · central (always on, no heavy modules) · satellite (voice + training near a GPU)
JOIN_CODE=""
CENTRAL_URL=""
LAN_IP=""
SATELLITE_SERVICES="hub echo metis"
HEAVY_SERVICES="metis"          # the voice weighs about 110 MB until a local model is used: it stays, with the cloud or a light voice

# ── language ───────────────────────────────────────────────────────────────────────────────────────────────────
# Messages are English, in the language of the computer (or --lang / HESTIA_LANG) when Hestia has a catalog for it:
# Hestia-Shared/hestia_common/locales/<code>/installer.tsv, one line «English<TAB>translation», values as {0} {1}.
# It is read next to this script, else downloaded from the same repository; no catalog → English. A new language =
# one new file, no change here. Every message is written "$(t "english {0}" "$value")".
detect_lang() {
  local l="${HESTIA_LANG:-${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}}"
  if [ -z "$l" ] || [ "$l" = C ] || [ "$l" = POSIX ] || [ "${l#C.}" != "$l" ]; then
    l="$(defaults read -g AppleLocale 2>/dev/null || true)"
  fi
  lang_code "$l"
}
lang_code() {
  local c
  c="$(printf '%s' "$1" | cut -c1-2 | tr '[:upper:]' '[:lower:]')"
  case "$c" in [a-z][a-z]) printf '%s' "$c" ;; *) printf en ;; esac
}
UI_LANG="$(detect_lang)"
TR_FILE=""
load_texts() {
  TR_FILE=""
  [ "$UI_LANG" = en ] && return 0
  local rel="Hestia-Shared/hestia_common/locales/$UI_LANG/installer.tsv" here
  here="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
  if [ -n "$here" ] && [ -f "$here/$rel" ]; then TR_FILE="$here/$rel"; return 0; fi
  if [ -f "$PWD/$rel" ]; then TR_FILE="$PWD/$rel"; return 0; fi   # piped from a copy of the repository
  TR_FILE="${TMPDIR:-/tmp}/hestia-installer-$UI_LANG-$$.tsv"
  if ! curl -fsSL --max-time 10 -o "$TR_FILE" "$HESTIA_RAW_URL/$rel" 2>/dev/null; then
    rm -f "$TR_FILE"; TR_FILE=""   # [🔄] no catalog for this language or no network yet: English
  fi
}
t() {
  local text="$1" found="" i=0 v
  shift
  if [ -n "$TR_FILE" ]; then
    found="$(awk -F '\t' -v k="$text" '$1 == k { print $2; exit }' "$TR_FILE" 2>/dev/null || true)"
    [ -n "$found" ] && text="$found"
  fi
  for v in "$@"; do text="${text//\{$i\}/$v}"; i=$((i + 1)); done
  printf '%s' "$text"
}

# ── output ─────────────────────────────────────────────────────────────────────────────────────────────────────
say()  { printf '\033[1;33m[Hestia]\033[0m %s\n' "$*"; log "say msg=\"$*\""; now "$*"; }
ok()   { printf '\033[1;32m[Hestia]\033[0m %s\n' "$*"; log "ok msg=\"$*\""; now "$*"; }
now()  { printf '%s\n%s\n' "$RANDOM$RANDOM" "$*" > "$NOW_FILE" 2>/dev/null || true; }   # "" = silent (a question is open)
note() { NOTES+=("$*"); }
log()  { mkdir -p "$STATE_DIR" 2>/dev/null && printf '%s event=%s\n' "$(date -u +%FT%TZ)" "$*" >> "$LOG_FILE" || true; }

# The screen never stands still: when a step has said nothing new for 20 seconds a line says which one is running, for how
# long, and how far a download is. One helper for every step, from the beginning to the end.
STILL_PID=""
still_there() {
  [ "$DRY_RUN" = 0 ] || return 0
  (
    set +e; trap - ERR EXIT
    last="" waited=0
    while sleep 5 >/dev/null 2>&1; do
      kill -0 $$ 2>/dev/null || exit 0
      { read -r id; read -r step; } < "$NOW_FILE" 2>/dev/null || continue
      if [ "$id" != "$last" ]; then last="$id"; waited=0; continue; fi
      waited=$((waited + 5))
      { [ -n "$step" ] && [ $((waited % 20)) = 0 ]; } || continue
      # sudo may be waiting for the password: a line here would hide its question.
      if pgrep -x sudo >/dev/null 2>&1 && ! sudo -n true 2>/dev/null; then continue; fi
      printf '         %s\n' "$(t "…{0} min {1} s: {2}" "$((waited / 60))" "$((waited % 60))" "$(how_far "$step")")"
    done
  ) </dev/null &
  STILL_PID=$!
  trap 'kill "$STILL_PID" 2>/dev/null || true' EXIT
}

how_far() {  # how_far <step>: the numbers of the download that is running, or the step itself
  local mb count disk
  if [ -f "$PULL_FILE" ]; then
    mb="$(awk '/ Downloading/ && match($0, /[0-9.]+[kMG]?B/) { v = substr($0, RSTART, RLENGTH); u = 1e-6
        if (v ~ /kB/) u = 0.001; else if (v ~ /MB/) u = 1; else if (v ~ /GB/) u = 1000
        got[$1] = v * u } END { for (l in got) sum += got[l]; printf "%d", sum }' "$PULL_FILE" 2>/dev/null)"
    count="$(sed -n 's/^count //p' "$PULL_FILE" 2>/dev/null | tail -n 1)"; count="${count:-0 0 0}"
    disk="$(docker_free_mb)"; disk=$(( (${count##* } - disk) / 100 )); [ "$disk" -ge 0 ] || disk=0
    count="${count% *}"
    t "{0} of {1} modules ready, {2} MB downloaded, {3} GB written on the disk" "${count% *}" "${count#* }" "${mb:-0}" "$((disk / 10)).$((disk % 10))"
  elif [ -f "$NOW_FILE.ollama" ]; then
    t "downloading Ollama, {0} MB on the disk so far" "$(du -sm /usr/local/lib/ollama 2>/dev/null | cut -f1 || true)"
  else
    printf '%s' "$1"
  fi
}

# tell <what> <value>: one line for the page that launched this run. Without a page it does nothing.
tell() { [ -z "$PAGE_DIR" ] || printf '%s\t%s\n' "$1" "$(printf '%s' "${2:-}" | tr '\t\n' '  ')" >> "$PAGE_DIR/told"; }
step() { tell step "$1"; }

# no_internet: the page tries again by itself.
no_internet() { tell fix internet; fail "$(t "I cannot reach github.com: check the internet connection.")"; }
online() { curl -fsS --max-time 15 -o /dev/null "${HESTIA_REPO_URL%.git}.git/info/refs?service=git-upload-pack"; }

fail() {
  tell problem "$1"
  printf '\n\033[1;31m[Hestia] %s\033[0m %s\n' "$(t "I stopped:")" "$1"
  printf '         %s\n' "$(t "Run the same command again when done: I pick up from here.")"
  printf '         %s %s\n' "$(t "Details:")" "$LOG_FILE"
  log "install_failed reason=\"$1\""
  exit 1
}

trap 'log "[🔄] unexpected_error line=$LINENO cmd=\"$BASH_COMMAND\""' ERR

usage() {
  cat <<'TXT'
Hestia installer (Linux, macOS)
  --dir PATH            install folder (default: where you launch it; a Hestia folder is used as it is)
  --channel stable      latest release, ready-made images (default for a new install; a re-run keeps yours)
  --channel latest      latest code on main, built here
  --test BRANCH         a version still being tried, with its ready-made images (before a release)
  --lang CODE           language of the messages, e.g. en, it (default: the computer's)
  --update / --repair   same as no option: resume, repair, update
  --uninstall [--purge] stop Hestia (data kept); --purge also deletes data after typing DELETE (the word in your language)
                        what was downloaded stays for the next install; add --downloads to delete that too
  --dry-run             only print what it would do
  --no-browser          do not open the browser at the end
  --role all            everything on this machine (default)
  --role central        always-on home, e.g. Raspberry Pi: everything but training
  --role satellite      voice and training here, near the graphics card; the rest stays on the central one
  --models none         no program for local models on this computer: only online services
  --no-page             everything in this terminal, without the page that asks
  --gpu yes|no          use the graphics card for the models, or not (default: found by itself; Linux)
  --join CODE --central IP   link this machine as a satellite (code from System -> Machines on the central one)
TXT
  exit 0
}

# ── helpers ────────────────────────────────────────────────────────────────────────────────────────────────────
run() {  # run a command (array form); in --dry-run only print it
  if [ "$DRY_RUN" = 1 ]; then printf '  [dry-run] %s\n' "$*"; return 0; fi
  log "run cmd=\"$*\""
  "$@" >> "$LOG_FILE" 2>&1
}

run_sh() {  # run a shell string (pipes); in --dry-run only print it
  if [ "$DRY_RUN" = 1 ]; then printf '  [dry-run] %s\n' "$1"; return 0; fi
  log "run_sh cmd=\"$1\""
  bash -c "$1" >> "$LOG_FILE" 2>&1
}

retry() {  # retry <what> <cmd...>: 3 tries, backoff 2/4/8 s
  local what="$1"; shift
  local delay=2 i
  for i in 1 2 3; do
    if "$@"; then return 0; fi
    [ "$i" = 3 ] && break
    log "[🔄] retry what=\"$what\" attempt=$i next_in=${delay}s"
    say "$(t "{0}: did not work, retrying in {1}s…" "$what" "${delay}")"
    sleep "$delay"; delay=$((delay * 2))
  done
  return 1
}

hestia_images() { dk images --format '{{.Repository}}:{{.Tag}}' 2>/dev/null | { grep -E "^${HESTIA_IMAGES:-ghcr.io/saibboriginal/hestia}:|^hestia-[a-z]+:" || true; }; }

has() { command -v "$1" >/dev/null 2>&1; }
has_tty() { (: < /dev/tty) 2>/dev/null; }   # someone to ask: the file is always there, a terminal behind it is not

state_done() { [ -f "$STATE_FILE" ] && grep -qx "$1" "$STATE_FILE"; }
state_mark() { [ "$DRY_RUN" = 1 ] && return 0; mkdir -p "$STATE_DIR"; state_done "$1" || echo "$1" >> "$STATE_FILE"; }

dk() { "${DOCKER[@]}" "$@"; }
compose() {
  local files=(-f docker-compose.global.yml) version="${VERSION_TAG#v}" cmd=("${DOCKER[@]}")
  if [ -n "$VERSION_TAG" ] && [ -f "$HESTIA_DIR/docker-compose.images.yml" ]; then files+=(-f docker-compose.images.yml); fi
  # sudo drops the environment: pass the version explicitly.
  [ "${cmd[0]}" = sudo ] && cmd=(sudo env "HESTIA_VERSION=$version" docker)
  (cd "$HESTIA_DIR" && HESTIA_VERSION="$version" "${cmd[@]}" compose -p "$PROJECT" "${files[@]}" "$@")
}

# ── 0. preflight ───────────────────────────────────────────────────────────────────────────────────────────────
detect_os() {
  case "$(uname -s)" in
    Linux)  OS=linux ;;
    Darwin) OS=mac ;;
    *) fail "$(t "this installer is for Linux and macOS. On Windows use Install-Hestia.cmd (or install.ps1).")" ;;
  esac
  if [ "$(id -u)" != 0 ]; then
    has sudo || [ "$OS" = mac ] || fail "$(t "'sudo' is needed (or run as root).")"
    SUDO="sudo"
  fi
  if [ "$OS" = linux ]; then
    if has apt-get; then PKG=apt; elif has dnf; then PKG=dnf; elif has yum; then PKG=yum
    elif has pacman; then PKG=pacman; elif has zypper; then PKG=zypper; elif has apk; then PKG=apk; fi
  else
    has brew && PKG=brew
  fi
  log "os os=$OS arch=$(uname -m) pkg=${PKG:-none}"
}

# A computer just turned on often updates itself in the background, and only one program at a time may install packages:
# wait for it (at most 20 minutes) instead of failing. ``/proc/locks`` shows who holds apt's files without being root.
apt_busy() {
  local file id
  for file in /var/lib/dpkg/lock-frontend /var/lib/dpkg/lock /var/lib/apt/lists/lock /var/cache/apt/archives/lock; do
    id="$(stat -c %i "$file" 2>/dev/null)" || continue
    grep -Eq "WRITE [0-9-]+ [0-9a-f]+:[0-9a-f]+:$id " /proc/locks 2>/dev/null && return 0
  done
  return 1
}

APT_WAIT=(-o DPkg::Lock::Timeout=600)   # and if it starts again between the check and our turn
wait_apt() {
  local waited=0
  { [ "$PKG" = apt ] && [ "$DRY_RUN" = 0 ]; } || return 0
  while apt_busy; do
    [ "$waited" -ge 1200 ] && { log "[🔄] apt_still_busy waited=${waited}s"; return 0; }
    [ $((waited % 60)) = 0 ] && say "$(t "The computer is updating itself: I wait for it to finish, then I go on…")"
    sleep 5; waited=$((waited + 5))
  done
}

# «The password at most once»: sudo forgets it after about 15 minutes, and a download can be longer. Until the end it is
# renewed every minute; before he has typed it this does nothing.
keep_sudo() {
  { [ -n "$SUDO" ] && [ "$DRY_RUN" = 0 ]; } || return 0
  (while sleep 50; do kill -0 $$ 2>/dev/null || exit 0; sudo -n -v || true; done) >/dev/null 2>&1 </dev/null &
}

pkg_install() {  # pkg_install <package...>
  wait_apt
  case "$PKG" in
    apt)    run $SUDO apt-get "${APT_WAIT[@]}" update -qq \
              && run $SUDO env DEBIAN_FRONTEND=noninteractive apt-get "${APT_WAIT[@]}" install -y -qq "$@" ;;
    dnf)    run $SUDO dnf install -y -q "$@" ;;
    yum)    run $SUDO yum install -y -q "$@" ;;
    pacman) run $SUDO pacman -Sy --noconfirm --needed "$@" ;;
    zypper) run $SUDO zypper --non-interactive install "$@" ;;
    apk)    run $SUDO apk add --no-cache "$@" ;;
    brew)   run brew install "$@" ;;
    *) return 1 ;;
  esac
}

preflight() {
  say "$(t "Checking the computer…")"
  local parent
  if [ "$OS" = linux ]; then
    # Rounded up: the system keeps a part for itself, and a computer sold with 4 GB says 3.7.
    RAM_GB=$(( ($(awk '/MemTotal/ {print $2}' /proc/meminfo) + 1048575) / 1048576 ))
  else
    RAM_GB=$(( $(sysctl -n hw.memsize) / 1024 / 1024 / 1024 ))
  fi
  parent="$HESTIA_DIR"; while [ ! -d "$parent" ]; do parent="$(dirname "$parent")"; done
  FREE_GB=$(( $(df -Pk "$parent" | awk 'NR==2 {print $4}') / 1024 / 1024 ))
  log "preflight ram_gb=$RAM_GB free_gb=$FREE_GB"
  [ "$RAM_GB" -lt 8 ] && note "$(t "You have {0} GB of RAM: Hestia works, but local models need at least 16. Use cloud models." "${RAM_GB}")"
  # Once Hestia runs here its modules are already on the disk: an update or a repair needs at most the new ones.
  # An always-on small home has no training module: about 9 GB in all, and a 32 GB microSD is enough.
  local need=20
  { [ "$ROLE" = central ] || [ "$ACTION" = prepare ]; } && need=14
  grep -qx healthy "$STATE_FILE" 2>/dev/null && [ -f "$HESTIA_DIR/docker-compose.global.yml" ] && need=8
  # The modules of a Hestia removed earlier are still on the disk: they are used again.
  if [ "$need" != 8 ] && has docker && docker_ready && [ "$(hestia_images | grep -c .)" -ge 20 ]; then need=8; fi
  if [ "$FREE_GB" -lt "$need" ]; then
    if [ "$need" = 8 ]; then fail "$(t "at least {0} GB free are needed on {1} to update, there are {2}. Free some space." "$need" "$parent" "${FREE_GB}")"; fi
    fail "$(t "at least {0} GB free (better 30) are needed on {1}, there are {2}. Free some space." "$need" "$parent" "${FREE_GB}")"
  fi
  has curl || pkg_install curl || fail "$(t "'curl' is missing and I cannot install it.")"
  retry "$(t "Internet connection")" online || no_internet
  if [ "$OS" = linux ] && [ "$(uname -m)" = x86_64 ] && ! grep -Eq 'vmx|svm|hypervisor' /proc/cpuinfo; then
    note "$(t "Virtualization does not look on in the BIOS: Docker usually does not need it on Linux, but if something does not start, turn it on.")"
  fi
}

# A busy port is named with what holds it. Another Hestia (its containers, from another folder or an older install)
# is offered to be stopped, so the user never hunts for it; any other program is named so they know what to close.
port_holder() {   # prints «container:<name>» or «program:<name>» or nothing
  local row prog=""
  if dk info >/dev/null 2>&1; then
    while IFS= read -r row; do
      case "${row#*|}" in *":$1->"*) printf 'container:%s' "${row%%|*}"; return 0 ;; esac
    done < <(dk ps --format '{{.Names}}|{{.Ports}}' 2>/dev/null)
  fi
  has lsof && prog="$(lsof -nP -iTCP:"$1" -sTCP:LISTEN 2>/dev/null | awk 'NR==2 {print $1}')"
  [ -z "$prog" ] && has ss && prog="$(ss -ltnp 2>/dev/null | grep "[:.]$1 " | sed -n 's/.*users:(("\([^"]*\)".*/\1/p' | head -n1)"
  [ -n "$prog" ] && printf 'program:%s' "$prog"
  return 0
}

# The folder a container was started from, "" when unknown.
started_from() { dk inspect -f '{{ index .Config.Labels "com.docker.compose.project.working_dir" }}' "$1" 2>/dev/null || true; }
real_dir() { (cd "$1" 2>/dev/null && pwd -P) || printf '%s' "$1"; }

ports_check() {
  # A Hestia running from this same folder of course holds its own ports; one started from another folder does not
  # count: its containers have our names, and everything would be downloaded only to stop at «name already in use».
  if grep -q '^hestia_hub$' < <(dk ps --format '{{.Names}}' 2>/dev/null); then
    local from; from="$(started_from hestia_hub)"
    [ -z "$from" ] || [ "$(real_dir "$from")" = "$(real_dir "$HESTIA_DIR")" ] && return 0
  fi
  local busy="" others="" hestia="" port holder
  local ports="19001 19031 19002 19015 5432"
  [ "$ROLE" = satellite ] && ports="19001 19031"
  for port in $ports; do
    if { has ss && grep -q "[:.]$port " < <(ss -ltn 2>/dev/null); } || \
       { has lsof && lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; }; then
      busy="$busy $port"
      holder="$(port_holder "$port")"
      case "$holder" in
        container:hestia_*) hestia="$hestia ${holder#container:}" ;;
        ?*) others="$others $port (${holder#*:})" ;;
        *) others="$others $port" ;;
      esac
    fi
  done
  log "ports_busy ports=\"${busy# }\" hestia=\"${hestia# }\" others=\"${others# }\""
  [ -n "$others" ] && fail "$(t "these ports are already used by another program:{0}. Close it and run again." "$others")"
  [ -z "$hestia" ] && return 0
  # Another Hestia is on: stop all of its containers. When Docker knows it under another name (a folder not called
  # «Hestia») its containers also go, or their names stay taken; its data stays in its volumes.
  local first where place answer="n" running
  first="$(echo $hestia | awk '{print $1}')"
  where="$(started_from "$first")"
  place="${where:-$(t "another folder")}"
  running="$(dk ps --format '{{.Names}}' 2>/dev/null | grep '^hestia_' | tr '\n' ' ')"
  say "$(t "Another Hestia is already on ({0}) and holds the ports Hestia needs." "$place")"
  if [ -n "$PAGE_DIR" ] && [ "${HESTIA_STOP_OTHER:-}" != 1 ]; then
    tell fix stop_other
    fail "$(t "Another Hestia is already on ({0}) and holds the ports Hestia needs." "$place")"
  fi
  now ""
  [ -z "$PAGE_DIR" ] && has_tty && read -r -p "[Hestia] $(t "Stop it and go on? [Y/n]") " answer < /dev/tty || true
  has_tty || answer="n"
  [ -z "$PAGE_DIR" ] || answer="y"
  case "$answer" in [nN]*) fail "$(t "stop the other Hestia first (docker stop on its containers), then run again.")" ;; esac
  # shellcheck disable=SC2086
  [ "$DRY_RUN" = 1 ] || dk stop $running >/dev/null 2>&1 || true
  if [ "$DRY_RUN" != 1 ] && [ "$(dk inspect -f '{{ index .Config.Labels "com.docker.compose.project" }}' "$first" 2>/dev/null)" != "$PROJECT" ]; then
    # shellcheck disable=SC2046
    dk rm $(dk ps -a --format '{{.Names}}' | grep '^hestia_') >/dev/null 2>&1 || true
  fi
  log "other_hestia_stopped where=\"$place\""
  say "$(t "Other Hestia stopped: its data stays where it was.")"
  return 0
}

# ── 1. git ─────────────────────────────────────────────────────────────────────────────────────────────────────
ensure_git() {
  has git && return 0
  say "$(t "Installing git…")"
  if [ "$OS" = mac ]; then
    [ -n "$PKG" ] && retry "$(t "Installing git")" pkg_install git && return 0
    run xcode-select --install || true
    fail "$(t "macOS needs git: confirm the «Command Line Tools» window that opened (or install Homebrew from https://brew.sh).")"
  fi
  retry "$(t "Installing git")" pkg_install git && return 0
  note "$(t "git did not install: I download Hestia as an archive (updates will use git once it is there).")"
  return 0
}

# ── 2–3. Docker ────────────────────────────────────────────────────────────────────────────────────────────────
docker_ready() {
  if docker info >/dev/null 2>&1; then DOCKER=(docker); return 0; fi
  if [ -n "$SUDO" ] && sudo -n docker info >/dev/null 2>&1; then DOCKER=(sudo docker); return 0; fi
  if [ -n "$SUDO" ] && [ "$OS" = linux ] && sudo docker info >/dev/null 2>&1; then DOCKER=(sudo docker); return 0; fi
  return 1
}

# Docker's own script calls apt by itself: the same patience goes to it through a configuration file of apt.
docker_script() {
  local conf="${TMPDIR:-/tmp}/hestia-apt-$$.conf" done=0
  wait_apt
  printf 'DPkg::Lock::Timeout "600";\n' > "$conf"
  run_sh "curl -fsSL https://get.docker.com | $SUDO env APT_CONFIG='$conf' sh" || done=1
  rm -f "$conf"
  return "$done"
}

install_docker_linux() {
  say "$(t "Installing Docker (it takes a few minutes)…")"
  if retry "$(t "Installing Docker")" docker_script; then return 0; fi
  log "[🔄] docker_fallback via=distro_package"
  case "$PKG" in
    apt) pkg_install docker.io docker-compose-v2 || pkg_install docker.io docker-compose-plugin ;;
    dnf|yum) pkg_install docker docker-compose-plugin || pkg_install moby-engine docker-compose ;;
    pacman) pkg_install docker docker-compose ;;
    zypper) pkg_install docker docker-compose ;;
    apk) pkg_install docker docker-cli-compose ;;
    *) false ;;
  esac || fail "$(t "I cannot install Docker. Install it following https://docs.docker.com/engine/install/ and run again.")"
}

ensure_compose() {
  dk compose version >/dev/null 2>&1 && return 0
  log "[🔄] compose_missing installing_plugin"
  case "$PKG" in
    apt) pkg_install docker-compose-plugin || pkg_install docker-compose-v2 ;;
    dnf|yum) pkg_install docker-compose-plugin ;;
    *) false ;;
  esac && dk compose version >/dev/null 2>&1 && return 0
  # Last fallback: the official compose plugin binary, user-wide.
  local arch; arch="$(uname -m)"; [ "$arch" = arm64 ] && arch=aarch64
  run mkdir -p "$HOME/.docker/cli-plugins"
  retry "$(t "Downloading docker compose")" run curl -fsSL -o "$HOME/.docker/cli-plugins/docker-compose" \
    "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-$arch" \
    && run chmod +x "$HOME/.docker/cli-plugins/docker-compose" && dk compose version >/dev/null 2>&1 \
    || fail "$(t "'docker compose' is missing and I cannot install it.")"
}

wait_docker() {  # wait_docker <seconds> <message>
  local limit="$1" waited=0
  [ "$DRY_RUN" = 1 ] && return 0
  say "$2"
  until docker_ready; do
    [ "$waited" -ge "$limit" ] && return 1
    sleep 5; waited=$((waited + 5))
    [ $((waited % 30)) = 0 ] && say "$(t "…still waiting for Docker ({0}s)" "${waited}")"
  done
}

# After a power cut Hestia comes back alone: every container restarts with Docker, so Docker (and Ollama) must start with
# the computer also where they were already here and never set to do it.
start_with_computer() {
  if [ "$OS" = linux ]; then
    has systemctl || { [ "$DRY_RUN" = 1 ] || note "$(t "This system has no systemd: check that Docker starts with the computer.")"; return 0; }
    local unit
    for unit in docker ollama; do
      systemctl cat "$unit.service" >/dev/null 2>&1 || continue
      systemctl is-enabled --quiet "$unit" 2>/dev/null || run $SUDO systemctl enable "$unit" \
        || note "$(t "{0} does not start with the computer: turn it on with sudo systemctl enable {0}" "$unit")"
    done
    return 0
  fi
  # Docker Desktop has its own «start when you sign in» off: this opens it at every sign-in, without its window.
  local plist="$HOME/Library/LaunchAgents/com.hestia.docker.plist"
  [ "$DRY_RUN" = 1 ] && { printf '  [dry-run] Docker Desktop at every sign-in: %s\n' "$plist"; return 0; }
  mkdir -p "${plist%/*}"
  printf '%s\n' '<?xml version="1.0" encoding="UTF-8"?>' '<plist version="1.0"><dict>' \
    '<key>Label</key><string>com.hestia.docker</string>' '<key>RunAtLoad</key><true/>' \
    '<key>ProgramArguments</key><array><string>/usr/bin/open</string><string>-g</string><string>-j</string><string>-a</string><string>Docker</string></array>' \
    '</dict></plist>' > "$plist"
  note "$(t "Hestia comes back by itself when you sign in to the Mac. For a restart without you, turn on the automatic sign-in of macOS.")"
}

ensure_docker() {
  docker_ready && { ensure_compose; return 0; }
  if [ "$OS" = linux ]; then
    has docker || install_docker_linux
    run $SUDO systemctl enable --now docker || run $SUDO service docker start || true
    wait_docker 120 "$(t "Starting Docker…")" || fail "$(t "Docker is installed but does not start. Try: sudo systemctl start docker")"
    if [ -n "$SUDO" ] && ! grep -qw docker < <(id -nG "$USER"); then
      run $SUDO usermod -aG docker "$USER" || true
      note "$(t "I added you to the 'docker' group: from your next login docker commands no longer ask for sudo.")"
    fi
    ensure_compose
  else
    if [ ! -d /Applications/Docker.app ]; then
      [ "$PKG" = brew ] || fail "$(t "macOS needs Homebrew (https://brew.sh) or Docker Desktop (https://docker.com/products/docker-desktop).")"
      say "$(t "Installing Docker Desktop…")"
      retry "$(t "Installing Docker Desktop")" run brew install --cask docker \
        || fail "$(t "Docker Desktop does not install: download it from https://docker.com/products/docker-desktop and run again.")"
    fi
    run open -a Docker || true
    wait_docker 300 "$(t "Opening Docker Desktop: if it is the first time, accept the license in its window.")" \
      || fail "$(t "Docker Desktop does not answer: open it, accept the license, wait for «running» and run again.")"
  fi
}

# ── 5. Ollama (native on the host: GPU on Linux, Metal on Mac) ──────────────────────────────────────────────────
ollama_up() { curl -fsS --max-time 3 http://127.0.0.1:11434/api/version >/dev/null 2>&1; }

# A graphics card that Ollama can use (NVIDIA or AMD), also when its driver is not installed yet. --gpu yes|no decides
# instead when this is wrong.
has_gpu() {
  case "$GPU" in yes) return 0 ;; no) return 1 ;; esac
  if has nvidia-smi || [ -e /proc/driver/nvidia ] || [ -e /etc/nv_tegra_release ] || [ -e /dev/dxg ]; then return 0; fi
  local dev
  for dev in /sys/bus/pci/devices/*; do
    case "$(cat "$dev/class" 2>/dev/null || true)" in 0x03*) ;; *) continue ;; esac
    case "$(cat "$dev/vendor" 2>/dev/null || true)" in 0x10de|0x1002) return 0 ;; esac
  done
  return 1
}

# A Linux computer without a graphics card: Ollama's own files without the graphics libraries, 25 MB instead of 1.8 GB
# (tools/release/ollama-cpu.Dockerfile). The service is written like Ollama's installer does. False = the full one is needed.
OLLAMA_SMALL_MARK=/usr/local/lib/ollama/hestia-small
ollama_small() {
  local arch
  case "$(uname -m)" in aarch64|arm64) arch=arm64 ;; x86_64|amd64) arch=amd64 ;; *) return 1 ;; esac
  has systemctl || return 1
  if has_gpu; then return 1; fi
  local image="${HESTIA_IMAGES:-ghcr.io/saibboriginal/hestia}:ollama-cpu-$arch" box="hestia_ollama_files" out group done=1
  say "$(t "No graphics card here: I take the light Ollama. If there is one, run the same command again with --gpu yes.")"
  if [ "$DRY_RUN" = 1 ]; then run "${DOCKER[@]}" pull "$image"; return 0; fi
  out="$(mktemp -d)"
  dk rm -f "$box" >/dev/null 2>&1 || true
  if retry "$(t "Installing Ollama")" run "${DOCKER[@]}" pull -q "$image" && run "${DOCKER[@]}" create --name "$box" "$image" \
    && run "${DOCKER[@]}" cp "$box:/bin" "$out/bin" && run "${DOCKER[@]}" cp "$box:/lib" "$out/lib" \
    && run $SUDO mkdir -p /usr/local/bin /usr/local/lib/ollama && run $SUDO cp -a "$out/lib/ollama/." /usr/local/lib/ollama/ \
    && run $SUDO install -o0 -g0 -m755 "$out/bin/ollama" /usr/local/bin/ollama \
    && run $SUDO touch "$OLLAMA_SMALL_MARK" && run $SUDO chown -R 0:0 /usr/local/lib/ollama && run /usr/local/bin/ollama --version; then
    id ollama >/dev/null 2>&1 || run $SUDO useradd -r -s /bin/false -U -m -d /usr/share/ollama ollama || true
    for group in render video; do
      if getent group "$group" >/dev/null 2>&1; then run $SUDO usermod -a -G "$group" ollama || true; fi
    done
    run $SUDO usermod -a -G ollama "$(id -un)" || true
    printf '%s\n' '[Unit]' 'Description=Ollama Service' 'After=network-online.target' '' '[Service]' \
      'ExecStart=/usr/local/bin/ollama serve' 'User=ollama' 'Group=ollama' 'Restart=always' 'RestartSec=3' '' \
      '[Install]' 'WantedBy=default.target' | $SUDO tee /etc/systemd/system/ollama.service >/dev/null \
      && run $SUDO systemctl daemon-reload && run $SUDO systemctl enable ollama && run $SUDO systemctl restart ollama && done=0
  fi
  dk rm -f "$box" >/dev/null 2>&1 || true
  dk rmi "$image" >/dev/null 2>&1 || true
  $SUDO rm -rf "$out"
  if [ "$done" != 0 ]; then
    log "[🔄] ollama_small_failed fallback=full"
    has systemctl && run $SUDO rm -f /usr/local/bin/ollama
  fi
  return "$done"
}

# Ollama's own installer says nothing for the whole download (1.8 GB): still_there reads how much is on the disk.
ollama_full() {
  local done=0
  say "$(t "It is a big download (about 2 GB, only the program): it can take 20 minutes or more.")"
  [ "$DRY_RUN" = 1 ] || : > "$NOW_FILE.ollama"
  run_sh "curl -fsSL https://ollama.com/install.sh | sh" || done=1
  rm -f "$NOW_FILE.ollama"
  return "$done"
}

# The models of an Ollama installed by Hestia live in the downloads folder; those already on the computer go there, and
# are not downloaded again. An Ollama the owner had before keeps its own place: other programs may count on it.
OLLAMA_OURS=0
ollama_models_folder() {
  local store="$DOWNLOADS_DIR/ollama" old=/usr/share/ollama/.ollama/models conf=/etc/systemd/system/ollama.service.d/downloads.conf
  { [ "$OLLAMA_OURS" = 1 ] || [ -e "$OLLAMA_SMALL_MARK" ]; } || return 0
  { [ "$DRY_RUN" = 0 ] && [ ! -f "$conf" ] && has systemctl && id ollama >/dev/null 2>&1; } || return 0
  run $SUDO systemctl stop ollama || true
  run $SUDO mkdir -p "$DOWNLOADS_DIR"
  run $SUDO rmdir "$store" || true   # an empty one would only get the old folder inside it
  if $SUDO test -d "$old/manifests" && ! $SUDO test -e "$store"; then   # no manifests = no model there
    say "$(t "I move the models already on this computer into {0}: they are not downloaded again." "$DOWNLOADS_DIR")"
    run $SUDO mv "$old" "$store" || true
  fi
  if run $SUDO mkdir -p "$store" "${conf%/*}" && run $SUDO chown -R ollama:ollama "$store"; then
    printf '%s\n' '[Service]' "Environment=\"OLLAMA_MODELS=$store\"" | run $SUDO tee "$conf"
  fi
  run $SUDO systemctl daemon-reload || true
  run $SUDO systemctl start ollama || true
  sleep 3
}

ensure_ollama() {
  [ -n "$MODELS" ] || MODELS="$(sed -n 's/.*"models": *"\([a-z]*\)".*/\1/p' "$HESTIA_DIR/.hestia-install/hardware.json" 2>/dev/null || true)"
  [ "$MODELS" = none ] && [ "$ROLE" != satellite ] && { log "ollama_skipped reason=only_online"; return 0; }
  local grow=0
  # The light one is here and now there is a card (added later, or said with --gpu yes): the full one takes its place.
  if [ "$OS" = linux ] && [ -e "$OLLAMA_SMALL_MARK" ] && has_gpu; then grow=1; fi
  if [ "$grow" = 1 ] || { ! has ollama && ! ollama_up; }; then
    say "$(t "Installing Ollama, the program that runs the models on this computer (no model yet: you choose them later)…")"
    if [ "$OS" = linux ] && ollama_small; then :
    elif [ "$OS" = linux ]; then
      has zstd || pkg_install zstd || true   # Ollama's installer unpacks with it, and a small Debian does not have it
      retry "$(t "Installing Ollama")" ollama_full || {
        note "$(t "Ollama did not install: Hestia will use cloud models. You can install it later from https://ollama.com.")"
        return 0; }
    else
      { [ "$PKG" = brew ] && retry "$(t "Installing Ollama")" run brew install ollama; } || {
        note "$(t "Ollama did not install: Hestia will use cloud models. You can install it from https://ollama.com.")"
        return 0; }
    fi
    OLLAMA_OURS=1
  fi
  [ "$OS" = linux ] && ollama_models_folder
  if ! ollama_up; then
    if [ "$OS" = linux ]; then run $SUDO systemctl enable --now ollama || run_sh "nohup ollama serve >/dev/null 2>&1 &" || true
    else run brew services start ollama || run open -a Ollama || true; fi
    [ "$DRY_RUN" = 1 ] || sleep 3
  fi
  [ "$OS" = linux ] && ollama_reachable_from_docker
  [ "$ROLE" = satellite ] && ollama_bind_all   # the central one's brain uses this graphics card
  return 0
}

# No model is downloaded here: the guided setup shows what is already on the computer and downloads only what the
# owner picks, with its progress (Oracle /api/llm/setup/pull).

ollama_reachable_from_docker() {
  # Containers reach Ollama at host.docker.internal = the Docker bridge; Ollama listens only on 127.0.0.1 by default.
  [ "$DRY_RUN" = 1 ] && return 0
  local probe=(run --rm --add-host host.docker.internal:host-gateway curlimages/curl:8.10.1 -fsS --max-time 5
               http://host.docker.internal:11434/api/version)
  if ! grep -qs OLLAMA_HOST /etc/systemd/system/ollama.service.d/hestia.conf; then   # ours is rewritten when it changes
    dk "${probe[@]}" >/dev/null 2>&1 && return 0
  fi
  has systemctl && systemctl list-unit-files ollama.service >/dev/null 2>&1 || {
    note "$(t "The containers cannot reach Ollama: start it with OLLAMA_HOST=0.0.0.0 ollama serve.")"
    return 0; }
  log "[🔄] ollama_bind_all reason=containers_cannot_reach"
  ollama_bind_all
  dk "${probe[@]}" >/dev/null 2>&1 || note "$(t "Ollama does not answer the containers: Hestia will use cloud models until you fix it.")"
}

# Ollama listening on every address: the containers (Docker bridge) and, on a satellite, the central one over the LAN.
ollama_bind_all() {
  if [ "$OS" = mac ]; then
    run launchctl setenv OLLAMA_HOST 0.0.0.0:11434 || true
    run brew services restart ollama || true
    note "$(t "Ollama now listens on the home network (port 11434): do not open that port on the router.")"
    return 0
  fi
  if has systemctl && systemctl list-unit-files ollama.service >/dev/null 2>&1; then
    # Ollama has no password: only the containers of this machine reach it, never the rest of the home network. A
    # satellite is the exception, because the central home uses its graphics card. The rule is made at every start.
    local conf=/etc/systemd/system/ollama.service.d/hestia.conf want="[Service]
Environment=OLLAMA_HOST=0.0.0.0:11434" door
    if [ "$ROLE" = satellite ]; then
      door="for t in iptables ip6tables; do \$\$t -D INPUT -p tcp --dport 11434 -j HESTIA-OLLAMA; done; true"
    else
      door="for t in iptables ip6tables; do \$\$t -N HESTIA-OLLAMA; \$\$t -F HESTIA-OLLAMA; for i in lo docker0 br-+; do \$\$t -A HESTIA-OLLAMA -i \$\$i -j RETURN; done; \$\$t -A HESTIA-OLLAMA -j DROP; \$\$t -C INPUT -p tcp --dport 11434 -j HESTIA-OLLAMA || \$\$t -I INPUT -p tcp --dport 11434 -j HESTIA-OLLAMA; done; true"
    fi
    want="$want
ExecStartPre=-+/bin/sh -c '$door'"
    if [ "$(cat "$conf" 2>/dev/null)" != "$want" ]; then
      run $SUDO mkdir -p "${conf%/*}"
      printf '%s\n' "$want" | run $SUDO tee "$conf" >/dev/null
      run $SUDO systemctl daemon-reload && run $SUDO systemctl restart ollama || true
      [ "$DRY_RUN" = 1 ] || sleep 3
    fi
  else
    note "$(t "To let the other machines see it, start Ollama with: OLLAMA_HOST=0.0.0.0 ollama serve")"
    return 0
  fi
  if has ufw && grep -q "Status: active" < <($SUDO ufw status 2>/dev/null); then
    run $SUDO ufw allow from 172.16.0.0/12 to any port 11434 proto tcp || true
    if [ "$ROLE" = satellite ]; then   # the central one reaches this machine's Hub door and Ollama over the LAN
      local p
      for p in 11434 19031; do run $SUDO ufw allow from 192.168.0.0/16 to any port "$p" proto tcp || true; done
      for p in 11434 19031; do run $SUDO ufw allow from 10.0.0.0/8 to any port "$p" proto tcp || true; done
    fi
  else
    [ "$ROLE" != satellite ] || note "$(t "Ollama now also listens on the home network (port 11434): do not open that port on the router.")"
  fi
}

# ── 6. Hestia code ─────────────────────────────────────────────────────────────────────────────────────────────
ensure_code() {
  if [ -d "$HESTIA_DIR/.git" ]; then
    grep -qi 'hestia' < <(git -C "$HESTIA_DIR" remote get-url origin 2>/dev/null) \
      || fail "$(t "{0} exists but is not Hestia. Choose another folder with --dir." "$HESTIA_DIR")"
    retry "$(t "Updating the code")" run git -C "$HESTIA_DIR" fetch --tags --prune origin \
      || note "$(t "I could not download the code changes: I use the version already here.")"
  elif [ -f "$HESTIA_DIR/docker-compose.global.yml" ]; then
    log "code_existing_without_git dir=$HESTIA_DIR"
  elif [ -d "$HESTIA_DIR" ] && [ -n "$(ls -A "$HESTIA_DIR" 2>/dev/null)" ]; then
    fail "$(t "{0} exists and is not empty. Choose another folder with --dir." "$HESTIA_DIR")"
  else
    say "$(t "Downloading Hestia into {0}…" "${HESTIA_DIR}")"
    if has git; then
      retry "$(t "Downloading Hestia")" run git clone --quiet "$HESTIA_REPO_URL" "$HESTIA_DIR" \
        || fail "$(t "I cannot download Hestia from GitHub. Check the connection.")"
    else
      log "[🔄] code_tarball reason=no_git"
      run mkdir -p "$HESTIA_DIR"
      retry "$(t "Downloading Hestia")" run_sh "curl -fsSL '$HESTIA_TARBALL_URL' | tar -xz -C '$HESTIA_DIR' --strip-components=1" \
        || fail "$(t "I cannot download Hestia from GitHub. Check the connection.")"
    fi
  fi
  pick_version
}

pick_version() {
  [ -d "$HESTIA_DIR/.git" ] || { VERSION_TAG=""; return 0; }
  if [ -n "$(git -C "$HESTIA_DIR" status --porcelain --untracked-files=no 2>/dev/null)" ]; then
    note "$(t "The Hestia folder has local changes: I did not change the code version.")"
    VERSION_TAG="$(git -C "$HESTIA_DIR" describe --tags --exact-match 2>/dev/null || true)"
    return 0
  fi
  if [ -n "$TEST_REF" ]; then
    run git -C "$HESTIA_DIR" -c advice.detachedHead=false checkout --quiet "origin/$TEST_REF" \
      || fail "$(t "I cannot find the test version {0}." "$TEST_REF")"
    VERSION_TAG="test"
    ok "$(t "Test version {0}" "$(git -C "$HESTIA_DIR" rev-parse --short HEAD 2>/dev/null || true)")"
    return 0
  fi
  if [ "$CHANNEL" = stable ]; then
    VERSION_TAG="$(git -C "$HESTIA_DIR" tag -l 'v*.*.*' --sort=-v:refname | head -n1)"
    if [ -n "$VERSION_TAG" ]; then
      run git -C "$HESTIA_DIR" -c advice.detachedHead=false checkout --quiet "$VERSION_TAG"
      ok "$(t "Version {0}" "$VERSION_TAG")"
      return 0
    fi
    note "$(t "There is no published version yet: I install the latest development one and build it here (slower, only once).")"
  fi
  VERSION_TAG=""
  local branch; branch="$(git -C "$HESTIA_DIR" rev-parse --abbrev-ref HEAD)"
  if [ "$branch" = HEAD ]; then run git -C "$HESTIA_DIR" checkout --quiet main; branch=main; fi
  run git -C "$HESTIA_DIR" pull --quiet --ff-only origin "$branch" \
    || note "$(t "The local code no longer follows GitHub: I left it as it is.")"
}

# What the guided setup shows («16 GB graphics card») and uses to suggest models: git-ignored, no personal data.
write_hardware() {
  [ "$DRY_RUN" = 1 ] && return 0
  local gpu="" vram=0 line mib
  if has nvidia-smi; then
    line="$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits 2>/dev/null | head -n1)"
    gpu="$(printf '%s' "${line%,*}" | tr -d '"\\')"
    mib="${line##*, }"
    case "$mib" in ''|*[!0-9]*) mib=0 ;; esac
    vram=$(( mib / 1024 ))
  elif [ "$OS" = mac ] && [ "$(uname -m)" = arm64 ]; then
    gpu="Apple"; vram=$(( RAM_GB * 2 / 3 ))   # unified memory: Ollama may use about two thirds
  fi
  local model=""      # «Raspberry Pi 4 Model B»: the page calls this computer by its name
  [ ! -r /proc/device-tree/model ] || model="$(tr -d '\000"\\' < /proc/device-tree/model)"
  mkdir -p "$HESTIA_DIR/.hestia-install"
  printf '{"os": "%s", "ram_gb": %s, "free_gb": %s, "gpu": "%s", "vram_gb": %s, "role": "%s", "lan_ip": "%s", "models": "%s", "model": "%s"}\n' \
    "$OS" "$RAM_GB" "$FREE_GB" "$gpu" "${vram:-0}" "$ROLE" "$LAN_IP" "$MODELS" "$model" > "$HESTIA_DIR/.hestia-install/hardware.json"
  log "hardware gpu=\"$gpu\" vram_gb=${vram:-0} role=$ROLE lan_ip=$LAN_IP"
}

# A re-run keeps the channel in use: an installed folder on a branch follows the latest code, one on a tag the
# releases. Without this a repair took a folder on the latest code back to the older release.
resolve_channel() {
  CHANNEL=stable
  if [ -f "$HESTIA_DIR/.hestia-install/hardware.json" ] && has git \
    && git -C "$HESTIA_DIR" symbolic-ref --quiet HEAD >/dev/null 2>&1; then CHANNEL=news; fi
}

# ── machines: role, LAN address, link to the central one (docs/work/2026-10-30-one-click-setup §4.0) ─────────────
resolve_role() {
  if [ -z "$ROLE" ]; then   # a re-run keeps the role chosen before
    ROLE="$(sed -n 's/.*"role": *"\([a-z]*\)".*/\1/p' "$HESTIA_DIR/.hestia-install/hardware.json" 2>/dev/null || true)"
    [ -n "$ROLE" ] || ROLE=all
  fi
  if [ "$ROLE" = satellite ] && [ -z "$JOIN_CODE" ] && ! grep -Eq '^HUB_NODE_TOKEN=.+' "$HESTIA_DIR/.env" 2>/dev/null; then
    fail "$(t "to link this machine you need the code: on the central home open «Computers and phones», «Link a computer», then run again with --join CODE --central ADDRESS.")"
  fi
  LAN_IP="$(detect_lan_ip)"
  log "role role=$ROLE lan_ip=$LAN_IP"
}

detect_lan_ip() {
  local ip=""
  if [ "$OS" = mac ]; then
    ip="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)"
  else
    has ip && ip="$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -n1)"
    [ -n "$ip" ] || ip="$(hostname -I 2>/dev/null | awk '{print $1}')"
  fi
  printf '%s' "$ip"
}

set_root_env() {  # set_root_env KEY VALUE: replaces or appends in the root .env; the value is never printed or logged
  local file="$HESTIA_DIR/.env" tmp
  if [ "$DRY_RUN" = 1 ]; then printf '  [dry-run] .env %s=…\n' "$1"; return 0; fi
  touch "$file"; tmp="$file.hestia-tmp"
  grep -v "^$1=" "$file" > "$tmp" || true
  printf '%s=%s\n' "$1" "$2" >> "$tmp"
  cat "$tmp" > "$file"; rm -f "$tmp"
  log "env_set key=$1"
}

link_machine() {
  if [ "$ROLE" != satellite ]; then
    # Not (or no longer) a satellite: its Hub is the central one again.
    grep -Eq '^HUB_UPSTREAM_URL=.+' "$HESTIA_DIR/.env" 2>/dev/null || return 0
    log "[🔄] machine_unlink reason=role_$ROLE"
    set_root_env HUB_UPSTREAM_URL ""; set_root_env HUB_NODE_TOKEN ""; set_root_env HUB_NODE_ADDRESS ""
    return 0
  fi
  [ -n "$JOIN_CODE" ] || return 0   # already linked (re-run): keep the token
  [ -n "$LAN_IP" ] || fail "$(t "I cannot find this machine's address on the home network: connect it to Wi-Fi or cable and run again.")"
  say "$(t "Linking this machine to the central home ({0})…" "$CENTRAL_URL")"
  if [ "$DRY_RUN" = 1 ]; then printf '  [dry-run] POST %s/api/nodes/join\n' "$CENTRAL_URL"; return 0; fi
  local name out code token
  name="$(hostname 2>/dev/null | tr -cd 'A-Za-z0-9 ._-' | cut -c1-40)"
  out="$STATE_DIR/join.json"
  ( umask 077; : > "$out" )
  code="$(curl -sS --max-time 15 -o "$out" -w '%{http_code}' -H 'Content-Type: application/json' \
          -d "{\"code\": \"$JOIN_CODE\", \"name\": \"${name:-satellite}\", \"address\": \"$LAN_IP\"}" \
          "$CENTRAL_URL/api/nodes/join" 2>>"$LOG_FILE" || true)"
  token="$(sed -n 's/.*"token": *"\([A-Za-z0-9_-]*\)".*/\1/p' "$out")"
  rm -f "$out"
  log "machine_join status=$code"
  case "$code" in
    200) ;;
    000) fail "$(t "I cannot reach the central home at {0}: check that it is on and on the same network." "$CENTRAL_URL")" ;;
    403) fail "$(t "the code is wrong or expired: ask the central home for a new one (page «Computers and phones»).")" ;;
    *) fail "$(t "the central home refused the link (error {0})." "$code")" ;;
  esac
  [ -n "$token" ] || fail "$(t "the central home gave no link key: ask for a new code and run again.")"
  set_root_env HUB_UPSTREAM_URL "$CENTRAL_URL/api"
  set_root_env HUB_NODE_TOKEN "$token"
  set_root_env HUB_NODE_ADDRESS "$LAN_IP"
  token=""
  ok "$(t "Linked to the central home.")"
}

# Drops the containers this machine's role keeps stopped on purpose (reads names from stdin).
not_my_role() {
  local c
  while IFS= read -r c; do
    case "$ROLE" in
      satellite) case " $SATELLITE_SERVICES " in *" ${c#hestia_} "*) printf '%s\n' "$c" ;; esac ;;
      central) case " $HEAVY_SERVICES " in *" ${c#hestia_} "*) ;; *) printf '%s\n' "$c" ;; esac ;;
      *) printf '%s\n' "$c" ;;
    esac
  done
}

# The services of this machine's role (empty = all of them).
role_services() {
  case "$ROLE" in
    satellite) printf '%s\n' $SATELLITE_SERVICES ;;
    central) compose config --services 2>/dev/null | grep -vxE "$(printf '%s' "$HEAVY_SERVICES" | tr ' ' '|')" || true ;;
    *) ;;
  esac
}

# Hestia's containers work as root: on Linux the key files they wrote (versions up to 1.0.2) and the code they updated
# belong to root, and git or compose run by this user stop on them. They go back to the user; the data folders stay.
own_files() {
  { [ "$OS" = linux ] && [ "$(id -u)" != 0 ] && [ -d "$HESTIA_DIR" ]; } || return 0
  [ -n "$(find "$HESTIA_DIR" -name data -prune -o ! -user "$(id -u)" -print 2>/dev/null | sed -n 1p)" ] || return 0
  log "[🔄] files_of_root dir=\"$HESTIA_DIR\" action=give_back"
  local give=(find /w -name data -prune -o ! -user "$(id -u)" -exec chown -h "$(id -u):$(id -g)" '{}' +)
  run "${DOCKER[@]}" run --rm -v "$HESTIA_DIR:/w" python:3.12-slim "${give[@]}" && return 0
  give[1]="$HESTIA_DIR"
  if [ -z "$SUDO" ] || ! run "$SUDO" "${give[@]}"; then log "[🔄] files_of_root_left"; fi
  return 0
}

# ── 7. .env files with generated secrets (python runs in a throwaway container, none needed on the host) ────────
ensure_env() {
  local args=(--generate-secrets)
  dk volume inspect "${PROJECT}_hestia_archive_pgdata" >/dev/null 2>&1 || args+=(--new-db)
  local user=()
  [ "$OS" = linux ] && user=(--user "$(id -u):$(id -g)")
  if retry "$(t "Preparing the configuration")" run "${DOCKER[@]}" run --rm ${user[@]+"${user[@]}"} -v "$HESTIA_DIR:/w" -w /w \
       python:3.12-slim python tools/init_env.py "${args[@]}"; then
    return 0
  fi
  log "[🔄] env_host_python reason=container_failed"
  has python3 && run_sh "cd '$HESTIA_DIR' && python3 tools/init_env.py ${args[*]}" && return 0
  fail "$(t "I cannot prepare the configuration files (.env).")"
}

# Voices and the newer Claude program go in the downloads folder (Linux); on macOS they stay in their Docker volume, which
# --purge keeps. What an older install had elsewhere is brought along.
downloads_folder() {
  { [ "$OS" = linux ] && [ "$DRY_RUN" = 0 ]; } || return 0
  local volume="${PROJECT}_hestia_echo_models" old="$HESTIA_DIR/Hestia-Oracle/app/data/claude-code"
  grep -q '^HESTIA_VOICE_FILES=.' "$HESTIA_DIR/.env" 2>/dev/null && return 0
  run $SUDO mkdir -p "$DOWNLOADS_DIR/voice" "$DOWNLOADS_DIR/claude" || { log "[🔄] downloads_folder_failed fallback=volume"; return 0; }
  if dk volume inspect "$volume" >/dev/null 2>&1; then
    run "${DOCKER[@]}" run --rm -v "$volume:/from:ro" -v "$DOWNLOADS_DIR/voice:/to" python:3.12-slim cp -an /from/. /to/ \
      || { log "[🔄] voices_not_moved fallback=volume"; return 0; }
  fi
  if $SUDO test -f "$old/state.json" && ! $SUDO test -e "$DOWNLOADS_DIR/claude/state.json"; then
    run $SUDO cp -a "$old/." "$DOWNLOADS_DIR/claude/" && run $SUDO rm -rf "$old" || true
  fi
  set_root_env HESTIA_VOICE_FILES "$DOWNLOADS_DIR/voice"
  set_root_env HESTIA_CLAUDE_FILES "$DOWNLOADS_DIR/claude"
}

# Copies that nothing uses any more: the volume whose voices are now in the folder, and the modules of the try before
# this one (only with --test: they have no name left).
old_copies() {
  [ "$DRY_RUN" = 0 ] || return 0
  if grep -q '^HESTIA_VOICE_FILES=.' "$HESTIA_DIR/.env" 2>/dev/null; then
    dk volume rm "${PROJECT}_hestia_echo_models" >> "$LOG_FILE" 2>&1 || true
  fi
  [ -n "$TEST_REF" ] || return 0
  dk images -q -f dangling=true -f "label=org.opencontainers.image.version=test" 2>/dev/null | sort -u \
    | xargs -r "${DOCKER[@]}" rmi >> "$LOG_FILE" 2>&1 || true
}

# ── 8–9. images, start, health ─────────────────────────────────────────────────────────────────────────────────
# -- the safe address (https): the browser gives the microphone only there -----------------------------------------
# The WebUI serves it by itself (docs/work/2027-01-01-everything-from-the-page 3.1). Here only the doors of this
# computer: 443 and 80 when nobody uses them, so the address has no number; otherwise https stays on 19443.
door_free() {   # nobody listens there, or it is Hestia itself
  case "$(port_holder "$1")" in container:hestia_webui|container:hestia_https) return 0 ;; ?*) return 1 ;; esac
  ! (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null
}

safe_address() {
  [ "$ROLE" = satellite ] && return 0
  local https=19443 door="127.0.0.1:19080"
  if take_over_https; then
    door_free 443 && https=443
    door_free 80 && door=80
  fi
  set_root_env HESTIA_HTTPS_PORT "$https"
  set_root_env HESTIA_HTTP_DOOR "$door"
  log "safe_address https=$https door=$door"
}

# A home that made its own https by hand has a container «hestia_https» (Caddy). Its authority becomes Hestia's, so the
# computers that already trust it have nothing to do; then only the container goes, its folder and its volume stay.
# 1 = it could not be read: it keeps its door and Hestia uses the other one.
take_over_https() {
  dk inspect hestia_https >/dev/null 2>&1 || return 0
  if [ "$DRY_RUN" = 1 ]; then printf '  [dry-run] hestia_https → hestia_webui\n'; return 0; fi
  local tmp rc=1 from=hestia_https:/data/caddy/pki/authorities/local
  tmp="$(mktemp -d)"; mkdir -m 700 "$tmp/https"
  if dk cp "$from/root.crt" "$tmp/https/root.pem" >/dev/null 2>&1 && dk cp "$from/root.key" "$tmp/https/root.key" >/dev/null 2>&1 \
     && run_quiet_compose up --no-start --no-deps webui; then
    [ "$(id -u)" = 0 ] || sudo chown -R "$(id -u)" "$tmp/https" 2>/dev/null || true   # docker with sudo writes as root
    chmod 600 "$tmp/https/"* 2>/dev/null || true
    if dk cp "$tmp/https" hestia_webui:/app/data/ >/dev/null 2>&1; then
      dk stop hestia_https >/dev/null 2>&1 || true
      dk rm hestia_https >/dev/null 2>&1 && rc=0
    fi
  fi
  rm -rf "$tmp"
  [ "$rc" = 0 ] && log "https_taken_over" || log "[🔄] https_taken_over ok=false"
  return "$rc"
}

# Some computers keep 443 and 80 for themselves without showing it: the site must start anyway.
start_modules() {
  run_quiet_compose "$@" && return 0
  case "$(dk inspect -f '{{.State.Error}}' hestia_webui 2>/dev/null)" in *port*)
    log "[🔄] safe_address reason=door_refused"
    set_root_env HESTIA_HTTPS_PORT 19443
    set_root_env HESTIA_HTTP_DOOR 127.0.0.1:19080 ;;
  esac
  return 1
}

start_stack() {
  dk network inspect hestia_net >/dev/null 2>&1 || run "${DOCKER[@]}" network create hestia_net \
    || fail "$(t "I cannot create the Docker network hestia_net.")"
  local services=() svc
  while IFS= read -r svc; do [ -n "$svc" ] && services+=("$svc"); done < <(role_services)
  if [ -n "$VERSION_TAG" ]; then
    core_first
    say "$(t "Downloading the ready-made modules of version {0}: those already on the disk are not downloaded again…" "${VERSION_TAG}")"
    retry "$(t "Downloading the modules")" pull_with_progress --ignore-pull-failures ${services[@]+"${services[@]}"} \
      || { [ "$DRY_RUN" = 1 ] || online || no_internet; note "$(t "Some modules did not download: I build them here.")"; }
  else
    say "$(t "Building the modules (the first time takes a while, then it is quick)…")"
    build_all ${services[@]+"${services[@]}"}
  fi
  say "$(t "Starting Hestia…")"
  if [ "$ROLE" = satellite ]; then
    # Only the satellite's own modules: everything else (memory, settings, the WebUI) lives on the central one.
    local others
    others="$(compose config --services 2>/dev/null | { grep -vxE "$(printf '%s' "$SATELLITE_SERVICES" | tr ' ' '|')" || true; } | tr '\n' ' ' || true)"
    [ -z "$others" ] || run_quiet_compose stop $others || true
    retry "$(t "Starting the modules")" run_quiet_compose up -d --no-deps --remove-orphans "${services[@]}" \
      || fail "$(t "the modules do not start. See {0} (last lines) or run again." "$LOG_FILE")"
    return 0
  fi
  [ "$ROLE" = central ] && { run_quiet_compose stop $HEAVY_SERVICES || true; }
  safe_address
  if ! telegram_configured; then
    # No bot token yet: Telegram would only crash-loop. Its container is created, not started: the guided setup
    # writes the token and starts it.
    [ ${#services[@]} -gt 0 ] || while IFS= read -r svc; do services+=("$svc"); done < <(compose config --services 2>/dev/null)
    local kept=()
    for svc in ${services[@]+"${services[@]}"}; do [ "$svc" = telegram ] || kept+=("$svc"); done
    services=(${kept[@]+"${kept[@]}"})
    note "$(t "Telegram is linked in the guided setup that opens in the browser.")"
  fi
  retry "$(t "Starting the modules")" start_modules up -d --remove-orphans ${services[@]+"${services[@]}"} \
    || fail "$(t "the modules do not start. See {0} (last lines) or run again." "$LOG_FILE")"
  if ! telegram_configured; then run_quiet_compose create telegram || true; fi
}

# A new home: first what is needed to talk and to finish the setup, switched on at once; the other modules arrive while
# the owner is already using it. A failure here is not one: the normal way below does everything again.
core_first() {
  { [ "$ROLE" != satellite ] && [ "$DRY_RUN" = 0 ] && ! state_done healthy; } || return 0
  local core=" $CORE_SERVICES " svc up=()
  say "$(t "Downloading the base: then you can already use it…")"
  # shellcheck disable=SC2086
  pull_with_progress $CORE_SERVICES archive_db || { online || no_internet; return 0; }
  safe_address
  for svc in $core; do { [ "$svc" = telegram ] && ! telegram_configured; } || up+=("$svc"); done
  start_modules up -d "${up[@]}" || { log "[🔄] core_first_failed"; return 0; }
  telegram_configured || run_quiet_compose create telegram || true
  local waited=0
  until curl -fsS --max-time 3 "$HUB_URL/health" >/dev/null 2>&1 && curl -fsS --max-time 3 "$WEBUI_URL/health" >/dev/null 2>&1; do
    [ "$waited" -ge 180 ] && { log "[🔄] core_first_slow"; return 0; }
    sleep 3; waited=$((waited + 3))
  done
  ARRIVING=1; arriving 0
  tell ready "$SETUP_URL"; step modules
}

# How many of the modules are on the disk, for the site that is already on (Hephaestus /api/setup/arriving).
ARRIVING=0
arriving() {
  [ "$ARRIVING" = 1 ] || return 0
  local total; total="$(compose config --services 2>/dev/null | grep -c . || true)"
  printf '{"done": %s, "total": %s, "at": %s}\n' "$1" "$total" "$(date +%s)" > "$HESTIA_DIR/.hestia-install/arriving.json" 2>/dev/null || true
}

telegram_configured() {  # the value is never read into a variable or printed
  grep -Eq '^TELEGRAM_BOT_TOKEN=.+' "$HESTIA_DIR/Hestia-Telegram/app/.env" 2>/dev/null
}

# Free space where Docker keeps its images, in MB (0 = unknown).
docker_free_mb() { { df -Pm /var/lib/docker 2>/dev/null || df -Pm / 2>/dev/null || true; } | awk 'NR == 2 {print $4 + 0}'; }

# The download of the ready-made modules takes minutes: every module that arrives is shown (name, done/total), so a
# slow line never looks frozen. The full compose output still goes to the log.
pull_with_progress() {
  if [ "$DRY_RUN" = 1 ]; then printf '  [dry-run] docker compose pull %s\n' "$*"; return 0; fi
  log "compose args=\"pull $*\""
  local seen=" " got=" " nseen=0 ndone=0 line raw what name mark rc_file free
  rc_file="$(mktemp)"; free="$(docker_free_mb)"; : > "$PULL_FILE"   # still_there reads it
  { compose pull "$@" 2>&1; echo $? > "$rc_file"; } | while IFS= read -r line; do
    # Layer progress (Downloading/Extracting ... many lines a second) stays out of the log: it only feeds the numbers.
    case "$line" in *" Downloading "*) printf '%s\n' "$line" >> "$PULL_FILE" ;; esac
    case "$line" in *[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]" Downloading"*|\
                    *" Extracting"*|*" Waiting"*|*" Verifying"*) continue ;; esac
    printf '%s\n' "$line" >> "$LOG_FILE"
    raw="$(printf '%s' "$line" | sed -nE 's/.*[[:space:]]([^[:space:]]+)[[:space:]]+(Pulling|Pulled|Error)([[:space:]].*)?$/\1 \2/p')"
    [ -n "$raw" ] || continue
    what="${raw##* }"; raw="${raw% *}"
    case "$raw" in [0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]) continue ;; esac
    name="$(printf '%s' "$raw" | sed -nE 's/.*:([a-z0-9]+)-([0-9]+\.[0-9]+\.[0-9]+|test).*/\1/p')"
    [ -n "$name" ] || { name="${raw%%:*}"; name="${name##*/}"; }
    case "$seen" in *" $name "*) ;; *) seen="$seen$name "; nseen=$((nseen + 1)); printf 'count %s %s %s\n' "$ndone" "$nseen" "$free" >> "$PULL_FILE" ;; esac
    [ "$what" = Pulling ] && continue
    case "$got" in *" $name "*) continue ;; esac
    got="$got$name "; ndone=$((ndone + 1)); printf 'count %s %s %s\n' "$ndone" "$nseen" "$free" >> "$PULL_FILE"
    if [ "$what" = Pulled ]; then mark="$(t "ready")"; else mark="$(t "not downloaded")"; fi
    printf '         %s %s (%s/%s)\n' "$name" "$mark" "$ndone" "$nseen"
    arriving "$ndone"
  done
  rm -f "$PULL_FILE"
  local rc; rc="$(cat "$rc_file" 2>/dev/null)"; rm -f "$rc_file"
  [ "${rc:-1}" = 0 ]
}

run_quiet_compose() {
  if [ "$DRY_RUN" = 1 ]; then printf '  [dry-run] docker compose %s\n' "$*"; return 0; fi
  log "compose args=\"$*\""
  compose "$@" >> "$LOG_FILE" 2>&1
}

build_all() {  # build_all [service...]: none = all
  retry "$(t "Building the modules")" run_quiet_compose build "$@" && return 0
  # Find the one that breaks, rebuild it from scratch, then the rest.
  local svc bad="" list="$*"
  [ -n "$list" ] || list="$(compose config --services 2>/dev/null)"
  for svc in $list; do
    run_quiet_compose build "$svc" && continue
    log "[🔄] build_no_cache service=$svc"
    run_quiet_compose build --no-cache "$svc" || bad="$bad $svc"
  done
  [ -z "$bad" ] || fail "$(t "I cannot build:{0}. See {1}." "$bad" "$LOG_FILE")"
}

wait_healthy() {
  [ "$DRY_RUN" = 1 ] && return 0
  say "$(t "Waiting for every module to answer…")"
  local waited=0
  until curl -fsS --max-time 3 "$HUB_URL/health" >/dev/null 2>&1; do
    [ "$waited" -ge 300 ] && fail "$(t "the heart of Hestia (Hub) does not answer after 5 minutes.")"
    sleep 5; waited=$((waited + 5))
  done
  waited=0
  while :; do
    local down
    down="$(dk ps -a --filter "name=hestia_" --format '{{.Names}} {{.Status}}' | { grep -Ev ' (Up|Created)' || true; } | awk '{print $1}' | not_my_role | tr '\n' ' ')"
    if [ -z "$down" ] && { [ "$ROLE" = satellite ] || curl -fsS --max-time 3 "$WEBUI_URL" >/dev/null 2>&1; }; then
      ok "$(t "Every module is on.")"
      return 0
    fi
    if [ "$waited" -ge 600 ]; then
      local c
      for c in $down; do log "container_down name=$c"; dk logs --tail 20 "$c" >> "$LOG_FILE" 2>&1 || true; done
      note "$(t "These modules did not start: {0}(last lines in {1}). Hestia works without them anyway." "$down" "$LOG_FILE")"
      return 0
    fi
    sleep 10; waited=$((waited + 10))
  done
}

# ── 10. browser + shortcut ─────────────────────────────────────────────────────────────────────────────────────
finish() {
  if [ "$ROLE" = satellite ]; then
    echo
    ok "$(t "This machine is a satellite of {0}: voice and training run here." "${CENTRAL_URL:-$(t "the central home")}")"
    printf '         %s\n' "$(t "You manage it from the central home: Settings → Connections → Computers and phones.")"
    local n
    for n in ${NOTES[@]+"${NOTES[@]}"}; do printf '         · %s\n' "$n"; done
    log "install_done role=satellite version=${VERSION_TAG:-dev} notes=${#NOTES[@]}"
    return 0
  fi
  if [ "$OS" = linux ] && [ "$DRY_RUN" = 0 ]; then
    local apps="$HOME/.local/share/applications"
    mkdir -p "$apps"
    printf '[Desktop Entry]\nType=Link\nName=Hestia\nURL=%s\nIcon=applications-internet\n' "$WEBUI_URL" > "$apps/hestia.desktop"
    [ -d "$HOME/Desktop" ] && cp "$apps/hestia.desktop" "$HOME/Desktop/hestia.desktop" 2>/dev/null || true
  fi
  if [ "$OPEN_BROWSER" = 1 ] && [ "$DRY_RUN" = 0 ]; then
    if [ "$OS" = mac ]; then open "$SETUP_URL" || true
    elif has xdg-open && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then xdg-open "$SETUP_URL" >/dev/null 2>&1 || true; fi
  fi
  [ "$DRY_RUN" = 1 ] || FREE_GB=$(( $(df -Pk "$HESTIA_DIR" | awk 'NR==2 {print $4}') / 1024 / 1024 ))   # what is left now
  [ "$FREE_GB" -ge 30 ] || note "$(t "Free space: {0} GB. Enough for Hestia; it may not be enough for large local models." "${FREE_GB}")"
  echo
  # An always-on home often has no screen: localhost would mean nothing on the computer in front of the person.
  if [ -n "$LAN_IP" ] && { [ -n "${SSH_CONNECTION:-}" ] || [ "$ROLE" = central ]; }; then
    ok "$(t "Hestia is ready: open {0} in the browser of your computer or phone (same home network)." "${SETUP_URL/localhost/$LAN_IP}")"
  else
    ok "$(t "Hestia is ready: {0} (the guided setup is at {1})" "$WEBUI_URL" "$SETUP_URL")"
    [ -z "$LAN_IP" ] || printf '         %s\n' "$(t "From another device at home: {0}" "${SETUP_URL/localhost/$LAN_IP}")"
  fi
  local n
  for n in ${NOTES[@]+"${NOTES[@]}"}; do printf '         · %s\n' "$n"; done
  printf '         %s\n' "$(t "To update or repair: run this same command again.")"
  log "install_done version=${VERSION_TAG:-dev} notes=${#NOTES[@]}"
}

# ── uninstall ──────────────────────────────────────────────────────────────────────────────────────────────────
uninstall() {
  if [ "$WIPE_DOWNLOADS" = 1 ] && [ "$PURGE" = 1 ] && [ ! -e "$HESTIA_DIR" ]; then log "uninstall only=downloads"
  else [ -f "$HESTIA_DIR/docker-compose.global.yml" ] || fail "$(t "I cannot find Hestia in {0} (use --dir)." "$HESTIA_DIR")"; fi
  docker_ready || fail "$(t "Docker does not answer: start it and run again.")"
  if [ "$PURGE" = 1 ]; then
    say "$(t "WARNING: I delete Hestia AND ALL ITS DATA (memories, chats, settings). There is no way back.")"
    local typed=""
    word="$(t "DELETE")"
    now ""
    [ -z "$PAGE_DIR" ] && has_tty && read -r -p "[Hestia] $(t "Type {0} to confirm" "$word"): " typed < /dev/tty || true
    [ -n "$PAGE_DIR" ] && [ "${HESTIA_ERASE:-}" = 1 ] && typed="$word"      # written in the page
    [ "$typed" = "$word" ] || fail "$(t "I deleted nothing (no confirmation).")"
    if [ -e "$HESTIA_DIR" ]; then run_quiet_compose down --remove-orphans || true; fi
    if [ "$DRY_RUN" = 0 ]; then
      # Every volume of Hestia holds data, except the one of the voices: that is a download.
      dk volume ls -q --filter "label=com.docker.compose.project=$PROJECT" 2>/dev/null \
        | { if [ "$WIPE_DOWNLOADS" = 1 ]; then cat; else grep -v '_hestia_echo_models$' || true; fi; } \
        | xargs -r "${DOCKER[@]}" volume rm >> "$LOG_FILE" 2>&1 || true
    fi
    if [ -f "$TR_FILE" ]; then cp "$TR_FILE" "$STATE_DIR/texts.tsv" && TR_FILE="$STATE_DIR/texts.tsv"; fi   # it goes with the folder
    # The data folders were written by the containers, as root: without sudo they would stay there.
    run rm -rf "$HESTIA_DIR" || run $SUDO rm -rf "$HESTIA_DIR" \
      || fail "$(t "I cannot delete the folder {0}: delete it by hand." "$HESTIA_DIR")"
    ok "$(t "Hestia and its data have been deleted.")"
    if [ "$WIPE_DOWNLOADS" = 1 ]; then wipe_downloads
    else say "$(t "What was downloaded stays, so a new install is quick: the modules in Docker, models and voices. To delete that too: --uninstall --purge --downloads.")"; fi
    run rm -rf "$STATE_DIR"
  else
    run_quiet_compose down --remove-orphans || true
    ok "$(t "Hestia is off and the containers removed. The data stay (folder {0} and Docker volumes); --purge to delete them." "$HESTIA_DIR")"
  fi
}

# Docker and Ollama themselves stay: other programs may use them. Ollama's folder is emptied, not removed (it could not
# make it again by itself).
wipe_downloads() {
  [ "$DRY_RUN" = 0 ] || { printf '  [dry-run] rm modules and %s\n' "$DOWNLOADS_DIR"; return 0; }
  hestia_images | xargs -r "${DOCKER[@]}" rmi >> "$LOG_FILE" 2>&1 || true
  if [ -d "$DOWNLOADS_DIR" ]; then
    run $SUDO rm -rf "$DOWNLOADS_DIR/voice" "$DOWNLOADS_DIR/claude" || true
    run $SUDO find "$DOWNLOADS_DIR/ollama" -mindepth 1 -delete || true
    if has systemctl; then run $SUDO systemctl try-restart ollama || true; fi
  fi
  ok "$(t "The downloads have been deleted too.")"
}

# ── main ───────────────────────────────────────────────────────────────────────────────────────────────────────
parse_args() {
  while [ $# -gt 0 ]; do
    case "$1" in
      --dir) HESTIA_DIR="$2"; shift ;;
      --dir=*) HESTIA_DIR="${1#*=}" ;;
      --channel) CHANNEL="$2"; shift ;;
      --test) TEST_REF="$2"; HESTIA_RAW_URL="https://raw.githubusercontent.com/SaibboRiginal/Hestia/$2"; shift ;;
      --channel=*) CHANNEL="${1#*=}" ;;
      --update|--repair) ACTION=install; PAGE=no ;;      # no question: what is here is brought up to date
      --uninstall) ACTION=uninstall ;;
      --purge) PURGE=1 ;;
      --downloads) WIPE_DOWNLOADS=1 ;;
      --dry-run) DRY_RUN=1 ;;
      --no-browser) OPEN_BROWSER=0; PAGE=no ;;
      --lang) UI_LANG="$(lang_code "$2")"; shift ;;
      --lang=*) UI_LANG="$(lang_code "${1#*=}")" ;;
      --role) ROLE="$2"; shift ;;
      --models) case "${2:-}" in none|local) MODELS="$2" ;; *) fail "$(t "--models wants none or local")" ;; esac; shift ;;
      --no-page) PAGE=no ;;
      --prepare) ACTION=prepare ;;      # used by the page: what every answer needs, while the person answers
      --gpu) case "${2:-}" in yes|no|auto) GPU="$2" ;; *) fail "$(t "--gpu wants yes, no or auto")" ;; esac; shift ;;
      --role=*) ROLE="${1#*=}" ;;
      --join) JOIN_CODE="$2"; shift ;;
      --join=*) JOIN_CODE="${1#*=}" ;;
      --central) CENTRAL_URL="$2"; shift ;;
      --central=*) CENTRAL_URL="${1#*=}" ;;
      -h|--help) usage ;;
      *) fail "$(t "unknown option: {0} (see --help)" "$1")" ;;
    esac
    shift
  done
  load_texts
  # Absolute: docker takes a relative folder for the name of a volume.
  case "$HESTIA_DIR" in /*) ;; \~|\~/*) HESTIA_DIR="$HOME${HESTIA_DIR#\~}" ;; .) HESTIA_DIR="$PWD" ;; *) HESTIA_DIR="$PWD/${HESTIA_DIR#./}" ;; esac
  [ -n "$CHANNEL" ] || resolve_channel
  case "$CHANNEL" in latest) CHANNEL=news ;; esac
  case "$CHANNEL" in stable|news) ;; *) fail "$(t "unknown channel: {0} (stable or latest)" "$CHANNEL")" ;; esac
  case "$ROLE" in ''|all|central|satellite) ;; *) fail "$(t "unknown role: {0} (all, central or satellite)" "$ROLE")" ;; esac
  if [ -n "$JOIN_CODE" ]; then
    [ -z "$ROLE" ] || [ "$ROLE" = satellite ] || fail "$(t "--join is only for a satellite.")"
    ROLE=satellite
    [ -n "$CENTRAL_URL" ] || fail "$(t "--join also needs --central (the address of the central home, e.g. 192.168.1.10).")"
    JOIN_CODE="$(printf '%s' "$JOIN_CODE" | tr -cd '0-9')"
  fi
  if [ -n "$CENTRAL_URL" ]; then   # 192.168.1.10 → http://192.168.1.10:19031
    CENTRAL_URL="${CENTRAL_URL%/}"; CENTRAL_URL="${CENTRAL_URL%/api}"
    case "$CENTRAL_URL" in http://*|https://*) ;; *) CENTRAL_URL="http://$CENTRAL_URL" ;; esac
    case "$CENTRAL_URL" in *.local|*.local:*)   # Docker does not know the names of the home network: its number
      name="${CENTRAL_URL#*://}"; name="${name%%:*}"
      ip="$(python3 -c 'import socket,sys; print(socket.gethostbyname(sys.argv[1]))' "$name" 2>/dev/null || true)"
      [ -z "$ip" ] || CENTRAL_URL="$(printf '%s' "$CENTRAL_URL" | sed "s/$name/$ip/")" ;;
    esac
    case "${CENTRAL_URL#*://}" in *:*) ;; *) CENTRAL_URL="$CENTRAL_URL:19031" ;; esac
  fi
  return 0
}

# ── the page ────────────────────────────────────────────────────────────────────────────────────────────────────
# A person in front of a terminal: everything is asked and told in a page. The terminal asks the password, once.
page_wanted() {
  [ "$PAGE" != no ] && [ "$ACTION" = install ] && [ "$DRY_RUN" = 0 ] && [ -z "$PAGE_DIR" ] && has_tty
}

page_files() {   # next to this script, or from the same repository; prints the folder
  local here file dir="$STATE_DIR-page"
  here="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
  mkdir -p "$dir"
  for file in server.py page.html; do
    if [ -n "$here" ] && [ -f "$here/installer/$file" ]; then cp "$here/installer/$file" "$dir/$file"
    else curl -fsSL --max-time 20 -o "$dir/$file" "$HESTIA_RAW_URL/installer/$file" || return 1; fi
  done
  # The run it launches is this script: piped from curl there is no file, so it is taken again.
  if [ -n "$here" ] && [ -f "$here/install.sh" ]; then cp "$here/install.sh" "$dir/install.sh"
  else curl -fsSL --max-time 20 -o "$dir/install.sh" "$HESTIA_RAW_URL/install.sh" || return 1; fi
  printf '%s' "$dir"
}

open_page() {   # 1 = no page possible here: the terminal does it all
  local dir python
  python="$(command -v python3 || true)"
  # On a Mac without Apple's tools «python3» only asks to install them.
  [ "$OS" = mac ] && ! xcode-select -p >/dev/null 2>&1 && python=""
  [ -n "$python" ] || { [ "$OS" = linux ] && pkg_install python3 && python="$(command -v python3)"; } || return 1
  has curl || pkg_install curl || return 1
  dir="$(page_files)" || { log "[🔄] page_files_failed fallback=terminal"; return 1; }
  if [ -n "$SUDO" ] && ! sudo -n true 2>/dev/null; then
    say "$(t "The password of this computer, only once: the rest is in the page.")"
    sudo -v < /dev/tty || return 1
  fi
  local open=""
  if [ -z "${SSH_CONNECTION:-}" ]; then
    if [ "$OS" = mac ]; then open=open; elif has xdg-open && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then open=xdg-open; fi
  fi
  now ""
  trap '' HUP      # the terminal may close: the page goes on
  HESTIA_RAW_URL="$HESTIA_RAW_URL" HESTIA_REPO_URL="$HESTIA_REPO_URL" "$python" "$dir/server.py" \
    --port "$PAGE_PORT" --dir "$HESTIA_DIR" --lang "$UI_LANG" --os "$OS" --lan "$(detect_lan_ip)" --open "$open" \
    --gpu "$(has_gpu && echo yes || echo no)" --texts "${TR_FILE:-}" --channel "$CHANNEL" --test "$TEST_REF" \
    --state "$STATE_DIR" --role "$ROLE" --central "$CENTRAL_URL" --code "$JOIN_CODE"
}

main() {
  parse_args "$@"
  mkdir -p "$STATE_DIR"
  log "install_start action=$ACTION channel=$CHANNEL dry_run=$DRY_RUN page=${PAGE_DIR:+yes}"
  detect_os
  rm -f "$PULL_FILE" "$NOW_FILE.ollama"
  still_there
  if [ "$ACTION" = uninstall ]; then uninstall; return 0; fi
  if page_wanted; then
    keep_sudo
    local rc=0; open_page || rc=$?
    [ "$rc" = 0 ] && return 0
    [ "$rc" = 1 ] || return "$rc"
    log "[🔄] page_not_possible fallback=terminal"
  fi
  say "$(t "Installing Hestia in {0} (channel {1}). I will ask for the computer password at most once." "$HESTIA_DIR" "${CHANNEL/news/latest}")"
  keep_sudo
  step check; preflight
  if [ "$ACTION" = prepare ]; then step tools; ensure_git; ensure_docker; tell prepared; return 0; fi
  resolve_role
  step tools
  ensure_git;    state_mark git
  ensure_docker; state_mark docker
  ports_check
  step models
  ensure_ollama; state_mark ollama
  start_with_computer
  own_files
  step code
  ensure_code;   state_mark code
  write_hardware
  ensure_env;    state_mark env
  downloads_folder
  link_machine
  step base
  start_stack;   state_mark started
  step finish
  wait_healthy;  state_mark healthy
  rm -f "$HESTIA_DIR/.hestia-install/arriving.json"
  old_copies
  finish
  local n; for n in ${NOTES[@]+"${NOTES[@]}"}; do tell note "$n"; done
  tell "done" "$SETUP_URL"
}

# Everything runs from here: a download cut halfway through (curl | bash) never executes half a script.
main "$@"
