# Invendis Catalogue Builder

Builds the uniform one-page A4 product catalogue (PDF + editable Word) — the same catalogues, the same engine and the
same features as **CatalogueGenerator** (the Streamlit app), with a friendlier web UI and one new ability:
**creating a catalogue for a new product that isn't on the website yet.**

The project is two separate programs: a **backend** (Python API + catalogue engine) and a **frontend** (React web
UI). On your PC each runs in its own terminal. On the server both run permanently behind Nginx.

| Where | Address | How it runs |
|---|---|---|
| **Server (live)** | **https://172.16.1.159:8444/** | Always on (systemd + Nginx). Updated with `deploy\deploy.cmd`. See [Deploying to the server](#deploying-to-the-server) |
| Your PC (development) | http://localhost:5173 | Backend and frontend started by hand. See [Setup](#setup-once) and [Run](#run--terminal-1-backend-first) |

```
Invendis-CatalogueBuilder/
├─ backend/                 Python · FastAPI  — the API on port 8000
│  ├─ api/                  HTTP API (routers: products, records, library, admin, master, audit_log)
│  │                        auth.py = Microsoft sign-in · audit.py = audit log
│  ├─ core/                 catalogue engine — copied unchanged from CatalogueGenerator
│  │  └─ custom_products.py   new: products created in the app
│  ├─ templates/ assets/    page template, fonts, logos (unchanged)
│  ├─ config.yaml           paths, company, brand, categories (unchanged)
│  ├─ data/ work/ output/   sources, drafts & approvals, built catalogues
│  ├─ .env                  Microsoft IDs and other settings (copy of .env.example, not in git)
│  ├─ allowed_users.txt     the editors (not in git)
│  └─ requirements.txt
├─ frontend/                React · TypeScript · Vite  — the web UI people open in the browser
│  ├─ src/                  app shell, product editor, wizard, settings, master catalogue
│  └─ .env                  where the backend is (copy of .env.example)
├─ deploy/                  Linux server deployment: deploy.cmd / deploy-to-server.ps1 (run on your PC),
│                           install.sh, catalogue-deploy.sh, service, Nginx site, backup script
└─ docs/DEPLOY_LINUX.md     the full server guide
```

The browser only talks to the **frontend's URL**. The frontend server forwards every `/api/...` request to the
backend (`BACKEND_URL` in `frontend/.env`), so the backend never needs to be exposed to users. On the server,
Nginx does the same job.

## Setup (once)

Needs Python 3.10 and Node.js 18+. In PowerShell:

```powershell
# backend
cd backend
py -3.10 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium          # headless browser used to print the PDF
cd ..

# frontend
cd frontend
npm install
copy .env.example .env               # BACKEND_URL=http://127.0.0.1:8000
cd ..
```

## Sign-in with Microsoft (once)

Only people whose Microsoft work account is on the **editors list** can use Invendis Catalogue Builder. Everyone else sees
"Access denied". Sign-in is done by Microsoft Entra ID (Azure AD). No client secret is needed.

**1. Create the app registration** in the Azure portal (https://entra.microsoft.com → *Identity* → *Applications* →
*App registrations* → **New registration**):

| Setting | Value |
|---|---|
| Name | `Invendis Catalogue Builder` |
| Supported account types | **Accounts in this organizational directory only** (single tenant) |
| Redirect URI | platform **Single-page application (SPA)**, `http://localhost:5173/` |

Click **Register**. On the app's **Overview** page, copy the **Application (client) ID** and the **Directory (tenant) ID**.

Then go to **Authentication** → *Single-page application* → **Add URI** and add every other address the UI is opened
from, each ending in `/`:
- `http://localhost:4173/` for `npm run preview`
- `https://172.16.1.159:8444/` for the server (already added). If the server's address ever changes (for example
  to a DNS name), add the new one here too. Apart from localhost, it must be https.

Nothing else is needed. The default *User.Read* permission is enough. Users may be asked once to consent; if your
company blocks user consent, an admin clicks **API permissions → Grant admin consent**.

**2. Configure the backend:**

```powershell
cd backend
copy .env.example .env                       # then fill in AZURE_TENANT_ID and AZURE_CLIENT_ID
copy allowed_users.example.txt allowed_users.txt
```

**3. List the editors** in `backend/allowed_users.txt`, one work email per line, for example
`jane.doe@yourcompany.com`. Changes take effect immediately, with no restart. Removing someone signs them out at their
next click. This file is for your PC. The server has its own list (see
[Deploying to the server](#deploying-to-the-server)).

Notes:
- Open the UI as **`http://localhost:5173`**, not `127.0.0.1`. The address must match a registered redirect URI exactly.
- A sign-in lasts 12 hours (`SESSION_HOURS`). The **sign-out** button is in the top-right corner.
- For local work without Azure you can set `AUTH_DISABLED=1` in `backend/.env`. Sign-in is then off and anyone who can
  reach the backend can edit. **Never use this on a server.**
- If the backend has no tenant/client ID (and `AUTH_DISABLED` isn't set), it refuses all requests and the UI says so.

All backend settings (in `backend/.env`, or as environment variables, which take precedence):

| Setting | Meaning |
|---|---|
| `AZURE_TENANT_ID`, `AZURE_CLIENT_ID` | the app registration's IDs (Microsoft sign-in) |
| `ALLOWED_USERS_FILE` | the editors list (default `allowed_users.txt`) |
| `SESSION_SECRET` | signs the sign-in cookie. Empty: generated once into `backend/.session_secret` |
| `SESSION_HOURS` | how long a sign-in lasts (default 12) |
| `COOKIE_SECURE` | `1` when the site is HTTPS (set on the server) |
| `COOKIE_SAMESITE` | `lax` (default), or `none` only if the frontend and backend are on different sites |
| `CORS_ORIGINS` | only if the frontend calls the backend on another URL |
| `AUDIT_DB` | where the audit log is stored (default `work/audit_log.db`) |
| `AUTH_DISABLED` | `1` = no sign-in, for local work only |

## Audit log

Every signed-in editor can open **Audit log** in the top bar. It shows who did what and when:

- sign-ins, refused sign-ins (people not on the list) and sign-outs
- product created, edited (which sections), approved & built, reopened, kept delivered version, edits discarded,
  re-imported, images uploaded, deleted, downloaded
- batch rebuilds, shared footer changes (old → new values), logos added/deleted, Master Catalogue settings and builds,
  catalogues marked completed, background jobs that failed

Filter by person, action, product and dates, search, click a row for full details, and **Export to Excel (CSV)**.
Each product page shows its last change ("Approved & built by … · date") with a **History** link.

- Autosave runs every few seconds, so one person's edits to one product within 30 minutes are merged into a single
  "Edited" row (number of saves, first and last time, sections changed).
- Stored in `backend/work/audit_log.db` (SQLite; change with `AUDIT_DB`). Back it up with the rest of `work/`.
  Entries can't be edited or deleted from the app. Times are stored in UTC and shown in each viewer's local time.

## Page numbers

A product's own PDF and Word file (the downloads) have **no page number**. The page number (*Page no.* in the
editor's Header step) is printed only in the **Master Catalogue**. *Approve & build* therefore writes two PDFs:

```
output/<NAME>/<NAME>_Catalogue.pdf / .docx / .html      download: no page number
output/<NAME>/master/<NAME>_Catalogue_master.pdf         with "Page NN": used by the Master Catalogue
```

The Master Catalogue uses the `master/` copy, or the single PDF for catalogues built before this change (those still
show their page number). To remove the number from older downloads, rebuild them (Settings → batch rebuild).

## Branding

The UI uses the Invendis brand from the Employee Portal: logo blue `#000099`, logo red `#FE0000` (accents only),
Inter font, the official logo and favicons (`frontend/public/`). Colours are CSS tokens at the top of
`frontend/src/styles.css`.

## Run — terminal 1: backend first

```powershell
cd backend
.venv\Scripts\activate
uvicorn api.main:app --port 8000
```

Check: http://localhost:8000/api/health → `{"ok": true}`. API documentation (every endpoint, try-it-out):
http://localhost:8000/docs

## Run — terminal 2: frontend

```powershell
cd frontend
npm run dev
```

Open **http://localhost:5173**. Changes to the UI code reload instantly. (For backend development add `--reload` to
the uvicorn command.)

To run the built, production version of the UI instead:

```powershell
npm run build                        # → frontend/dist/
npm run preview                      # serves dist/ on http://localhost:4173, forwarding /api to the backend
```

Stop either one with **Ctrl+C**.

## Using it

**Products** (sidebar): search, filter **All · To do · Reopened · Completed** with counts, progress bar, products grouped
by category, ● completed (locked) · ● reopened · ● draft · ○ not started. The open product stays listed whatever the
filter. Products you created are on top, tagged **NEW**.

**Editing a product** — ten numbered steps, with Back / Next buttons at the bottom:
1 Sources (website JSON vs Master PDF differences, Master Catalogue pages + re-import, product image, discard edits) ·
2 Header · 3 Tiles & highlights (symbols shown as pictures, logo library) · 4 Hardware · 5 Software · 6 Ordering
(table and/or image, load from JSON / Master PDF) · 7 Physical & use cases · 8 Compliance (ready-made marks, reset to
defaults) · 9 Footer (per-product overrides, ✎) · 10 Page layout (section placement, text size).
- Every table: switch rows on/off, add, delete and **reorder rows with ↑ ↓**.
- The **live preview** on the right is the real page template, updated as you type and scaled to fit.
- Edits are **auto-saved as a draft** ("Draft saved" next to the title).
- Tick the review box, then **Approve & build** → `output/<NAME>/<NAME>_Catalogue.pdf`, `.docx`, `.html`. The product is
  then completed and locked, showing the delivered PDF with download buttons and **Next to do**.
- **Reopen for editing** unlocks it; **Keep delivered version** locks it again unchanged.

**New product** (top right) — a short wizard:
- **Start from scratch** — type the key specs (CPU, RAM, ports, Wi-Fi, power, …); the spec tiles, highlights, hardware
  table and compliance marks are filled in automatically, as for website products.
- **Copy an existing catalogue** — duplicate a similar product's page with every section and setting, then change what
  differs.
- **From a Master Catalogue page** — pick the product's page in the Master PDF; its specs and ordering table are read
  from there.

Then add an image and it opens in the editor as a draft. New products are stored as product JSONs in
`backend/data/json/custom/` (same format as the website JSONs) and can be deleted from the editor; website products
can't be deleted.

**Master Catalogue** (top bar): logos & output folder, cover page fields, index heading and category order, product →
display name / category mapping, preview of cover & index, approve and build with progress, download.

**Settings** (top bar): sources & folders, completed products (scan the output folder again, mark products as
completed by hand), batch rebuild (optionally including products built with the earlier version), the shared footer
(+ "rebuild completed products now"), and the logo library.

## Data

`backend/data`, `backend/work` and `backend/output` started as a **copy** of CatalogueGenerator's on 2026-12-17.
The two apps don't share files: work done in one doesn't appear in the other. To use other folders, set `paths` in
`backend/config.yaml` (absolute paths are fine).

**Since the server went live (2026-12-18), the server holds the real data**: drafts, approvals, built catalogues,
the audit log and the shared footer made by the editors. The copies in this repository are only for development.
Deploying never overwrites the server's `work/` or `output/`. Built catalogues are downloaded from the app (product
page: PDF / Word, Master Catalogue page: PDF), so nobody needs access to the server's folders.

## Deploying to the server

The app runs on the company's Ubuntu server (the one that also hosts the Employee Portal), always on, at
**https://172.16.1.159:8444/**. `http://172.16.1.159:8082/` only redirects there. Nobody starts anything in a
terminal: the backend is a systemd service (`catalogue-builder`) that restarts on failure and at boot, and Nginx
serves the built website and forwards `/api` to the backend.

The full guide (layout, settings, data rules, troubleshooting) is [docs/DEPLOY_LINUX.md](docs/DEPLOY_LINUX.md).

### Deploying a new version

The server installs what is on **GitHub** (branch `main`), not what is on your PC. So:

1. Commit and push:
   ```powershell
   git add -A
   git commit -m "what changed"
   git push
   ```
2. Double-click **`deploy\deploy.cmd`**, or in PowerShell, in the repository folder:
   ```powershell
   powershell -ExecutionPolicy Bypass -File deploy\deploy-to-server.ps1
   ```
3. Type your **sudo password** for the server when `[sudo] password for …` appears. Nothing is shown while you type.
   An update takes a minute or two and ends with a **Summary**.

The script runs on your PC and connects to the server over SSH (host alias `portal-server` in `~\.ssh\config`, the
same as for the Employee Portal). It stops if you have changes that aren't committed or pushed, so you never deploy an
old version by mistake. On the server it runs `sudo catalogue-deploy`, which:

- backs up the data first;
- replaces the code, and reinstalls Python libraries or `npm` packages only when `requirements.txt` or
  `package-lock.json` changed;
- copies in files changed **in git** in `backend/data/` and `backend/assets/logos/`, and merges `config.yaml` changes
  into the server's copy;
- builds the website, restarts the backend, checks it answers, and reloads Nginx.

Options (also with `deploy\deploy.cmd -Status` and so on):

| Option | What it does |
|---|---|
| `-Status` | the installed version and the latest commit on GitHub |
| `-History` | past deployments: when, which commit, by whom |
| `-Version <commit>` | install a specific commit, e.g. go back to an earlier version (the data stays as it is) |
| `-DryRun` | show what would be run on the server, without running it |
| `-Force` | deploy GitHub's version even though this PC has changes that aren't pushed |

The same commands work directly on the server (`ssh portal-server`): `sudo catalogue-deploy`, `--status`, `--history`,
`sudo catalogue-deploy <commit>`.

**First installation (already done, 2026-12-18).** The same script installs everything when the app isn't on the
server yet: it uses the Microsoft IDs from `backend\.env`, the editors from `backend\allowed_users.txt` and the
server's SSH address as the website address. To install on another server: ask IT to open ports 8082 and 8444, add
`https://<server>:8444/` as a redirect URI in Azure, and run the script with `-Server <ssh alias>` (and `-Site <name>`
for a DNS name).

### On the server

| What | Where |
|---|---|
| Program and data | `/opt/catalogue-builder/app/backend` (data: `work/`, `output/`, `data/`, `assets/logos/`, `config.yaml`) |
| Settings | `/etc/catalogue-builder/catalogue.conf`: address, ports, Microsoft IDs. Run `sudo catalogue-deploy` after editing |
| Editors | `/etc/catalogue-builder/allowed_users.txt`, one email per line. Applies at once (`sudo nano …`) |
| Backups | `/var/backups/catalogue-builder`: nightly at 02:15 (14 kept) and before each update (5 kept). `sudo catalogue-backup` makes one now |
| Backend log | `sudo journalctl -u catalogue-builder -n 100` (add `-f` to follow) |
| Restart the backend | `sudo systemctl restart catalogue-builder` |
| Install log | `sudo tail -n 100 /var/log/catalogue-builder-install.log` |
| Ports | 8444 website (HTTPS), 8082 redirect, 8010 backend (inside the server only). The Employee Portal's ports are untouched |

Notes:
- The HTTPS certificate is self-signed, so each browser warns once (**Advanced → Continue**). For a real certificate,
  get a DNS name and a certificate from IT (section 6 of [docs/DEPLOY_LINUX.md](docs/DEPLOY_LINUX.md)), and add the
  new address as a redirect URI in Azure.
- The backend runs with **one worker** on purpose: drafts, the completed register and background jobs live in files
  and in that one process.
- `backend\.env` and `allowed_users.txt` on your PC are not copied to the server after the first installation. The
  server's settings are in `/etc/catalogue-builder/`.
