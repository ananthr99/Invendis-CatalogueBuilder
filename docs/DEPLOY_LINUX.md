# Running Invendis Catalogue Builder on the Linux server

The app runs on the same Ubuntu server as the Employee Portal, always on, at
**`https://<server>:8444/`**. Nobody needs to start the backend or frontend in a terminal. After every push to
GitHub, one command on the server installs the new version.

| | |
|---|---|
| Website | `https://<server>:8444/`. `http://<server>:8082/` only redirects to it |
| Backend | service `catalogue-builder` (FastAPI on 127.0.0.1:8010, inside the server only), restarted on failure and at boot |
| Web server | Nginx serves the website and forwards `/api` to the backend. The Employee Portal (8081, 8443, 8000) and the other application (80, 443) are left alone |
| Update | `sudo catalogue-deploy`: fetches the latest commit from GitHub and installs it |
| Data | `/opt/catalogue-builder/app/backend/{work,output,data,assets/logos,config.yaml}`: kept across updates, backed up nightly and before every update |
| Settings | `/etc/catalogue-builder/catalogue.conf` (address, ports, Microsoft IDs, admin). The editors and approvers are edited in the app (Settings > Users and approvers) and kept in `backend/work/` |

All the deployment files are in [`deploy/`](../deploy): `install.sh` does the work, `catalogue-deploy.sh` becomes the
`catalogue-deploy` command, and there are the service, Nginx site and backup script.

## 1. Before the first installation

1. **Push your work to GitHub.** The server installs what is on GitHub (branch `main`), not what is on your PC.
2. **Firewall:** ask IT to open TCP **8082** and **8444** on the server to users, as was done for 8081/8443 for the
   Employee Portal. To use other ports, set `HTTP_PORT` / `HTTPS_PORT` in `catalogue.conf` (section 6).
3. **Microsoft sign-in:** in the Azure portal, open the app registration **Invendis Catalogue Builder** →
   **Authentication** → *Single-page application* → **Add URI**:
   `https://<server>:8444/`, for example `https://172.16.1.159:8444/` (the slash at the end matters).
   Have the **Directory (tenant) ID** and **Application (client) ID** from its Overview page ready.
   If Azure refuses an IP address, ask IT for a DNS name for the server (e.g. `catalogue.invendis.com`), register
   `https://catalogue.invendis.com:8444/` and use that name as `SITE` below.

## 2. First installation

**From your PC, one command** (or double-click `deploy\deploy.cmd`). In PowerShell, in the repository folder:

```powershell
powershell -ExecutionPolicy Bypass -File deploy\deploy-to-server.ps1
```

It checks that your work is pushed, connects to `portal-server`, and sees the app isn't installed yet. It then
runs the installation with the Microsoft IDs from your `backend\.env`, the editors from
`backend\work\allowed_users.txt` (or the older `backend\allowed_users.txt`), and the server's SSH address as the website address (`-Site <name>` to change it).
You type only your sudo password. Add `-DryRun` to see what it would run without running it.

**Or by hand on the server** (`ssh portal-server`):

```bash
git clone https://github.com/ananthr99/Invendis-CatalogueBuilder.git ~/cb-setup
sudo env SITE=172.16.1.159 \
         AZURE_TENANT_ID=<tenant id> AZURE_CLIENT_ID=<client id> \
         EDITORS=first.person@invendis.com,second.person@invendis.com \
         bash ~/cb-setup/deploy/install.sh
rm -rf ~/cb-setup
```

It takes several minutes the first time (packages, Python libraries, Chromium for the PDFs, website build). It ends
with a **Summary**: the website address and anything that still needs attention. The values given with
`sudo env …` are saved in `/etc/catalogue-builder/catalogue.conf` and the editors list, so they're never needed
again.

The first installation starts with the data in the repository: drafts, approvals, built catalogues, the audit log,
the Master Catalogue settings, and so on. **From then on the server is the master copy of that data** (see section 5).

Open `https://<server>:8444/`. The certificate is temporary, so the browser warns the first time: click
**Advanced → Continue**. Then sign in with Microsoft.

## 3. Every new version

Commit and push to GitHub, then run the same script (or double-click `deploy\deploy.cmd`):

```powershell
powershell -ExecutionPolicy Bypass -File deploy\deploy-to-server.ps1
```

It sees the app is installed and runs `sudo catalogue-deploy` on the server (the same as
`ssh -t portal-server sudo catalogue-deploy`). Add `-Status`, `-History` or `-Version <commit>` for the commands
below. It:

1. fetches `main` from GitHub;
2. backs up the data (`/var/backups/catalogue-builder/catalogue-before-update-…`);
3. replaces the backend code, and installs Python libraries only when `requirements.txt` changed;
4. applies what changed **in git** in `backend/data/` and `backend/assets/logos/` since the last deployment,
   and merges `backend/config.yaml` changes into the server's copy (section 5);
5. builds the website (`npm ci` only when `package-lock.json` changed) and swaps it in;
6. restarts the backend, checks it answers, and reloads Nginx.

Other commands:

```bash
sudo catalogue-deploy --status      # installed version, and the latest commit on GitHub
sudo catalogue-deploy --history     # the last deployments: when, which commit, by whom
sudo catalogue-deploy 88f4c69       # install a specific commit, e.g. go back to an earlier version
```

Going back replaces only the program. The data stays as it is.

## 4. Day to day

| Task | How |
|---|---|
| Add or remove an editor | In the app: Settings > Users and approvers (admin and management), tick **Editor**. Applies at once, no restart |
| Backend log | `sudo journalctl -u catalogue-builder -n 100` (add `-f` to follow) |
| Restart the backend | `sudo systemctl restart catalogue-builder` |
| Installation log | `sudo tail -n 100 /var/log/catalogue-builder-install.log` |
| Back up now (complete, encrypted, copied to OneDrive) | `sudo catalogue-backup` |
| Set or change the backup passphrase | `ssh -t portal-server sudo catalogue-backup --set-passphrase` |
| Last nightly backup's result | `sudo journalctl -u catalogue-backup -n 50`; next run: `systemctl list-timers catalogue-backup` |
| Restore | `sudo catalogue-restore <backup>.tar.gz.gpg` (see below) |

### The complete backup

Every night at 00:00 India time (`catalogue-backup.timer`), **`catalogue-backup`** makes one file holding everything
needed to rebuild the Catalogue Builder on a new server, as the Employee Portal's backup does:

| In the backup | What |
|---|---|
| `app/backend/` | all the data: `work/` (drafts, approvals, reviews, settings, users and approvers, the audit log as a consistent copy), `output/` (approved PDFs and Word files, catalogues), `data/` (sources, uploads, new products), `assets/logos/`, `config.yaml` |
| `settings/` | `backend/.env`, the sign-in secret, `/etc/catalogue-builder/` (`catalogue.conf`, the **Microsoft 365 email certificate**, `tls/`) |
| `https/` | the HTTPS certificate and key in use |
| `release/` | the installed version's code (a git bundle of that commit), so a restore needs no GitHub and code and data match |
| `server/` | Nginx site, services, timer, versions, firewall (reference) |
| `RESTORE.txt`, `SHA256SUMS` | how to restore, and a checksum of every file |

- **Encrypted** (gpg, AES-256) with the passphrase in `/etc/catalogue-builder/backup-passphrase` (root only; it is
  never put in the backup). Set it once with `ssh -t portal-server sudo catalogue-backup --set-passphrase`, and keep
  the same passphrase **outside the server** (e.g. a password manager): without it the OneDrive copy can't be opened.
  Without a passphrase the backup stays on the server unencrypted and is **never** uploaded.
- **Checked** after it is made: opened again, every checksum verified, the audit log database integrity-checked, the
  code bundle read.
- **Kept on the server**: `/var/backups/catalogue-builder/daily` (14 days), Sundays also in `weekly/` (60 days).
  Before every update the installer also keeps a quick copy of the data (`catalogue-before-update-*`, last 5).
- **Copied to OneDrive** (set up below): `Backups/CatalogueBuilder/catalogue-backup-latest.tar.gz.gpg`, replaced every
  night (OneDrive keeps the earlier nights as the file's **Version history**); the size is checked after the upload.
- **Any failure** (a step of the backup, or the upload) emails the backup owner (`BACKUP_ONEDRIVE_USER`) and the
  admins.

### Restoring

- **A new server** (Ubuntu 24.04): copy the backup there (`scp catalogue-backup-latest.tar.gz.gpg newserver:`), then
  ```
  gpg -d catalogue-backup-latest.tar.gz.gpg | tar -xz        # asks for the backup passphrase
  sudo bash catalogue-backup/release/restore.sh
  ```
  It puts back the settings, the certificates and all the data, installs the backup's exact version (packages,
  Python, website, service, Nginx, nightly backup) and checks the app answers. Then point the DNS name, and the
  company firewall's port forwarding (public 4000), to the new server. Later updates come from GitHub as usual.
- **The same server** (e.g. after a mistake in the app): `sudo catalogue-restore <backup>.tar.gz.gpg` asks **1 = the data
  only** (settings, certificates and the installed version stay) or **2 = everything** (also `.env`,
  `/etc/catalogue-builder`, the HTTPS certificate and the backup's version). The current data and settings are saved
  first in `/var/backups/catalogue-builder/before-restore/`.
- **Just look inside** (any PC with gpg, e.g. Git Bash): `gpg -d catalogue-backup-latest.tar.gz.gpg | tar -xz`, then
  `cd catalogue-backup && sha256sum -c SHA256SUMS`.

### OneDrive: set up once

1. **Azure** (an admin of the tenant): Entra ID > App registrations > the app that sends the emails
   (`GRAPH_CLIENT_ID`, else `AZURE_CLIENT_ID`) > **API permissions** > Add a permission > Microsoft Graph >
   **Application permissions** > **Files.ReadWrite.All** > Add, then **Grant admin consent**.
2. **The server**: add to `/opt/catalogue-builder/app/backend/.env` (`sudo nano …`), with the OneDrive owner's work
   email:
   ```
   BACKUP_ONEDRIVE_USER=<work email>
   # optional, the file in that OneDrive:
   # BACKUP_ONEDRIVE_PATH=Backups/CatalogueBuilder/catalogue-backup-latest.tar.gz.gpg
   ```
   The email certificate (`GRAPH_CERT_PATH`) must already be set up (it is when approval emails work).
3. **The passphrase**: `ssh -t portal-server sudo catalogue-backup --set-passphrase` (once).
4. **Test**: `sudo catalogue-backup`. It ends with `OneDrive copy: done (<link>)`, or says what is wrong
   (403: step 1 is missing or not consented yet; it can take a few minutes after consent).

## 5. Data: what an update changes and what it keeps

People edit catalogues on the server, so after the first installation:

| In the repository | On the server after `catalogue-deploy` |
|---|---|
| Code (`backend/api`, `core`, `templates`, `frontend/`…) | replaced by the new version |
| `backend/work/`, `backend/output/` | **never touched**: drafts, approvals, built catalogues and the audit log made on the server stay. Committing your PC's `work/` or `output/` does not change the server |
| `backend/data/`, `backend/assets/logos/` | files **changed in git** since the last deployment are copied in (e.g. a new website JSON or image). Files uploaded on the server (product images, new products, logos) are kept. If the same file was changed in both places, git's version wins |
| `backend/config.yaml` | changes from git are **merged** into the server's copy, which the app edits (shared footer). If both changed the same lines, the server's copy is kept and the Summary says so |

## 6. Settings (`/etc/catalogue-builder/catalogue.conf`)

```
SITE=172.16.1.159        website address (DNS name or IP); empty = the server's first IP
HTTP_PORT=8082           redirects to HTTPS
HTTPS_PORT=8444          the port Nginx listens on, on this server
PUBLIC_PORT=             the port people use, when the company firewall publishes the site on another port
                         (e.g. 4000 -> 8444); used for the links in emails. Empty = HTTPS_PORT
API_PORT=8010            backend, inside the server
BRANCH=main              what catalogue-deploy installs
AZURE_TENANT_ID=…        Microsoft sign-in
AZURE_CLIENT_ID=…
SESSION_HOURS=12
```

Edit with `sudo nano /etc/catalogue-builder/catalogue.conf`, then run `sudo catalogue-deploy`. If you change `SITE`
or `HTTPS_PORT`, add the new address as a redirect URI in Azure too.

**Real HTTPS certificate:** copy the certificate (with its chain) and its key to
`/etc/catalogue-builder/tls/fullchain.pem` and `/etc/catalogue-builder/tls/privkey.pem`, set `SITE` to the name the
certificate is for, and run `sudo catalogue-deploy`. The browser warning is then gone.

## 7. When something goes wrong

| Symptom | Cause / fix |
|---|---|
| `Port 8082/8444 is already used` | Something else has it. Choose other ports in `catalogue.conf`. The installer changes nothing before this check |
| The website doesn't open from your PC | Network firewall: `Test-NetConnection <server> -Port 8444` in PowerShell must succeed. Ask IT to open 8082/8444 |
| Sign-in fails with a redirect URI error | The address in the browser must match a redirect URI in Azure exactly, including `https://`, the port and the final `/` |
| "Access denied" after signing in | The email isn't on `VIEWER_DOMAINS` (default invendis.com, which gives the Dashboard only), nothing is ticked for it in Settings > Users and approvers, and it isn't in `ADMIN_EMAILS` |
| *Approve & build* fails | `sudo journalctl -u catalogue-builder -n 100`. The installer prints a test PDF each time and says so in the Summary if Chromium can't |
| `The backend does not answer` during an update | Its log is printed above the message. Fix it and push, or go back: `sudo catalogue-deploy <previous commit>` (`--history` lists them) |
