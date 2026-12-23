#!/bin/bash
# kickoff.sh: the one command. Checks this machine, installs what is missing, starts the campaign as a service.
#   ./kickoff.sh            start (asks at most for your sudo password, and for a DeepSeek key if none is found)
#   ./kickoff.sh --check    everything except starting it
#   ./kickoff.sh --force    start although a check failed
set -uo pipefail
cd "$(dirname "$(readlink -f "$0")")" || exit 1
ROOT=$PWD CHECK=0 FORCE=0
for a in "$@"; do case "$a" in --check) CHECK=1 ;; --force) FORCE=1 ;; -h|--help) sed -n 2,5p "$0"; exit 0 ;; *) echo "unknown option $a"; exit 2 ;; esac; done
say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
die() { printf '\nkickoff: %s\n' "$*" >&2; exit 1; }
[ "$(uname -s)" = Linux ] || die "this runs on the Linux machine with the two MI25, not here ($(uname -s))"
[ "$(id -u)" -ne 0 ] || die "run it as your normal user; it asks for sudo where it needs to"
case "$ROOT" in *[[:space:]]*) die "this path contains spaces: move the directory" ;; esac

say "1/5 sudo, once"
sudo -n true 2>/dev/null || { echo "Your password is needed one time, to install the root helper and the services."; sudo -v || die "no sudo"; }
need=(); for t in git curl python3 xz; do command -v $t >/dev/null || need+=("${t/xz/xz-utils}"); done
[ ${#need[@]} -eq 0 ] || { sudo apt-get update -qq; sudo apt-get install -y -qq "${need[@]}" || die "cannot install ${need[*]}"; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || die "python3 is older than 3.10"

say "2/5 root helper (/usr/local/sbin/hg9-root), Docker"
max=$(sed -n 's/^MAX_REBOOTS=\([0-9]*\).*/\1/p' config.env); allow=$(sed -n 's/^ALLOW_REBOOT=\([0-9]*\).*/\1/p' config.env)
[ "${allow:-1}" = 1 ] || max=0
tmp=$(mktemp); sed -e "s|@USER@|$(id -un)|; s|@GROUP@|$(id -gn)|; s|@HOME@|$HOME|; s|@ROOT@|$ROOT|; s|@MAX_REBOOTS@|${max:-2}|" systemd/hg9-root > "$tmp"
sudo install -o root -g root -m 0755 "$tmp" /usr/local/sbin/hg9-root || die "cannot install the root helper"
printf '%s ALL=(root) NOPASSWD: /usr/local/sbin/hg9-root\n' "$(id -un)" > "$tmp"
sudo visudo -cqf "$tmp" && sudo install -o root -g root -m 0440 "$tmp" /etc/sudoers.d/hg9 || die "the sudoers rule was refused"
rm -f "$tmp"
if ! command -v docker >/dev/null || ! id -nG "$(id -un)" | tr ' ' '\n' | grep -qx docker; then
  sudo -n /usr/local/sbin/hg9-root install-docker || echo "Docker could not be set up; a native ROCm is used if there is one."
fi
# a group joined a moment ago is not in this shell yet: run the checks through it
run() { if docker info >/dev/null 2>&1 || ! command -v sg >/dev/null || ! getent group docker >/dev/null; then "$@"; else sg docker -c "$(printf '%q ' "$@")"; fi; }

say "3/5 git, DeepSeek Harness, the key, one request to the model"
[ -d .git ] || [ ! -f MANIFEST.sha256 ] || sha256sum -c --quiet MANIFEST.sha256 || die "files are damaged or missing: unpack the tarball again"
[ -d .git ] || { git init -q -b main . && git -c user.name=cydonia -c user.email=forge@cydonia.local add -A && git -c user.name=cydonia -c user.email=forge@cydonia.local commit -qm "cydonia as delivered"; }
./hg9 setup; rc=$?
if [ $rc -eq 3 ] && [ -t 0 ]; then
  read -rsp "DeepSeek API key (not shown, saved in run/secrets/deepseek.env): " k; echo
  [ -n "$k" ] || die "no key"
  mkdir -p run/secrets; chmod 700 run/secrets; (umask 077; printf 'DEEPSEEK_API_KEY=%s\n' "$k" > run/secrets/deepseek.env); unset k
  ./hg9 setup; rc=$?
fi
[ $rc -eq 0 ] || [ $FORCE -eq 1 ] || die "dsh or the model does not answer (above). Nothing was started."

say "4/5 this machine"
run ./hg9 doctor; ok=$?
[ $ok -eq 0 ] || [ $FORCE -eq 1 ] || die "fix what is marked FAIL and run ./kickoff.sh again (or --force). Nothing was started."
[ $CHECK -eq 0 ] || { echo; echo "Checked. ./kickoff.sh starts it."; exit 0; }

say "5/5 start"
if [ -d /run/systemd/system ]; then sudo -n /usr/local/sbin/hg9-root install-units || die "cannot write the services"; fi
run ./hg9 start || die "it did not start"
cat <<'M'

Campaign started. You can log out.
  ./hg9 watch      where it stands        ./hg9 log -f     what it does
  ./hg9 pause      give me the GPUs       ./hg9 stop       stop, state saved
A working engine exists after the first hours (results/BASELINE.md); REPORT.md is the end.
M
