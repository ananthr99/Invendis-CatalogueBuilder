#!/usr/bin/env bash
# catalogue-restore: put Invendis Catalogue Builder back from a complete backup made by catalogue-backup.
#
#   sudo catalogue-restore <backup>.tar.gz.gpg     asks for the backup passphrase (unless it is this server's own)
#   sudo catalogue-restore <unpacked catalogue-backup folder>
#   (from an unpacked backup, without the app installed: sudo bash catalogue-backup/release/restore.sh)
#
# A server WITHOUT the app (new server, Ubuntu 24.04): puts back the settings (/etc/catalogue-builder: catalogue.conf,
#   the email certificate, tls/), backend/.env, the HTTPS certificate and all the data, then installs the backup's exact
#   version from the code inside the backup (install.sh does the rest: packages, Python, website, service, Nginx,
#   nightly backup). No GitHub needed; later updates come from GitHub as usual (sudo catalogue-deploy).
# A server WITH the app: asks what to put back:
#   1 = the data only: e.g. after a mistake in the app. Settings, certificates and the installed version stay.
#   2 = everything: data, backend/.env, /etc/catalogue-builder, the HTTPS certificate and the backup's code version.
#   Either way the current data (and settings) are saved first, in /var/backups/catalogue-builder/before-restore.
set -euo pipefail

APP=/opt/catalogue-builder
REPO=$APP/repo
LIVE=$APP/app
B=$LIVE/backend
ETC=/etc/catalogue-builder
TLS=/etc/ssl/catalogue-builder
DEST=/var/backups/catalogue-builder
PASSFILE=$ETC/backup-passphrase
USR=catalogue
SVC=catalogue-builder
DATA=(work output data assets/logos config.yaml)

[[ $EUID -eq 0 ]] || { echo "Run it with sudo: sudo catalogue-restore $*" >&2; exit 1; }
[[ $# -eq 1 ]] || { sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
SRC=$(realpath "$1")
cd /
exec 9>/run/catalogue-restore.lock
flock -n 9 || { echo "catalogue-restore is already running." >&2; exit 1; }

say() { echo; echo "==> $*"; }
work=$(mktemp -d /var/tmp/catalogue-restore.XXXXXX)
trap '[[ -z ${GNUPGHOME:-} ]] || gpgconf --kill gpg-agent 2>/dev/null || true; rm -rf "$work"' EXIT

# ---------------------------------------------------------------------------------------------------------------
say "1. Opening the backup"
if [[ -d $SRC ]]; then
  K=$SRC
elif [[ -f $SRC ]]; then
  if [[ $SRC == *.gpg ]]; then
    command -v gpg >/dev/null || { apt-get update -q && apt-get install -y -q gnupg; }
    export GNUPGHOME=$work/gnupg
    install -d -m 700 "$GNUPGHOME"
    decrypt() { gpg --batch --quiet --pinentry-mode loopback "$@" -d "$SRC" | tar -xz -C "$work"; }
    if [[ -s $PASSFILE ]] && decrypt --passphrase-file "$PASSFILE" 2>/dev/null; then
      echo "    opened with this server's backup passphrase"
    else
      [[ -t 0 ]] || { echo "Run it in a terminal (ssh -t ...): it asks for the backup passphrase." >&2; exit 1; }
      read -rs -p "    Backup passphrase: " pass; echo
      printf '%s' "$pass" | decrypt --passphrase-fd 0 || { echo "Wrong passphrase, or the file is damaged." >&2; exit 1; }
      if [[ ! -s $PASSFILE ]]; then   # a new server: the nightly backup goes on with the same passphrase
        install -d -m 755 "$ETC"
        (umask 077; printf '%s' "$pass" > "$PASSFILE")
        echo "    the passphrase is saved for the nightly backup ($PASSFILE, readable only by root)"
      fi
      unset pass
    fi
  else
    tar -xzf "$SRC" -C "$work"
  fi
  K=$work/catalogue-backup
else
  echo "No such file or folder: $1" >&2; exit 1
fi
[[ -f $K/RESTORE.txt && -f $K/SHA256SUMS && -d $K/app/backend/work ]] || { echo "$1 is not a catalogue-backup." >&2; exit 1; }
(cd "$K" && sha256sum --quiet -c SHA256SUMS) || { echo "The backup is damaged (checksums do not match)." >&2; exit 1; }
BCOMMIT=$(cat "$K/release/COMMIT" 2>/dev/null || true)
BVERSION=$(cat "$K/release/VERSION" 2>/dev/null || echo unknown)
ORIGIN=$(cat "$K/release/ORIGIN" 2>/dev/null || true)
echo "    $(head -1 "$K/RESTORE.txt")"
echo "    checked: nothing is damaged"

ask() { local a; read -r -p "    $1 " a < /dev/tty; echo "$a"; }
INSTALLED=no; [[ -f $B/.env && -d $B/work ]] && INSTALLED=yes
MODE=all
if [[ $INSTALLED == yes ]]; then
  cur=$(cat "$APP/DEPLOYED" 2>/dev/null || echo unknown)
  echo
  echo "    The Catalogue Builder is installed here (version $cur). What should be put back?"
  echo "      1  the data only. Settings, certificates and the installed version stay as they are."
  echo "      2  everything: data, backend/.env, /etc/catalogue-builder, the HTTPS certificate and version $BVERSION"
  case $(ask "1 or 2 [1]:") in
    ""|1) MODE=data ;;
    2) MODE=all ;;
    *) echo "Nothing done." >&2; exit 1 ;;
  esac
fi
[[ $MODE == data || -f $K/release/catalogue-builder.bundle || $INSTALLED == yes ]] ||
  { echo "This backup holds no code version, so it can't set up a new server. Install from GitHub first (docs/DEPLOY_LINUX.md), then restore the data." >&2; exit 1; }
echo
echo "    This REPLACES the app's current data with the backup's (what people did since the backup is lost)."
[[ $(ask "Type RESTORE to continue:") == RESTORE ]] || { echo "Nothing done."; exit 1; }

# ---------------------------------------------------------------------------------------------------------------
id "$USR" >/dev/null 2>&1 || adduser --system --group --home "$APP" --shell /bin/bash "$USR"
install -d -o "$USR" -g "$USR" -m 755 "$APP" "$LIVE" "$B"

put_data() { # the backup's data into backend/ (what isn't in the backup is removed, as in the backup)
  for d in work output data assets/logos; do
    rm -rf "${B:?}/$d"
    if [[ -d $K/app/backend/$d ]]; then
      mkdir -p "$(dirname "$B/$d")"
      cp -a "$K/app/backend/$d" "$B/$d"
    fi
  done
  [[ ! -f $K/app/backend/config.yaml ]] || cp -p "$K/app/backend/config.yaml" "$B/config.yaml"
  chown -R "$USR:$USR" "$B/work" "$B/output" "$B/data" "$B/assets" "$B/config.yaml" 2>/dev/null || true
  echo "    data put back: $(du -sh "$B/work" "$B/output" "$B/data" 2>/dev/null | awk '{print $1}' | paste -sd' ') (work, output, data)"
}
put_settings() { # backend/.env, the sign-in secret, /etc/catalogue-builder (email certificate, tls), the HTTPS certificate
  install -o "$USR" -g "$USR" -m 600 "$K/settings/env" "$B/.env"
  [[ ! -f $K/settings/session_secret ]] || install -o "$USR" -g "$USR" -m 600 "$K/settings/session_secret" "$B/.session_secret"
  install -d -m 755 "$ETC"
  (cd "$K/settings/etc" && tar -cf - .) | tar -xf - -C "$ETC"
  if [[ -f $K/settings/cert/PATH ]]; then           # an email certificate kept outside /etc/catalogue-builder
    p=$(cat "$K/settings/cert/PATH"); install -d "$(dirname "$p")"
    install -m 600 "$K/settings/cert/$(basename "$p")" "$p"
  fi
  # the email certificate: readable by the app only
  cert=$(grep -E '^GRAPH_CERT_PATH=' "$B/.env" | head -1 | cut -d= -f2- | tr -d '"\r' || true)
  [[ -z $cert || ! -f $cert ]] || { chown "root:$USR" "$cert"; chmod 640 "$cert"; }
  if [[ -s $K/https/fullchain.pem && -s $K/https/privkey.pem ]]; then
    install -d -m 755 "$TLS"
    install -m 644 "$K/https/fullchain.pem" "$TLS/fullchain.pem"
    install -m 600 "$K/https/privkey.pem" "$TLS/privkey.pem"
    if [[ -f $K/https/SELF-SIGNED ]]; then cp "$K/https/SELF-SIGNED" "$TLS/"; else rm -f "$TLS/SELF-SIGNED"; fi
  fi
  echo "    backend/.env, /etc/catalogue-builder (catalogue.conf, email certificate, tls) and the HTTPS certificate put back"
}
use_backup_code() { # the backup's version as the server's checkout, then its installer does the rest
  command -v git >/dev/null || { apt-get update -q && apt-get install -y -q git; }
  # the app user reads the code from a folder of its own (the unpacked backup next to it holds private keys)
  local code; code=$(mktemp -d /var/tmp/catalogue-code.XXXXXX)
  install -m 644 "$K/release/catalogue-builder.bundle" "$code/code.bundle"; chmod 755 "$code"
  if [[ ! -d $REPO/.git ]]; then
    rm -rf "$REPO.new"
    sudo -u "$USR" -H git clone -q "$code/code.bundle" "$REPO.new"
    rm -rf "$REPO"; mv "$REPO.new" "$REPO"
  else
    sudo -u "$USR" -H git -C "$REPO" fetch -q "$code/code.bundle" HEAD
  fi
  rm -rf "$code"
  # later updates come from GitHub again (sudo catalogue-deploy)
  [[ -z $ORIGIN ]] || sudo -u "$USR" -H git -C "$REPO" remote set-url origin "$ORIGIN" 2>/dev/null ||
    sudo -u "$USR" -H git -C "$REPO" remote add origin "$ORIGIN"
  sudo -u "$USR" -H git -C "$REPO" checkout -q -f --detach "$BCOMMIT"
  echo "    code of version $BVERSION ready; installing it (install.sh)"
  bash "$REPO/deploy/install.sh"
}
save_current() { # the current data and settings, before anything is replaced
  install -d -m 700 "$DEST/before-restore"
  local f="$DEST/before-restore/catalogue-before-restore-$(date +%Y%m%d-%H%M%S).tar.gz" items=()
  for p in "${DATA[@]}" .env .session_secret; do [[ -e $B/$p ]] && items+=("$p"); done
  tar -czf "$f" -C "$B" "${items[@]}" -C / "${ETC#/}" 2>/dev/null || tar -czf "$f" -C "$B" "${items[@]}"
  chmod 600 "$f"
  echo "    the current data and settings are saved in $f"
}

if [[ $INSTALLED == no ]]; then
  say "2. Settings and certificates"
  put_settings
  say "3. The data"
  put_data
  say "4. Installing version $BVERSION (install.sh, from the code in the backup)"
  use_backup_code
else
  say "2. Saving what is here now"
  systemctl stop "$SVC" || true
  save_current
  say "3. The data"
  put_data
  if [[ $MODE == all ]]; then
    say "4. Settings, certificates and version $BVERSION"
    put_settings
    if [[ -n $BCOMMIT && -f $K/release/catalogue-builder.bundle ]]; then use_backup_code; else systemctl start "$SVC"; fi
  else
    systemctl start "$SVC"
  fi
fi

# ---------------------------------------------------------------------------------------------------------------
say "Check"
port=$(grep -E '^API_PORT=' "$ETC/catalogue.conf" 2>/dev/null | head -1 | cut -d= -f2 | tr -d '\r" ' || true)
port=${port:-8010}
health=""
for _ in $(seq 1 20); do
  if health=$(curl -fsS "http://127.0.0.1:$port/api/health" 2>/dev/null); then break; fi
  sleep 2
done
if [[ -z $health ]]; then
  journalctl -u "$SVC" -n 30 --no-pager || true
  echo "!! The app does not answer after the restore (its log is above)." >&2
  exit 1
fi
echo "    $health"
echo
echo "  Restored from: $(head -1 "$K/RESTORE.txt")"
echo "  Website:       $(grep -E '^PUBLIC_URL=' "$B/.env" | cut -d= -f2- || true)"
[[ -s $PASSFILE ]] || echo "  To do:         set the backup passphrase, so the nightly backup works: sudo catalogue-backup --set-passphrase"
[[ $INSTALLED == yes ]] || echo "  To do:         point the DNS name to this server, and the firewall's port forwarding to its HTTPS port"
