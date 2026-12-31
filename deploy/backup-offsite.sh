#!/usr/bin/env bash
# catalogue-backup-offsite: the name of the nightly backup command before 31-12-2026. It is now catalogue-backup (the
# complete, encrypted backup, copied to OneDrive; deploy/backup.sh); this name still works and runs it.
exec /usr/local/sbin/catalogue-backup "$@"
