# Invendis Catalogue Builder

Builds the uniform one-page A4 product catalogue (PDF + editable Word) — the same catalogues, the same engine and the
same features as **CatalogueGenerator** (the Streamlit app), with a friendlier web UI and one new ability:
**creating a catalogue for a new product that isn't on the website yet.**

The project is two separate programs: a **backend** (Python API + catalogue engine) and a **frontend** (React web
UI). Each runs in its own terminal, and each can later be deployed on its own.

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
│  └─ requirements.txt
└─ frontend/                React · TypeScript · Vite  — the web UI people open in the browser
   ├─ src/                  app shell, product editor, wizard, settings, master catalogue
   └─ .env                  where the backend is (copy of .env.example)
```

The browser only talks to the **frontend's URL**. The frontend server forwards every `/api/...` request to the
backend (`BACKEND_URL` in `frontend/.env`), so the backend never needs to be exposed to users.

**On the Linux server** the app runs permanently (systemd + Nginx, HTTPS on port 8444). After every push to GitHub,
`sudo catalogue-deploy` on the server installs the new version. See [docs/DEPLOY_LINUX.md](docs/DEPLOY_LINUX.md).
The setup below is for running it on your own PC.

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
- later, the public URL, e.g. `https://catalogue.yourcompany.com/` (must be https)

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
next click.

Notes:
- Open the UI as **`http://localhost:5173`**, not `127.0.0.1`. The address must match a registered redirect URI exactly.
- A sign-in lasts 12 hours (`SESSION_HOURS`). The **sign-out** button is in the top-right corner.
- For local work without Azure you can set `AUTH_DISABLED=1` in `backend/.env`. Sign-in is then off and anyone who can
  reach the backend can edit. **Never use this on a server.**
- If the backend has no tenant/client ID (and `AUTH_DISABLED` isn't set), it refuses all requests and the UI says so.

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

## Deploying to a server

Goal: the backend runs on the server, and people open **one URL** (the frontend) in their browser.

**Backend** (on the server):

```bash
cd backend
pip install -r requirements.txt
playwright install --with-deps chromium
# + backend/.env and backend/allowed_users.txt (see "Sign-in with Microsoft")
uvicorn api.main:app --host 127.0.0.1 --port 8000 --workers 1
```

- Keep `--workers 1`: drafts and the completed register are files, and one process keeps saves consistent.
- Run it as a service (systemd on Linux, NSSM / Task Scheduler on Windows) so it restarts with the machine.
- Back up / keep on persistent disk: `data/`, `work/`, `output/`, `assets/logos/`, `config.yaml`.

**Frontend** — build it once (`npm run build`), then serve `frontend/dist/` at your URL. Two ways:

1. **Recommended: same URL, forwarding (no CORS needed).** A web server (nginx, Caddy, IIS) serves `dist/` and
   forwards `/api/` to the backend. Example nginx:

   ```nginx
   server {
     listen 80;
     server_name catalogue.yourcompany.com;
     root /srv/invendis-catalogue-builder/frontend/dist;
     client_max_body_size 50m;                     # image / logo uploads
     location /api/ { proxy_pass http://127.0.0.1:8000; proxy_read_timeout 600s; }
     location / { try_files $uri /index.html; }
   }
   ```

   Quick alternative without nginx: `npm run preview -- --host 0.0.0.0` serves the build on port 4173 and forwards
   `/api` to `BACKEND_URL` — fine for an internal network.

2. **Frontend and backend on different URLs.** Build the UI with the backend's URL, and allow the UI's URL on the
   backend:

   ```
   frontend/.env:   VITE_API_URL=https://catalogue-api.yourcompany.com      (then npm run build)
   backend:         CORS_ORIGINS=https://catalogue.yourcompany.com         (environment variable)
   ```

   Also set `COOKIE_SAMESITE=none` on the backend (both URLs must be https), so the sign-in cookie reaches the API.

**Sign-in on the server:** copy `backend/.env` (tenant/client ID) and `backend/allowed_users.txt` to the server, set
`COOKIE_SECURE=1` (the site must be HTTPS) and a fixed `SESSION_SECRET`, and add the public URL (`https://…/`) as a
Single-page application redirect URI in the app registration. Make sure `AUTH_DISABLED` is **not** set.
