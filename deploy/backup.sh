#!/usr/bin/env bash
# catalogue-backup: the complete backup of Invendis Catalogue Builder, everything needed to rebuild it on a new server:
#   app/                       all the data: backend/work (drafts, approvals, reviews, settings, users and approvers,
#                              audit log as a consistent copy), output (approved PDFs / Word, catalogues), data (sources,
#                              uploads, new products), assets/logos, config.yaml (shared footer)
#   settings/env               backend/.env (Microsoft IDs, mail settings, backup settings)
#   settings/session_secret    backend/.session_secret (keeps people signed in across a restore)
#   settings/etc/              /etc/catalogue-builder: catalogue.conf, the Microsoft 365 email certificate, tls/
#   https/                     the HTTPS certificate and key in use (/etc/ssl/catalogue-builder)
#   release/                   the installed version's code (a git bundle of that commit), so code and data match
#   server/                    Nginx site, services, timer, versions (reference: install.sh recreates them)
#   RESTORE.txt, SHA256SUMS    how to restore, and a checksum of every file
# It is encrypted (gpg, AES-256) with the passphrase in /etc/catalogue-builder/backup-passphrase, test-opened, kept in
# /var/backups/catalogue-builder/daily (14 days; Sundays also in weekly/, 60 days), then copied to OneDrive
# (BACKUP_ONEDRIVE_USER in backend/.env), replacing last night's copy there. Any failure emails the backup owner
# (BACKUP_ONEDRIVE_USER) and the admins (ADMIN_EMAILS).
#
#   runs every night at 00:00 India time: systemd timer catalogue-backup.timer (install.sh installs it)
#   sudo catalogue-backup                      run it now (e.g. to test it; it also replaces the OneDrive copy)
#   sudo catalogue-backup --set-passphrase     set or change the passphrase (once; keep the same one OUTSIDE the server)
#   sudo journalctl -u catalogue-backup -n 50  what the last nightly run said
#   sudo catalogue-restore <file>              restore (deploy/restore.sh)
#   catalogue-backup before-update <version>   install.sh: a quick copy of the data before each update (last 5 kept)
set -euo pipefail

# the locations (CB_* only to try it on a copy, never on the server)
APP=${CB_APP:-/opt/catalogue-builder}
LIVE=$APP/app
B=$LIVE/backend
REPO=$APP/repo
ETC=${CB_ETC:-/etc/catalogue-builder}
TLS=${CB_TLS:-/etc/ssl/catalogue-builder}
DEST=${CB_DEST:-/var/backups/catalogue-builder}
PASSFILE=$ETC/backup-passphrase
PY="$B/.venv/bin/python"
DATA=(work output data assets/logos config.yaml)

# ---------------------------------------------------------------------------------------------------------------
# install.sh, before every update: a quick copy of the data only (not encrypted, not uploaded; last 5 kept)
if [[ ${1:-} == before-update ]]; then
  [[ -d $B/work ]] || { echo "Nothing to back up yet ($B/work does not exist)."; exit 0; }
  install -d -m 700 "$DEST"
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  [[ ! -f $B/work/audit_log.db ]] || python3 - "$B/work/audit_log.db" "$tmp/audit_log.db" <<'PY'
import sqlite3, sys
src, dst = sqlite3.connect(sys.argv[1]), sqlite3.connect(sys.argv[2])
src.backup(dst); dst.close(); src.close()
PY
  items=(); for p in "${DATA[@]}"; do [[ -e $B/$p ]] && items+=("$p"); done
  audit=(); [[ -f $tmp/audit_log.db ]] && audit=(-C "$tmp" --transform='s|^audit_log\.db$|work/audit_log.db|' audit_log.db)
  f="$DEST/catalogue-before-update-$(date +%Y%m%d-%H%M%S)${2:+-$2}.tar.gz"
  tar -czf "$f.tmp" --exclude='work/audit_log.db*' -C "$B" "${items[@]}" "${audit[@]}"
  mv "$f.tmp" "$f"; chmod 600 "$f"
  ls -1t "$DEST"/catalogue-before-update-*.tar.gz 2>/dev/null | tail -n +6 | xargs -r rm --
  echo "$f"
  exit 0
fi

[[ $EUID -eq 0 || -n ${CB_APP:-} ]] || { echo "Run it with sudo: sudo catalogue-backup $*" >&2; exit 1; }

if [[ ${1:-} == --set-passphrase ]]; then
  [[ -t 0 ]] || { echo "Run it in a terminal: ssh -t portal-server sudo catalogue-backup --set-passphrase" >&2; exit 1; }
  read -rs -p "New backup passphrase (at least 12 characters): " a; echo
  read -rs -p "Type it again: " b; echo
  [[ $a == "$b" ]] || { echo "They are different: nothing changed." >&2; exit 1; }
  (( ${#a} >= 12 )) || { echo "Too short: nothing changed." >&2; exit 1; }
  install -d -m 755 "$ETC"
  (umask 077; printf '%s' "$a" > "$PASSFILE.tmp")
  mv "$PASSFILE.tmp" "$PASSFILE"
  echo "Saved in $PASSFILE (readable only by root)."
  echo "Keep the same passphrase OUTSIDE this server too: without it, the OneDrive backup cannot be opened."
  echo "Backups made before this change still need the passphrase they were made with."
  exit 0
fi
[[ $# -eq 0 ]] || { sed -n '2,24p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }

cd /
if command -v flock >/dev/null; then
  exec 9>"${CB_LOCK:-/run/catalogue-backup.lock}"
  flock -n 9 || { echo "catalogue-backup is already running." >&2; exit 1; }
fi

notify() { # email the backup owner and the admins; never fails the script itself
  [[ -x $PY ]] && (cd "$B" && "$PY" scripts/onedrive_backup.py --notify "$1") || true
}
failed() {
  echo "!! BACKUP FAILED: $1" >&2
  notify "$1"
  exit 1
}
trap 'failed "unexpected error at line $LINENO (see: sudo journalctl -u catalogue-backup -n 50)"' ERR

[[ -d $B/work ]] || failed "$B/work does not exist: is the Catalogue Builder installed here?"
VERSION=$(cat "$APP/DEPLOYED" 2>/dev/null || echo unknown)
COMMIT=$(cat "$APP/DEPLOYED_COMMIT" 2>/dev/null || echo "")
STAMP=$(date +%Y-%m-%d)
echo "=== Catalogue Builder complete backup $(date '+%F %T'), version $VERSION"

work=$(mktemp -d "${TMPDIR:-/var/tmp}/catalogue-backup.XXXXXX")
trap '[[ -z ${GNUPGHOME:-} ]] || gpgconf --kill gpg-agent 2>/dev/null || true; rm -rf "$work"' EXIT
K=$work/catalogue-backup
mkdir -p "$K"/{app/backend,settings/etc,https,release,server}

# 1. the data, with a consistent copy of the audit log (the app may be writing to it)
items=(); for p in "${DATA[@]}"; do [[ -e $B/$p ]] && items+=("$p"); done
tar -cf - --exclude='work/audit_log.db*' --exclude='__pycache__' -C "$B" "${items[@]}" | tar -xf - -C "$K/app/backend"
if [[ -f $B/work/audit_log.db ]]; then
  python3 - "$B/work/audit_log.db" "$K/app/backend/work/audit_log.db" <<'PY' || failed "the audit log could not be copied"
import sqlite3, sys
src, dst = sqlite3.connect(sys.argv[1]), sqlite3.connect(sys.argv[2])
src.backup(dst); dst.close(); src.close()
PY
fi
datasheets=$(python3 -c "import json,sys; print(len(json.load(open(sys.argv[1], encoding='utf-8'))))" \
  "$B/work/completed.json" 2>/dev/null || echo 0)
echo "    data: $(du -sh "$K/app" | cut -f1), $datasheets delivered datasheets"

# 2. settings, the sign-in secret, /etc/catalogue-builder (email certificate, tls) without the backup passphrase
[[ -f $B/.env ]] || failed "$B/.env is missing"
cp -p "$B/.env" "$K/settings/env"
[[ ! -f $B/.session_secret ]] || cp -p "$B/.session_secret" "$K/settings/session_secret"
if [[ -d $ETC ]]; then
  tar -cf - --exclude=./backup-passphrase --exclude='./backup-passphrase.tmp' -C "$ETC" . | tar -xf - -C "$K/settings/etc"
fi
cert=$(grep -E '^GRAPH_CERT_PATH=' "$B/.env" | head -1 | cut -d= -f2- | tr -d '"\r' || true)
if [[ -n $cert && $cert == /* && -f $cert && $cert != "$ETC"/* ]]; then  # the email certificate kept elsewhere
  mkdir -p "$K/settings/cert"; cp -p "$cert" "$K/settings/cert/"; echo "$cert" > "$K/settings/cert/PATH"
fi
[[ -z $cert || -f $cert || -f $B/$cert ]] || echo "    note: the email certificate ($cert) was not found"

# 3. the HTTPS certificate in use
[[ ! -d $TLS ]] || cp -p "$TLS"/* "$K/https/" 2>/dev/null || true
[[ -s $K/https/fullchain.pem && -s $K/https/privkey.pem ]] || echo "    note: no HTTPS certificate found in $TLS"

# 4. the installed version's code: a git bundle of that commit (no GitHub needed to restore it)
if [[ -n $COMMIT && -d $REPO/.git ]]; then
  git -c safe.directory='*' -C "$REPO" bundle create "$K/release/catalogue-builder.bundle" HEAD >/dev/null 2>&1 ||
    failed "the code bundle could not be made"
  echo "$COMMIT" > "$K/release/COMMIT"
  echo "$VERSION" > "$K/release/VERSION"
  git -c safe.directory='*' -C "$REPO" remote get-url origin > "$K/release/ORIGIN" 2>/dev/null || true
else
  echo "    note: the installed version is unknown (no $APP/DEPLOYED_COMMIT): the backup holds the data and settings only"
fi
cat > "$K/release/restore.sh" <<'EOF'
#!/usr/bin/env bash
# Restore from this unpacked backup with the restore script of the version it holds (works without the app installed).
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
work=$(mktemp -d /var/tmp/catalogue-restore-code.XXXXXX)
command -v git >/dev/null || { apt-get update -q && apt-get install -y -q git; }
git clone -q "$here/catalogue-builder.bundle" "$work/code"
exec bash "$work/code/deploy/restore.sh" "$(dirname "$here")"
EOF

# 5. server configuration, for reference (install.sh recreates all of it)
cp -p /etc/nginx/sites-available/catalogue-builder "$K/server/nginx-site" 2>/dev/null || true
cp -p /etc/systemd/system/catalogue-builder.service /etc/systemd/system/catalogue-backup.* "$K/server/" 2>/dev/null || true
{
  echo "Backup made:        $(date '+%F %T %Z')"
  echo "Server:             $(hostname) ($(hostname -I 2>/dev/null | xargs))"
  echo "Version:            $VERSION ($COMMIT)"
  echo "Datasheets:         $datasheets delivered"
  echo "Website:            $(grep -E '^PUBLIC_URL=' "$B/.env" | cut -d= -f2- || true)"
  echo "OS:                 $( (. /etc/os-release && echo "$PRETTY_NAME") 2>/dev/null || uname -s)"
  echo "Python:             $(python3 --version 2>&1)"
  echo "Nginx:              $(nginx -v 2>&1 | cut -d' ' -f3 || true)"
  echo; echo "Firewall:"; ufw status 2>/dev/null || echo "(ufw not available)"
  echo; echo "Listening ports:"; ss -Htln 2>/dev/null | awk '{print $4}' | sort -u || true
} > "$K/server/about.txt"

# 6. instructions and checksums
cat > "$K/RESTORE.txt" <<EOF
Invendis Catalogue Builder: complete backup of $(date '+%d %b %Y %H:%M') (version $VERSION, $datasheets delivered datasheets)

OPEN IT (any Linux / WSL / Git Bash with gpg; asks for the backup passphrase):
    gpg -d catalogue-backup-latest.tar.gz.gpg | tar -xz
  This makes the folder catalogue-backup/ with this file in it. Check nothing is damaged:
    cd catalogue-backup && sha256sum -c SHA256SUMS

RESTORE (on the server, as a user with sudo; copy the .gpg file there first, e.g. with scp):
  A new server (Ubuntu 24.04), or a server where the app must be rebuilt:
    gpg -d catalogue-backup-latest.tar.gz.gpg | tar -xz
    sudo bash catalogue-backup/release/restore.sh
  That installs this exact version with these settings, certificates and data (no GitHub needed), then prints a
  summary. On a new server, point the DNS name (and the firewall's port forwarding to the HTTPS port) to it.

  The same server (e.g. after a mistake in the app):
    sudo catalogue-restore catalogue-backup-latest.tar.gz.gpg   (asks: data only, or everything)
  The current data is backed up first, in /var/backups/catalogue-builder/before-restore.

WHAT IS INSIDE
  app/backend/          work, output, data, assets/logos, config.yaml (everything people made in the app)
  settings/env          backend/.env      settings/session_secret     settings/etc/  /etc/catalogue-builder
  https/                HTTPS certificate and key       release/   the code of version $VERSION (git bundle)
  server/               Nginx, services, firewall and versions at the time (reference)
KEEP IT PRIVATE: it holds settings and private keys.
EOF
(cd "$K" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)

# 7. pack, encrypt, check
install -d -m 700 "$DEST" "$DEST/daily" "$DEST/weekly"
export GNUPGHOME=${CB_GNUPGHOME:-$work/gnupg}   # a short path: gpg can't work in a folder deeper than ~100 characters
install -d -m 700 "$GNUPGHOME"
if [[ -s $PASSFILE ]]; then
  out="$DEST/daily/catalogue-complete-$STAMP.tar.gz.gpg"
  tar -czf - -C "$work" catalogue-backup |
    gpg --batch --yes --quiet --pinentry-mode loopback --passphrase-file "$PASSFILE" \
      --symmetric --cipher-algo AES256 -o "$out.tmp"
  open_it() { gpg --batch --quiet --pinentry-mode loopback --passphrase-file "$PASSFILE" -d "$out.tmp"; }
else
  out="$DEST/daily/catalogue-complete-$STAMP.tar.gz"   # on the server only: never uploaded without encryption
  tar -czf "$out.tmp" -C "$work" catalogue-backup
  open_it() { cat "$out.tmp"; }
fi
chmod 600 "$out.tmp"
mkdir "$work/check"
open_it | tar -xz -C "$work/check" || failed "the new backup file could not be opened again"
(cd "$work/check/catalogue-backup" && sha256sum --quiet -c SHA256SUMS) ||
  failed "the new backup file is damaged (checksums)"
if [[ -f $work/check/catalogue-backup/app/backend/work/audit_log.db ]]; then
  ok=$(python3 -c "import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute('PRAGMA integrity_check').fetchone()[0])" \
    "$work/check/catalogue-backup/app/backend/work/audit_log.db" 2>&1 || true)
  [[ $ok == ok ]] || failed "the audit log in the new backup is damaged ($ok)"
fi
if [[ -f $work/check/catalogue-backup/release/catalogue-builder.bundle ]]; then
  git bundle list-heads "$work/check/catalogue-backup/release/catalogue-builder.bundle" >/dev/null 2>&1 ||
    failed "the code in the new backup cannot be read"
fi
mv "$out.tmp" "$out"
[[ $(date +%u) != 7 ]] || cp -p "$out" "$DEST/weekly/"
echo "    backup: $out ($(du -h "$out" | cut -f1)), checked"

# older ones: 14 days (daily), 60 days (weekly); the data-only nightly backups of earlier versions after 14 days
find "$DEST/daily" -type f -name 'catalogue-complete-*' -mtime +14 -delete
find "$DEST/weekly" -type f -name 'catalogue-complete-*' -mtime +60 -delete
find "$DEST" -maxdepth 1 -type f -name 'catalogue-nightly-*' -mtime +14 -delete

# 8. the copy off the server
if [[ ! -s $PASSFILE ]]; then
  failed "the backup was made on the server ($out), but NOT encrypted and NOT copied to OneDrive: no passphrase is set yet. Set it once with: ssh -t portal-server sudo catalogue-backup --set-passphrase"
fi
trap - ERR
if [[ -n ${CB_APP:-} ]]; then echo "=== Done (a test copy: not uploaded)"; exit 0; fi
if ! (cd "$B" && "$PY" scripts/onedrive_backup.py "$out"); then
  echo "!! The OneDrive copy failed (the email above says why); the backup is safe on the server." >&2
  exit 1
fi
echo "=== Done $(date '+%F %T')"
