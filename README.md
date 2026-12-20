# Invendis Catalogue Builder

A web app for building Invendis's **product catalogues**. Each product gets a uniform one-page A4 datasheet as a
PDF and an editable Word file. All approved datasheets can be merged into one branded **Master Catalogue** with a
cover page and a clickable index.

| | |
|---|---|
| **Live app** | **https://172.16.1.159:8444/** (company network, Microsoft sign-in) |
| **Who uses it** | Editors on the list in `allowed_users.txt` |
| **What it produces** | Per product: `<NAME>_Catalogue.pdf` + `.docx`. Master: `master_catalogue.pdf` |
| **Built with** | Python · FastAPI · Playwright/Chromium (backend), React · TypeScript · Vite (frontend) |
| **Runs on** | Ubuntu server (systemd + Nginx), or your own PC for development |

<table>
<tr>
<td align="center" width="33%"><img src="docs/images/product-page.png" width="240" alt="A product datasheet"><br><sub><b>A product datasheet</b>: one A4 page per product</sub></td>
<td align="center" width="33%"><img src="docs/images/master-cover.png" width="240" alt="Master Catalogue cover"><br><sub><b>Master Catalogue cover</b></sub></td>
<td align="center" width="33%"><img src="docs/images/master-index.png" width="240" alt="Master Catalogue index"><br><sub><b>Master Catalogue index</b>: every line links to its page</sub></td>
</tr>
</table>

---

## Contents

1. [The big picture](#1-the-big-picture)
2. [How a catalogue is made](#2-how-a-catalogue-is-made)
3. [Using the app](#3-using-the-app)
4. [Architecture](#4-architecture)
5. [Project structure](#5-project-structure)
6. [Data: what is stored where](#6-data-what-is-stored-where)
7. [Sign-in and access control](#7-sign-in-and-access-control)
8. [Audit log](#8-audit-log)
9. [Running it on your PC](#9-running-it-on-your-pc)
10. [The live server](#10-the-live-server)
11. [Deploying a new version](#11-deploying-a-new-version)
12. [Configuration reference](#12-configuration-reference)
13. [API reference](#13-api-reference)
14. [Troubleshooting](#14-troubleshooting)
15. [Glossary](#15-glossary)

---

## 1. The big picture

Product information comes from two places: the **website's product JSONs** and the existing **Master Catalogue
PDF**. The app merges them into one editable record per product. An editor reviews and corrects it in the browser,
with a live preview, then approves it. The app then prints the final PDF and Word files. When the products are
done, the Master Catalogue page merges them all into one book.

```mermaid
flowchart LR
    subgraph Sources["📥 Sources"]
        J["Website product JSONs<br/>data/json/"]
        M["Existing Master Catalogue PDF<br/>data/Master Catalogue.pdf"]
        I["Product images<br/>data/images/"]
    end

    subgraph App["🛠️ Catalogue Builder"]
        R["Merged record<br/>(one per product)"]
        E["Editor in the browser<br/>+ live preview"]
        A["Approve & build"]
    end

    subgraph Out["📤 Output"]
        P["Product PDF + Word<br/>output/NAME/"]
        MC["Master Catalogue PDF<br/>cover + index + all pages"]
    end

    J --> R
    M --> R
    I --> R
    R --> E --> A --> P --> MC
```

**Main abilities**

- **Edit every section** of a datasheet: header, spec tiles, hardware and software tables, ordering table, use
  cases, compliance marks, footer and layout. Every change shows at once in a live preview of the real page.
- **Create new products** that aren't on the website yet: from scratch, by copying an existing product, or from a
  Master Catalogue page.
- **Approve & build**: prints a pixel-exact PDF with headless Chromium and writes an editable Word version. The
  product is then locked as *completed*.
- **Master Catalogue**: design the cover and index, then merge every completed datasheet into one PDF.
- **Download everything from the browser.** Nobody needs access to the server's folders.
- **Microsoft sign-in** with an editor allow-list, and an **audit log** of who did what.

---

## 2. How a catalogue is made

### 2.1 From sources to a finished page

```mermaid
flowchart TD
    A["Website JSON<br/>(specs, ordering, images)"] --> C{"merge.py<br/>Merge both sources"}
    B["Master Catalogue PDF page<br/>(brief + detailed page)"] --> C
    C -->|"values agree"| D["Merged record"]
    C -->|"values differ"| X["⚠️ Source difference<br/>editor picks which one"]
    X --> D
    D --> E["Editor<br/>(10 steps, autosaved as a draft)"]
    E --> F["render.py<br/>record → HTML (Jinja template)"]
    F --> G["pdf_worker.py<br/>Chromium prints the HTML to A4 PDF"]
    G --> H{"Fits on one page?"}
    H -->|"no"| I["Reduce density step by step<br/>(down to min_density 0.86)"]
    I --> G
    H -->|"yes"| J["✅ PDF"]
    D --> K["docx_export.py<br/>editable Word file"]
    J --> L["output/NAME/"]
    K --> L
```

- The **record** is a JSON document that holds everything on the page. Drafts and approved records are saved in
  `backend/work/`.
- The page is designed once as an HTML template (`backend/templates/catalogue.html.j2`). The live preview in the
  editor and the final PDF use the same template, so what you see is what you get.
- Chromium runs in a separate process (`core/pdf_worker.py`), so a slow print never blocks the web server.

### 2.2 What *Approve & build* writes

```
output/<NAME>/
├─ <NAME>_Catalogue.pdf          ← the download: no page number
├─ <NAME>_Catalogue.docx         ← editable Word version
├─ <NAME>_Catalogue.html         ← the HTML the PDF was printed from
└─ master/
   └─ <NAME>_Catalogue_master.pdf ← same page with "Page NN": used by the Master Catalogue
```

The page number (*Page no.* in the editor's Header step) is printed only in the Master Catalogue copy. Catalogues
built before this rule was added have a single PDF that still shows the number. Rebuild them (Settings → batch
rebuild) to remove it from the download.

### 2.3 The life of a product

Every product is in one of four states. They are shown in the sidebar with coloured dots:

```mermaid
stateDiagram-v2
    direction LR
    [*] --> NotStarted
    NotStarted --> Draft: first edit (autosaved)
    Draft --> Completed: Approve & build
    Completed --> Reopened: Reopen for editing
    Reopened --> Completed: Approve & build (new version)
    Reopened --> Completed: Keep delivered version (no rebuild)
    Draft --> NotStarted: Discard my edits

    NotStarted: ○ Not started
    Draft: ● Draft (work in progress)
    Completed: ● Completed (locked, PDF delivered)
    Reopened: ● Reopened (being changed)
```

| State | What it means | What the product page shows |
|---|---|---|
| ○ **Not started** | Nobody has edited it yet | The editor, filled from the sources |
| ● **Draft** | Edited, never approved | The editor with the saved draft |
| ● **Completed** | Approved and built. **Locked:** never rebuilt by accident | The delivered PDF, download buttons and *Next to do* |
| ● **Reopened** | Unlocked for changes | The editor, plus the delivered version's downloads |

A product can also become *completed* without being built in this app. *Settings → scan the output folder*
detects PDFs already in `output/`, and products can be marked completed by hand. Both are recorded in
`work/completed.json`.

### 2.4 How the Master Catalogue is assembled

```mermaid
flowchart LR
    S["Scan output/*/master/<br/>*_master.pdf"] --> N["Read each page's<br/>number, name and category"]
    N --> O["Sort by page number"]
    CS["Cover settings<br/>(title, year, tagline, contact)"] --> CV["Cover page<br/>(ReportLab)"]
    IS["Index settings<br/>(heading, category order,<br/>name/category overrides)"] --> IX["Index page with<br/>clickable links"]
    O --> IX
    CV --> MG["Merge<br/>(PyMuPDF)"]
    IX --> MG
    O --> MG
    MG --> F["master_catalogue.pdf<br/>p.1 cover · p.2 index · p.3+ products"]
```

The build runs in the background, and the page shows its progress. When it finishes, **Download PDF** on the
Master Catalogue page gets the result. The last build is remembered in `work/mc_last_build.json`.

---

## 3. Using the app

### 3.1 The screens

```mermaid
flowchart TD
    L["Sign in with Microsoft"] --> H["Products<br/>(sidebar + editor)"]
    H --> NP["New product<br/>(wizard)"]
    H --> MC["Master Catalogue"]
    H --> ST["Settings"]
    H --> AL["Audit log"]
```

```
┌──────────────────────────────────────────────────────────────────────────────────────┐
│ Invendis Catalogue Builder        Master Catalogue · Settings · Audit log   [+ New] 👤 │
├───────────────────────┬──────────────────────────────────────────────────────────────┤
│ 🔍 Search             │  RVXX  · Industrial 4G Dual Modem Router       Draft saved ✓  │
│ All·To do·Reopened·Done│ ┌──────────────────────────────┐  ┌───────────────────────┐ │
│ ▓▓▓▓▓▓▓▓░░ 41/53      │  │ 1 Sources  2 Header  3 Tiles │  │                       │ │
│                       │  │ 4 Hardware 5 Software ...    │  │    LIVE PREVIEW       │ │
│ ROUTERS               │  │                              │  │  (the real A4 page,   │ │
│  ● RVXX               │  │   form for the current step  │  │   updated as you      │ │
│  ● RTXX               │  │                              │  │   type)               │ │
│  ○ RU60               │  │       [◀ Back]   [Next ▶]    │  │                       │ │
│ GATEWAYS              │  └──────────────────────────────┘  └───────────────────────┘ │
│  ● IAXX-X   …         │  ☐ I have reviewed this page       [ Approve & build ]       │
└───────────────────────┴──────────────────────────────────────────────────────────────┘
```

### 3.2 Products sidebar

- Search, and filter by **All · To do · Reopened · Completed**, with counts and a progress bar.
- Products are grouped by category. ● completed · ● reopened · ● draft · ○ not started.
- Products you created are listed at the top, tagged **NEW**.
- The product you have open stays listed whatever the filter.

### 3.3 The editor: ten steps

| # | Step | What you do there |
|---|---|---|
| 1 | **Sources** | See differences between the website JSON and the Master PDF and choose which value to keep. Pick the Master Catalogue pages and re-import. Set the product image. Discard your edits |
| 2 | **Header** | Name, subtitle, category, description, page number (Master Catalogue only) |
| 3 | **Tiles & highlights** | The five spec tiles and the highlight badges. Symbols are shown as pictures, and there is a logo library |
| 4 | **Hardware** | Hardware specification table |
| 5 | **Software** | Software & networking table |
| 6 | **Ordering** | Ordering table and/or image. Load it from the JSON or the Master PDF |
| 7 | **Physical & use cases** | Dimensions, enclosure, mounting… and the typical applications |
| 8 | **Compliance** | CE, FCC, RoHS, WEEE, ISO 9001, Made in India… Ready-made marks, or reset to defaults |
| 9 | **Footer** | Per-product overrides of the shared footer (✎) |
| 10 | **Page layout** | Where each section sits on the page, and the text size |

- Every table: switch rows on or off, add, delete and **reorder rows with ↑ ↓**.
- Edits are **autosaved** as a draft every few seconds ("Draft saved" next to the title).
- Tick *I have reviewed this page*, then click **Approve & build**. If there are unresolved source differences,
  the app asks you to settle them first.

### 3.4 New product wizard

```mermaid
flowchart LR
    W["+ New product"] --> A["Start from scratch<br/>type key specs"]
    W --> B["Copy an existing catalogue<br/>every section & setting"]
    W --> C["From a Master Catalogue page<br/>specs + ordering read from the PDF"]
    A --> IMG["Add an image"]
    B --> IMG
    C --> IMG
    IMG --> D["Opens in the editor as a Draft"]
```

From scratch, the tiles, highlights, hardware table and compliance marks are filled in automatically from the specs
you type, just as for website products. New products are stored as JSON in `backend/data/json/custom/`, in the
same format as the website JSONs. They can be deleted; website products can't.

### 3.5 Master Catalogue page

1. **Logos & output folder**: which logos and which output folder to use.
2. **Cover**: eyebrow, title, year, tagline, company and contact details.
3. **Index**: heading, category order, and for each product its display name and category.
4. **Preview cover & index**: generates both pages as images, using the current settings.
5. **Approve & build**: merges everything, showing progress, and then offers **Download PDF**. The
   *Latest Master Catalogue* card always offers the most recent build.

### 3.6 Settings page

- **Sources & folders** in use.
- **Completed products**: scan the output folder again, or mark products completed by hand.
- **Batch rebuild** of completed products, for example after a template or footer change. It runs in the
  background with progress.
- **Shared footer**: company details and QR code on every page, plus *rebuild completed products now*.
- **Logo library**: upload or delete logos for tiles, badges and compliance marks.

### 3.7 Downloads

| What | Where in the app |
|---|---|
| A product's PDF / Word | Product page: **Download PDF**, **Download Word**. A reopened product also offers the delivered version |
| The Master Catalogue | Master Catalogue page: **Download PDF** |
| The audit log | Audit log page: **Export to Excel (CSV)** |

Downloads are never cached by the browser, so you always get the latest build.

---

## 4. Architecture

### 4.1 On the server (production)

```mermaid
flowchart LR
    U["👤 Editor's browser"] -->|"HTTPS :8444"| N
    U -.->|"HTTP :8082 → redirect"| N
    U <-->|"sign-in"| MS["Microsoft Entra ID<br/>(login.microsoftonline.com)"]

    subgraph Server["Ubuntu server 172.16.1.159"]
        N["Nginx<br/>TLS, serves the website,<br/>forwards /api"]
        N -->|"static files"| FE["Built frontend<br/>app/frontend/dist"]
        N -->|"/api/* → 127.0.0.1:8010"| BE["Backend service<br/>catalogue-builder<br/>(FastAPI · uvicorn, 1 worker)"]
        BE --> CH["Chromium<br/>(PDF printing)"]
        BE --> FS[("Files<br/>work/ output/ data/<br/>config.yaml")]
        BE --> DB[("SQLite<br/>audit_log.db")]
    end
```

- Users reach only **Nginx**. The backend listens on `127.0.0.1:8010` and can't be reached from outside the
  server.
- The backend runs as a **systemd service**, so it starts at boot and restarts if it crashes.
- It runs **one worker** on purpose: drafts, the completed register and background jobs live in files and in that
  one process.
- The Employee Portal on the same server (ports 80, 443, 8081, 8443, 8000) is not affected.

### 4.2 On your PC (development)

```mermaid
flowchart LR
    U["Browser<br/>http://localhost:5173"] --> V["Vite dev server<br/>(frontend, port 5173)"]
    V -->|"/api/* forwarded to BACKEND_URL"| B["uvicorn<br/>(backend, port 8000)"]
    B --> F[("backend/work, output, data")]
```

The frontend dev server forwards `/api` to the backend (`BACKEND_URL` in `frontend/.env`), so the browser only
ever talks to one address, just as on the server.

### 4.3 What happens when you click *Approve & build*

```mermaid
sequenceDiagram
    autonumber
    actor E as Editor
    participant UI as Frontend (React)
    participant API as Backend (FastAPI)
    participant R as render.py
    participant C as Chromium (subprocess)
    participant FS as Files

    E->>UI: Approve & build
    UI->>API: POST /api/products/{id}/approve (record)
    API->>API: check: signed in, editor, no open source differences, not locked
    par download copy
        API->>R: build_pdf (no page number)
        R->>C: print HTML → A4 PDF
        C-->>R: PDF (density reduced if it overflowed)
    and master copy
        API->>R: build_pdf (with "Page NN")
        R->>C: print HTML → A4 PDF
    end
    API->>FS: write PDF, HTML, Word into output/NAME/
    API->>FS: save approved record, mark completed (locked)
    API->>FS: audit log: "Approved & built"
    API-->>UI: done + next product to do
    UI-->>E: delivered PDF, download buttons, "Next to do"
```

### 4.4 Technology

| Layer | Technology | Used for |
|---|---|---|
| Frontend | React 18, TypeScript, Vite | The web UI |
| Sign-in (browser) | MSAL.js (single-page app, redirect) | Microsoft sign-in, no client secret |
| Backend | Python 3.10+, FastAPI, uvicorn | The API |
| Page rendering | Jinja2 HTML template | The datasheet layout (preview and PDF) |
| PDF printing | Playwright + headless Chromium | Pixel-exact A4 PDFs |
| Word | python-docx | Editable `.docx` |
| PDF reading / merging | PyMuPDF | Parsing the Master PDF, page images, merging the Master Catalogue |
| Cover / index pages | ReportLab | Drawing the Master Catalogue cover and index |
| Audit log | SQLite | Who did what, when |
| Server | Ubuntu 24.04, systemd, Nginx | Running it permanently over HTTPS |

---

## 5. Project structure

```
Invendis-CatalogueBuilder/
├─ backend/                      Python · FastAPI — the API and the catalogue engine
│  ├─ api/                       HTTP layer
│  │  ├─ main.py                 app setup, routers, CORS, health check
│  │  ├─ auth.py                 Microsoft sign-in, editor allow-list, session cookie
│  │  ├─ audit.py                audit log (SQLite)
│  │  ├─ jobs.py                 background jobs (batch rebuild, Master build) with progress
│  │  ├─ state.py                shared state: products, records, statuses, locking
│  │  └─ routers/
│  │     ├─ products.py          list, editor record, autosave, approve, reopen, images, downloads, new products
│  │     ├─ records.py           live preview HTML, source-difference choices
│  │     ├─ library.py           icons, logos, compliance presets, categories, Master PDF page images
│  │     ├─ master.py            Master Catalogue settings, preview, build, download
│  │     ├─ admin.py             completed register, batch rebuild, shared footer, jobs
│  │     └─ audit_log.py         read and export the audit log
│  ├─ core/                      the catalogue engine (no web code)
│  │  ├─ sources.py              config, product JSONs, images, drafts/approved store, statuses
│  │  ├─ merge.py                website JSON + Master PDF → one record, finds differences
│  │  ├─ master_pdf.py           indexes and parses the Master Catalogue PDF
│  │  ├─ render.py               record → HTML → PDF, auto-fit to one page
│  │  ├─ pdf_worker.py           Chromium printing in a subprocess
│  │  ├─ docx_export.py          the Word version
│  │  ├─ assemble.py             Master Catalogue: cover, index, merge
│  │  ├─ completed.py            completed register (locked products)
│  │  ├─ custom_products.py      products created in the app
│  │  ├─ compliance.py, icons.py, footer.py, mc_state.py
│  ├─ templates/catalogue.html.j2   the datasheet page design
│  ├─ assets/                    fonts, logos (assets/logos = logo library)
│  ├─ config.yaml                folders, company, brand colours, categories, defaults
│  ├─ data/                      SOURCES: json/ (website + custom/), images/, Master Catalogue.pdf
│  ├─ work/                      STATE: drafts/, approved/, completed.json, mc_settings.json, audit_log.db …
│  ├─ output/                    RESULTS: one folder per product
│  ├─ .env                       settings: Microsoft IDs etc. (copy of .env.example, not in git)
│  ├─ allowed_users.txt          the editors on your PC (not in git)
│  └─ requirements.txt
├─ frontend/                     React · TypeScript · Vite — the web UI
│  ├─ src/
│  │  ├─ App.tsx                 shell: top bar, sidebar, routing
│  │  ├─ ProductPage.tsx         product editor / delivered view
│  │  ├─ editor/sections.tsx     the ten editor steps
│  │  ├─ NewProductWizard.tsx    new product wizard
│  │  ├─ MasterPage.tsx          Master Catalogue
│  │  ├─ SettingsPage.tsx        Settings
│  │  ├─ AuditPage.tsx           Audit log
│  │  ├─ auth.tsx, api.ts        sign-in and API calls
│  │  └─ components/             preview, table editor, icon picker, logo library
│  ├─ public/                    logo, favicons
│  └─ .env                       BACKEND_URL (copy of .env.example)
├─ deploy/                       server deployment
│  ├─ deploy.cmd                 ← double-click on your PC to install / update the server
│  ├─ deploy-to-server.ps1       what deploy.cmd runs
│  ├─ install.sh                 the installer (runs on the server)
│  ├─ catalogue-deploy.sh        becomes the server command "catalogue-deploy"
│  ├─ backup.sh                  becomes "catalogue-backup" (nightly backups)
│  ├─ catalogue-builder.service  systemd service
│  ├─ nginx.conf                 Nginx site
│  └─ catalogue.conf.example     server settings template
└─ docs/
   ├─ DEPLOY_LINUX.md            full server guide
   └─ images/                    pictures used in this README
```

---

## 6. Data: what is stored where

```mermaid
flowchart TB
    subgraph code["📦 Code: replaced on every deploy"]
        C1["backend/api, core, templates"]
        C2["frontend (rebuilt)"]
    end
    subgraph src["📥 Sources: updated from git when changed"]
        S1["data/json/ · data/images/<br/>data/Master Catalogue.pdf"]
        S2["assets/logos/"]
        S3["config.yaml (merged)"]
    end
    subgraph state["💾 State: never overwritten by a deploy"]
        W1["work/ drafts, approved records,<br/>completed register, Master settings,<br/>audit log"]
        W2["output/ built catalogues"]
        W3["master_catalogue.pdf"]
    end
```

| Folder / file | Holds | Changed by |
|---|---|---|
| `data/json/` | Website product JSONs, plus `custom/` for products created in the app | git, and *New product* |
| `data/images/` | Product images | git, and uploads in the editor |
| `data/Master Catalogue.pdf` | The existing Master Catalogue, used as a source | git |
| `work/drafts/`, `work/approved/` | Each product's draft and approved record (JSON) | the editor |
| `work/completed.json` | Which products are completed, and whether they're locked | approve / reopen / Settings |
| `work/page_mappings.json` | Which Master PDF pages belong to which product | Sources step |
| `work/mc_settings.json`, `work/mc_last_build.json` | Master Catalogue settings, and the last build | Master Catalogue page |
| `work/use_case_library.json` | Reusable use-case texts | the editor |
| `work/audit_log.db` | The audit log | every action |
| `output/<NAME>/` | Built PDFs, Word and HTML files | Approve & build |
| `assets/logos/` | Logo library | git, and Settings |
| `config.yaml` | Folders, company, footer/QR, brand, categories, defaults | git, and *Shared footer* in Settings |

> **The live server holds the real data** (since 2026-12-18). The copies of `work/`, `output/` and `data/` in this
> repository are for development only. Deploying never overwrites the server's `work/` or `output/`. Changes to
> `data/` and `assets/logos/` that are **made in git** are copied in, and `config.yaml` is merged. See
> [docs/DEPLOY_LINUX.md §5](docs/DEPLOY_LINUX.md#5-data-what-an-update-changes-and-what-it-keeps).

Initially, `data/`, `work/` and `output/` were a copy of CatalogueGenerator's (the earlier Streamlit app), taken on
2026-12-17. The two apps don't share files. To use other folders, set `paths` in `backend/config.yaml`; absolute
paths are fine.

---

## 7. Sign-in and access control

Only people with a Microsoft work account **on the editors list** can use the app. Everyone else sees *Access
denied*. No client secret is involved.

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant B as Browser (frontend)
    participant MS as Microsoft Entra ID
    participant API as Backend

    U->>B: open the app
    B->>API: GET /api/auth/config
    API-->>B: tenant ID, client ID
    B->>MS: sign in (MSAL redirect to the Microsoft page)
    MS-->>B: ID token
    B->>API: POST /api/auth/login (ID token)
    API->>API: verify signature, tenant, client ID, expiry
    API->>API: is the email in allowed_users.txt?
    alt on the list
        API-->>B: session cookie cs_session (HttpOnly, 12 h)
        B-->>U: the app
    else not on the list
        API-->>B: 403
        B-->>U: "Access denied"
    end
    Note over API: Every /api request checks the cookie<br/>and the list again, so removing someone<br/>locks them out at their next click
```

### 7.1 The Azure app registration (done once)

| Setting | Value |
|---|---|
| Name | `Invendis Catalogue Builder` |
| Supported account types | Accounts in this organizational directory only (single tenant) |
| Platform | **Single-page application (SPA)** |
| Redirect URIs | `http://localhost:5173/` (dev), `http://localhost:4173/` (preview), `https://172.16.1.159:8444/` (server) |
| Permissions | the default *User.Read* is enough |

The **Directory (tenant) ID** and **Application (client) ID** from the registration's Overview page go into
`backend/.env` (`AZURE_TENANT_ID`, `AZURE_CLIENT_ID`). If the app is ever opened at a new address (for example a
DNS name), add that address as a redirect URI too, ending in `/`. Apart from localhost, it must be https.

### 7.2 The editors list

| Where | File | Change it with |
|---|---|---|
| Your PC | `backend/allowed_users.txt` | any text editor |
| Server | `/etc/catalogue-builder/allowed_users.txt` | `ssh portal-server`, then `sudo nano /etc/catalogue-builder/allowed_users.txt` |

One work email per line. Changes apply immediately, with no restart.

Notes:
- On your PC, open the UI as **`http://localhost:5173`**, not `127.0.0.1`. The address must match a redirect URI
  exactly.
- A sign-in lasts 12 hours (`SESSION_HOURS`). **Sign out** is in the top-right corner.
- `AUTH_DISABLED=1` in `backend/.env` turns sign-in off for local work without Azure. **Never on a server.**
- Without a tenant/client ID (and without `AUTH_DISABLED`), the backend refuses every request and the UI says so.

---

## 8. Audit log

Every signed-in editor can open **Audit log** in the top bar to see who did what, and when.

| Recorded | Examples |
|---|---|
| Sign-in | sign-ins, refused sign-ins (people not on the list), sign-outs |
| Products | created, edited (which sections), approved & built, reopened, kept delivered version, edits discarded, re-imported, images uploaded, deleted, downloaded |
| Workspace | batch rebuilds, shared footer changes (old → new values), logos added/deleted, catalogues marked completed, failed background jobs |
| Master Catalogue | settings saved, builds, downloads |

- Filter by person, action, product and dates. Search. Click a row for full details, or **Export to Excel (CSV)**.
- Each product page shows its last change ("Approved & built by … · date") with a **History** link.
- Autosave runs every few seconds, so one person's edits to one product within 30 minutes are merged into one
  "Edited" row: number of saves, first and last time, and sections changed.
- Stored in `backend/work/audit_log.db` (SQLite, path set by `AUDIT_DB`). Entries can't be edited or deleted from
  the app. Times are stored in UTC and shown in each viewer's local time.

---

## 9. Running it on your PC

Needs **Python 3.10+**, **Node.js 18+** and Git, on Windows (PowerShell).

### 9.1 Setup (once)

```powershell
# backend
cd backend
py -3.10 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium                     # headless browser used to print the PDFs
copy .env.example .env                          # then fill in AZURE_TENANT_ID and AZURE_CLIENT_ID
copy allowed_users.example.txt allowed_users.txt   # then add your work email
cd ..

# frontend
cd frontend
npm install
copy .env.example .env                          # BACKEND_URL=http://127.0.0.1:8000
cd ..
```

### 9.2 Run (two terminals)

```mermaid
flowchart LR
    T1["Terminal 1<br/>cd backend<br/>.venv\Scripts\activate<br/>uvicorn api.main:app --port 8000"] --> OK1["http://localhost:8000/api/health<br/>→ {ok: true}"]
    T2["Terminal 2<br/>cd frontend<br/>npm run dev"] --> OK2["open http://localhost:5173"]
```

**Terminal 1, backend (start it first):**

```powershell
cd backend
.venv\Scripts\activate
uvicorn api.main:app --port 8000
```

Check http://localhost:8000/api/health → `{"ok": true}`. Interactive API documentation is at
http://localhost:8000/docs.

**Terminal 2, frontend:**

```powershell
cd frontend
npm run dev
```

Open **http://localhost:5173**. Stop either one with **Ctrl+C**.

| You changed… | To see it |
|---|---|
| Frontend code (`frontend/src`) | Nothing: the page reloads by itself |
| Backend code (`backend/api`, `core`) | Restart the backend (Ctrl+C, then run uvicorn again), or start it with `--reload` |
| The page template (`templates/`) | Restart the backend, then rebuild the product |
| `config.yaml` | Restart the backend |

To try the production build of the UI: `npm run build`, then `npm run preview` (http://localhost:4173, forwarding
`/api` to the backend).

> On Windows, a PDF that's open in a viewer can't be replaced. If a build fails with *Permission denied*, close the
> PDF and build again.

---

## 10. The live server

| | |
|---|---|
| **Website** | **https://172.16.1.159:8444/** · `http://172.16.1.159:8082/` only redirects there |
| Server | Ubuntu 24.04, SSH alias `portal-server` (shared with the Employee Portal) |
| Backend | systemd service `catalogue-builder`, FastAPI on `127.0.0.1:8010` |
| Web server | Nginx: HTTPS with a self-signed certificate (each browser warns once: **Advanced → Continue**) |
| Program and data | `/opt/catalogue-builder/app/backend` |
| Settings | `/etc/catalogue-builder/catalogue.conf`, `/etc/catalogue-builder/allowed_users.txt` |
| Backups | `/var/backups/catalogue-builder`: nightly at 02:15 (14 kept), and before every update (5 kept) |

### 10.1 Layout on the server

```
/opt/catalogue-builder/
├─ repo/                   git clone of GitHub, checked out at the deployed commit
├─ app/                    what runs
│  ├─ backend/             code + .venv + the live data (work/, output/, data/, config.yaml …)
│  └─ frontend/dist/       the built website, served by Nginx
├─ build/frontend/         where the website is built (node_modules kept between builds)
├─ ms-playwright/          Chromium for PDF printing
├─ DEPLOYED_COMMIT         which commit is installed
└─ deploy-history.log      every deployment: when, which commit, who

/etc/catalogue-builder/
├─ catalogue.conf          address, ports, branch, Microsoft IDs, session hours
├─ allowed_users.txt       the editors
└─ tls/                    put a real certificate here (fullchain.pem, privkey.pem)

/etc/ssl/catalogue-builder/        the certificate Nginx uses (self-signed until one is put in tls/)

/usr/local/sbin/catalogue-deploy   install the latest (or a given) commit
/usr/local/sbin/catalogue-backup   back up now
/etc/cron.d/catalogue-builder      nightly backup at 02:15
```

### 10.2 Day-to-day tasks on the server

Connect with `ssh portal-server`, then:

| Task | Command |
|---|---|
| Add or remove an editor | `sudo nano /etc/catalogue-builder/allowed_users.txt`. Applies at once |
| Is it running? | `systemctl status catalogue-builder` |
| Backend log | `sudo journalctl -u catalogue-builder -n 100` (add `-f` to follow) |
| Restart the backend | `sudo systemctl restart catalogue-builder` |
| Installed version | `sudo catalogue-deploy --status` |
| Deployment history | `sudo catalogue-deploy --history` |
| Install log | `sudo tail -n 100 /var/log/catalogue-builder-install.log` |
| Back up now | `sudo catalogue-backup` |
| Restore a backup | `sudo systemctl stop catalogue-builder`, then `sudo tar -xzf /var/backups/catalogue-builder/<file>.tar.gz -C /opt/catalogue-builder/app/backend`, then `sudo systemctl start catalogue-builder` |

The full server guide is [docs/DEPLOY_LINUX.md](docs/DEPLOY_LINUX.md).

---

## 11. Deploying a new version

The server installs what is on **GitHub** (branch `main`), not what is on your PC.

```mermaid
flowchart LR
    A["✏️ Change code<br/>on your PC"] --> B["▶️ Test locally<br/>localhost:5173"]
    B --> C["💾 git commit<br/>+ git push"]
    C --> D["🖱️ Double-click<br/>deploy\deploy.cmd"]
    D --> E["🔑 Type your sudo<br/>password"]
    E --> F["✅ Live on<br/>172.16.1.159:8444"]
```

### 11.1 Step by step

1. Commit and push:
   ```powershell
   git add -A
   git commit -m "what changed"
   git push
   ```
2. Double-click **`deploy\deploy.cmd`**, or run `powershell -ExecutionPolicy Bypass -File deploy\deploy-to-server.ps1`
   from the repository folder.
3. When `[sudo] password for …` appears, type your server password. Nothing is shown while you type.
4. An update takes a minute or two and ends with a **Summary**.

Documentation-only changes, like this README, don't need a deploy.

### 11.2 What happens

```mermaid
sequenceDiagram
    autonumber
    actor Y as You (PC)
    participant PS as deploy-to-server.ps1
    participant GH as GitHub
    participant S as Server (catalogue-deploy)

    Y->>PS: double-click deploy.cmd
    PS->>PS: everything committed and pushed? (else stop)
    PS->>S: ssh portal-server: is it installed?
    alt installed
        PS->>S: sudo catalogue-deploy
    else first time
        PS->>S: clone repo, sudo install.sh<br/>(Microsoft IDs from backend\.env,<br/>editors from allowed_users.txt)
    end
    S->>GH: fetch main
    S->>S: 1. back up the data
    S->>S: 2. replace the code (pip only if requirements changed)
    S->>S: 3. apply git changes to data/ and logos, merge config.yaml
    S->>S: 4. build the website (npm ci only if the lock file changed)
    S->>S: 5. restart the backend, check /api/health, reload Nginx
    S-->>Y: Summary: website address + anything to fix
```

### 11.3 Options

Run as `deploy\deploy.cmd -Status`, and so on:

| Option | What it does |
|---|---|
| *(none)* | Install the latest commit on GitHub (or the first installation) |
| `-Status` | Show the installed version and the latest commit on GitHub |
| `-History` | List past deployments |
| `-Version <commit>` | Install a specific commit, for example to go back to an earlier version. The data stays as it is |
| `-DryRun` | Show what would run on the server, without running it |
| `-Force` | Deploy GitHub's version even though this PC has changes that aren't pushed |

### 11.4 After deploying a change to the cover, template or footer

Built files don't change by themselves:
- **Master Catalogue** (cover / index changes): open the Master Catalogue page and **Approve & build** again.
- **Product pages** (template / footer changes): Settings → **Batch rebuild**, or *rebuild completed products now*
  under the shared footer.

### 11.5 Installing on another server

The same script does a first installation when the app isn't there yet:
1. Ask IT to open TCP ports **8082** and **8444**.
2. Add `https://<server>:8444/` as a redirect URI in Azure.
3. Run `deploy\deploy.cmd -Server <ssh alias>`. Add `-Site <dns name>` if it has a DNS name.

---

## 12. Configuration reference

### 12.1 `backend/.env` (or environment variables, which take precedence)

| Setting | Meaning | Default |
|---|---|---|
| `AZURE_TENANT_ID`, `AZURE_CLIENT_ID` | The Azure app registration's IDs | *(required)* |
| `ALLOWED_USERS_FILE` | The editors list | `allowed_users.txt` |
| `SESSION_SECRET` | Signs the sign-in cookie | generated once into `backend/.session_secret` |
| `SESSION_HOURS` | How long a sign-in lasts | `12` |
| `COOKIE_SECURE` | `1` when the site is HTTPS (set on the server) | off |
| `COOKIE_SAMESITE` | `lax`, or `none` only if the frontend and backend are on different sites | `lax` |
| `CORS_ORIGINS` | Only if the frontend calls the backend on another URL | *(none)* |
| `AUDIT_DB` | Where the audit log is stored | `work/audit_log.db` |
| `AUTH_DISABLED` | `1` = no sign-in, **local only** | off |

### 12.2 `frontend/.env`

| Setting | Meaning |
|---|---|
| `BACKEND_URL` | Where the dev server forwards `/api` (default `http://127.0.0.1:8000`) |
| `VITE_API_URL` | Optional: the browser calls the backend directly at this URL instead (then set `CORS_ORIGINS`) |

### 12.3 `backend/config.yaml`

| Section | Controls |
|---|---|
| `paths` | Where the Master PDF, JSONs, images, output and work folders are |
| `company`, `qr` | The shared footer on every page (also editable in Settings → Shared footer) |
| `brand` | Datasheet colours (primary blue, accent red) |
| `categories`, `default_tiles` | Category labels and which spec tiles each category shows |
| `default_compliance`, `compliance_presets` | Compliance marks new products start with |
| `hardware_default_hidden`, `software_default_hidden` | Table rows unticked by default |
| `min_density` | How far a page may be compressed to fit on one A4 page (default `0.86`) |

### 12.4 Server: `/etc/catalogue-builder/catalogue.conf`

```
SITE=172.16.1.159        website address (DNS name or IP)
HTTP_PORT=8082           redirects to HTTPS
HTTPS_PORT=8444          the website
API_PORT=8010            backend, inside the server only
BRANCH=main              what catalogue-deploy installs
AZURE_TENANT_ID=…        Microsoft sign-in
AZURE_CLIENT_ID=…
SESSION_HOURS=12
```

After editing it, run `sudo catalogue-deploy`. If `SITE` or `HTTPS_PORT` changes, add the new address in Azure.

### 12.5 Branding

- **UI:** Invendis brand from the Employee Portal. Logo blue `#000099`, logo red `#FE0000` (accents only), Inter
  font. Colours are CSS tokens at the top of `frontend/src/styles.css`.
- **Datasheets:** `brand` in `config.yaml` and the template `backend/templates/catalogue.html.j2`.
- **Master Catalogue cover:** the `COVER_*` colours at the top of `backend/core/assemble.py`.

---

## 13. API reference

Every route is under `/api` and, apart from `/api/health` and `/api/auth/*`, requires a signed-in editor.
Interactive documentation for all of them: `http://localhost:8000/docs` when running locally.

| Area | Main routes |
|---|---|
| **Auth** | `GET /auth/config` · `POST /auth/login` · `GET /auth/me` · `POST /auth/logout` |
| **Products** | `GET /products` · `GET /products/{id}` · `PUT /products/{id}/draft` (autosave) · `POST /products/{id}/approve` · `POST …/reopen` · `POST …/keep-delivered` · `POST …/discard` · `POST …/reimport` · `GET …/download/{pdf\|docx}` · `POST /products` (new) · `DELETE /products/{id}` |
| **Images** | `GET /products/{id}/images` · `POST …/image` · `POST …/ordering-image` · `GET …/delivered.png` |
| **Records** | `POST /records/preview` (live preview HTML) · `POST /records/apply-conflict` · `POST /records/normalize` |
| **Library** | `GET /meta` · `GET /icons/{name}` · `GET/POST /logos` · `DELETE /logos/{name}` · `GET /master/page/{n}.png` · `POST /compliance/preset-row` · `POST /compliance/defaults` |
| **Master Catalogue** | `GET /master-catalogue` · `PUT …/settings` · `POST …/preview` · `POST …/build` · `GET …/download` · `GET …/scan` |
| **Admin** | `GET /completed` · `POST /completed/scan` · `POST /completed/mark` · `POST /jobs/rebuild` · `GET /jobs/{id}` · `GET/PUT /footer/shared` · `GET /file` |
| **Audit log** | `GET /audit` · `GET /audit/export.csv` |
| **Health** | `GET /health` → `{"ok": true}` |

---

## 14. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Sign-in fails with a *redirect URI* error | The address in the browser must match an Azure redirect URI exactly, including `https://`, the port and the final `/`. Locally, use `localhost`, not `127.0.0.1` |
| *Access denied* after signing in | The email isn't in the editors list (PC: `backend/allowed_users.txt`, server: `/etc/catalogue-builder/allowed_users.txt`) |
| *Approve & build* says to resolve source differences | Open step 1 **Sources** and choose a value for each difference |
| Build fails with *Permission denied* (Windows) | The PDF is open in a viewer. Close it and build again |
| A downloaded PDF looks old | Check you opened the newest file in Downloads, for example `master_catalogue (1).pdf` |
| The Master Catalogue preview looks old | Click **Preview cover & index** again. The preview is only redrawn on request |
| A code change doesn't show locally | Backend changes need a backend restart; frontend changes reload by themselves |
| The website doesn't open from a PC | `Test-NetConnection 172.16.1.159 -Port 8444` must succeed. If not, IT needs to open the port |
| Browser certificate warning | Expected with the self-signed certificate: **Advanced → Continue**. A real certificate removes it ([DEPLOY_LINUX.md §6](docs/DEPLOY_LINUX.md#6-settings-etccatalogue-buildercatalogueconf)) |
| `deploy.cmd` says changes aren't committed / pushed | Commit and push first, or use `-Force` to deploy GitHub's version anyway |
| Deploy stops with *The backend does not answer* | Its log is printed above the message. Fix and push, or go back with `deploy\deploy.cmd -Version <previous commit>` (`-History` lists them) |
| *Fatal error in launcher* when starting the backend | The project folder was moved after `.venv` was created. Delete `backend\.venv` and repeat the backend setup (§9.1) |

More server-side cases: [docs/DEPLOY_LINUX.md §7](docs/DEPLOY_LINUX.md#7-when-something-goes-wrong).

---

## 15. Glossary

| Term | Meaning |
|---|---|
| **Datasheet / product catalogue** | The one-page A4 page for one product (PDF + Word) |
| **Master Catalogue** | All datasheets merged into one PDF, with cover and index |
| **Master Catalogue PDF (source)** | The existing catalogue in `data/Master Catalogue.pdf`, read as a source of specs and ordering tables |
| **Brief / detailed page** | The two kinds of page in the source Master PDF: a summary page, and a full hardware/software grid |
| **Website JSON** | One product's data from the website's product selector (`data/json/`) |
| **Record** | The merged, editable JSON for one product: everything on its page |
| **Draft** | Unapproved edits, autosaved |
| **Approved / completed** | Built and delivered. Locked until reopened |
| **Source difference (conflict)** | A value that differs between the website JSON and the Master PDF. The editor picks one |
| **Density** | How compressed the page is. Lowered automatically, down to `min_density`, so that the content fits on one page |
| **Shared footer** | Company details and QR code printed on every page, from `config.yaml` |
| **Editor** | A person on the allow-list who can use the app |
| `catalogue-deploy` | The server command that installs a commit from GitHub |
| `deploy.cmd` | The double-click file on your PC that runs a deploy over SSH |
