#!/usr/bin/env bash
# Install or update Invendis Catalogue Builder on an Ubuntu server (24.04). Nothing to type.
#
# First time, from a copy of the repository (see docs/DEPLOY_LINUX.md):
#     git clone https://github.com/ananthr99/Invendis-CatalogueBuilder.git ~/cb-setup
#     sudo bash ~/cb-setup/deploy/install.sh
# After that, for every new commit on GitHub:
#     sudo catalogue-deploy           (fetches the commit, then runs this script from it)
#
# What it sets up (first time) or updates (later):
#   /opt/catalogue-builder/repo       the GitHub checkout being installed (owned by the "catalogue" user)
#   /opt/catalogue-builder/app        the running app: backend/ (code, .venv, data) and frontend/dist (website)
#   /etc/catalogue-builder/           catalogue.conf (address, ports, Microsoft IDs)
#   app/backend/work/                 also the editors (allowed_users.txt) and approvers lists, edited in the app
#   catalogue-builder.service         the backend, always running, restarted on failure and at boot
#   Nginx site on HTTP_PORT/HTTPS_PORT the website; ports 80/443 and other Nginx sites are left alone
#   /var/backups/catalogue-builder    nightly complete backups (catalogue-backup, encrypted, copied to OneDrive),
#                                     and a copy of the data before every update
#
# The program is replaced on every update. What people make in the app is NOT: backend/work, output, data,
# assets/logos and config.yaml are copied from the repository the first time only. Later, only what changed
# in git in data/ and assets/logos/ since the last deployment is applied, and config.yaml changes are merged
# into the server's copy (which the app edits: shared footer).
#
# Safe to run again. Everything it prints is also written to /var/log/catalogue-builder-install.log.
set -euo pipefail

APP=/opt/catalogue-builder
REPO=$APP/repo
LIVE=$APP/app
BUILD=$APP/build
BROWSERS=$APP/ms-playwright
ETC=/etc/catalogue-builder
CONF=$ETC/catalogue.conf
USERS_FILE=$LIVE/backend/work/allowed_users.txt   # the editors: edited in Settings > Users and approvers
OLD_USERS_FILE=$ETC/allowed_users.txt             # where it was before: moved into work/ once
TLS=/etc/ssl/catalogue-builder
LOG=/var/log/catalogue-builder-install.log
SVC=catalogue-builder
USR=catalogue
SRC=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

[[ $EUID -eq 0 ]] || { echo "Run it with sudo:  sudo bash $0" >&2; exit 1; }
[[ -f $SRC/backend/api/main.py && -f $SRC/frontend/package.json ]] ||
  { echo "$SRC is not a Catalogue Builder repository." >&2; exit 1; }
cd /

# ---------------------------------------------------------------------------------------------------------------
# First time, run from a clone elsewhere: make the server's own checkout of the same commit and continue from it.
if [[ $SRC != "$REPO" ]]; then
  command -v git >/dev/null || { apt-get update -q && apt-get install -y -q git; }
  url=$(git -c safe.directory='*' -C "$SRC" remote get-url origin)
  rev=$(git -c safe.directory='*' -C "$SRC" rev-parse HEAD)
  id "$USR" >/dev/null 2>&1 || adduser --system --group --home "$APP" --shell /bin/bash "$USR"
  install -d -o "$USR" -g "$USR" -m 755 "$APP"
  [[ -d $REPO/.git ]] || sudo -u "$USR" -H git clone -q "$url" "$REPO"
  sudo -u "$USR" -H git -C "$REPO" fetch -q --prune --tags origin
  sudo -u "$USR" -H git -C "$REPO" checkout -q -f --detach "$rev"
  exec bash "$REPO/deploy/install.sh"
fi

exec 9>/run/catalogue-builder-install.lock
flock -n 9 || { echo "An installation is already running." >&2; exit 1; }
exec > >(tee -a "$LOG") 2>&1 </dev/null   # never waits for input

step() { echo; echo "==> $*"; }
note() { echo "    $*"; }
# run as the app user: as_cat 'commands using "$1" "$2"…' arg1 arg2…
as_cat() { local script=$1; shift; sudo -u "$USR" -H bash -euo pipefail -c "$script" _ "$@"; }
git_c() { sudo -u "$USR" -H git -C "$REPO" "$@"; }
port_used() { ss -Htln "sport = :$1" | grep -q .; }
TODO=()

REV=$(git_c rev-parse HEAD)
VERSION="$(git_c log -1 --format=%cd --date=format:%Y%m%d-%H%M)-$(git_c rev-parse --short HEAD)"
PREV=$(cat "$APP/DEPLOYED_COMMIT" 2>/dev/null || true)
FIRST=no; [[ -d $LIVE/backend/work ]] || FIRST=yes
echo "=== Catalogue Builder install $(date '+%F %T'): version $VERSION$([[ $FIRST == yes ]] && echo ' (first installation)')"

# ---------------------------------------------------------------------------------------------------------------
step "1. Settings ($CONF)"
install -d -m 755 "$ETC"
[[ -f $CONF ]] || install -m 644 "$REPO/deploy/catalogue.conf.example" "$CONF"
sed -i 's/\r$//' "$CONF"
set_conf() { # set_conf KEY VALUE: replace the line, or add it
  if grep -qE "^$1=" "$CONF"; then sed -i "s|^$1=.*|$1=$2|" "$CONF"; else echo "$1=$2" >> "$CONF"; fi
}
# values given on the command line (sudo env AZURE_TENANT_ID=… bash install.sh) are saved for next time
for k in SITE AZURE_TENANT_ID AZURE_CLIENT_ID; do
  v=${!k:-}
  if [[ -n $v ]]; then set_conf "$k" "$v"; fi
done
conf() { grep -E "^$1=" "$CONF" | head -1 | cut -d= -f2- | sed -E 's/[[:space:]]+#.*$//; s/^"(.*)"$/\1/; s/[[:space:]]*$//' || true; }
SITE=$(conf SITE);                 [[ -n $SITE ]] || SITE=$(hostname -I | awk '{print $1}')
HTTP_PORT=$(conf HTTP_PORT);       HTTP_PORT=${HTTP_PORT:-8082}
HTTPS_PORT=$(conf HTTPS_PORT);     HTTPS_PORT=${HTTPS_PORT:-8444}
API_PORT=$(conf API_PORT);         API_PORT=${API_PORT:-8010}
# the port people use from outside (the company firewall forwards it to HTTPS_PORT here); empty = HTTPS_PORT
PUBLIC_PORT=$(conf PUBLIC_PORT);   PUBLIC_PORT=${PUBLIC_PORT:-$HTTPS_PORT}
TENANT=$(conf AZURE_TENANT_ID)
CLIENT=$(conf AZURE_CLIENT_ID)
HOURS=$(conf SESSION_HOURS);       HOURS=${HOURS:-12}
ADMINS=$(conf ADMIN_EMAILS | tr -d ' ')
[[ -z $ADMINS || $ADMINS =~ ^[A-Za-z0-9._%+@,-]+$ ]] || { echo "Not a valid ADMIN_EMAILS in $CONF: '$ADMINS'" >&2; exit 1; }
[[ $SITE =~ ^[A-Za-z0-9.-]+$ ]] || { echo "Not a valid website address (SITE in $CONF): '$SITE'" >&2; exit 1; }
for p in "$HTTP_PORT" "$HTTPS_PORT" "$API_PORT" "$PUBLIC_PORT"; do
  [[ $p =~ ^[0-9]+$ ]] || { echo "Not a valid port in $CONF: '$p'" >&2; exit 1; }
done
[[ $HTTP_PORT != 80 && $HTTPS_PORT != 443 ]] || { echo "Ports 80/443 belong to another application here." >&2; exit 1; }
APP_URL="https://$SITE:$PUBLIC_PORT"          # the address people open, and the links in emails
id "$USR" >/dev/null 2>&1 || adduser --system --group --home "$APP" --shell /bin/bash "$USR"
if [[ $PUBLIC_PORT != "$HTTPS_PORT" ]]; then
  note "website $APP_URL (the firewall forwards $PUBLIC_PORT to Nginx on $HTTPS_PORT here), API on 127.0.0.1:$API_PORT"
else
  note "website $APP_URL, API on 127.0.0.1:$API_PORT"
fi

step "2. Ports $HTTP_PORT, $HTTPS_PORT and $API_PORT"
if [[ ! -e /etc/nginx/sites-enabled/$SVC ]]; then
  for p in "$HTTP_PORT" "$HTTPS_PORT"; do
    if port_used "$p"; then
      ss -tlnp "sport = :$p"
      echo "Port $p is already used (above). Choose another one in $CONF, then run this again." >&2; exit 1
    fi
  done
fi
if ! systemctl is-active --quiet "$SVC" && port_used "$API_PORT"; then
  ss -tlnp "sport = :$API_PORT"
  echo "Port $API_PORT is already used (above). Choose another API_PORT in $CONF, then run this again." >&2; exit 1
fi
note "free"

step "3. Packages (Python, Node.js, Nginx, fonts)"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q ca-certificates curl openssl rsync git build-essential python3 python3-venv python3-dev \
  fontconfig fonts-liberation fonts-dejavu-core gnupg
if ! command -v nginx >/dev/null; then
  # don't let a fresh Nginx start with its default page on port 80 (another application's)
  printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d; chmod 755 /usr/sbin/policy-rc.d
  apt-get install -y -q nginx || { rm -f /usr/sbin/policy-rc.d; exit 1; }
  rm -f /usr/sbin/policy-rc.d /etc/nginx/sites-enabled/default
fi
if ! command -v node >/dev/null || ! command -v npm >/dev/null; then
  apt-get install -y -q nodejs npm
fi
node_major=$(node -p 'process.versions.node.split(".")[0]')
(( node_major >= 18 )) || { echo "Node.js 18 or newer is needed to build the website (found $(node -v))." >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' ||
  { echo "Python 3.10 or newer is needed (found $(python3 --version))." >&2; exit 1; }
systemctl enable -q --now nginx
note "python $(python3 --version | cut -d' ' -f2), node $(node -v), $(nginx -v 2>&1 | cut -d' ' -f3)"

step "4. App user and folders"
chmod 755 "$APP"           # Nginx reads the website files; settings and data are protected separately
install -d -o "$USR" -g "$USR" -m 755 "$LIVE" "$LIVE/backend" "$LIVE/frontend" "$BUILD" "$BROWSERS"
note "$APP (user $USR)"

# ---------------------------------------------------------------------------------------------------------------
if [[ $FIRST == no ]]; then
  step "5. Backing up the data before updating"
  note "$(bash "$REPO/deploy/backup.sh" before-update "$VERSION")"
fi

step "6. Code"
# never replaced from the repository: settings, the Python environment, and everything the app writes
rsync -a --delete --chown="$USR:$USR" \
  --exclude=/.env --exclude=/.session_secret --exclude=/allowed_users.txt --exclude='/.venv*/' \
  --exclude=/work/ --exclude=/output/ --exclude=/data/ --exclude=/assets/logos/ --exclude=/config.yaml \
  --exclude='/*.pdf' --exclude=__pycache__/ "$REPO/backend/" "$LIVE/backend/"   # *.pdf: built Master Catalogues
note "backend code of $VERSION"

step "7. Data (drafts, catalogues, sources, uploads, logos, config.yaml)"
STATE_DIRS=(work output data assets/logos)
if [[ $FIRST == yes ]]; then
  for d in "${STATE_DIRS[@]}"; do
    as_cat 'mkdir -p "$1"' "$LIVE/backend/$d"
    rsync -a --chown="$USR:$USR" "$REPO/backend/$d/" "$LIVE/backend/$d/"
  done
  install -o "$USR" -g "$USR" -m 644 "$REPO/backend/config.yaml" "$LIVE/backend/config.yaml"
  note "first installation: started with the data in the repository"
elif [[ -n $PREV ]] && git_c cat-file -e "$PREV^{commit}" 2>/dev/null; then
  # what changed in git in data/ and assets/logos/ since the last deployment (new website JSONs, images, ...)
  n=0
  while IFS= read -r -d '' st && IFS= read -r -d '' path; do
    rel=${path#backend/}
    if [[ $st == D ]]; then
      rm -f "$LIVE/backend/$rel"
    else
      as_cat 'mkdir -p "$1"' "$(dirname "$LIVE/backend/$rel")"
      install -o "$USR" -g "$USR" -m 644 "$REPO/$path" "$LIVE/backend/$rel"
    fi
    n=$((n + 1))
  done < <(git_c diff --no-renames --name-status -z "$PREV" "$REV" -- backend/data backend/assets/logos)
  note "$n file(s) in data/ and assets/logos/ updated from git; work/ and output/ kept as they are"
  # config.yaml: the app edits it (shared footer), so merge the repository's changes into the server's copy
  if ! git_c diff --quiet "$PREV" "$REV" -- backend/config.yaml; then
    tmp=$(mktemp -d)
    git_c show "$PREV:backend/config.yaml" > "$tmp/base"
    if git merge-file -p "$LIVE/backend/config.yaml" "$tmp/base" "$REPO/backend/config.yaml" > "$tmp/merged"; then
      install -o "$USR" -g "$USR" -m 644 "$tmp/merged" "$LIVE/backend/config.yaml"
      note "config.yaml: changes from git merged into the server's copy"
    else
      TODO+=("config.yaml changed both in git and on the server (shared footer) in the same lines: the server's copy was kept. Compare $LIVE/backend/config.yaml with $REPO/backend/config.yaml and edit the server's copy.")
    fi
    rm -rf "$tmp"
  fi
else
  note "previous version unknown: data and config.yaml kept as they are"
fi
for d in "${STATE_DIRS[@]}"; do as_cat 'mkdir -p "$1"' "$LIVE/backend/$d"; done

# the editors list lives in work/ (the app edits it; deployments never replace it; in the nightly backup)
if [[ ! -f $USERS_FILE ]]; then
  if [[ -f $OLD_USERS_FILE ]]; then
    install -o "$USR" -g "$USR" -m 640 "$OLD_USERS_FILE" "$USERS_FILE"
    # kept (older versions read it), marked as no longer used
    sed -i "1i # NOT USED ANY MORE: the editors list is now $USERS_FILE, edited in Settings > Users and approvers." "$OLD_USERS_FILE"
    note "editors list moved from $OLD_USERS_FILE to $USERS_FILE (edit it in Settings > Users and approvers)"
  else
    {
      echo "# Editors: who may sign in to Datasheet Builder, one Microsoft work email per line. Edited in Settings."
      [[ -z ${EDITORS:-} ]] || tr ', ' '\n\n' <<<"$EDITORS" | grep -E '@' || true
    } > "$USERS_FILE"
    chown "$USR:$USR" "$USERS_FILE"; chmod 640 "$USERS_FILE"
  fi
fi

step "8. Python packages and the PDF engine (Chromium)"
as_cat '
  cd "$1"
  [[ -x .venv/bin/python ]] || python3 -m venv .venv
  sha=$(sha256sum requirements.txt | cut -c1-64)
  if [[ $(cat .venv/.requirements-sha 2>/dev/null) != "$sha" ]]; then
    .venv/bin/pip install -q --disable-pip-version-check --upgrade pip
    .venv/bin/pip install -q --disable-pip-version-check -r requirements.txt
    echo "$sha" > .venv/.requirements-sha
    rm -f .venv/.chromium-ok
  fi' "$LIVE/backend"
if [[ ! -f $LIVE/backend/.venv/.chromium-ok ]]; then
  "$LIVE/backend/.venv/bin/python" -m playwright install-deps chromium          # system libraries (apt)
  as_cat 'PLAYWRIGHT_BROWSERS_PATH="$1" "$2/.venv/bin/python" -m playwright install chromium
          touch "$2/.venv/.chromium-ok"' "$BROWSERS" "$LIVE/backend"
fi
if as_cat 'cd "$2" && PLAYWRIGHT_BROWSERS_PATH="$1" .venv/bin/python -c "
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(); pg.set_content(\"<p>ok</p>\"); pg.pdf(); b.close()"' \
   "$BROWSERS" "$LIVE/backend"; then
  note "ok (test PDF printed)"
else
  TODO+=("The PDF engine (Chromium) could not print a test page (error above): Approve & build will fail.")
fi

step "9. Backend settings (backend/.env)"
ENV=$LIVE/backend/.env
if [[ ! -f $ENV ]]; then
  install -o "$USR" -g "$USR" -m 600 "$REPO/backend/.env.example" "$ENV"
  sed -i 's/\r$//' "$ENV"
fi
set_env() { # set_env KEY VALUE: replace the line (commented out or not), or add it
  if grep -qE "^#? *$1=" "$ENV"; then sed -i -E "s|^#? *$1=.*|$1=$2|" "$ENV"; else echo "$1=$2" >> "$ENV"; fi
}
set_env AZURE_TENANT_ID "$TENANT"
set_env AZURE_CLIENT_ID "$CLIENT"
set_env ALLOWED_USERS_FILE "$USERS_FILE"
set_env SESSION_HOURS "$HOURS"
set_env COOKIE_SECURE 1                     # the website is HTTPS
set_env COOKIE_SAMESITE lax
set_env PUBLIC_URL "$APP_URL"                # the links in approval emails
set_env ADMIN_EMAILS "$ADMINS"               # may always sign in and edit the editors and approvers in Settings
sed -i -E '/^AUTH_DISABLED=/d' "$ENV"       # never on a server
sed -i -E '/^DEV_ACT_AS=/d' "$ENV"          # the local "Act as" testing switch: never on a server
chown "$USR:$USR" "$ENV"; chmod 600 "$ENV"
[[ -n $TENANT && -n $CLIENT ]] ||
  TODO+=("Microsoft sign-in is not set up, so nobody can sign in: put AZURE_TENANT_ID and AZURE_CLIENT_ID in $CONF, then run: sudo catalogue-deploy")
[[ -n $ADMINS ]] ||
  TODO+=("No admin: put ADMIN_EMAILS=<your work email> in $CONF, then run: sudo catalogue-deploy. The admin sets up the editors and approvers in Settings > Users and approvers.")
grep -qE '^[^#[:space:]]+@' "$USERS_FILE" ||
  TODO+=("No editors yet: the admin adds them in Settings > Users and approvers (tick Editor). It applies at once.")
note "sign-in: $([[ -n $TENANT && -n $CLIENT ]] && echo "Microsoft IDs set" || echo "NOT SET"); editors: $(grep -cE '^[^#[:space:]]+@' "$USERS_FILE" || true)"

step "10. Website (frontend build)"
as_cat '
  rsync -a --delete --exclude=/node_modules/ --exclude=/dist/ --exclude=/.env --exclude="*.tsbuildinfo" "$1/" "$2/"
  cd "$2"
  sha=$(sha256sum package-lock.json | cut -c1-64)
  if [[ ! -d node_modules || $(cat node_modules/.lock-sha 2>/dev/null) != "$sha" ]]; then
    npm ci --no-audit --no-fund --loglevel=error
    echo "$sha" > node_modules/.lock-sha
  fi
  rm -rf dist
  npm run build --silent' "$REPO/frontend" "$BUILD/frontend"
[[ -f $BUILD/frontend/dist/index.html ]] || { echo "The website build produced no dist/index.html." >&2; exit 1; }
# copied next to the live one, then swapped, so users never see a half-copied site
rm -rf "$LIVE/frontend/dist-new" "$LIVE/frontend/dist-old"
rsync -a --chown="$USR:$USR" "$BUILD/frontend/dist/" "$LIVE/frontend/dist-new/"
[[ ! -d $LIVE/frontend/dist ]] || mv "$LIVE/frontend/dist" "$LIVE/frontend/dist-old"
mv "$LIVE/frontend/dist-new" "$LIVE/frontend/dist"
rm -rf "$LIVE/frontend/dist-old"
note "ok"

step "11. Backend service ($SVC)"
sed -e 's/\r$//' -e "s/__API_PORT__/$API_PORT/g" "$REPO/deploy/catalogue-builder.service" > "/etc/systemd/system/$SVC.service"
systemctl daemon-reload
systemctl enable -q "$SVC"
systemctl restart "$SVC"
ok=""
for _ in $(seq 1 20); do
  if curl -fsS "http://127.0.0.1:$API_PORT/api/health" >/dev/null 2>&1; then ok=yes; break; fi
  sleep 2
done
if [[ -z $ok ]]; then
  journalctl -u "$SVC" -n 40 --no-pager || true
  echo "!! The backend does not answer (its log is above). Data backup: /var/backups/catalogue-builder" >&2
  exit 1
fi
note "running"

step "12. Nginx on $HTTP_PORT (redirect) and $HTTPS_PORT (HTTPS)"
SELF=$TLS/SELF-SIGNED   # exists while a temporary certificate is in use; holds the address it was made for
install -d -m 755 "$TLS"
if [[ -s $ETC/tls/fullchain.pem && -s $ETC/tls/privkey.pem ]]; then
  # a real certificate, put here by hand: /etc/catalogue-builder/tls/fullchain.pem and privkey.pem
  install -m 644 "$ETC/tls/fullchain.pem" "$TLS/fullchain.pem"
  install -m 600 "$ETC/tls/privkey.pem" "$TLS/privkey.pem"
  rm -f "$SELF"
  note "certificate from $ETC/tls"
elif [[ ! -s $TLS/fullchain.pem || ( -f $SELF && $(cat "$SELF") != "$SITE" ) ]]; then
  if [[ $SITE =~ ^[0-9.]+$ ]]; then san="IP:$SITE"; else san="DNS:$SITE"; fi
  openssl req -x509 -newkey rsa:2048 -nodes -days 825 -subj "/CN=$SITE/O=Invendis Catalogue Builder (temporary)" \
    -addext "subjectAltName=$san" -keyout "$TLS/privkey.pem" -out "$TLS/fullchain.pem" 2>/dev/null
  chmod 600 "$TLS/privkey.pem"; chmod 644 "$TLS/fullchain.pem"
  echo "$SITE" > "$SELF"
  note "temporary self-signed certificate made for $SITE"
fi
[[ ! -f $SELF ]] || TODO+=("Temporary certificate: browsers warn the first time (Advanced > Continue). For a real one, put fullchain.pem and privkey.pem in $ETC/tls/ and run: sudo catalogue-deploy")
had_site=no
if [[ -e /etc/nginx/sites-available/$SVC ]]; then cp "/etc/nginx/sites-available/$SVC" /run/catalogue-nginx.bak; had_site=yes; fi
sed -e 's/\r$//' -e "s|__SITE__|$SITE|g" -e "s|__HTTP_PORT__|$HTTP_PORT|g" -e "s|__HTTPS_PORT__|$HTTPS_PORT|g" \
    -e "s|__API_PORT__|$API_PORT|g" -e "s|__ROOT__|$APP|g" "$REPO/deploy/nginx.conf" > "/etc/nginx/sites-available/$SVC"
ln -sf "/etc/nginx/sites-available/$SVC" "/etc/nginx/sites-enabled/$SVC"
if nginx -t 2>&1; then
  systemctl reload nginx
  sleep 1
  page=$(curl -fsSk --resolve "$SITE:$HTTPS_PORT:127.0.0.1" "https://$SITE:$HTTPS_PORT/" || true)
  if curl -fsSk --resolve "$SITE:$HTTPS_PORT:127.0.0.1" "https://$SITE:$HTTPS_PORT/api/health" >/dev/null &&
     [[ $page == *'id="root"'* ]]; then
    note "the website answers on port $HTTPS_PORT of this server"
  else
    TODO+=("Nginx is on, but https://$SITE:$HTTPS_PORT/ did not answer on this server: see  sudo journalctl -u nginx")
  fi
else
  # never leave Nginx broken for the other applications
  if [[ $had_site == yes ]]; then cp /run/catalogue-nginx.bak "/etc/nginx/sites-available/$SVC"
  else rm -f "/etc/nginx/sites-enabled/$SVC"; fi
  systemctl reload nginx || true
  TODO+=("Nginx did not accept the Catalogue Builder site (error above); the previous state was put back.")
fi
if ufw status 2>/dev/null | grep -q '^Status: active'; then
  ufw allow "$HTTP_PORT,$HTTPS_PORT/tcp" >/dev/null
  note "firewall (ufw): $HTTP_PORT and $HTTPS_PORT allowed"
else
  note "ufw is off: if another firewall is used, TCP $HTTP_PORT and $HTTPS_PORT must be open to the users"
fi

step "13. Commands and the nightly complete backup"
sed 's/\r$//' "$REPO/deploy/catalogue-deploy.sh" > /usr/local/sbin/catalogue-deploy && chmod 755 /usr/local/sbin/catalogue-deploy
sed 's/\r$//' "$REPO/deploy/backup.sh" > /usr/local/sbin/catalogue-backup && chmod 755 /usr/local/sbin/catalogue-backup
sed 's/\r$//' "$REPO/deploy/backup-offsite.sh" > /usr/local/sbin/catalogue-backup-offsite && chmod 755 /usr/local/sbin/catalogue-backup-offsite
sed 's/\r$//' "$REPO/deploy/restore.sh" > /usr/local/sbin/catalogue-restore && chmod 755 /usr/local/sbin/catalogue-restore
# nightly at 00:00 India time, whatever the server's time zone; run at start-up if the server was off at midnight.
# The complete backup (data, settings, certificates, code version), encrypted, checked, then copied to OneDrive when
# BACKUP_ONEDRIVE_USER is set in backend/.env.
rm -f /etc/cron.d/catalogue-builder          # the old 02:15 cron job: replaced by this timer
cat > /etc/systemd/system/catalogue-backup.service <<'UNIT'
[Unit]
Description=Invendis Catalogue Builder: complete backup, copied to OneDrive
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/catalogue-backup
UNIT
cat > /etc/systemd/system/catalogue-backup.timer <<'UNIT'
[Unit]
Description=Invendis Catalogue Builder: complete backup every night at 00:00 India time

[Timer]
OnCalendar=*-*-* 00:00:00 Asia/Kolkata
Persistent=true

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable -q --now catalogue-backup.timer
onedrive=$(grep -E '^BACKUP_ONEDRIVE_USER=.+' "$LIVE/backend/.env" 2>/dev/null | cut -d= -f2- || true)
note "sudo catalogue-deploy (update), sudo catalogue-backup (back up now), sudo catalogue-restore <file>; nightly 00:00 IST in /var/backups/catalogue-builder$([[ -n $onedrive ]] && echo ", copied to OneDrive of $onedrive" || echo " (OneDrive copy: not set up)")"
if [[ ! -s $ETC/backup-passphrase ]]; then
  TODO+=("Backup passphrase not set: the nightly backup stays on the server (unencrypted) and is NOT copied to OneDrive. Set it once, from the PC: ssh -t portal-server sudo catalogue-backup --set-passphrase  (keep the same passphrase somewhere outside the server)")
fi

# ---------------------------------------------------------------------------------------------------------------
echo "$REV" > "$APP/DEPLOYED_COMMIT"
echo "$VERSION" > "$APP/DEPLOYED"
echo "$(date '+%F %T')  $VERSION  by ${SUDO_USER:-root}  $(git_c log -1 --format=%s | cut -c1-80)" >> "$APP/deploy-history.log"

step "Summary"
echo
echo "  Version:  $VERSION"
echo "  Website:  $APP_URL"
[[ $PUBLIC_PORT == "$HTTPS_PORT" ]] || echo "  On this network also:  https://$(hostname -I | awk '{print $1}'):$HTTPS_PORT/"
echo "  Update:   sudo catalogue-deploy        (after every push to GitHub)"
echo "  Log:      $LOG"
if [[ $FIRST == yes ]]; then
  TODO+=("Microsoft app registration > Authentication > Single-page application: add the redirect URI  $APP_URL/")
fi
if ((${#TODO[@]})); then
  echo
  echo "  Needs attention:"
  for t in "${TODO[@]}"; do echo "  - $t"; done
else
  echo
  echo "  All done."
fi
echo
