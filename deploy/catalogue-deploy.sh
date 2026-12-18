#!/usr/bin/env bash
# catalogue-deploy: update Invendis Catalogue Builder on this server from GitHub.
# install.sh installs this file as /usr/local/sbin/catalogue-deploy.
#
#   sudo catalogue-deploy                 install the latest commit of the branch (BRANCH in catalogue.conf, main)
#   sudo catalogue-deploy <commit|tag>    install that version, e.g. go back:  sudo catalogue-deploy 88f4c69
#   sudo catalogue-deploy --status        what is installed, and the latest commit on GitHub
#   sudo catalogue-deploy --history       the last deployments
#
# Only the program is replaced. Everything people made in the app (drafts, approvals, built catalogues, uploads,
# audit log, shared footer) stays as it is, and is backed up before every deployment.
set -euo pipefail

APP=/opt/catalogue-builder
REPO=$APP/repo
USR=catalogue
CONF=/etc/catalogue-builder/catalogue.conf

[[ $EUID -eq 0 ]] || { echo "Run it with sudo:  sudo catalogue-deploy $*" >&2; exit 1; }
[[ -d $REPO/.git ]] || { echo "Not installed yet: see docs/DEPLOY_LINUX.md (first installation)." >&2; exit 1; }
cd /

git_c() { sudo -u "$USR" -H git -C "$REPO" "$@"; }
BRANCH=$(grep -E '^BRANCH=' "$CONF" 2>/dev/null | head -1 | cut -d= -f2 | tr -d '\r" ' || true)
BRANCH=${BRANCH:-main}

usage() { sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }

case "${1:-}" in
  -h|--help) usage ;;
  --status)
    echo "Installed: $(cat "$APP/DEPLOYED" 2>/dev/null || echo none)"
    git_c fetch -q --prune origin
    echo "GitHub $BRANCH: $(git_c log -1 --format='%h  %ad  %s' --date=format:'%Y-%m-%d %H:%M' "origin/$BRANCH")"
    ;;
  --history)
    tail -n 20 "$APP/deploy-history.log" 2>/dev/null || echo "No deployments yet."
    ;;
  -*) usage ;;
  *)
    want=${1:-$BRANCH}
    [[ $want =~ ^[A-Za-z0-9._/-]+$ ]] || { echo "Not a valid version: $want" >&2; exit 1; }
    echo "==> Fetching from GitHub"
    git_c fetch -q --prune --tags origin
    if git_c rev-parse -q --verify "origin/$want^{commit}" >/dev/null; then
      rev=$(git_c rev-parse "origin/$want^{commit}")          # a branch: its latest commit on GitHub
    elif rev=$(git_c rev-parse -q --verify "$want^{commit}"); then
      :                                                       # a commit or tag
    else
      echo "Version $want not found on GitHub (did you push it?)." >&2; exit 1
    fi
    git_c checkout -q -f --detach "$rev"
    echo "    $(git_c log -1 --format='%h  %ad  %s' --date=format:'%Y-%m-%d %H:%M')"
    # the new version's installer does the rest
    exec bash "$REPO/deploy/install.sh"
    ;;
esac
