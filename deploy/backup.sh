#!/usr/bin/env bash
# catalogue-backup [label] [suffix]: archive everything people create in the Catalogue Builder on this server:
# work/ (drafts, approvals, audit log, settings), output/ (built catalogues), data/ (sources, uploads, new
# products), assets/logos/ (uploaded logos) and config.yaml (shared footer).
#
#   sudo catalogue-backup                    nightly at 00:00 India time (catalogue-backup.timer, through
#                                            catalogue-backup-offsite, which also copies it to OneDrive); last 14 kept
#   install.sh runs it as "before-update" before every deployment; the last 5 are kept
#
# Backups are in /var/backups/catalogue-builder. Restore one (stops the app, unpacks over the data, starts it):
#   sudo systemctl stop catalogue-builder
#   sudo tar -xzf /var/backups/catalogue-builder/<file>.tar.gz -C /opt/catalogue-builder/app/backend
#   sudo systemctl start catalogue-builder
set -euo pipefail

B=/opt/catalogue-builder/app/backend
DEST=/var/backups/catalogue-builder
label=${1:-nightly}
suffix=${2:+-$2}
[[ -d $B/work ]] || { echo "Nothing to back up yet ($B/work does not exist)." >&2; exit 0; }
install -d -m 700 "$DEST"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
# a consistent copy of the audit log even while the app is writing to it
if [[ -f $B/work/audit_log.db ]]; then
  python3 - "$B/work/audit_log.db" "$tmp/audit_log.db" <<'PY'
import sqlite3, sys
src, dst = sqlite3.connect(sys.argv[1]), sqlite3.connect(sys.argv[2])
src.backup(dst)
dst.close(); src.close()
PY
fi

items=()
for p in work output data assets/logos config.yaml; do [[ -e $B/$p ]] && items+=("$p"); done
audit=()   # the snapshot goes into the archive as work/audit_log.db
[[ -f $tmp/audit_log.db ]] && audit=(-C "$tmp" --transform='s|^audit_log\.db$|work/audit_log.db|' audit_log.db)
f="$DEST/catalogue-$label-$(date +%Y%m%d-%H%M%S)$suffix.tar.gz"
tar -czf "$f.tmp" --exclude='work/audit_log.db*' -C "$B" "${items[@]}" "${audit[@]}"
mv "$f.tmp" "$f"
chmod 600 "$f"

keep=14; [[ $label == nightly ]] || keep=5
ls -1t "$DEST"/catalogue-"$label"-*.tar.gz 2>/dev/null | tail -n +$((keep + 1)) | xargs -r rm --
echo "$f"
