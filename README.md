# Invendis Datasheet Builder

A web app for building Invendis's **product datasheets**. Each product gets a uniform one-page A4
datasheet as a PDF and an editable Word file. Changes made by editors go through an **approval workflow**: the
right hardware/support approvers review them, management is kept informed by email, and only approved datasheets
can be downloaded. All approved datasheets can be merged into one branded **Master Catalogue** with a cover page and
a clickable index.

|                      |                                                                                                   |
| -------------------- | ------------------------------------------------------------------------------------------------- |
| **Live app**         | **https://172.16.1.159:8444/** (company network, Microsoft sign-in)                               |
| **Who uses it**      | **Editors** (marketing / sales), **Approvers** (hardware / support, per product category), **Management** |
| **What it produces** | Per product: `<NAME>_Datasheet.pdf` + `.docx`. Master: `master_catalogue.pdf`                     |
| **Built with**       | Python · FastAPI · Playwright/Chromium (backend), React · TypeScript · Vite (frontend)            |
| **Runs on**          | Ubuntu server (systemd + Nginx), or your own PC for development                                   |

<table>
<tr>
<td align="center" width="33%"><img src="docs/images/product-page.png" width="240" alt="A product datasheet"><br><sub><b>A product datasheet</b>: one A4 page per product</sub></td>
<td align="center" width="33%"><img src="docs/images/master-cover.png" width="240" alt="Master Catalogue cover"><br><sub><b>Master Catalogue cover</b></sub></td>
<td align="center" width="33%"><img src="docs/images/master-index.png" width="240" alt="Master Catalogue index"><br><sub><b>Master Catalogue index</b>: every line links to its page</sub></td>
</tr>
</table>

> **Release status.** The live server runs branch `main`. The approval workflow (roles, send for approval, review,
> emails, approved-only downloads) and variant datasheets are in `main` and go live with the next deploy (see
> [§19 Roadmap](#19-roadmap-and-pending-work)). This README describes the app **with** the workflow.

---

## Contents

1. [The big picture](#1-the-big-picture)
2. [How a datasheet is made](#2-how-a-datasheet-is-made)
3. [Roles and the approval workflow](#3-roles-and-the-approval-workflow)
4. [Email notifications](#4-email-notifications)
5. [Using the app](#5-using-the-app)
6. [Architecture](#6-architecture)
7. [Project structure](#7-project-structure)
8. [Data: what is stored where](#8-data-what-is-stored-where)
9. [Sign-in and access control](#9-sign-in-and-access-control)
10. [Audit log](#10-audit-log)
11. [Testing other people's roles on your PC (Act as)](#11-testing-other-peoples-roles-on-your-pc-act-as)
12. [Running it on your PC](#12-running-it-on-your-pc)
13. [The live server](#13-the-live-server)
14. [Deploying](#14-deploying)
15. [Configuration reference](#15-configuration-reference)
16. [API reference](#16-api-reference)
17. [Troubleshooting](#17-troubleshooting)
18. [Glossary](#18-glossary)
19. [Roadmap and pending work](#19-roadmap-and-pending-work)

---

## 1. The big picture

Product information comes from two places: the **website's product JSONs** and the existing **Master Catalogue
PDF**. The app merges them into one editable record per product. An **editor** corrects it in the browser with a
live preview and **sends it for approval**. An **approver** for that product's category reviews the finished
datasheet and either **approves** it (the app then prints the final PDF and Word files) or **requests changes** with
comments. Everyone involved is told by **email**. Approved datasheets are merged into the Master Catalogue.

```mermaid
flowchart LR
    subgraph Sources["📥 Sources"]
        J["Website product JSONs<br/>data/json/"]
        M["Existing Master Catalogue PDF<br/>data/Master Catalogue.pdf"]
        I["Product images<br/>data/images/"]
    end

    subgraph App["🛠️ Datasheet Builder"]
        R["Merged record<br/>(one per product)"]
        E["✏️ Editor edits<br/>+ live preview"]
        S["📨 Send for approval"]
        V{"🔍 Approver reviews"}
        A["✅ Approve & build"]
    end

    subgraph Out["📤 Output"]
        P["Product PDF + Word<br/>output/NAME/"]
        MC["Master Catalogue PDF<br/>approved datasheets only"]
    end

    J --> R
    M --> R
    I --> R
    R --> E --> S --> V
    V -->|"approve"| A --> P --> MC
    V -->|"request changes"| E
```

**Main abilities**

- **Edit every section** of a datasheet: header, spec tiles, hardware and software tables, ordering table, use
  cases, compliance marks, footer and layout, with a live preview of the real page.
- **Create new products** that aren't on the website yet: from scratch, by copying an existing product, or from a
  Master Catalogue page.
- **Variant datasheets** (e.g. RTS04-1, RTS60 under RTSXX): created on demand from the product's variants table,
  pre-filled from each variant's row, inheriting everything else from the main product row by row, with markers
  for what each variant changes and a "needs update" flag when the main product changes.
- **Approval workflow**: editors send for approval (one datasheet, or several of a family **together**); approvers
  per product category and management approve or request changes (with comments per section); approvers and
  management approve their own edits directly. The admin can turn sending for approval **off**: then editors build
  and download datasheets themselves ([§3.13](#313-turning-send-for-approval-off)).
- **Email notifications** through Microsoft 365, from a shared mailbox, with links straight to the right page.
- **Downloads only after approval**: PDF and Word appear once a datasheet is approved; the last approved version
  stays available while a new version is being worked on.
- **Approve & build** prints a pixel-exact PDF with headless Chromium and writes an editable Word version; the
  datasheet then shows **"Approved by X on dd-mm-yyyy hh:mm:ss IST"** and is locked.
- **Master Catalogue**: design the cover and index, then merge every approved datasheet into one PDF.
- **Microsoft sign-in**, role badges, and an **audit log** of who did what, with pagination and Excel export.
- **Preview zoom**: zoom in (up to 400 %), scroll around, or open the datasheet full screen to read every line.
- Fits laptop screens: **no horizontal scrolling** at common widths (checked at 1920, 1440, 1280, 1100 and 900 px).

---

## 2. How a datasheet is made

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
- The page is designed once as an HTML template (`backend/templates/catalogue.html.j2`). The live preview, the
  approver's review screen and the final PDF all use the same template, so what you see is what you get.
- Chromium runs in a separate process (`core/pdf_worker.py`), so a slow print never blocks the web server.
- The PDF and Word files are produced **only by Approve & build**, which only approvers and management can use.

### 2.2 What _Approve & build_ writes

```
output/<NAME>/
├─ <NAME>_Datasheet.pdf          ← the download: no page number
├─ <NAME>_Datasheet.docx         ← editable Word version
├─ <NAME>_Datasheet.html         ← the HTML the PDF was printed from
├─ master/
│  └─ <NAME>_Datasheet_master.pdf ← same page with "Page NN": used by the Master Catalogue
└─ variants/                      ← variant datasheets of this product (never in the Master Catalogue)
   └─ <PART>/<PART>_Datasheet.pdf + .docx + .html     e.g. variants/RTS04-1/RTS04-1_Datasheet.pdf
```

Files built before 26-12-2026 are named `<NAME>_Catalogue.*`. The app still finds them; when a product is rebuilt its
old-named files are replaced by `<NAME>_Datasheet.*` (Settings → **Batch rebuild** renames all at once).

It also records **who approved it, when, and who sent it for approval** in `work/completed.json`, which is what the
product page shows as "Approved by …". The page number (_Page no._ in the Header step) is printed only in the Master
Catalogue copy.

### 2.3 The life of a product

Every product is in one of six states, shown as a coloured pill on the product page and a dot in the sidebar:

```mermaid
stateDiagram-v2
    direction LR
    [*] --> NotStarted
    NotStarted --> Draft: first edit (autosaved)
    Draft --> Pending: editor sends for approval
    Pending --> Draft: withdrawn
    Pending --> Changes: approver requests changes
    Changes --> Pending: editor sends again
    Pending --> Completed: approver approves & builds
    Draft --> Completed: approver or management approves own edits
    Completed --> Reopened: Reopen for editing
    Reopened --> Pending: editor sends for approval
    Reopened --> Completed: approve again, or keep delivered version

    NotStarted: ○ Not started
    Draft: ● Draft
    Pending: ● Awaiting approval (locked)
    Changes: ● Changes requested
    Completed: ● Completed (locked, PDF delivered)
    Reopened: ● Reopened
```

| State                    | Colour | What it means                                                     | What the product page shows                                               |
| ------------------------ | ------ | ----------------------------------------------------------------- | ------------------------------------------------------------------------- |
| ○ **Not started**        | grey   | Nobody has edited it yet                                          | The editor, filled from the sources                                       |
| ● **Draft**              | amber  | Edited, not approved                                              | The editor with the saved draft                                           |
| ● **Awaiting approval**  | orange | Sent for approval. **Nobody can edit it** until approved, sent back or withdrawn | The finished datasheet, who sent it and their note; **Review** for approvers, **Withdraw** for the sender |
| ● **Changes requested**  | red    | An approver sent it back with comments                            | The editor with a red box listing the comments, and **!** badges on the sections to fix |
| ● **Completed**          | green  | Approved and built. **Locked**: never rebuilt by accident         | "Approved by X on dd-mm-yyyy hh:mm:ss IST", download buttons, _Next to do_ |
| ● **Reopened**           | blue   | Unlocked for changes after approval                               | The editor, plus downloads of the **last approved version**               |

A product can also become _completed_ without being built in this app: _Settings → scan the output folder_ detects
PDFs already in `output/`, and products can be marked completed by hand. Variant datasheets have the same states,
plus a **needs update** tag when their main product changed after they were approved ([§2.5](#25-variant-datasheets)).

### 2.4 How the Master Catalogue is assembled

```mermaid
flowchart LR
    REG["Completed register<br/>work/completed.json"] --> OK["Approved folders only"]
    S["output/*/master/<br/>*_master.pdf"] --> OK
    OK --> N["Read each page's<br/>number, name and category"]
    N --> O["Sort by page number"]
    CS["Cover settings<br/>(title, year, tagline, contact)"] --> CV["Cover page<br/>(ReportLab)"]
    IS["Index settings<br/>(heading, category order,<br/>name/category overrides)"] --> IX["Index page with<br/>clickable links"]
    O --> IX
    CV --> MG["Merge<br/>(PyMuPDF)"]
    IX --> MG
    O --> MG
    MG --> F["master_catalogue.pdf<br/>p.1 cover · p.2 index · p.3+ products"]
```

- Only **approved** datasheets are included: folders in `output/` that belong to a completed product. Folders of
  deleted or renamed products, never-approved products, or files copied in by hand are **left out**, and the page
  lists them. Variant datasheets are never included: one page per main product, whose ordering table lists its
  variants.
- **Anyone** can build and download the Master Catalogue. The build runs in the background with progress; the last
  build is remembered in `work/mc_last_build.json`.

### 2.5 Variant datasheets

Many products are families: **RTSXX** has variants **RTS00, RTS04-1 … RTS65-2**, which differ in cellular,
Wi-Fi, 4G/5G and number of modems; gateways also differ in RS485, RS232, PoE or DIO. 41 of the 53 website products
have a **variants table** (110 variants in total). Each variant can have its own datasheet.

```mermaid
flowchart LR
    T["RTSXX's variants table<br/>(website JSON)"] --> C["Create datasheet<br/>(one or all)"]
    A["RTSXX's APPROVED record"] --> M{"merge"}
    O["RTS04-1's overrides<br/>(only what differs)"] --> M
    C --> O
    M --> R["RTS04-1's full record<br/>(no ordering section)"]
    R --> E["Editor: every step,<br/>markers 'from RTSXX' / 'changed'"]
    E --> AP["Approval<br/>(individual or group)"]
    AP --> F["output/RTSXX/variants/RTS04-1/<br/>RTS04-1_Datasheet.pdf + .docx"]
```

**How a variant works**

- **On demand:** open the main product → **Variants · 10** → **Create** (one) or **Create all**. **Add a variant**
  covers part numbers that aren't in the website's table. Variants are listed **under their main product** in the
  sidebar (folded by default, with a count).
- **Inheritance:** a variant stores **only what differs** from its main product and is built on the main product's
  **approved** version (its unapproved edits never leak into variants). Tables are inherited **row by row**: a
  variant that changes only its Cellular row still gets a later CPU change from RTSXX.
- **Everything is editable** per variant: image, header, tiles, highlights, hardware, software, physical, use cases,
  compliance, footer, layout.
- **No ordering section, ever:** a variant is one part number, already its title. Its Ordering step is shown empty
  and read-only, and the page, PDF and Word have no ordering table or image. (The main product's table lists all
  variants.)

**Pre-filled from the variant's row** (when created, or with **Fill in from RTS04-1's details**):

| | RTSXX (main) | RTS04-1 (Cellular ✓, Wi-Fi —, 4G, Single) | RTS60 (Wi-Fi 6 only) |
|---|---|---|---|
| Title / subtitle | RTSXX · Industrial 5G/4G Dual Modem Router | **RTS04-1** · Industrial 4G Single Modem Router | **RTS60** · Industrial Wi-Fi 6 Router |
| Red label | ROUTERS | ROUTERS · **RTSXX SERIES** | same |
| Cellular tile / badge | Dual · 5G MODEMS / 5G Ready | **Single · 4G MODEM** / 4G Ready | removed |
| Wi-Fi tile / badge | Wi-Fi 6 | removed | Wi-Fi 6 |
| Hardware / software rows | Cellular, SIM, Wi-Fi, Wi-Fi Mode … | Cellular "4G cellular, single modem"; Wi-Fi rows off | Cellular + SIM off |

The description isn't rewritten (free text); the Header step warns while it is still the main product's.

**What the editor shows on a variant**

```
 Steps:  1 Sources · 2 Header ✎ · 3 Tiles & highlights ✎ · 4 Hardware ✎ · 5 Software ✎ · 6 Ordering · …
 ┌──────────────────────────────────────────────────────────────────────────────┐
 │ Changed for RTS04-1: hardware table                    [↺ Use RTSXX's Hardware] │
 └──────────────────────────────────────────────────────────────────────────────┘
   CPU        MediaTek MT7981 …                         ← follows RTSXX
 ▌ Cellular   4G cellular, single modem          [↺]    ← changed (amber edge, restore)
 ▌ Wi-Fi      (switched off)                     [↺]
 ▌ Variant    4G only                                   ← added (blue edge)
   Not on this variant (from RTSXX):  [+ Reset]          ← removed rows, one click to bring back
```

Fields show **changed · use RTSXX's** next to their label; the Sources step explains what is inherited and offers
the product image (a variant can have its own picture).

**Approval:** exactly like main products (send, review, request changes, withdraw, emails, "Approved by"), sent to
the **main product's category** approvers, individually or **in a group** ([§3.12](#312-sending-several-datasheets-together-group-approval)).
Variants are never in the Master Catalogue.

**When the main product changes**

```mermaid
sequenceDiagram
    autonumber
    actor Ap as Approver
    participant M as RTSXX (main)
    participant V as RTS04-1 (approved variant)
    Ap->>M: reopen, change description, Approve & build
    M-->>V: would now print something different?
    Note over V: yes → "RTSXX changed: needs update"<br/>(its old PDF stays downloadable)
    Ap->>M: Approve & rebuild all variants
    M->>V: rebuilt on RTSXX's new version, own changes kept,<br/>new "Approved by", audit "Rebuilt variant"
```

At approval a variant remembers exactly what it printed. A variant is flagged **needs update** only if building it on
the main product's current approved version would print something different, so a change it overrides anyway
(for example its own description) doesn't flag it. The main product's page lists them with **Approve & rebuild all**;
each variant has **Approve & rebuild**; the sidebar and the Variants list tag them **update**.

**Batch rebuild** (Settings, after a footer or template change) re-renders approved variants too, exactly as
approved (approval kept). Variants that need updating are skipped and named: an approver rebuilds those.

---

## 3. Roles and the approval workflow

### 3.1 The three roles

```mermaid
flowchart LR
    subgraph ED["✏️ Editor<br/>marketing / sales"]
        E1["Edits datasheets,<br/>creates new products"]
        E2["Sends for approval<br/>(can't approve)"]
    end
    subgraph AP["🔍 Approver<br/>hardware / support"]
        A1["Reviews what editors send<br/>for THEIR categories"]
        A2["Approves own edits directly,<br/>in any category"]
    end
    subgraph MG["🏛️ Management"]
        M1["Reviews anything"]
        M2["Copied on every<br/>approval email"]
    end
    E2 -->|"email"| A1
    E2 -.->|"Cc"| M2
```

| Role           | Who                                                     | Listed in                                              | Badge (top bar) |
| -------------- | ------------------------------------------------------- | ------------------------------------------------------ | --------------- |
| **Editor**     | Marketing / sales: prepare and update datasheets       | Settings → **Users and approvers**, **Editor** ticked (and not an approver) | teal            |
| **Approver**   | Hardware engineers / support: check technical accuracy | Settings → **Users and approvers**, under one or more **product categories** | purple          |
| **Management** | Supervises the whole flow                               | Settings → **Users and approvers**, under **Management**         | navy            |

Hover the badge for details, for example _"Approver: reviews what editors send for Router; approves own edits in
any category"_. Approvers and management can sign in even if **Editor** isn't ticked for them.

**Admin** is not an approval role: it's whoever is in the `ADMIN_EMAILS` server setting. The admin can always sign
in and edit the editors, approvers and management in **Settings → Users and approvers**, whatever the lists say, so nobody can lock
everyone out ([§3.3](#33-users-approvers-and-the-admin)). An admin who is otherwise an editor has a dark **Admin**
badge instead of Editor; an admin who is also an approver or in management keeps that badge.

### 3.2 Who can do what

| Action                                          | Editor | Approver                     | Management |
| ----------------------------------------------- | :----: | :--------------------------: | :--------: |
| Edit, reopen, create products                   | ✅     | ✅                           | ✅         |
| **Send for approval**                           | ✅     | (not needed)                 | (not needed) |
| **Approve & build** own edits                   | ❌     | ✅ any category              | ✅         |
| **Review** (approve / request changes) a submission | ❌ | ✅ only **their** categories | ✅ all     |
| **Withdraw** a submission                       | ✅ own | ❌                           | ✅         |
| Download approved PDF / Word                    | ✅     | ✅                           | ✅         |
| Build / download the Master Catalogue           | ✅     | ✅                           | ✅         |
| Settings → **Users and approvers** (edit the lists) | ❌ | ❌                           | ✅ (and the admin) |
| Settings → **Email** card                       | ❌     | ❌                           | ✅ (and the admin) |
| Settings → **Approval workflow** (on / off)     | ❌     | ❌                           | ❌ (the admin only) |

With the approval workflow turned **off**, editors also **build** (and so download) their own datasheets, and
nobody sends anything for approval ([§3.13](#313-turning-send-for-approval-off)).

The server enforces every rule (a button that isn't shown can't be called directly either).

### 3.3 Users, approvers and the admin

**Settings → Users and approvers** (admin and management only) is a table with one row per person (email) and
these columns:

| Column           | A tick means                                                                       | Saved in                 |
| ---------------- | ---------------------------------------------------------------------------------- | ------------------------ |
| Admin            | the admin. **Read-only**: set on the server by `ADMIN_EMAILS`                       | `catalogue.conf`         |
| Editor           | may sign in, edit datasheets and send them for approval                            | `work/allowed_users.txt` |
| Management       | approves any product, copied on every approval email                               | `work/approvers.txt`     |
| one per category | approves that category's products (nobody ticked: management approves)             | `work/approvers.txt`     |

To add someone, type their email in **Add a person** (Enter or the button), then tick what they do. To take
someone's access away, untick everything or click the bin at the end of their row: a person with no tick can't sign
in. The bottom row counts each column (_mgmt_ means nobody is ticked, so management approves it). Then **Save**. It
applies at once (people see their new role when they refresh), and every change is in the audit log as _Changed
the users and approvers_ with what was added and removed. Two safeguards:

- A management member can't remove **themselves** from Management (they would lose the page). Another member or
  the admin can.
- The **admin** (`ADMIN_EMAILS`) always has access, even if Management is emptied by mistake.

| Setting        | Your PC                                              | Server                                                       |
| -------------- | ---------------------------------------------------- | ------------------------------------------------------------ |
| Admin          | `ADMIN_EMAILS=` in `backend/.env`                    | `ADMIN_EMAILS=` in `/etc/catalogue-builder/catalogue.conf`, then `sudo catalogue-deploy` |
| The lists      | `backend/work/allowed_users.txt` and `backend/work/approvers.txt` (not in git) | the same files in `/opt/catalogue-builder/app/backend/work/` (never replaced by a deploy; in the nightly backup) |

They all stay out of git because the repository is public. Files from before are copied over once: locally
`backend/allowed_users.txt` and `backend/approvers.txt` the first time the backend starts; on the server
`/etc/catalogue-builder/allowed_users.txt` by the next deploy (the old file is kept, marked _NOT USED ANY MORE_).
The files can still be edited by hand. The editors file is one email per line; the approvers file is saved in this
format:

```text
# Category: email, email, ...     (category = the product's category in the app; capitals don't matter)
Router:              first.approver@example.com, second.approver@example.com
Intel Based Devices: third.approver@example.com
Energy Meter:        second.approver@example.com, fourth.approver@example.com
Management:          first.manager@example.com, second.manager@example.com
```

- Categories in the app: **Gateway, Router, Switch, Intel Based Devices, Energy Meter, Outdoor Unit, PCB, Other**.
- A person can be listed under several categories. A category with **nobody listed is approved by management**.
- **One approval is enough.** Changes apply immediately, with no restart (the file is re-read when it changes).
- The rows on the page are the categories from `config.yaml` and the products, so a new category appears by itself.

### 3.4 The whole flow, end to end

```mermaid
sequenceDiagram
    autonumber
    actor Ed as ✏️ Editor
    participant App as Datasheet Builder
    actor Ap as 🔍 Approver (category)
    actor Mg as 🏛️ Management

    Ed->>App: edit datasheet (autosaved as a draft)
    Ed->>App: Send for approval (+ optional note)
    App->>App: status → Awaiting approval, editing locked
    App-->>Ap: ✉️ "Approval needed" (link to the review screen)
    App-->>Mg: ✉️ Cc
    App-->>Ed: ✉️ Cc (own copy)
    Ap->>App: open link → sign in → review screen
    alt approve
        Ap->>App: Approve & build
        App->>App: build PDF + Word, lock, record "Approved by" (IST)
        App-->>Ed: ✉️ "Approved" (link to download)
        App-->>Mg: ✉️ Cc
    else request changes
        Ap->>App: comments (general + per section)
        App->>App: status → Changes requested, editable again
        App-->>Ed: ✉️ "Changes requested" with every comment
        App-->>Mg: ✉️ Cc
        Ed->>App: fix, then Send for approval again
    end
    Note over App: Every step is written to the audit log
```

### 3.5 Sending for approval (editor)

At the top of the preview, editors see a note box and **Send for approval**, with the list of approvers who will
receive it. Unresolved source differences must be settled first. Once sent:

- the product shows **Awaiting approval ⏳** and **nobody can edit it** (not even by autosave);
- the page shows the finished datasheet, who sent it and when, the note, and the approvers;
- if an earlier version was approved, its PDF/Word stay downloadable ("Last approved version …").

### 3.6 The Awaiting approval tab

```
┌──────────────────────────────────────────────────────────────────────────┐
│ Awaiting approval                                                        │
│ ┌──────────────────────────────────────────────────────────────────────┐ │
│ │ Waiting for your approval (2)    Products in Router, oldest first    │ │
│ │  RVXX   [Awaiting approval ⏳]                            [Review]   │ │
│ │  Router · sent by Priya Nair · 24-12-2026 15:42:10 IST               │ │
│ │  "Updated the cellular module and the ordering table."               │ │
│ │  ─────────────────────────────────────────────────────────────────── │ │
│ │  RTXX   [Awaiting approval ⏳]                            [Review]   │ │
│ └──────────────────────────────────────────────────────────────────────┘ │
│ ┌──────────────────────────────────────────────────────────────────────┐ │
│ │ Sent by you (1)                                                      │ │
│ │  IAXX-X [Changes requested]                     [Make the changes]   │ │
│ └──────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────┘
```

- **Approvers** see what waits in their categories; **management** sees everything; **everyone** sees what they sent.
- The tab shows a red **count of what needs your action** (to review, or sent back to you).
- When nothing is left: _"All done: nothing is waiting for your approval"_ with a link back to Products.

### 3.7 The review screen

**Review** (from the tab, from the product page, or from the email link `#/review/<product>`) opens **one product
on its own**: the product list is hidden, the finished datasheet is shown large, and _← Back to awaiting approval_
is at the top. The tabs stay available.

```
┌─ ← Back to awaiting approval ──────────────┬──────────────────────────────┐
│ RVXX  [Awaiting approval]                  │                              │
│ ┌ Sent for approval ─────────────────────┐ │                              │
│ │ by Priya Nair · 24-12-2026 15:42 IST   │ │      THE FINISHED            │
│ │ "Updated the cellular module …"        │ │      DATASHEET               │
│ └────────────────────────────────────────┘ │      (exactly what will      │
│ ┌ Approve ───────────────────────────────┐ │       be printed)            │
│ │ ☐ I have reviewed this datasheet       │ │                              │
│ │ [ Approve & build ]                    │ │                              │
│ └────────────────────────────────────────┘ │                              │
│ ┌ Request changes ───────────────────────┐ │                              │
│ │ [ General comment …                  ] │ │                              │
│ │ Hardware ✕ [ RAM is 512 MB on base … ] │ │                              │
│ │ Comment on a section: +Header +Tiles … │ │                              │
│ │ [ Request changes ]                    │ │                              │
│ └────────────────────────────────────────┘ │                              │
└────────────────────────────────────────────┴──────────────────────────────┘
```

- **Approve & build** builds the files, locks the datasheet and returns to the list (next item).
- **Request changes** needs at least one comment: a general one and/or one per section (Header, Tiles &
  highlights, Hardware, Software, Ordering, Physical & use cases, Compliance, Footer, Page layout). It asks for
  confirmation, then returns to the list.
- If the product is no longer waiting (approved, withdrawn or sent back by someone else), or isn't in your
  categories, the screen says so and offers to open the product instead.

### 3.8 Changes requested (what the editor sees)

The product turns **red (Changes requested)** and counts under **To do**. Above the editor:

```
┌───────────────────────────────────────────────────────────────────┐
│ 💬 Changes requested by Rahul Menon · 24-12-2026 16:05:33 IST     │
│ Mostly fine, two corrections.                                     │
│ ┌──────────────┬────────────────────────────────────────────────┐ │
│ │ Hardware     │ RAM is 512 MB on the base model.               │ │  ← click = go to that step
│ │ Ordering     │ Add the -W suffix for the Wi-Fi variant.       │ │
│ └──────────────┴────────────────────────────────────────────────┘ │
│ Make the changes, then send it for approval again.               │
└───────────────────────────────────────────────────────────────────┘
 Steps: 1 Sources · 2 Header · 3 Tiles · 4 Hardware (!) · … · 6 Ordering (!) · …
```

Editing works again; the button reads **Send for approval again**. Old comments are kept in the audit log.

### 3.9 Withdrawing

While a product is **Awaiting approval**, the person who sent it, or management, can **Withdraw** it. It becomes an
editable draft again, and the approvers get a "No longer needs approval" email so they don't open an old link.

### 3.10 Downloads only after approval

```mermaid
flowchart LR
    D["Draft / Awaiting approval /<br/>Changes requested<br/>(never approved)"] -->|"no PDF/Word yet"| N["🔒 'Downloads become available<br/>once it's approved'"]
    C["Completed"] --> Y["⬇️ Download PDF · Download Word"]
    R["Reopened / waiting again<br/>(approved before)"] --> L["⬇️ Last approved version<br/>(until the new one is approved)"]
```

- Files exist only after **Approve & build**, so there is nothing to download before the first approval.
- Reopening never deletes the approved files; they are replaced only when the new version is approved.
- Datasheet files can't be fetched any other way: the general file route (`/api/file`) serves images only.
- Limit: the on-screen preview can't be protected against screenshots.

### 3.11 "Approved by" and IST times

A completed product shows:

> **Approved by Rahul Menon**
> **on 24-12-2026 19:25:03 IST**
> Sent for approval by Priya Nair · Approved and built in this app

- **Every time in the app is dd-mm-yyyy hh:mm:ss IST**, whatever time zone the viewer's PC or the server uses.
- New times are stored with their time zone (for example `2026-12-24T19:25:03+05:30`); older times without one were
  made in India and are read as IST.
- Products approved before approvals were recorded take the approver from the audit log when it has one; otherwise
  they show _"Completed 12-11-2026 12:05:25 IST · Approved and built in this app"_.
- A rebuild after a shared-settings change (footer, template) keeps the original approval and notes when the files
  were last built.

### 3.12 Sending several datasheets together (group approval)

An editor can send several datasheets of **one family** (the main product and/or its variants) in **one request**;
plain **Send for approval** still sends just one.

```mermaid
sequenceDiagram
    autonumber
    actor Ed as ✏️ Editor
    participant App as Datasheet Builder
    actor Ap as 🔍 Approver
    Ed->>App: "Send several RTXX datasheets together…": tick RT04-1, RT04-2, RT05-1 + note
    App->>App: all checked first (all or nothing), then each one waits, locked
    App-->>Ap: ✉️ ONE email "Approval needed: 3 datasheets (RTXX)" → #/review-group/…
    Ap->>App: group review: a tab per datasheet, finished page in the preview
    alt per datasheet
        Ap->>App: Approve & build RT04-1 · Request changes to RT04-2 (comments)
    else the rest at once
        Ap->>App: Approve all remaining (background job, progress bar)
    end
    App-->>Ed: ✉️ ONE summary "Approval result: RTXX (2 approved, 1 need changes)" with the comments
```

- **Sending:** a list of the family; completed or already-waiting datasheets are greyed out; **Select all**, a note,
  **Send N for approval**. If any one can't be sent, none is sent.
- **Awaiting approval:** the group is **one row** ("RTXX family · 3 datasheets sent together") with each
  datasheet's state; **Review** opens the group review screen.
- **Group review screen:** tabs per datasheet (Awaiting approval / Approved / Changes requested / Withdrawn), the
  selected one's page with zoom, **Approve & build** or **Request changes** per datasheet, **Approve all
  remaining**, and **Withdraw all** (the sender or management).
- **Emails:** one "Approval needed" email for the group and one summary when every datasheet is decided; no
  per-datasheet emails. Withdrawing the group sends one "No longer needs approval" email.
- A datasheet waiting in a group links to the group; the sender can still withdraw just that one.

### 3.13 Turning send for approval off

**Settings → Approval workflow** (the admin only) has one button: **Turn off** / **Turn on**. It asks for
confirmation, applies at once (people see it when they open or refresh a datasheet), and is in the audit log as
_Turned send for approval on/off_, with who and when.

| Workflow           | Editor                                                                                     | Approvers and management   |
| ------------------ | ------------------------------------------------------------------------------------------ | -------------------------- |
| **On** (default)   | **Send for approval**; PDF and Word only after an approver or management approves         | Approve & build, review    |
| **Off**            | **Build PDF & Word** (tick _I have checked this datasheet_), then download at once         | Approve & build, as before |

While it is off:

- **Send for approval** and **Send several … together** are hidden, and the server refuses them.
- Datasheets **already waiting** for approval stay waiting: their approvers can still approve them (as before), or
  the editor withdraws one and builds it.
- No approval emails, as nothing is sent for approval. The datasheet shows _Approved by_ the person who built it.
- The **Master Catalogue** uses every built datasheet, as usual.

Turning it back on changes nothing that was built; from then on editors send for approval again. The setting is
saved in `work/workflow.json` (not in git; a deploy never replaces it). Without that file it is **on**.

---

## 4. Email notifications

<table>
<tr>
<td align="center" width="50%"><img src="docs/images/email-approval-needed.png" width="380" alt="Approval needed email"><br><sub><b>"Approval needed"</b>: to the category's approvers</sub></td>
<td align="center" width="50%"><img src="docs/images/email-changes-requested.png" width="380" alt="Changes requested email"><br><sub><b>"Changes requested"</b>: to the editor, with every comment</sub></td>
</tr>
</table>

### 4.1 Which emails, to whom

| When                                  | Label (colour)            | To                                               | Cc                                 | Button opens                      |
| ------------------------------------- | ------------------------- | ------------------------------------------------ | ---------------------------------- | --------------------------------- |
| An editor **sends for approval**      | ACTION NEEDED (orange)    | The category's approvers (management if none)    | Management + the editor(s)         | **That product's review screen**  |
| An approver **approves** a submission | APPROVED (green)          | The editor who sent it                           | Management + other editor(s)       | The product, to download          |
| An approver **requests changes**      | CHANGES REQUESTED (red)   | The editor who sent it                           | Management + other editor(s)       | The product, with the comments    |
| A submission is **withdrawn**         | WITHDRAWN (grey)          | The category's approvers                         | Management + the editor(s)         | Awaiting approval                 |

- **"The editor(s)"** = whoever sent it, plus anyone else who edited that version since it was last approved
  (from the audit log).
- Duplicates are removed, and nobody is emailed about their own action (except the editor's own copy).
- **No email** when an approver or management approves their **own** edits: nobody is waiting, and the audit log
  records it.
- The links work even when the reader isn't signed in: they sign in with Microsoft and land on the right page.

### 4.2 How an email is delivered

```mermaid
flowchart LR
    ACT["Send / approve /<br/>request changes / withdraw"] --> Q["Outbox<br/>work/mail_outbox.json"]
    Q --> W["Background sender<br/>(in the backend process)"]
    W -->|"MAIL_MODE=graph"| G["Microsoft Graph<br/>sendMail"]
    G --> MB["Shared mailbox<br/>(copy in Sent Items)"]
    MB --> IN["📥 Recipients' inboxes"]
    W -->|"MAIL_MODE=console"| F["work/mail/*.html<br/>(saved, not sent)"]
    W -->|"fails"| RT["Retry: 30 s, 2 min,<br/>10 min, 30 min"]
    RT --> W
    W --> AL["Audit log:<br/>Email sent / Email failed"]
```

- The action **finishes immediately**; the email is delivered within seconds by the background sender, and
  waiting emails are sent after a restart too.
- A failed delivery is retried **5 times**; then it is marked failed and an **"Email failed"** entry (with the reason)
  appears in the audit log and on the Settings → Email card.

### 4.3 The design

Branded, table-based HTML that renders properly in Outlook desktop, Outlook on the web and phone mail apps: the
**official Invendis logo** (sent inside the email as an inline image, so Outlook shows it without "Download
pictures"), a coloured status label, the product in its own panel, a details list, the editor's note as a quote,
the approver's comments in a red "What to change" panel, a rounded button (also in Outlook desktop), inbox preview
text, and a footer saying why the reader received it. Every email also has a plain-text version.

### 4.4 Modes and settings

| `MAIL_MODE`             | Use                    | What happens                                                                         |
| ----------------------- | ---------------------- | ------------------------------------------------------------------------------------ |
| `console` _(default)_   | Your PC, testing       | Nothing is sent. Each email is saved as `backend/work/mail/*.html` with To/Cc shown at the top |
| `graph`                 | Server, after IT setup | Sent through Microsoft 365 from the shared mailbox (`MAIL_SENDER`)                    |
| `off`                   | If ever needed         | No emails                                                                            |

**Testing safely on the server:** set `MAIL_REDIRECT_TO=<your email>`. Every email then goes **only** to you,
subject `[TEST] …`, with a yellow banner showing who it would have gone to. Remove it to go live.

**Settings → Email** (management and the admin) shows the mode, sender, where links point, the last sent / failed email, and
**Send a test email to me**.

### 4.5 One-time Microsoft 365 setup (IT)

The same setup as the Employee Portal:

1. A **shared mailbox** (suggested `product.portal@invendis.com`, display name _Invendis Product Portal_; no licence
   needed).
2. On the app's **app registration** (named _Invendis Catalogue Builder_ in Azure): Microsoft Graph **application** permission **Mail.Send**, with
   admin consent.
3. A **certificate** instead of a client secret. Make it on the server (as root: `/etc/catalogue-builder` is
   root's, and `backend/var/` would be wiped by the next deploy), then let the app read the key:
   ```bash
   sudo /opt/catalogue-builder/app/backend/.venv/bin/python \
        /opt/catalogue-builder/app/backend/scripts/make_graph_cert.py --out-dir /etc/catalogue-builder
   sudo chown root:catalogue /etc/catalogue-builder/graph-mail.pem
   sudo chmod 640 /etc/catalogue-builder/graph-mail.pem
   ```
   This writes `graph-mail.pem` (private key + certificate: **stays on the server**, `GRAPH_CERT_PATH` points to it)
   and `graph-mail.cer` (public: IT uploads it under _Certificates & secrets_; the script prints the thumbprint to
   compare).
4. **Limit the app to that mailbox only** (Exchange Online), for example:
   `New-ApplicationAccessPolicy -AppId <app id> -PolicyScopeGroupId product.portal@invendis.com -AccessRight RestrictAccess -Description "Datasheet Builder sends only from its own mailbox"`

Then set `MAIL_MODE=graph`, `MAIL_SENDER`, `GRAPH_CERT_PATH` (and first `MAIL_REDIRECT_TO`) in the server settings,
restart, and use **Send a test email to me**.

---

## 5. Using the app

### 5.1 The screens

```mermaid
flowchart TD
    L["Sign in with Microsoft"] --> H["Products<br/>(sidebar + editor)"]
    EM["✉️ Link in an email"] --> L
    H --> AW["Awaiting approval<br/>(what waits for you)"]
    AW --> RV["Review screen<br/>(one product)"]
    EM -.->|"after sign-in"| RV
    H --> NP["New product<br/>(wizard)"]
    H --> MC["Master Catalogue"]
    H --> ST["Settings"]
    H --> AL["Audit log"]
```

```
┌───────────────────────────────────────────────────────────────────────────────────────────────┐
│ Invendis │ Products · Awaiting approval (2) · Master Catalogue · Settings · Audit log │ [+ New product] AR [Approver] Sign out │
├───────────────────────┬───────────────────────────────────────────────────────────────────────┤
│ 🔍 Search             │  RVXX [Draft]                                         Draft saved ✓   │
│ All·To do·Awaiting·…  │ ┌──────────────────────────────┐  ┌──────────────────────────────────┐ │
│ ▓▓▓▓▓▓▓▓░░ 41/53      │ │ 1 Sources  2 Header  3 Tiles │  │ Note for the approver [        ] │ │
│                       │ │ 4 Hardware 5 Software ...    │  │ Approvers: …     [Send for approval] │
│ ROUTER                │ │                              │  ├──────────────────────────────────┤ │
│  ● RVXX               │ │   form for the current step  │  │        LIVE PREVIEW              │ │
│  ● RTXX               │ │                              │  │  (the real A4 page, updated as   │ │
│  ○ RU60               │ │       [◀ Back]   [Next ▶]    │  │   you type)                      │ │
└───────────────────────┴─┴──────────────────────────────┴──┴──────────────────────────────────┴─┘
```

### 5.2 Top bar

- Tabs: **Products · Awaiting approval** (with a red count) **· Master Catalogue · Settings · Audit log**, then
  **+ New product**, your avatar, your **role badge** and **Sign out**.
- On narrower screens it tightens in stages so it never runs off the right edge: name and email move into the
  avatar's tooltip (the role badge stays), spacing and text size shrink but **every tab keeps its name**, and only
  below 1150 px do the other tabs collapse to icons.

### 5.3 Products sidebar

- Search, and filter by **All · To do** (new, draft, changes requested) **· Awaiting approval · Reopened ·
  Completed**, with counts and a progress bar.
- Grouped by category. Products you created are at the top, tagged **NEW**. The open product stays listed whatever
  the filter. A legend explains the dot colours. The sidebar can be folded away for more room.
- **Variant datasheets are nested under their main product** (e.g. RTSXX **10 ▾**): click the count to show or
  hide them (remembered). Filters and search show matching variants automatically; **update** marks variants that
  need updating. The progress bar counts main products.

### 5.4 The editor: ten steps

| #   | Step                     | What you do there                                                                                                                                                                    |
| --- | ------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1   | **Sources**              | See differences between the website JSON and the Master PDF and choose which value to keep. Pick the Master Catalogue pages and re-import. Set the product image. Discard your edits |
| 2   | **Header**               | Name, subtitle, category, description, page number (Master Catalogue only)                                                                                                           |
| 3   | **Tiles & highlights**   | The five spec tiles and the highlight badges (including an SFP port symbol). Symbols are shown as pictures, and there is a logo library                                             |
| 4   | **Hardware**             | Hardware specification table                                                                                                                                                         |
| 5   | **Software**             | Software & networking table                                                                                                                                                          |
| 6   | **Ordering**             | Ordering table and/or image. Load it from the JSON or the Master PDF                                                                                                                 |
| 7   | **Physical & use cases** | Dimensions, enclosure, mounting… and the typical applications                                                                                                                        |
| 8   | **Compliance**           | CE, FCC, RoHS, WEEE, ISO 9001, Made in India… Ready-made marks, or reset to defaults                                                                                                 |
| 9   | **Footer**               | Per-product overrides of the shared footer (✎)                                                                                                                                       |
| 10  | **Page layout**          | Where each section sits on the page, and the text size                                                                                                                               |

- Every table: switch rows on or off, add, delete and **reorder rows with ↑ ↓**.
- Edits are **autosaved** as a draft every few seconds ("Draft saved" next to the title).
- At the top of the preview: **editors** get a note box and **Send for approval** (and, for a family, **Send
  several … datasheets together…**); **approvers and management** get _I have reviewed this datasheet_ and
  **Approve & build**. Unresolved source differences must be settled first.
- Under the product name: the last change and a **History** link to that product's audit log. A main product with a
  variants table shows **Variants · N** next to its name.
- **On a variant**, the steps show what it changes (✎, "Changed for RTS04-1: …", **Use RTSXX's …**, per-field and
  per-row markers), the Sources step explains the inheritance, and the Ordering step is empty ([§2.5](#25-variant-datasheets)).

### 5.5 New product wizard

```mermaid
flowchart LR
    W["+ New product"] --> A["Start from scratch<br/>type key specs"]
    W --> B["Copy an existing datasheet<br/>every section & setting"]
    W --> C["From a Master Catalogue page<br/>specs + ordering read from the PDF"]
    A --> IMG["Add an image"]
    B --> IMG
    C --> IMG
    IMG --> D["Opens in the editor as a Draft"]
    D --> AP["…then the approval workflow"]
```

New products are stored as JSON in `backend/data/json/custom/`, in the same format as the website JSONs. They can be
deleted; website products can't.

### 5.6 Master Catalogue page

1. **Latest Master Catalogue**: download the most recent build.
2. **Logos & output folder** (shows how many **approved** datasheets were found).
3. **Cover**: eyebrow, title, year, tagline, company and contact details.
4. **Index**: heading, category order, and each product's display name and category. Folders left out because they
   aren't approved are listed.
5. **Preview cover & index**, then **Build Master Catalogue** (background, with progress) and **Download PDF**.

### 5.7 Settings page

- **Sources & folders** in use.
- **Completed products**: scan the output folder again, or mark products completed by hand.
- **Batch rebuild** of completed products **and approved variant datasheets** (for example after a template or
  footer change), from their approved records. Approvals are kept. Variants whose main product changed since are
  skipped and named (an approver rebuilds them).
- **Shared footer**: company details and QR code on every page, plus _rebuild completed products now_.
- **Logo library**: upload or delete logos for tiles, badges and compliance marks.
- **Email** (management and the admin): see [§4.4](#44-modes-and-settings).

### 5.8 Downloads

| What                   | Where in the app                                                                                         |
| ---------------------- | -------------------------------------------------------------------------------------------------------- |
| A product's PDF / Word | Product page, **only when approved**. Reopened / waiting products offer the **last approved version**    |
| A variant's PDF / Word | The variant's page, the same way (files in `output/<MAIN>/variants/<PART>/`)                              |
| The Master Catalogue   | Master Catalogue page: **Download PDF**                                                                  |
| The audit log          | Audit log page: **Export to Excel (CSV)**                                                                |

Downloads are never cached by the browser, so you always get the latest build.

### 5.9 Reading the preview: zoom and full screen

Every preview (editor, review screen, group review) has a small toolbar at its bottom right:

```
                                    ┌────────────────────────────┐
                                    │  −   200 %   +   ⛶          │
                                    └────────────────────────────┘
   −  /  +      zoom from "fit the page" up to 400 % (also Ctrl + mouse wheel); scroll around the page when zoomed
   Fit / 200 %  click to go back to the whole page
   ⛶            full screen (opens at 150 %, readable on a laptop); Esc or ✕ closes it
```

### 5.10 Page widths

Awaiting approval, Master Catalogue, Settings and Audit log use the window's width (24 px margins; at most 1680 px
wide on very large screens). No page scrolls sideways at 1920, 1440, 1280, 1100 or 900 px; on narrower windows the
audit log wraps dates and long email addresses instead.

---

## 6. Architecture

### 6.1 On the server (production)

```mermaid
flowchart LR
    U["👤 Browser"] -->|"HTTPS :8444"| N
    U -.->|"HTTP :8082 → redirect"| N
    U <-->|"sign-in"| MS["Microsoft Entra ID<br/>(login.microsoftonline.com)"]

    subgraph Server["Ubuntu server 172.16.1.159"]
        N["Nginx<br/>TLS, serves the website,<br/>forwards /api"]
        N -->|"static files"| FE["Built frontend<br/>app/frontend/dist"]
        N -->|"/api/* → 127.0.0.1:8010"| BE["Backend service<br/>catalogue-builder<br/>(FastAPI · uvicorn, 1 worker)"]
        BE --> CH["Chromium<br/>(PDF printing)"]
        BE --> FS[("Files<br/>work/ output/ data/<br/>config.yaml")]
        BE --> DB[("SQLite<br/>audit_log.db")]
        BE --> MW["Email sender thread<br/>(outbox)"]
        ET["/etc/catalogue-builder<br/>settings, editors,<br/>approvers, certificate"] --> BE
    end
    MW -->|"HTTPS"| GR["Microsoft Graph<br/>graph.microsoft.com"]
```

- Users reach only **Nginx**. The backend listens on `127.0.0.1:8010` and can't be reached from outside.
- The backend runs as a **systemd service** (starts at boot, restarts if it crashes) with **one worker** on
  purpose: drafts, the registers, background jobs and the email sender live in that one process, so emails are
  never sent twice.
- The server can reach `graph.microsoft.com:443` and `login.microsoftonline.com:443` (checked).
- The Employee Portal on the same server (ports 80, 443, 8081, 8443, 8000) is not affected.

### 6.2 On your PC (development)

```mermaid
flowchart LR
    U["Browser<br/>http://localhost:5173"] --> V["Vite dev server<br/>(frontend, port 5173)"]
    V -->|"/api/* forwarded to BACKEND_URL"| B["uvicorn<br/>(backend, port 8000)"]
    B --> F[("backend/work, output, data")]
    B --> M["work/mail/*.html<br/>(console emails)"]
```

### 6.3 What happens when an approver clicks _Approve & build_

```mermaid
sequenceDiagram
    autonumber
    actor A as Approver
    participant UI as Frontend (React)
    participant API as Backend (FastAPI)
    participant R as render.py
    participant C as Chromium (subprocess)
    participant FS as Files
    participant MQ as Email outbox

    A->>UI: Approve & build
    UI->>API: POST /api/products/{id}/approve (record)
    API->>API: signed in? may approve this product? no open differences? not locked?
    par download copy
        API->>R: build_pdf (no page number)
        R->>C: print HTML → A4 PDF
        C-->>R: PDF (density reduced if it overflowed)
    and master copy
        API->>R: build_pdf (with "Page NN")
        R->>C: print HTML → A4 PDF
    end
    API->>FS: write PDF, HTML, Word into output/NAME/
    API->>FS: save approved record, mark completed (locked) + approval (who, when, requested by)
    API->>FS: clear the approval request (work/reviews.json)
    API->>MQ: queue "Approved" email (if someone sent it for approval)
    API->>FS: audit log: "Approved & built"
    API-->>UI: done
    UI-->>A: back to Awaiting approval (or the delivered page)
```

### 6.4 Technology

| Layer                 | Technology                          | Used for                                                          |
| --------------------- | ----------------------------------- | ----------------------------------------------------------------- |
| Frontend              | React 18, TypeScript, Vite          | The web UI                                                        |
| Sign-in (browser)     | MSAL.js (single-page app, redirect) | Microsoft sign-in, no client secret                               |
| Backend               | Python 3.10+, FastAPI, uvicorn      | The API                                                           |
| Page rendering        | Jinja2 HTML template                | The datasheet layout (preview, review and PDF)                    |
| PDF printing          | Playwright + headless Chromium      | Pixel-exact A4 PDFs                                               |
| Word                  | python-docx                         | Editable `.docx`                                                  |
| PDF reading / merging | PyMuPDF                             | Parsing the Master PDF, page images, merging the Master Catalogue |
| Cover / index pages   | ReportLab                           | Drawing the Master Catalogue cover and index                      |
| Email                 | MSAL for Python + Microsoft Graph   | Sending from a shared mailbox with a certificate                  |
| Audit log             | SQLite                              | Who did what, when                                                |
| Server                | Ubuntu 24.04, systemd, Nginx        | Running it permanently over HTTPS                                 |

---

## 7. Project structure

```
Invendis-CatalogueBuilder/
├─ backend/                      Python · FastAPI — the API and the datasheet engine
│  ├─ api/                       HTTP layer
│  │  ├─ main.py                 app setup, routers, CORS, health check, starts the email sender
│  │  ├─ auth.py                 Microsoft sign-in, allow-list, session cookie, roles on every request, Act as
│  │  ├─ roles.py                editor / approver (per category) / management (work/approvers.txt), admin
│  │  ├─ workflow.py             send for approval on / off (work/workflow.json)
│  │  ├─ audit.py                audit log (SQLite)
│  │  ├─ mailer.py               email outbox, background sender, console / graph / off, test redirect
│  │  ├─ notify.py               which email goes to whom, and the email templates
│  │  ├─ jobs.py                 background jobs (batch rebuild, Master build) with progress
│  │  ├─ state.py                shared state: products, records, statuses, locking
│  │  └─ routers/
│  │     ├─ products.py          editor record, autosave, submit (one or a group) / withdraw / request changes /
│  │     │                       approve, reopen, images, downloads, new products, variant datasheets
│  │     │                       (list / create / fill in / rebuild / remove)
│  │     ├─ approvals.py         the Awaiting approval tab, group requests (view, approve all, withdraw all)
│  │     ├─ mail.py              Settings → Email (status, test email)
│  │     ├─ approver_lists.py    Settings → Users and approvers (editors, approvers, management)
│  │     ├─ workflow.py          Settings → Approval workflow (on / off, the admin only)
│  │     ├─ records.py           live preview HTML, source-difference choices
│  │     ├─ library.py           icons, logos, compliance presets, categories, Master PDF page images
│  │     ├─ master.py            Master Catalogue settings, preview, build (approved only), download
│  │     ├─ admin.py             completed register, batch rebuild, shared footer, jobs, images
│  │     └─ audit_log.py         read and export the audit log
│  ├─ core/                      the datasheet engine (no web code)
│  │  ├─ sources.py              config, product JSONs, images, drafts/approved store, statuses
│  │  ├─ reviews.py              approval requests (work/reviews.json) and group requests (review_groups.json)
│  │  ├─ variants.py             variant datasheets: register, inheritance (merge / diff), pre-fill, fingerprint
│  │  ├─ completed.py            completed register (locked products, approvals, approved folders)
│  │  ├─ timeutil.py             timestamps with their time zone
│  │  ├─ merge.py                website JSON + Master PDF → one record, finds differences
│  │  ├─ master_pdf.py           indexes and parses the Master Catalogue PDF
│  │  ├─ render.py               record → HTML → PDF, auto-fit to one page
│  │  ├─ pdf_worker.py           Chromium printing in a subprocess
│  │  ├─ docx_export.py          the Word version
│  │  ├─ assemble.py             Master Catalogue: cover, index, merge
│  │  ├─ custom_products.py      products created in the app
│  │  └─ compliance.py, icons.py, footer.py, mc_state.py
│  ├─ scripts/make_graph_cert.py makes the email certificate (.pem stays, .cer goes to IT)
│  ├─ templates/catalogue.html.j2   the datasheet page design
│  ├─ assets/                    fonts, logos (assets/logos = logo library), email/invendis-logo.png
│  ├─ config.yaml                folders, company, brand colours, categories, defaults
│  ├─ data/                      SOURCES: json/ (website + custom/), images/, Master Catalogue.pdf
│  ├─ work/                      STATE: drafts/, approved/, completed.json, reviews.json, variants.json, allowed_users.txt, approvers.txt, audit_log.db …
│  ├─ output/                    RESULTS: one folder per product (variant datasheets in <NAME>/variants/<PART>/)
│  ├─ .env                       settings (copy of .env.example, not in git)
│  └─ requirements.txt
├─ frontend/                     React · TypeScript · Vite — the web UI
│  ├─ src/
│  │  ├─ App.tsx                 shell: top bar, tabs, role badge, Act as, sidebar, routing
│  │  ├─ ProductPage.tsx         editor, waiting-for-approval view, changes requested box, delivered view
│  │  ├─ ApprovalsPage.tsx       Awaiting approval tab, the review screen, the group review screen
│  │  ├─ editor/inherit.ts       variant markers: what a variant changes compared with its main product
│  │  ├─ editor/sections.tsx     the ten editor steps
│  │  ├─ NewProductWizard.tsx    new product wizard
│  │  ├─ MasterPage.tsx          Master Catalogue
│  │  ├─ SettingsPage.tsx        Settings (incl. the Email card)
│  │  ├─ AuditPage.tsx           Audit log
│  │  ├─ auth.tsx, api.ts        sign-in (keeps the #/… address through sign-in), API calls, IST times
│  │  └─ components/             preview (with zoom / full screen), table editor (row markers), icon picker, logo
│  │                             library, VariantsPanel (create variants), GroupSend (send several together)
│  ├─ public/                    logo, favicons
│  └─ .env                       BACKEND_URL (copy of .env.example)
├─ deploy/                       server deployment
│  ├─ deploy.cmd                 ← double-click on your PC to install / update the server
│  ├─ deploy-to-server.ps1       what deploy.cmd runs (refuses to run from a branch other than main)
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

## 8. Data: what is stored where

```mermaid
flowchart TB
    subgraph code["📦 Code: replaced on every deploy"]
        C1["backend/api, core, templates, scripts"]
        C2["frontend (rebuilt)"]
    end
    subgraph src["📥 Sources: updated from git when changed"]
        S1["data/json/ · data/images/<br/>data/Master Catalogue.pdf"]
        S2["assets/logos/"]
        S3["config.yaml (merged)"]
    end
    subgraph state["💾 State: never overwritten by a deploy"]
        W1["work/ drafts, approved records,<br/>completed register, approval requests,<br/>variant register, email outbox,<br/>Master settings, audit log"]
        W2["output/ built datasheets"]
        W3["master_catalogue.pdf"]
    end
    subgraph secret["🔐 Settings & secrets: never in git"]
        X1["/etc/catalogue-builder/<br/>catalogue.conf,<br/>graph-mail.pem"]
    end
```

| Folder / file                                      | Holds                                                                 | Changed by                           |
| -------------------------------------------------- | --------------------------------------------------------------------- | ------------------------------------ |
| `data/json/`                                       | Website product JSONs, plus `custom/` for products created in the app | git, and _New product_               |
| `data/images/`                                     | Product images                                                        | git, and uploads in the editor       |
| `data/Master Catalogue.pdf`                        | The existing Master Catalogue, used as a source                       | git                                  |
| `work/drafts/`, `work/approved/`                   | Each product's draft and approved record (JSON). A variant (`<main>~<part>.json`) stores only its differences, plus a fingerprint of what was approved | the editor, Approve & build          |
| `work/completed.json`                              | Completed products, locked or not, and **who approved, when, sent by** | approve / reopen / Settings          |
| `work/reviews.json`                                | Products **awaiting approval** or **changes requested** (with comments) | send / withdraw / request changes / approve |
| `work/review_groups.json`                          | **Group requests**: which datasheets were sent together, and each one's outcome | send together / approve / request changes / withdraw |
| `work/variants.json`                               | Which **variant datasheets** exist (main product, part number, the variant's row) | Variants panel |
| `work/allowed_users.txt`                           | The editors (not in git)                                              | Settings → Users and approvers       |
| `work/workflow.json`                               | Approval workflow on or off, who changed it and when (no file: on)    | Settings → Approval workflow (admin) |
| `work/approvers.txt`                               | Approvers per category + management (not in git)                      | Settings → Users and approvers       |
| `work/mail_outbox.json`, `work/mail/`              | Emails waiting / sent / failed; console-mode copies                   | the email sender                     |
| `work/page_mappings.json`                          | Which Master PDF pages belong to which product                        | Sources step                         |
| `work/mc_settings.json`, `work/mc_last_build.json` | Master Catalogue settings, and the last build                         | Master Catalogue page                |
| `work/use_case_library.json`                       | Reusable use-case texts                                               | the editor                           |
| `work/audit_log.db`                                | The audit log                                                         | every action                         |
| `output/<NAME>/`                                   | Built PDFs, Word and HTML files (approved versions); variant datasheets in `variants/<PART>/` | Approve & build                      |
| `assets/logos/`                                    | Logo library                                                          | git, and Settings                    |
| `config.yaml`                                      | Folders, company, footer/QR, brand, categories, defaults              | git, and _Shared footer_ in Settings |

> **The live server holds the real data** (since 2026-12-18). The copies of `work/`, `output/` and `data/` in this
> repository are for development only. Deploying never overwrites the server's `work/` or `output/`. Changes to
> `data/` and `assets/logos/` that are **made in git** are copied in, and `config.yaml` is merged. See
> [docs/DEPLOY_LINUX.md §5](docs/DEPLOY_LINUX.md#5-data-what-an-update-changes-and-what-it-keeps).
> Approval and group requests, the variant register, the email outbox and console emails are not in git
> (`.gitignore`).

---

## 9. Sign-in and access control

Only people with a Microsoft work account who are **on the editors list or the approvers file** can use the app.
Everyone else sees _Access denied_. No client secret is involved in sign-in.

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant B as Browser (frontend)
    participant MS as Microsoft Entra ID
    participant API as Backend

    U->>B: open the app (or an email link like #/review/rvxx)
    B->>B: remember the #/… address
    B->>API: GET /api/auth/config
    API-->>B: tenant ID, client ID
    B->>MS: sign in (MSAL redirect to the Microsoft page)
    MS-->>B: ID token
    B->>API: POST /api/auth/login (ID token)
    API->>API: verify signature, tenant, client ID, expiry
    API->>API: an editor, approver, management or admin?
    alt allowed
        API-->>B: session cookie cs_session (HttpOnly, 12 h) + role
        B->>B: go back to the remembered #/… address
        B-->>U: the app, on the right page
    else not allowed
        API-->>B: 403
        B-->>U: "Access denied"
    end
    Note over API: Every /api request checks the cookie, the lists<br/>and the role again: list changes apply at the next click
```

### 9.1 The Azure app registration (done once)

| Setting                 | Value                                                                                                     |
| ----------------------- | --------------------------------------------------------------------------------------------------------- |
| Name                    | `Invendis Catalogue Builder` (the name it was registered with; it can be renamed in Azure at any time)     |
| Supported account types | Accounts in this organizational directory only (single tenant)                                            |
| Platform                | **Single-page application (SPA)**                                                                         |
| Redirect URIs           | `http://localhost:5173/` (dev), `http://localhost:4173/` (preview), `https://172.16.1.159:8444/` (server) |
| Permissions             | _User.Read_ for sign-in; **Mail.Send (application)** for emails (see §4.5)                                |
| Certificates            | `graph-mail.cer` for sending email (see §4.5)                                                             |

The **Directory (tenant) ID** and **Application (client) ID** go into `backend/.env` (`AZURE_TENANT_ID`,
`AZURE_CLIENT_ID`). They are deliberately kept out of this public repository. If the app is ever opened at a new
address (for example a DNS name), add that address as a redirect URI too, ending in `/`.

### 9.2 The lists

| List                       | Your PC                     | Server                                       | Format                           |
| -------------------------- | --------------------------- | -------------------------------------------- | -------------------------------- |
| Editors                    | Settings → **Users and approvers** | the same                              | saved in `work/allowed_users.txt` |
| Approvers + management     | Settings → **Users and approvers** | the same                              | saved in `work/approvers.txt` ([§3.3](#33-users-approvers-and-the-admin)) |

Changes apply immediately, with no restart, and nothing has to be edited on the server.

Notes:

- On your PC, open the UI as **`http://localhost:5173`**, not `127.0.0.1`. The address must match a redirect URI
  exactly.
- A sign-in lasts 12 hours (`SESSION_HOURS`). **Sign out** is in the top-right corner.
- `AUTH_DISABLED=1` in `backend/.env` turns sign-in off for local work without Azure (you act as management).
  **Never on a server.**

---

## 10. Audit log

Every signed-in user can open **Audit log** in the top bar to see who did what, and when.

```
┌───────┬─────────────────────────┬──────────────┬─────────────────────┬──────────┬──────────────────────────────┐
│ SL.NO │ WHEN                    │ WHO          │ ACTION              │ PRODUCT  │ DETAILS                      │
├───────┼─────────────────────────┼──────────────┼─────────────────────┼──────────┼──────────────────────────────┤
│     1 │ 24-12-2026 19:25:03 IST │ Rahul Menon  │ [Approved & built]  │ RVXX     │ Built RVXX_Datasheet.pdf …   │
│     2 │ 24-12-2026 19:25:04 IST │ (email)      │ [Email sent]        │ RVXX     │ Approved: RVXX → priya@…     │
│     3 │ 24-12-2026 15:42:10 IST │ Priya Nair   │ [Sent for approval] │ RVXX     │ To rahul@…                   │
└───────┴─────────────────────────┴──────────────┴─────────────────────┴──────────┴──────────────────────────────┘
 Showing 1–25 of 412 · newest first · times in IST   Rows per page [25 ▾]   « ‹ 1 2 [3] 4 5 … 17 › »   Go to [  ]
```

| Recorded         | Examples                                                                                                                                                 |
| ---------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Sign-in          | sign-ins, refused sign-ins, sign-outs                                                                                                                    |
| Products         | created, edited (which sections), **sent for approval** (alone or in a group), **withdrawn**, **changes requested** (with the comments), **approved & built** (and who requested it), reopened, kept delivered version, edits discarded, re-imported, images uploaded, deleted, downloaded |
| Variants         | variant datasheet **created** / **removed**, **rebuilt (main product changed)**; all product actions above also apply to variants |
| Email            | **email sent**, **email failed** (with the reason), test email                                                                                           |
| Workspace        | batch rebuilds, shared footer changes (old → new values), logos added/deleted, datasheets marked completed, failed background jobs                       |
| Master Catalogue | settings saved, builds, downloads                                                                                                                        |

- **Columns:** Sl.No (1 = newest, continuing across pages), When (IST), Who, Action, Product (link, plus _only this
  product_ to filter), Details. Click a row for everything else (first/last time, item id, IP address, full detail).
- **Pagination:** first / previous / numbered pages / next / last, **rows per page** 25, 50 or 100 (remembered),
  and **Go to page**.
- **Filters:** search, person, action (single or group), product and dates. **Export to Excel (CSV)**.
- Autosave runs every few seconds, so one person's edits to one product within 30 minutes are merged into one
  "Edited" row (number of saves, first and last time, sections changed).
- Stored in `backend/work/audit_log.db` (SQLite, path set by `AUDIT_DB`), times in UTC. Entries can't be edited or
  deleted from the app.

---

## 11. Testing other people's roles on your PC (Act as)

Testing the workflow needs several people: an editor sends, an approver approves, the editor sees the result. On
your PC, an **Act as** drop-down in the top bar lets one person do all of it:

1. Add `DEV_ACT_AS=1` to `backend/.env` and restart the backend.
2. A dashed **Act as: myself** box appears left of your name, listing everyone in Settings → **Users and
   approvers**.
3. Pick someone: the page reloads and the app treats you as them (name, role, categories). The box turns amber.
   Actions are recorded in your **local** audit log under that person.
4. Pick **Act as: myself** (or sign out) to go back.

**It can never appear on the live server**, for three independent reasons: it needs `DEV_ACT_AS=1`; it is ignored
whenever `COOKIE_SECURE=1` (always set on the server); and the installer deletes any `DEV_ACT_AS` line from the
server's settings.

---

## 12. Running it on your PC

Needs **Python 3.10+**, **Node.js 18+** and Git, on Windows (PowerShell).

### 12.1 Setup (once)

```powershell
# backend
cd backend
py -3.10 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium                       # headless browser used to print the PDFs
copy .env.example .env                            # then fill in AZURE_TENANT_ID, AZURE_CLIENT_ID and ADMIN_EMAILS
copy allowed_users.example.txt work\allowed_users.txt  # then add your work email (later: Settings → Users and approvers)
cd ..

# frontend
cd frontend
npm install
copy .env.example .env                            # BACKEND_URL=http://127.0.0.1:8000
cd ..
```

Optional in `backend/.env` for testing: `DEV_ACT_AS=1` (§11). Emails default to `MAIL_MODE=console`.

### 12.2 Run (two terminals)

```mermaid
flowchart LR
    T1["Terminal 1<br/>cd backend<br/>.venv\Scripts\activate<br/>uvicorn api.main:app --port 8000"] --> OK1["http://localhost:8000/api/health<br/>→ {ok: true}"]
    T2["Terminal 2<br/>cd frontend<br/>npm run dev"] --> OK2["open http://localhost:5173"]
```

```powershell
# Terminal 1 (start it first)
cd backend
.venv\Scripts\activate
uvicorn api.main:app --port 8000
```

```powershell
# Terminal 2
cd frontend
npm run dev
```

Open **http://localhost:5173**. API documentation: http://localhost:8000/docs. Stop either one with **Ctrl+C**.
The backend prints `Email: MAIL_MODE=console` at start.

| You changed…                                   | To see it                                                                         |
| ---------------------------------------------- | --------------------------------------------------------------------------------- |
| Frontend code (`frontend/src`)                 | Nothing: the page reloads by itself                                               |
| Backend code (`backend/api`, `core`)           | Restart the backend (Ctrl+C, then run uvicorn again), or start it with `--reload` |
| The page template (`templates/`)               | Restart the backend, then rebuild the product                                     |
| `config.yaml` or `backend/.env`                | Restart the backend                                                               |
| The editors or approvers                       | Nothing: refresh the page                                                         |

### 12.3 Trying the workflow locally

1. Set `ADMIN_EMAILS` to your email and `DEV_ACT_AS=1`. In Settings → **Users and approvers**, tick **Editor** for
   a colleague, **Router** for someone else, and **Management** for yourself.
2. **Act as** the editor → open a Router product → **Send for approval** with a note.
3. **Act as** the Router approver → **Awaiting approval (1)** → **Review** → request changes or approve.
4. Open the emails in `backend/work/mail/` in your browser to see what each person would receive.

> On Windows, a PDF that's open in a viewer can't be replaced. If a build fails with _Permission denied_, close the
> PDF and build again.

---

## 13. The live server

|                  |                                                                                                       |
| ---------------- | ----------------------------------------------------------------------------------------------------- |
| **Website**      | **https://172.16.1.159:8444/** · `http://172.16.1.159:8082/` only redirects there                     |
| Server           | Ubuntu 24.04, SSH alias `portal-server` (shared with the Employee Portal)                             |
| Backend          | systemd service `catalogue-builder`, FastAPI on `127.0.0.1:8010`                                      |
| Web server       | Nginx: HTTPS with a self-signed certificate (each browser warns once: **Advanced → Continue**)        |
| Program and data | `/opt/catalogue-builder/app/backend`                                                                  |
| Settings         | `/etc/catalogue-builder/`: `catalogue.conf`, `graph-mail.pem`. Editors and approvers: in the app      |
| Backups          | `/var/backups/catalogue-builder`: nightly at 02:15 (14 kept), and before every update (5 kept)        |

### 13.1 Layout on the server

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
├─ catalogue.conf          address, ports, branch, Microsoft IDs, admin, session hours
├─ graph-mail.pem          email certificate, private              (after IT setup)
└─ tls/                    put a real certificate here (fullchain.pem, privkey.pem)

/etc/ssl/catalogue-builder/        the certificate Nginx uses (self-signed until one is put in tls/)
/usr/local/sbin/catalogue-deploy   install the latest (or a given) commit
/usr/local/sbin/catalogue-backup   back up now
/etc/cron.d/catalogue-builder      nightly backup at 02:15
```

### 13.2 Day-to-day tasks on the server

Connect with `ssh portal-server`, then:

| Task                          | Command                                                                                                                                                                                         |
| ----------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Editors, approvers, management | In the app: **Settings → Users and approvers** (admin and management). Applies at once                                                                                                                   |
| Is it running?                | `systemctl status catalogue-builder`                                                                                                                                                            |
| Backend log (incl. emails)    | `sudo journalctl -u catalogue-builder -n 100` (add `-f` to follow)                                                                                                                              |
| Restart the backend           | `sudo systemctl restart catalogue-builder`                                                                                                                                                      |
| Installed version             | `sudo catalogue-deploy --status`                                                                                                                                                                |
| Deployment history            | `sudo catalogue-deploy --history`                                                                                                                                                               |
| Install log                   | `sudo tail -n 100 /var/log/catalogue-builder-install.log`                                                                                                                                       |
| Back up now                   | `sudo catalogue-backup`                                                                                                                                                                         |
| Restore a backup              | `sudo systemctl stop catalogue-builder`, then `sudo tar -xzf /var/backups/catalogue-builder/<file>.tar.gz -C /opt/catalogue-builder/app/backend`, then `sudo systemctl start catalogue-builder` |

The full server guide is [docs/DEPLOY_LINUX.md](docs/DEPLOY_LINUX.md).

---

## 14. Deploying

### 14.1 How to deploy

The server installs what is on **GitHub** (branch `main`), not what is on your PC. `deploy.cmd` refuses to run from
any other branch (it says so and explains how to switch).

```mermaid
flowchart LR
    A["✏️ Change code<br/>on your PC"] --> B["▶️ Test locally<br/>localhost:5173"]
    B --> C["💾 git commit<br/>+ git push (main)"]
    C --> D["🖱️ Double-click<br/>deploy\deploy.cmd"]
    D --> E["🔑 Type your sudo<br/>password"]
    E --> F["✅ Live on<br/>172.16.1.159:8444"]
```

1. Commit and push `main`: `git add -A`, `git commit -m "what changed"`, `git push`.
2. Double-click **`deploy\deploy.cmd`** (or `powershell -ExecutionPolicy Bypass -File deploy\deploy-to-server.ps1`).
3. When `[sudo] password for …` appears, type your server password (nothing is shown while you type).
4. An update takes a minute or two and ends with a **Summary**.

Documentation-only changes, like this README, don't need a deploy.

### 14.2 What happens

```mermaid
sequenceDiagram
    autonumber
    actor Y as You (PC)
    participant PS as deploy-to-server.ps1
    participant GH as GitHub
    participant S as Server (catalogue-deploy)

    Y->>PS: double-click deploy.cmd
    PS->>PS: on main? everything committed and pushed? (else stop)
    PS->>S: ssh portal-server: is it installed?
    alt installed
        PS->>S: sudo catalogue-deploy
    else first time
        PS->>S: clone repo, sudo install.sh<br/>(Microsoft IDs from backend\.env,<br/>editors from work\allowed_users.txt)
    end
    S->>GH: fetch main
    S->>S: 1. back up the data
    S->>S: 2. replace the code (pip only if requirements changed)
    S->>S: 3. apply git changes to data/ and logos, merge config.yaml
    S->>S: 4. settings: COOKIE_SECURE=1, PUBLIC_URL, remove AUTH_DISABLED / DEV_ACT_AS
    S->>S: 5. build the website (npm ci only if the lock file changed)
    S->>S: 6. restart the backend, check /api/health, reload Nginx
    S-->>Y: Summary: website address + anything to fix
```

### 14.3 Options

| Option              | What it does                                                                                     |
| ------------------- | ------------------------------------------------------------------------------------------------ |
| _(none)_            | Install the latest commit on GitHub (or the first installation)                                  |
| `-Status`           | Show the installed version and the latest commit on GitHub                                       |
| `-History`          | List past deployments                                                                            |
| `-Version <commit>` | Install a specific commit, for example to go back to an earlier version. The data stays as it is |
| `-DryRun`           | Show what would run on the server, without running it                                            |
| `-Force`            | Deploy GitHub's version even though this PC has changes that aren't pushed                       |

### 14.4 After deploying a change to the cover, template or footer

Built files don't change by themselves:

- **Master Catalogue** (cover / index changes): open the Master Catalogue page and build again.
- **Product pages** (template / footer changes): Settings → **Batch rebuild**, or _rebuild completed products now_
  under the shared footer. Approvals are kept.

### 14.5 Installing on another server

1. Ask IT to open TCP ports **8082** and **8444**.
2. Add `https://<server>:8444/` as a redirect URI in Azure.
3. Run `deploy\deploy.cmd -Server <ssh alias>`. Add `-Site <dns name>` if it has a DNS name.

---

## 15. Configuration reference

### 15.1 `backend/.env` (or environment variables, which take precedence)

| Setting                              | Meaning                                                                    | Default                                       |
| ------------------------------------ | -------------------------------------------------------------------------- | --------------------------------------------- |
| `AZURE_TENANT_ID`, `AZURE_CLIENT_ID` | The Azure app registration's IDs                                           | _(required)_                                  |
| `ALLOWED_USERS_FILE`                 | The editors list (edited in Settings → Users and approvers)                | `work/allowed_users.txt`                      |
| `APPROVERS_FILE`                     | Approvers per category + management (edited in Settings → Users and approvers)        | `work/approvers.txt`                          |
| `ADMIN_EMAILS`                       | Admin(s), comma-separated: always sign in, edit the editors and approvers   | _(none)_; on the server from `catalogue.conf` |
| `SESSION_SECRET`                     | Signs the sign-in cookie                                                   | generated once into `backend/.session_secret` |
| `SESSION_HOURS`                      | How long a sign-in lasts                                                   | `12`                                          |
| `COOKIE_SECURE`                      | `1` when the site is HTTPS (set on the server; also disables Act as)       | off                                           |
| `COOKIE_SAMESITE`                    | `lax`, or `none` only if the frontend and backend are on different sites   | `lax`                                         |
| `CORS_ORIGINS`                       | Only if the frontend calls the backend on another URL                      | _(none)_                                      |
| `AUDIT_DB`                           | Where the audit log is stored                                              | `work/audit_log.db`                           |
| `AUTH_DISABLED`                      | `1` = no sign-in, **local only**                                           | off                                           |
| `DEV_ACT_AS`                         | `1` = the Act as switch, **local only** (§11)                              | off                                           |
| `MAIL_MODE`                          | `console`, `graph` or `off` (§4.4)                                         | `console`                                     |
| `MAIL_SENDER`                        | The shared mailbox that sends (graph)                                      | _(none)_                                      |
| `GRAPH_CERT_PATH`                    | PEM with the private key + certificate (graph)                             | _(none)_                                      |
| `GRAPH_CLIENT_ID`                    | App registration holding Mail.Send                                         | `AZURE_CLIENT_ID`                             |
| `PUBLIC_URL`                         | The site's address, for links in emails (the installer sets it)            | `http://localhost:5173`                       |
| `MAIL_REDIRECT_TO`                   | Testing: send every email only to this address, marked `[TEST]`            | _(none)_                                      |

### 15.2 `frontend/.env`

| Setting        | Meaning                                                                                        |
| -------------- | ---------------------------------------------------------------------------------------------- |
| `BACKEND_URL`  | Where the dev server forwards `/api` (default `http://127.0.0.1:8000`)                         |
| `VITE_API_URL` | Optional: the browser calls the backend directly at this URL instead (then set `CORS_ORIGINS`) |

### 15.3 `backend/config.yaml`

| Section                                              | Controls                                                                    |
| ---------------------------------------------------- | --------------------------------------------------------------------------- |
| `paths`                                              | Where the Master PDF, JSONs, images, output and work folders are            |
| `company`, `qr`                                      | The shared footer on every page (also editable in Settings → Shared footer) |
| `brand`                                              | Datasheet colours (primary blue, accent red)                                |
| `categories`, `default_tiles`                        | Category labels and which spec tiles each category shows                    |
| `default_compliance`, `compliance_presets`           | Compliance marks new products start with                                    |
| `hardware_default_hidden`, `software_default_hidden` | Table rows unticked by default                                              |
| `min_density`                                        | How far a page may be compressed to fit on one A4 page (default `0.86`)     |

### 15.4 Server: `/etc/catalogue-builder/catalogue.conf`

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

### 15.5 Branding

- **UI:** Invendis brand from the Employee Portal. Logo blue `#000099`, logo red `#FE0000` (accents only), Inter
  font. Colours are CSS tokens at the top of `frontend/src/styles.css` (status and role colours included).
- **Datasheets:** `brand` in `config.yaml` and the template `backend/templates/catalogue.html.j2`.
- **Master Catalogue cover:** the `COVER_*` colours at the top of `backend/core/assemble.py`.
- **Emails:** `backend/api/notify.py` (colours, layout) and `backend/assets/email/invendis-logo.png` (replace with a
  larger official logo for sharper images on high-resolution screens).

---

## 16. API reference

Every route is under `/api` and, apart from `/api/health` and `/api/auth/*`, requires a signed-in user.
Interactive documentation: `http://localhost:8000/docs` when running locally.

| Area                 | Main routes                                                                                                                                                                                                                                                                         |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Auth**             | `GET /auth/config` · `POST /auth/login` · `GET /auth/me` (incl. role, categories) · `POST /auth/logout` · `GET/POST /auth/act-as` (local only)                                                                                                                                      |
| **Products**         | `GET /products` · `GET /products/{id}` · `PUT /products/{id}/draft` (autosave) · `POST …/approve` · `POST …/reopen` · `POST …/keep-delivered` · `POST …/discard` · `POST …/reimport` · `GET …/download/{pdf\|docx}` · `POST /products` (new) · `DELETE /products/{id}`              |
| **Approval**         | `POST /products/{id}/submit` (send for approval) · `POST …/submit-group` (several of a family together) · `POST …/withdraw` · `POST …/request-changes` · `GET /approvals` (the Awaiting approval tab) · `GET /approvals/groups/{gid}` · `POST /approvals/groups/{gid}/approve` (approve all, background job) · `POST /approvals/groups/{gid}/withdraw` |
| **Variants**         | `GET /products/{id}/variants` (the variants table + which have datasheets) · `POST /products/{id}/variants` (create: `parts`, `all` or `custom`) · `POST /products/{vid}/prefill` (fill in from the variant's row) · `POST /products/{vid}/rebuild` · `POST /products/{id}/rebuild-variants` (background job) · `DELETE /products/{vid}`. A variant's id is `<main>~<part>`, e.g. `rtsxx~rts04-1` |
| **Images**           | `GET /products/{id}/images` · `POST …/image` · `POST …/ordering-image` · `GET …/delivered.png` · `GET /file` (images only)                                                                                                                                                          |
| **Records**          | `POST /records/preview` (live preview HTML) · `POST /records/apply-conflict` · `POST /records/normalize`                                                                                                                                                                            |
| **Library**          | `GET /meta` · `GET /icons/{name}` · `GET/POST /logos` · `DELETE /logos/{name}` · `GET /master/page/{n}.png` · `POST /compliance/preset-row` · `POST /compliance/defaults`                                                                                                           |
| **Master Catalogue** | `GET /master-catalogue` · `PUT …/settings` · `POST …/preview` · `POST …/build` · `GET …/download` · `GET …/scan` (approved datasheets + left-out folders)                                                                                                                            |
| **Admin**            | `GET /completed` · `POST /completed/scan` · `POST /completed/mark` · `POST /jobs/rebuild` · `GET /jobs/{id}` · `GET/PUT /footer/shared`                                                                                                                                             |
| **Email**            | `GET /mail/status` · `POST /mail/test` (management and the admin)                                                                                                                                                                                                                   |
| **Approval workflow** | `GET /settings/workflow` (everyone) · `PUT /settings/workflow` `{approval_required: true/false}` (the admin only) |
| **Users and approvers** | `GET /settings/approvers` · `PUT /settings/approvers` `{editors, management, categories: [{name, emails}]}` (admin and management only; without `editors` the editors are left as they are) |
| **Audit log**        | `GET /audit` (filters, `limit`, `offset`) · `GET /audit/export.csv`                                                                                                                                                                                                                 |
| **Health**           | `GET /health` → `{"ok": true}`                                                                                                                                                                                                                                                      |

---

## 17. Troubleshooting

| Symptom                                                  | Cause / fix                                                                                                                                                                                 |
| -------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Sign-in fails with a _redirect URI_ error                | The address in the browser must match an Azure redirect URI exactly, including `https://`, the port and the final `/`. Locally, use `localhost`, not `127.0.0.1`                            |
| _Access denied_ after signing in                         | Nothing is ticked for that email in Settings → Users and approvers (and it isn't in `ADMIN_EMAILS`)                                                                                                                           |
| _Can't start · Backend error: Internal Server Error_     | The frontend can't get an answer from the backend: start it, or read the traceback in the backend terminal                                                                                  |
| My badge says Editor, but I should approve               | You aren't in Settings → Users and approvers (or it's misspelt). Fix it and refresh                                                                                                                   |
| An editor sees no Approve & build                        | Expected: editors **send for approval**. Only approvers and management approve                                                                                                              |
| A product can't be edited                                | It is **Awaiting approval**. The sender or management can **Withdraw** it                                                                                                                   |
| The review screen says "only an approver for … can approve" | The product isn't in your categories. Management, or that category's approver, reviews it                                                                                                |
| No download buttons                                      | The product has never been approved. Files appear after **Approve & build**                                                                                                                 |
| A product is missing from the Master Catalogue           | It isn't approved, or its folder in `output/` doesn't belong to it (renamed product). The Master Catalogue page lists left-out folders                                                     |
| No emails arrive                                         | Settings → Email: check the mode (`console` only saves files), any red problem message, and the last failure. The audit log shows _Email failed_ with the reason                           |
| Emails only reach me, with `[TEST]`                      | `MAIL_REDIRECT_TO` is set. Remove it to go live                                                                                                                                             |
| An email link opens Products instead of the review       | Make sure the link has `#/review/…`; sign-in keeps it. Check `PUBLIC_URL` points to the site                                                                                               |
| _Approve & build_ says to resolve source differences     | Open step 1 **Sources** and choose a value for each difference                                                                                                                              |
| Build fails with _Permission denied_ (Windows)           | The PDF is open in a viewer. Close it and build again                                                                                                                                       |
| A code change doesn't show locally                       | Backend changes need a backend restart; frontend changes reload by themselves                                                                                                               |
| The website doesn't open from a PC                       | `Test-NetConnection 172.16.1.159 -Port 8444` must succeed. If not, IT needs to open the port                                                                                                |
| Browser certificate warning                              | Expected with the self-signed certificate: **Advanced → Continue**. A real certificate removes it ([DEPLOY_LINUX.md §6](docs/DEPLOY_LINUX.md#6-settings-etccatalogue-buildercatalogueconf)) |
| `deploy.cmd` says you're on another branch               | The server installs `main`. `git switch main` (commit or stash first), or `-Version <commit>` on purpose                                                                                   |
| `deploy.cmd` says changes aren't committed / pushed      | Commit and push first, or use `-Force` to deploy GitHub's version anyway                                                                                                                    |
| Deploy stops with _The backend does not answer_          | Its log is printed above the message. Fix and push, or go back with `deploy\deploy.cmd -Version <previous commit>`                                                                         |
| _Fatal error in launcher_ when starting the backend      | The project folder was moved after `.venv` was created. Delete `backend\.venv` and repeat the backend setup (§12.1)                                                                         |
| `git push` from a tool says _could not read Username_    | Push from your own terminal, where your GitHub login is saved                                                                                                                               |
| A variant's preview still shows an ordering table        | The backend is running older code: restart it. Variants never print ordering information                                                                                                    |
| A variant shows **needs update**                         | Its main product was approved again with changes it inherits. An approver clicks **Approve & rebuild** (on the variant) or **Approve & rebuild all** (on the main product)                  |
| "Send several … together" lists greyed-out datasheets    | Completed (locked) ones must be reopened first; ones already waiting can't be sent again                                                                                                   |
| The preview is hard to read                              | Use the zoom toolbar at the bottom right of the preview (− / + / full screen), or Ctrl + mouse wheel                                                                                        |

More server-side cases: [docs/DEPLOY_LINUX.md §7](docs/DEPLOY_LINUX.md#7-when-something-goes-wrong).

---

## 18. Glossary

| Term                              | Meaning                                                                                                        |
| --------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| **Datasheet**                     | The one-page A4 page for one product (PDF + Word)                                                              |
| **Master Catalogue**              | All approved datasheets merged into one PDF, with cover and index                                              |
| **Master Catalogue PDF (source)** | The existing Master Catalogue in `data/Master Catalogue.pdf`, read as a source of specs and ordering tables           |
| **Brief / detailed page**         | The two kinds of page in the source Master PDF: a summary page, and a full hardware/software grid              |
| **Website JSON**                  | One product's data from the website's product selector (`data/json/`)                                          |
| **Record**                        | The merged, editable JSON for one product: everything on its page                                              |
| **Draft**                         | Unapproved edits, autosaved                                                                                    |
| **Editor**                        | Marketing / sales person who edits datasheets and sends them for approval                                      |
| **Approver**                      | Hardware / support person who reviews submissions for their product categories                                 |
| **Management**                    | Can review everything; copied on every approval email                                                          |
| **Send for approval / submission** | An editor's request for review; the product is locked while it waits                                          |
| **Awaiting approval**             | Status while a submission waits for an approver                                                                |
| **Changes requested**             | Status after an approver sends it back with comments                                                           |
| **Withdraw**                      | Take a submission back before it is reviewed                                                                   |
| **Approved / completed**          | Built and delivered, with "Approved by … on … IST". Locked until reopened                                      |
| **Last approved version**         | The approved files that stay downloadable while a new version is being worked on                               |
| **Source difference (conflict)**  | A value that differs between the website JSON and the Master PDF. The editor picks one                         |
| **Density**                       | How compressed the page is. Lowered automatically, down to `min_density`, so that the content fits on one page |
| **Shared footer**                 | Company details and QR code printed on every page, from `config.yaml`                                          |
| **Outbox**                        | Emails waiting to be sent (`work/mail_outbox.json`)                                                            |
| **Variant / variant datasheet**   | One part number of a product family (e.g. RTS04-1 of RTSXX) and its own datasheet, built on the main product's |
| **Main product**                  | The family's product (e.g. RTSXX) whose datasheet lists all variants in its ordering table                     |
| **Override / inherited**          | What a variant changes, versus what it takes from the main product (and keeps taking when that changes)        |
| **Needs update**                  | An approved variant whose main product was approved again with changes the variant inherits                    |
| **Group request**                 | Several datasheets of one family sent for approval together: one email, one review screen, one summary         |
| **Act as**                        | Local-only switch to test the app as another person                                                            |
| **IST**                           | India Standard Time (UTC+05:30): how every time is shown                                                       |
| `catalogue-deploy`                | The server command that installs a commit from GitHub                                                          |
| `deploy.cmd`                      | The double-click file on your PC that runs a deploy over SSH                                                   |

---

## 19. Roadmap and pending work

```mermaid
flowchart LR
    S1["✅ 1 Roles"] --> S2["✅ 2 Send for approval"] --> S3["✅ 3 Review &<br/>request changes"] --> S4["✅ 4 Approved-only<br/>downloads"] --> S5["✅ 5 Approved by (IST)"] --> S6["✅ 6 Emails"]
    S6 --> V["✅ Variant datasheets<br/>V1–V7"]
    V --> S7["⏳ 7 Existing products<br/>→ awaiting approval"] --> S8["⏳ 8 Server setup<br/>& release"]
```

| Step                     | Status  | What                                                                                                                                                                 |
| ------------------------ | ------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1–6                      | Done    | Roles · send for approval · review & request changes · approved-only downloads · approved by (IST) · emails · audit log pagination                                   |
| Variant datasheets       | Done    | V1 variants in the app · V2 inheritance markers · V3 pre-fill · no ordering on variants · V4 individual approval · V5 group approval · V6 main product changed → needs update · V7 batch rebuild + docs. Also: preview zoom, full-width pages |
| 7. Existing products     | Pending | The 53 current products become _Awaiting approval_, with **one summary email per approver**. Decision pending: whether their current files stay downloadable until re-approved |
| 8. Server and release    | Pending | `ADMIN_EMAILS` in `catalogue.conf`, approvers in Settings → Users and approvers, mail settings on the server, IT's mailbox + Mail.Send + certificate, test with `MAIL_REDIRECT_TO`, deploy |

**Waiting on IT:** a shared mailbox, Graph **Mail.Send** (application) on the app registration, the certificate
upload, and an access policy limiting the app to that mailbox (§4.5). Optional: an internal DNS name (suggested
`productportal.invendis.com`) with a proper TLS certificate, which removes the browser warning (then add it as an
Azure redirect URI and update `SITE`).

**The bigger picture.** Datasheet Builder is intended to become the first module of a wider **product lifecycle
portal**: management shares a block diagram with the hardware team for a new product → hardware design →
design and development → manufacturing → datasheet prepared, sent for approval and approved, which closes the
product's lifecycle. The roles, approval and email machinery built here are designed to be reused for those stages.

```mermaid
flowchart LR
    BD["🏛️ Management<br/>block diagram"] --> HW["🔧 Hardware team"] --> DD["💻 Design &<br/>development"] --> MF["🏭 Manufacturing"] --> DS["📄 Datasheet<br/>(this app)"] --> AP["✅ Approved:<br/>lifecycle complete"]
```
