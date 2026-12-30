#!/usr/bin/env bash
# catalogue-backup-offsite: the nightly backup (catalogue-backup nightly), then a copy of it to OneDrive that replaces
# last night's copy there (backend/scripts/onedrive_backup.py; set up with BACKUP_ONEDRIVE_USER in backend/.env).
#
#   runs every night at 00:00 India time: systemd timer catalogue-backup.timer (install.sh installs it)
#   sudo catalogue-backup-offsite            run it now (to test the OneDrive copy)
#   journalctl -u catalogue-backup -n 30     what the last nightly run said
set -euo pipefail

B=/opt/catalogue-builder/app/backend
f=$(/usr/local/sbin/catalogue-backup nightly | tail -n 1)
echo "Local backup: $f"
[[ -f $f ]] || { echo "No backup file was made, so nothing to copy to OneDrive."; exit 0; }
cd "$B"
exec "$B/.venv/bin/python" "$B/scripts/onedrive_backup.py" "$f"
