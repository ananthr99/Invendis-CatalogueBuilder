# Invendis Datasheet Builder

A web app for building Invendis's **product datasheets**. Each product gets a uniform one-page A4
datasheet as a PDF and an editable Word file. Changes go through a **two-stage review**: every reviewer the editor
picks (hardware, software, support…) checks their sections, then management gives the final approval; everyone is
kept informed by email, and only approved datasheets can be downloaded. A **Dashboard** lets anyone at Invendis find
and download every approved datasheet. All approved datasheets can be merged into one branded **Master Catalogue**
with a cover page and a clickable index.

|                      |                                                                                                   |
| -------------------- | ------------------------------------------------------------------------------------------------- |
| **Live app**         | **https://productportal.invendis.com:4000/** (anywhere, Microsoft sign-in) · in the office also https://172.16.1.159:8444/ · public IP https://182.76.82.101:4000/ |
| **Who uses it**      | **Editors** (marketing / sales), **Reviewers** (product owners), **Management**; the **Dashboard**: anyone with an @invendis.com account |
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

> **Release status.** The live server runs `main`. The two-stage review, the Dashboard and the History page are in
> `main` and go live with the next deploy (see [§19 Roadmap](#19-roadmap-and-pending-work)). This README describes
> the app **with** them.

---

## Contents

1. [The big picture](#1-the-big-picture)
2. [How a datasheet is made](#2-how-a-datasheet-is-made)
3. [Roles and the review workflow](#3-roles-and-the-review-workflow)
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
live preview and **sends it for review** to the reviewers they pick. **Every reviewer** checks the finished
datasheet and approves (ticking the sections they checked) or **requests changes**; once all have approved,
**management** gives the final approval and the app prints the PDF and Word files. Everyone involved is told by
**email**. Approved datasheets are listed on the **Dashboard** and merged into the Master Catalogue.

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
        S["📨 Send for review<br/>(pick reviewers)"]
        V{"🔍 All reviewers approve"}
        A["✅ Management:<br/>Approve & build"]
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
- **Two-stage review** ([§3](#3-roles-and-the-review-workflow)): the editor picks the reviewers (one datasheet, or
  several of a family **together**); **all** must approve, ticking the sections they checked, or request changes
  (collected until everyone has answered); then **any one member of management** gives the final approval.
  Reviewers and management can **edit during review**, one person at a time; an edit asks only the reviewers who
  checked that section to look again. When a datasheet comes back after changes, approvals that still hold are
  **kept**, and reviewers see **what changed next to what they asked for**. The sender or management can change
  the reviewers; management can **approve anyway** with a reason. The admin can turn sending for review **off**
  ([§3.16](#316-turning-send-for-review-off)).
- **Dashboard** ([§5.11](#511-dashboard)): the landing page, open to **everyone with an @invendis.com account**:
  every approved datasheet (variants nested), who created, reviewed and approved it, PDF / Word downloads, and the
  Master Catalogue.
- **History** per datasheet ([§5.12](#512-history-of-a-datasheet)): its whole story as a timeline of review rounds.
- **Email notifications** through Microsoft 365, from a shared mailbox, with links straight to the right page.
- **Downloads only after approval**: PDF and Word appear once a datasheet is approved, and are not available while
  it is in a review (review requested, waiting for approval, changes requested) or a new version is being edited.
- **Approve & build** prints a pixel-exact PDF with headless Chromium and writes an editable Word version; the
  datasheet then shows **"Approved by X on dd-mm-yyyy hh:mm:ss"** and is locked.
- **Master Catalogue**: design the cover and index, then merge every approved main product's datasheet into one PDF.
- **Custom catalogues** ([§2.4](#24-how-the-master-catalogue-and-custom-catalogues-are-assembled)): choose any
  approved datasheets (variants too), put them in order, set the cover text, name it and build. Every one built is
  kept with who made it and when, to download again, rebuild with the latest approved datasheets, or start a new one
  from. Catalogues number their pages by position; a product's own PDF has no page number.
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
    D --> E["Editor<br/>(12 steps, autosaved as a draft)"]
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
  reviewers' review screen and the final PDF all use the same template, so what you see is what you get.
- Chromium runs in a separate process (`core/pdf_worker.py`), so a slow print never blocks the web server.
- The PDF and Word files are produced **only by Approve & build**, which only approvers and management can use.

### 2.2 What _Approve & build_ writes

```
output/<NAME>/
├─ <NAME>_Datasheet.pdf          ← the download: no page number
├─ <NAME>_Datasheet.docx         ← editable Word version
├─ <NAME>_Datasheet.html         ← the HTML the PDF was printed from: catalogues print it again with "Page NN"
├─ <NAME>_Datasheet_Full.pdf     ← only with additional pages (§2.6): page 1 + the additional pages
├─ <NAME>_Datasheet_Full.docx    ←   … and its Word version
├─ <NAME>_Datasheet_Full.html    ←   … and the HTML it was printed from (catalogues with "all pages")
└─ variants/                      ← variant datasheets of this product (never in the Master Catalogue)
   └─ <PART>/<PART>_Datasheet.pdf + .docx + .html     e.g. variants/RTS04-1/RTS04-1_Datasheet.pdf
```

Files built before 26-12-2026 are named `<NAME>_Catalogue.*`. The app still finds them; when a product is rebuilt its
old-named files are replaced by `<NAME>_Datasheet.*` (Settings → **Batch rebuild** renames all at once).

It also records **who approved it, when, and who sent it for approval** in `work/completed.json`, which is what the
product page shows as "Approved by …".

**No page numbers on a product's own files.** Page numbers are given when a catalogue is built, by each datasheet's
place in it ([§2.4](#24-how-the-master-catalogue-and-custom-catalogues-are-assembled)). Before 29-12-2026 approval
also wrote `master/<NAME>_Datasheet_master.pdf`, a copy with the page number; it is no longer used and is removed
when the product is next built. Datasheets built by older versions of the app may still show "Page NN" in their own
PDF until they are rebuilt (Settings → **Batch rebuild**).

### 2.3 The life of a product

Every product is in one of six states, shown as a coloured pill on the product page and a dot in the sidebar:

```mermaid
stateDiagram-v2
    direction LR
    [*] --> NotStarted
    NotStarted --> Draft: first edit (autosaved)
    Draft --> Pending: editor sends for review
    Pending --> Draft: withdrawn
    Pending --> Changes: reviewers or management send it back
    Changes --> Pending: editor sends again
    Pending --> Completed: all reviewers, then management approve & build
    Draft --> Completed: management approves its own edits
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
| ● **Changes requested**  | red    | Sent back by the reviewers (all comments together) or management                            | The editor with a red box listing the comments, and **!** badges on the sections to fix |
| ● **Completed**          | green  | Approved and built. **Locked**: never rebuilt by accident         | "Approved by X on dd-mm-yyyy hh:mm:ss", download buttons, _Next to do_ |
| ● **Reopened**           | blue   | Unlocked for changes after approval                               | The editor, plus downloads of the **last approved version**               |

A product can also become _completed_ without being built in this app: _Settings → scan the output folder_ detects
PDFs already in `output/`, and products can be marked completed by hand. Variant datasheets have the same states,
plus a **needs update** tag when their main product changed after they were approved ([§2.5](#25-variant-datasheets)).

### 2.4 How the Master Catalogue and custom catalogues are assembled

```mermaid
flowchart LR
    REG["Completed register<br/>work/completed.json"] --> DS["Approved datasheets:<br/>PDF + the HTML it was printed from"]
    DS --> M["Master Catalogue:<br/>every main product, no variants,<br/>by category order, then Position"]
    DS --> C["Custom catalogue:<br/>the chosen datasheets<br/>(variants too) in the chosen order"]
    M --> P["Pages: 1 cover · 2… index ·<br/>then each datasheet in order"]
    C --> P
    P --> NB["Print each datasheet again<br/>with 'Page NN' (Chromium,<br/>a few browsers side by side)"]
    CS["Cover text<br/>(title, year, tagline, contact)"] --> CV["Cover page<br/>(ReportLab)"]
    P --> IX["Index pages, grouped by category,<br/>clickable 'p.NN' links"]
    CV --> MG["Merge<br/>(PyMuPDF)"]
    IX --> MG
    NB --> MG
    MG --> F["One PDF"]
```

- Only **approved** datasheets go in: products in the completed register whose PDF exists. While a newer version
  is being edited or reviewed, the **last approved version** is used (the custom catalogue list says so).
- **Page numbers** belong to the catalogue, not the datasheet: page 1 is the cover, then the index (it carries on
  to more pages when it doesn't fit on one, with "(continued)"), then the datasheets in order, each printed again
  from its approved HTML with "Page NN" in its header bar. The index's "p.NN" are the same numbers and link to the
  pages. A datasheet without that HTML (files made outside the app) goes in as it is, without a page number, and
  the build says so. Printing takes about 1 s per datasheet.
- **Datasheets with additional pages** ([§2.6](#26-additional-pages)) go in with their first page only, or with all
  their pages: the Master Catalogue has one setting for all its products (_Pages of each product_), a custom
  catalogue a choice per datasheet. With all pages, each of its pages gets its catalogue page number, and the pages
  after it and the index move on accordingly.
- **Master Catalogue** (_Catalogues → Master Catalogue_): every approved **main product**; variants are never
  included (the main product's ordering table lists them). Order: categories in the order set on the page, then
  each product's **Position** (Header step), then name. The PDF is saved beside the output folder; the last build
  is remembered in `work/mc_last_build.json`. Folders in `output/` that aren't an approved datasheet are listed as
  left out.
- **Custom catalogues** (_Catalogues → Custom catalogues_): for the people added in Settings. Tick approved
  datasheets (main products and variants, searchable, by category), arrange them (drag, or the arrows), set the
  cover's title, year, tagline, label and index heading (address and contact come from the Master Catalogue tab),
  name it and **Build catalogue**. The index groups them by category, in the order the categories first appear.
- **Saved catalogues**: every custom catalogue built is kept (`work/custom_catalogues.json`, PDFs in
  `output/_catalogues/<name>.pdf`, named as the user named the catalogue; a second one with the same name is
  `<name> (2).pdf`; ones saved earlier as `<id>.pdf` are renamed when the list is next opened) and listed for everyone added in Settings with its name, who created it and when, and its
  size. **PDF** downloads it as `<name>.pdf`; **Start from this** fills the builder with its datasheets, order and
  cover (as a new catalogue); **Rebuild** builds it again with the latest approved versions, keeping its name, cover
  and order (a note shows when datasheets were approved again since, or aren't approved any more). The creator or
  an admin can delete one. Builds, rebuilds, downloads and deletions are in the audit log.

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
reviewers the editor picks, individually or **in a group** ([§3.15](#315-sending-several-datasheets-together-group-review)).
Variants are never in the Master Catalogue.

**When the main product changes**

```mermaid
sequenceDiagram
    autonumber
    actor Ap as Management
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
approved (approval kept). Variants that need updating are skipped and named: management rebuilds those.

### 2.6 Additional pages

Page 1 is the one-page datasheet, as always. A datasheet can have **additional pages** after it, for what customers
ask for beyond page 1: technical drawings (top, front, side, back views), 3D renders, more specification tables.
They are made in the editor's last step, **Additional pages**, as **sections** in the order they should appear:

| Section | What it holds |
| --- | --- |
| **Pictures** | A heading (e.g. "Spatial Measurement") and pictures (PNG, JPG), each with a caption ("Top View"), **full width** or **half width**, and optionally its **width** and **height** (e.g. "123.2 mm"), drawn as dimension lines with arrows under it and on its right |
| **Table** | A heading (e.g. "Interfaces") and Specification / Value rows, edited like Hardware (rows on/off, ↑ ↓, line breaks kept) |

**Nobody arranges pages by hand.** The app lays the sections out on A4 pages by itself (`backend/core/extra_pages.py`),
in order, a new page when one is full:

- Every page has page 1's **header bar and footer**, and "Page n of N" in the header bar.
- A picture is never cut across two pages: one that nearly fits is made a little smaller, otherwise it goes on the
  next page. A heading is never left alone at the bottom of a page; a section that goes on to a new page repeats its
  heading as "… (continued)".
- Two half-width pictures sit side by side; a section with a **single half-width picture** sits beside the next such
  section, each with its heading (e.g. Top View | Front View).
- **Tables have exactly the size of page 1's tables** (one column wide, the first column a third of it, the same font).
  Table sections that follow one another fill **two columns**, each going into the shorter one; a long table goes on
  in the next column or on the next page, never cutting a row. Row heights are worked out from the text with the
  page's own font (a row is never cut off; the preview warns if anything ever doesn't fit).
- The pages are worked out before printing, so the preview, the PDF and the Word file have the same pages, and the
  page count is known for catalogues.

**Two versions.** A datasheet with additional pages has its one-page version (exactly as before) and an all-pages
version, both built at approval (`<NAME>_Datasheet_Full.pdf / .docx`; page 1 is the same in both, without a page
number in the one-page version). The preview switches between **1 page** and **All pages (N)**; the PDF and Word
buttons on the product page and the Dashboard offer **1 page** or **All N pages**. A datasheet without additional pages
is unchanged in every way.

**Reviews.** _Additional pages_ is a review section of its own (offered only when the datasheet has some): reviewers
tick it and comment on it, and a change to it asks only the reviewers who checked it to look again. Changes are
described in words in What changed, the review emails, History and the audit log, e.g. "Top View · Topview · picture
replaced: a.png -> b.png", "Interfaces · LAN: 4 x 10/100 -> 4 x 10/100/1000". **Variants** use their main product's
additional pages unless they change them (then they have their own). Pictures uploaded here are saved as
`data/images/uploads/<id>_page-<time>.<ext>` and aren't offered as product photos.

---

## 3. Roles and the review workflow

A datasheet goes through **two stages**: every reviewer the editor picks must approve it, then **any one member of
management** gives the final approval, which builds the PDF and Word files.

### 3.1 The roles

```mermaid
flowchart LR
    subgraph ED["✏️ Editor<br/>marketing / sales"]
        E1["Edits datasheets,<br/>creates new products"]
        E2["Sends for review,<br/>picking the reviewers"]
    end
    subgraph RV["🔍 Reviewers<br/>hardware, software, support…"]
        R1["Each checks their sections,<br/>approves or asks for changes"]
        R2["May edit it during review"]
    end
    subgraph MG["🏛️ Management"]
        M1["Final approval<br/>(any one of them)"]
        M2["Copied on every<br/>review email"]
    end
    E2 -->|"all must approve"| R1
    R1 -->|"then"| M1
    E2 -.->|"Cc"| M2
```

| Role           | Who                                                                      | Set in                                                     | Badge (top bar) |
| -------------- | ------------------------------------------------------------------------ | ---------------------------------------------------------- | --------------- |
| **Editor**     | Marketing / sales: prepare and update datasheets                         | Settings → **Users and approvers**, **Editor** ticked       | teal            |
| **Reviewer**   | Product owners (hardware layout, software specifications, support…): each checks their part | Settings → **Users and approvers**, **Reviewer** ticked | purple |
| **Management** | Final approval; supervises the whole flow                                | Settings → **Users and approvers**, **Management** ticked  | navy            |
| **Viewer**     | Anyone else with an **@invendis.com** account                            | nothing to set (the `VIEWER_DOMAINS` server setting)       | grey            |

- A **reviewer** can also create and edit datasheets; their own datasheets go through review like an editor's.
  An editor is normally not a reviewer (Settings still allows both).
- **Only management builds directly** (Approve & build on their own edits, without a review).
- A **viewer** sees only the **Dashboard**: approved datasheets and the Master Catalogue, to view and download
  ([§5.11](#511-dashboard)). Every other page and API route is for the people added in Settings, and the server
  enforces it.
- **Admin** is not a review role: it's whoever is in the `ADMIN_EMAILS` server setting. The admin can always sign in
  and change **Settings → Users and approvers**, whatever the lists say, so nobody can lock everyone out; the admin
  alone sees **Settings → Approval workflow** and **Settings → Email**. An admin who is otherwise an editor has a dark
  **Admin** badge.

### 3.2 Who can do what

| Action                                                    | Editor | Reviewer                         | Management                 | Viewer |
| --------------------------------------------------------- | :----: | :------------------------------: | :------------------------: | :----: |
| Dashboard: view and download approved datasheets, Master  | ✅     | ✅                               | ✅                         | ✅     |
| Edit, reopen, create products                             | ✅     | ✅                               | ✅                         | ❌     |
| **Send for review** (picking reviewers)                   | ✅     | ✅ (not to themselves)           | (builds directly)          | ❌     |
| **Approve as a reviewer** / request changes               | ❌     | ✅ when picked                   | request changes any time   | ❌     |
| **Edit a datasheet while it is being reviewed**           | ❌     | ✅ when picked                   | ✅                         | ❌     |
| **Final approval** (Approve & build) once all approved    | ❌     | ❌                               | ✅ any one                 | ❌     |
| **Approve anyway** (before every reviewer has, with a reason) | ❌ | ❌                               | ✅                         | ❌     |
| **Change the reviewers** of a waiting datasheet           | ✅ own | ✅ own                           | ✅                         | ❌     |
| **Withdraw** a submission                                 | ✅ own | ✅ own                           | ✅                         | ❌     |
| Build / download the Master Catalogue                     | ✅     | ✅                               | ✅                         | download |
| Build / download / rebuild **custom catalogues**          | ✅     | ✅                               | ✅                         | ❌     |
| Delete a custom catalogue                                 | ✅ own | ✅ own                           | ✅ own (the admin: any)    | ❌     |
| Settings → **Users and approvers**                        | ❌     | ❌                               | ✅ (and the admin)         | ❌     |
| Settings → **Approval workflow**, **Email**               | ❌     | ❌                               | ❌ (the admin only)        | ❌     |

With the approval workflow turned **off**, everyone except management **builds** their own datasheets, and nothing
is sent for review ([§3.16](#316-turning-send-for-review-off)). The server enforces every rule: a button that isn't
shown can't be called directly either.

### 3.3 Users, reviewers and the admin

**Settings → Users and approvers** (admin and management only) is a table with one row per person (email):

| Column     | A tick means                                                                    | Saved in                 |
| ---------- | ------------------------------------------------------------------------------- | ------------------------ |
| Admin      | the admin. **Read-only**: set on the server by `ADMIN_EMAILS`                    | `catalogue.conf`         |
| Editor     | may sign in, edit datasheets and send them for review                           | `work/allowed_users.txt` |
| Reviewer   | can be picked by an editor to review a datasheet (and may edit datasheets)      | `work/approvers.txt`     |
| Management | gives the final approval (any one of them); copied on review emails (switchable) | `work/approvers.txt`     |

To add someone, type their email in **Add a person**, tick what they do, then **Save**. A person with no tick can't
use anything but the Dashboard (if their email is on `VIEWER_DOMAINS`). It applies at once (people see their new role
when they refresh), and every change is in the audit log as _Changed the users and approvers_. Two safeguards: a
management member can't remove **themselves** from Management, and the admin always has access.

| Setting   | Your PC                                                                         | Server                                                       |
| --------- | ------------------------------------------------------------------------------- | ------------------------------------------------------------ |
| Admin     | `ADMIN_EMAILS=` in `backend/.env`                                               | `ADMIN_EMAILS=` in `/etc/catalogue-builder/catalogue.conf`, then `sudo catalogue-deploy` |
| The lists | `backend/work/allowed_users.txt` and `backend/work/approvers.txt` (not in git)  | the same files in `/opt/catalogue-builder/app/backend/work/` (never replaced by a deploy; in the nightly backup) |

They stay out of git because the repository is public. The editors file is one email per line; the approvers file
is two lines:

```text
Reviewers:  first.reviewer@example.com, second.reviewer@example.com
Management: first.manager@example.com, second.manager@example.com
```

An older file with one line per product category (`Router: a@…, b@…`, from before the two-stage review) still
works: everyone on those lines is a reviewer, and the next **Save** writes the two-line form. Nobody has to re-enter
the lists.

### 3.4 The whole flow, end to end

```mermaid
sequenceDiagram
    autonumber
    actor Ed as ✏️ Editor
    participant App as Datasheet Builder
    actor R1 as 🔍 Reviewer 1
    actor R2 as 🔍 Reviewer 2
    actor Mg as 🏛️ Management

    Ed->>App: Send for review, picking Reviewer 1 and 2 (+ note)
    App-->>R1: ✉️ "Review needed"
    App-->>R2: ✉️ "Review needed" (management and the editor in Cc)
    R1->>App: Approve, ticking the sections checked (Header, Hardware)
    R2->>App: Request changes (Software: "OS name is wrong")
    App->>App: everyone has answered, someone asked for changes
    App-->>Ed: ✉️ "Changes requested" with ALL the comments
    Ed->>App: fix Software, Send for review again
    App->>App: Reviewer 1's sections unchanged: approval kept
    App-->>R2: ✉️ "Review needed" + what changed next to what was asked
    R2->>App: Approve (Software)
    App->>App: every reviewer approved: stage 2
    App-->>Mg: ✉️ "Final approval needed" (who checked what)
    Mg->>App: Approve & build
    App->>App: build PDF + Word, lock, "Approved by" (IST)
    App-->>Ed: ✉️ "Approved" (reviewers and management in Cc)
    Note over App: Every step is in the audit log and on the datasheet's History page
```

The rules behind it:

- **All picked reviewers must approve**; then it moves to management **automatically**, and **any one** management
  member gives the final approval.
- A reviewer who **requests changes** doesn't stop the others: their comments wait until every reviewer has
  answered, then the editor gets **all the comments in one email**. Management can send it back at any stage, at
  once.
- **Nobody reviews their own datasheet** (the sender can't be picked).

### 3.5 Sending for review

The editor's right-hand panel has one button, **Send for review…** (and, for a family, _Send several … together…_).
It opens a dialog:

- **Reviewers**: type part of a name or email; matching reviewers (people ticked **Reviewer** in Settings) are
  listed; pick one or more. Picked reviewers show as pills below the box, each with **×** to remove. At least one
  is needed; the sender is never offered.
- A **note** for the reviewers, then **Send for review**. Management is copied on the emails (unless the admin turned
  that off in Settings → Approval workflow).
- Sent back before? The same reviewers are pre-filled, each pill saying what will happen
  ([§3.9](#39-sending-again-approvals-that-still-hold)).

Once sent, the datasheet shows **Awaiting approval ⏳** with the review progress (§3.7). The sender can't edit it
any more (they withdraw it to do so); its reviewers and management can ([§3.10](#310-editing-during-review-one-person-at-a-time)).
If an earlier version was approved, its PDF/Word stay downloadable meanwhile.

### 3.6 The Awaiting approval tab

```
┌──────────────────────────────────────────────────────────────────────────┐
│ Awaiting approval                                                        │
│ ┌ Waiting for you (2) ─────────────────────────────────────────────────┐ │
│ │  RVXX  [Awaiting approval ⏳]                              [Review]  │ │
│ │  Router · sent by Priya Nair · 24-12-2026 15:42:10     · History     │ │
│ │  With the reviewers: 1 of 2 approved                                 │ │
│ └──────────────────────────────────────────────────────────────────────┘ │
│ ┌ With the reviewers (3)      (management only) ───────────────────────┐ │
│ └──────────────────────────────────────────────────────────────────────┘ │
│ ┌ Sent by you (1) ─────────────────────────────────────────────────────┐ │
│ │  IAXX-X [Changes requested]                     [Make the changes]   │ │
│ └──────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────┘
```

- **Waiting for you**: for a reviewer, what was sent to them and they haven't answered; for management, what every
  reviewer has approved (ready for the final approval).
- **With the reviewers** (management only): still being reviewed, so management can see what's coming or send one
  back early.
- **Sent by you**: what you sent, still waiting or sent back. Each row says where it stands
  (_With the reviewers: 1 of 2 approved_ / _waiting for management_) and links to its **History**.
- The tab shows a red **count of what needs your action**.

### 3.7 The review screen

**Review** (from the tab, the product page, or an email link `#/review/<product>`) opens one datasheet with the
finished page large on the right. On the left:

- **Sent for review**: who sent it, when, the note, and the **progress**: a _1 · Reviewers → 2 · Management_ strip
  and one line per reviewer (approved, with the sections they checked and their comment; asked for changes; or
  hasn't answered yet), plus _Edited during review: Raj Kumar: Hardware_.
- **Edit this datasheet** (its reviewers and management) and **Change reviewers** (the sender and management).
- **What changed since it was sent back**, when it comes back after changes ([§3.9](#39-sending-again-approvals-that-still-hold)).
- **Approve as a reviewer** (a picked reviewer who hasn't answered): tick the **sections you checked** (at least
  one; _All sections_ ticks them all), add an optional comment, **Approve**. This builds nothing. The last
  reviewer's approval moves it to management.
- **Final approval** (management, once every reviewer approved): tick _I have checked this datasheet_, then
  **Approve & build**: builds the PDF and Word files and locks it.
- **Approve anyway** (management, while reviewers haven't all approved; [§3.11](#311-changing-the-reviewers-and-approve-anyway)).
- **Request changes**: a general comment and/or one per section. A reviewer's comments wait for the other
  reviewers; management's go back to the editor at once.

If there's nothing for you to do (you already approved, it moved on, it was withdrawn), the screen says where it
stands and offers to open the product.

### 3.8 Changes requested (what the editor sees)

The product turns **red (Changes requested)** and counts under **Changes requested**. Above the editor, every comment, per
section (each starting with the reviewer's name when several reviewers commented); clicking a section opens that
step. Editing works again, and the button reads **Send for review again…**.

### 3.9 Sending again: approvals that still hold

When a datasheet is sent again after changes, reviewers don't have to re-check what nobody touched:

| Reviewer last time                                     | This time                                                         |
| ------------------------------------------------------ | ----------------------------------------------------------------- |
| Approved, and **none of the sections they checked changed** | **Approval kept**: not asked again, not emailed                |
| Approved, but **a section they checked changed**       | Asked again; the email and the screen say which section changed   |
| Asked for changes                                      | Asked again, to check the fix                                     |

- The app keeps a fingerprint of each section of what each reviewer approved, and compares it with what is sent.
- In the dialog, each pill says what will happen (_approval kept: nothing they checked changed_ / _checks your
  changes_ / _reviews again: Hardware changed_). **Ask everyone to review again** (unticked by default) asks them
  all.
- If **everyone's** approval still holds (e.g. management sent it back for something no reviewer checked), it goes
  **straight to management**.

**What changed since it was sent back.** Whenever a datasheet goes back to the editor, the app saves a copy of it
as it was then (`work/review_versions/`). When it comes back, the review screen shows, **per section**, what was
asked next to exactly what changed, before → after:

```
┌ What changed since it was sent back ──────────────────────────────────────┐
│ ⚠ Asked, but nothing changed in: Hardware                                  │
│ Software   [asked and changed]                                             │
│   Asked: OS name should say OpenWRT 23                                     │
│   Software table · Operating System   ~~OpenWRT-based Linux OS~~ → OpenWRT 23 │
│ Hardware   [asked, not changed]   Asked: RAM is 2 GB                       │
│ Tiles      [also changed (not asked)]   tile 1 · value  ~~Single~~ → Dual   │
└────────────────────────────────────────────────────────────────────────────┘
```

Table rows changed, added, removed, shown or hidden; texts reworded; tiles, highlights, use cases, compliance marks,
ordering rows; a replaced image. The review email carries the same summary per section.

### 3.10 Editing during review, one person at a time

- A datasheet being reviewed can be edited by **its picked reviewers and management** (once it is with management:
  management only). **Edit this datasheet** opens the normal editor; the right-hand panel then offers **Done
  editing** / **Done: back to the review**.
- Each person's edited sections are recorded (_Edited during review_ on the review screen and in History).
- If someone changes a section another reviewer had **already approved**, that reviewer goes back to _hasn't
  answered_ ("Changed since they checked it (by Raj Kumar): Header") and gets a **Check again** email. Your own
  edits never reset your own approval; edits to sections nobody checked reset nothing. A change at the management
  stage to a section a reviewer checked sends it back to that reviewer first.
- **One person edits at a time, on every datasheet**: whoever saves a change first holds it; anyone else who opens
  it sees **"Being edited by X, since …"** and the latest saved version, read-only, and can edit again when X is done
  (the page checks every 20 seconds). The hold ends when X leaves the page, or 2 minutes after their page stops
  checking in. Management and the admin can **Take over editing** (logged).

### 3.11 Changing the reviewers, and Approve anyway

**Change reviewers** (the sender, or management) opens the same picker with the current reviewers and their status.
Someone added is emailed _Review needed_ (and if it was already with management, it goes back to the reviewers);
someone taken off is told _No longer needs your review_. At least one reviewer stays. If everyone left has approved,
it moves to management at once.

**Approve anyway** (management, while not every reviewer has approved) needs a **reason**. It builds the PDF and Word
files like Approve & build; the audit log and the _Approved_ email name who hadn't approved yet and why.

### 3.12 Withdrawing

While it waits, the person who sent it, or management, can **Withdraw** it. It becomes an editable draft again, and
the reviewers get a _No longer needs approval_ email.

### 3.13 Downloads only after approval

```mermaid
flowchart LR
    D["Draft / Awaiting approval /<br/>Changes requested<br/>(never approved)"] -->|"no PDF/Word yet"| N["🔒 'Downloads become available<br/>once it's approved'"]
    C["Completed"] --> Y["⬇️ Download PDF · Download Word<br/>(also on the Dashboard)"]
    R["Reopened / waiting again<br/>(approved before)"] --> L["⬇️ Last approved version<br/>(until the new one is approved)"]
```

- Files exist only after the final approval, so there is nothing to download before.
- Reopening never deletes the approved files; they are replaced only when the new version is approved.
- Datasheet files can't be fetched any other way: the general file route (`/api/file`) serves images only.
- Limit: the on-screen preview can't be protected against screenshots.

### 3.14 "Approved by" and times

A completed product shows **Approved by Rahul Menon on 24-12-2026 19:25:03** and who sent it.

- **Every time in the app is dd-mm-yyyy hh:mm:ss** (24-hour, India time; "IST" is not written), whatever time
  zone the viewer's PC or the server uses. Dates always come with their time (24-hour): the Dashboard, catalogues, History,
  the audit log and its Excel export, and emails.
- New times are stored with their time zone (for example `2026-12-24T19:25:03+05:30`); older times without one were
  made in India and are read as India time. (The audit log stores UTC; it is shown in India time.)
- A rebuild after a shared-settings change (footer, template) keeps the original approval.

### 3.15 Sending several datasheets together (group review)

An editor can send several datasheets of **one family** (the main product and/or its variants) in **one request**,
with the same reviewers for all.

- **Sending:** _Send several … together…_: tick the datasheets, pick the reviewers, a note. If any one can't be sent,
  none is.
- **Reviewing:** one email; the group review screen has a tab per datasheet. A reviewer approves each one (ticking
  sections) or uses **Approve all N as a reviewer** with the sections ticked; requests changes per datasheet.
- **Final approval:** management gets **one** _Final approval needed_ email once every datasheet of the group is
  approved by its reviewers, then **Approve & build all remaining** (a background job with progress) or one by one.
- **Emails:** one _Review needed_ for the group and one summary to the editor when every datasheet is decided.
- Changing reviewers and Approve anyway work per datasheet (from its own page or review screen).

### 3.16 Turning send for review off

**Settings → Approval workflow** (the admin only) has one button: **Turn off** / **Turn on**, with a confirmation,
applied at once, logged as _Turned send for approval on/off_.

| Workflow         | Editors and reviewers                                                                   | Management                 |
| ---------------- | --------------------------------------------------------------------------------------- | -------------------------- |
| **On** (default) | **Send for review**; PDF and Word only after the final approval                         | Approve & build, as above  |
| **Off**          | **Build PDF & Word** (tick _I have checked this datasheet_), then download at once      | Approve & build            |

While it is off, sending for review is hidden and refused by the server; datasheets **already waiting** stay with
their reviewers; no review emails. Saved in `work/workflow.json` (not in git); without that file it is **on**.

### 3.17 Reviewing every existing datasheet

**Settings → Approval workflow → Require a review for every datasheet** (the admin only, with a confirmation,
logged as _Every datasheet needs a review_) marks every delivered datasheet, main products and variants, as
**Needs review** and opens it for editing:

- Editors check each one and **send it for review**; it becomes _Approved_ again only through the review (its
  **Keep delivered version** button is gone, and the server refuses it). Management can still build directly.
- **Nothing is deleted:** the current PDF and Word stay downloadable (product page and Dashboard, marked _not yet
  reviewed_) until it is sent for review; while it is in the review they can't be downloaded. They stay in the
  Master Catalogue until the new version is approved. No emails are sent.
- The Dashboard shows a **Needs review** pill, then the review's steps once it is sent.
- **Take it off** puts the ones not yet sent for review back to approved and locked; those already in a review stay.
- A batch rebuild doesn't clear the mark; only an approval does.

### 3.18 Requests sent before the two-stage review

Datasheets that were already waiting when the two-stage review was installed keep the **old rule**: any one of the
approvers they were sent to (their category's approvers), or management, approves or sends them back. Everything
sent afterwards follows the two stages above.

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
| An editor **sends for review**        | ACTION NEEDED (orange)    | The picked reviewers (minus approvals kept), with what changed since it was sent back | Management* + the editor(s) | **That product's review screen** |
| **Every reviewer approved**           | FINAL APPROVAL NEEDED (orange) | Management                                  | The reviewers + the editor(s)      | The review screen                 |
| Management gives the **final approval** | APPROVED (green)        | The editor who sent it (incl. _Approve anyway_ and its reason) | Management + reviewers + other editor(s) | The product, to download |
| **Changes requested** (all reviewers answered, or management) | CHANGES REQUESTED (red) | The editor who sent it, with every comment | Management* + reviewers + other editor(s) | The product, with the comments |
| Someone **edited a section a reviewer had approved** | CHECK AGAIN (orange) | That reviewer                          | Management* + the sender           | The review screen                 |
| A reviewer is **added** / **taken off** | ACTION NEEDED / NO LONGER NEEDED | Them                                  | Management* + the sender (added)   | The review screen / Awaiting approval |
| A submission is **withdrawn**         | WITHDRAWN (grey)          | Its reviewers                                    | Management* + the editor(s)        | Awaiting approval                 |

- **Management\*** = only while **Settings → Approval workflow → Copy management on review emails** is on (the
  default; the admin turns it off to send management fewer emails). Off, management still gets every approval email
  (_Final approval needed_, _Approved_, the group summary), and _Changes requested_ / _Withdrawn_ for a datasheet that
  was already waiting for their final approval.
- **Admin copy:** with **Settings → Approval workflow → Copy the admin on all workflow emails** on (off by default),
  the admins (`ADMIN_EMAILS`) are in Cc of every email in this table.
- **"The editor(s)"** = whoever sent it, plus anyone else who edited that version since it was last approved
  (from the audit log).
- Duplicates are removed, and nobody is emailed about their own action (except the editor's own copy).
- **No email** when management builds its **own** edits directly: nobody is waiting, and the audit log records
  it. A reviewer's approval on its own sends no email (only the last one, which moves it to management).
- A group sent together gets **one** _Review needed_, **one** _Final approval needed_ and **one** summary.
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
the reviewers' comments in a red "What to change" panel, a rounded button (also in Outlook desktop), inbox preview
text, and a footer saying why the reader received it. Every email also has a plain-text version.

### 4.4 Modes and settings

| `MAIL_MODE`             | Use                    | What happens                                                                         |
| ----------------------- | ---------------------- | ------------------------------------------------------------------------------------ |
| `console` _(default)_   | Your PC, testing       | Nothing is sent. Each email is saved as `backend/work/mail/*.html` with To/Cc shown at the top |
| `graph`                 | Server, after IT setup | Sent through Microsoft 365 from the shared mailbox (`MAIL_SENDER`)                    |
| `off`                   | If ever needed         | No emails                                                                            |

**Testing safely on the server:** set `MAIL_REDIRECT_TO=<your email>`. Every email then goes **only** to you,
subject `[TEST] …`, with a yellow banner showing who it would have gone to. Remove it to go live.

**Settings → Email** (the admin only) shows the mode, sender, where links point, the last sent / failed email, and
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
    L["Sign in with Microsoft"] --> DB["Dashboard<br/>(landing page; viewers see only this)"]
    DB --> H["Products<br/>(sidebar + editor)"]
    DB --> HI["History<br/>(one datasheet)"]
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
│ Invendis │ Dashboard · Products · Awaiting approval (2) · Catalogues · Settings · Audit log │ [+ New product] AR [Reviewer] Sign out │
├───────────────────────┬───────────────────────────────────────────────────────────────────────┤
│ 🔍 Search             │  RVXX [Draft]                                         Draft saved ✓   │
│ All·Awaiting·Changes… │ ┌──────────────────────────────┐  ┌──────────────────────────────────┐ │
│ ▓▓▓▓▓▓▓▓░░ 41/53      │ │ 1 Sources  2 Header  3 Tiles │  │ Send several … together…         │ │
│                       │ │ 4 Hardware 5 Software ...    │  │              [Send for review…]  │ │
│ ROUTER                │ │                              │  ├──────────────────────────────────┤ │
│  ● RVXX               │ │   form for the current step  │  │        LIVE PREVIEW              │ │
│  ● RTXX               │ │                              │  │  (the real A4 page, updated as   │ │
│  ○ RU60               │ │       [◀ Back]   [Next ▶]    │  │   you type)                      │ │
└───────────────────────┴─┴──────────────────────────────┴──┴──────────────────────────────────┴─┘
```

### 5.2 Top bar

- Tabs: **Dashboard · Products · Awaiting approval** (with a red count) **· Catalogues · Settings · Audit
  log**, then **+ New product**, your avatar, your **role badge** and **Sign out**. A viewer sees only **Dashboard**,
  the grey **Viewer** badge and Sign out.
- On narrower screens it tightens in stages so it never runs off the right edge: name and email move into the
  avatar's tooltip (the role badge stays), spacing and text size shrink but **every tab keeps its name**, and only
  below 1150 px do the other tabs collapse to icons.

### 5.3 Products sidebar

- Search, and filter by **All · Awaiting approval · Changes requested · Completed · Reopened · Draft · Not
  started**, with counts and a progress bar. Each pill has the coloured dot its products show in the list; a selected
  pill is tinted in its colour.
- Grouped by category. Products you created are at the top, tagged **NEW**. The open product stays listed whatever
  the filter. The pills above the list explain the dot colours (no separate legend). The sidebar can be folded away
  for more room.
- **Variant datasheets are nested under their main product** (e.g. RTSXX **10 ▾**): click the count to show or
  hide them (remembered). Filters and search show matching variants automatically; **update** marks variants that
  need updating. The progress bar counts main products.

### 5.4 The editor: twelve steps

| #   | Step                     | What you do there                                                                                                                                                                    |
| --- | ------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1   | **Sources**              | See differences between the website JSON and the Master PDF and choose which value to keep. Pick the Master Catalogue pages and re-import. Set the product image. Discard your edits |
| 2   | **Header**               | Name, subtitle, category, description, Position (its place within its category in the Master Catalogue)                                                                              |
| 3   | **Tiles & highlights**   | The five spec tiles and the highlight badges (including an SFP port symbol). Symbols are shown as pictures, and there is a logo library                                             |
| 4   | **Hardware**             | Hardware specification table                                                                                                                                                         |
| 5   | **Software**             | Software & networking table                                                                                                                                                          |
| 6   | **Management Function** | Management features table (CLI, Telnet, SSH, SNMP, Web, RMON …), shown under Software on the page; empty: not on the page                                                             |
| 7   | **Ordering**             | Ordering table and/or image. Load it from the JSON or the Master PDF                                                                                                                 |
| 8   | **Physical & use cases** | Dimensions, enclosure, mounting… and the typical applications                                                                                                                        |
| 9   | **Compliance**           | CE, FCC, RoHS, WEEE, ISO 9001, Made in India… Ready-made marks, or reset to defaults                                                                                                 |
| 10  | **Footer**               | Per-product overrides of the shared footer (✎)                                                                                                                                       |
| 11  | **Page layout**          | Where each section sits on the page, and the text size                                                                                                                               |
| 12  | **Additional pages**     | Pages after page 1: pictures sections (drawings, views, dimension lines) and table sections, laid out automatically ([§2.6](#26-additional-pages)) |

- Every table: switch rows on or off, add, delete and **reorder rows with ↑ ↓**.
- **Product image** (Sources step): pick a picture, or upload one. The **✕** on a picture takes it off the list (not
  on the one in use): an upload no saved datasheet uses is deleted; a website picture, or one an approved version
  still uses, is only hidden for that datasheet (`work/hidden_images.json`). Ordering images aren't offered as photos.
- **Every upload is a new file** (`data/images/uploads/<id>-<yyyymmdd-hhmmss>.<ext>`), never written over an older
  one: a replaced picture shows as a change ("Product image replaced: old → new" in the review email, What changed,
  History and the audit log), and the approved version keeps the picture it was built with.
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

### 5.6 Catalogues page

Two tabs (`#/master` and `#/master/custom`):

**Master Catalogue**

1. **Latest Master Catalogue**: download the most recent build.
2. **Logos & output folder** (shows how many approved main-product datasheets go in; the PDF is saved beside the
   folder).
3. **Cover**: eyebrow, title, year, tagline, company and contact details.
4. **Pages of each product**: _First page only_ (the default) or _All pages_ for products with additional pages
   ([§2.6](#26-additional-pages)).
5. **Index**: heading, category order, and each product's display name and category, with the page it will be on
   (after **Save settings**). Folders left out because they aren't approved are listed.
6. **Preview cover & index**, then **Build Master Catalogue** (background, with progress) and **Download PDF**.

**Custom catalogues**

1. **Saved catalogues**: name, created by, created, datasheets and pages; **PDF**, **Start from this**, **Rebuild**,
   and delete (creator or admin). Notes show when datasheets were approved again since it was built.
2. **Build a custom catalogue**: on the left the approved datasheets (search, category, **Add all shown**; variants
   under their main product; "last approved version" when a newer one is being worked on); on the right the chosen
   ones in order with their page numbers (drag, ↑ ↓, ✕, **Clear**). A datasheet with additional pages has its own
   **1 page | All N** switch there (or set them all at once: _all to 1 page_ / _all to all pages_); Saved catalogues,
   **Rebuild** and **Start from this** keep the choices.
3. **Catalogue name** (also the download's name) and the cover text: title lines, year, tagline, label, index
   heading.
4. **Preview cover & index**, then **Build catalogue** (background, with progress); it is saved and listed above.

### 5.7 Settings page

- **Sources & folders** in use.
- **Completed products**: scan the output folder again, or mark products completed by hand.
- **Batch rebuild** of completed products **and approved variant datasheets** (for example after a template or
  footer change), from their approved records. Approvals are kept. Variants whose main product changed since are
  skipped and named (management rebuilds them).
- **Shared footer**: company details and QR code on every page, plus _rebuild completed products now_.
- **Logo library**: upload or delete logos for tiles, badges and compliance marks.
- **Email** (the admin only): see [§4.4](#44-modes-and-settings).

### 5.8 Downloads

| What                   | Where in the app                                                                                         |
| ---------------------- | -------------------------------------------------------------------------------------------------------- |
| A product's PDF / Word | Product page, **only when approved**. Reopened / waiting products offer the **last approved version**. With additional pages: **1 page** or **All N pages** |
| A variant's PDF / Word | The variant's page, the same way (files in `output/<MAIN>/variants/<PART>/`)                              |
| The Master Catalogue   | Catalogues → Master Catalogue: **Download PDF** (also on the Dashboard)                                  |
| A custom catalogue     | Catalogues → Custom catalogues → Saved catalogues: **PDF** (`<name>.pdf`)                                |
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
wide on very large screens). **Every page works on phones, tablets, laptops, monitors and TVs**, checked at 360, 414,
768, 1024, 1366, 1920, 2560 and 3840 px wide with nothing cut off or scrolling sideways:

- **Phones and small tablets (up to 900 px):** the tabs and Sign out open from a **menu button** (☰); the product
  list slides in over the page from the bar above the editor and closes when you pick a product; the editor and the
  preview are stacked; the Dashboard and the Audit log show **cards** instead of wide tables; dialogs fill the width.
- **Tablets in landscape (up to 1150 px):** tabs as icons, editor and preview stacked.
- **TVs and very large monitors (2400 px and wider):** the same layout drawn **1.3×** larger (**1.8×** from 3400 px,
  e.g. 4K), so it reads from a distance.

### 5.11 Dashboard

The **landing page** for everyone (`#/`), and the **only** page for viewers (anyone with an @invendis.com account who
isn't added in Settings, [§9](#9-sign-in-and-access-control)). It is the repository of finished datasheets:

```
┌ Catalogues ───────────────────────────────────────────────────────────────────────────────────┐
│ Catalogue                        Created by   Date        Contents                  Download    │
│ 📖 Master Catalogue              Mona         29-12-2026  53 products · 55 pages    [PDF]       │
│ 📚 Routers for ACME (custom)     Darshan      29-12-2026  6 datasheets · 8 pages    [PDF]       │
├ Datasheets ───────────────────────────────────────────────────────────────────────────────────┤
│ [🔍 Search products, categories, people…]  [All categories ▾]  58 datasheets                   │
│ Product          Category  Created by  Reviewed by       Approved by     Last approved  Download│
│ ▾ RTSXX · 2 var. Router    Imported    Rita, Raj         Mona            28-12-2026  [PDF][Word] │
│     └ RTS04-1    variant   Darshan     Rita              Mona            29-12-2026  [PDF][Word] │
│   RU60           Router    Imported    Karthik           Praveen Bijadi  29-12-2026  [PDF][Word] │
└────────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **Catalogues**: the latest **Master Catalogue** and every **custom catalogue** built on the Catalogues page
  (newest first; the first 5, then _Show all_), with who built / created it, when, its size and a **PDF** download
  (`<name>.pdf`). Viewers can download them too; building, rebuilding and deleting stay on the Catalogues page.
- Every datasheet that is **approved or being worked on** is listed (products nobody has started are not), with a
  **Status** pill: _Needs review_ ([§3.17](#317-reviewing-every-existing-datasheet)) · _Edited_ (reopened or a draft) · _Review requested_ · _Reviewed 1 of 2_ (some reviewers approved)
  · _Pending approval_ (every reviewer approved, with management) · _Changes requested_ · _Approved_. Variants are
  nested under their main product (the arrow opens them; a search opens them by itself).
- **PDF / Word download only while the status is _Approved_** (or _Needs review_ and not yet sent for review, when
  its current files stay available). While it is in a review (_Review requested_, _Reviewed 1 of 2_, _Pending
  approval_, _Changes requested_), while a new version is being edited, or if it was never approved, the buttons are
  greyed out with the reason on hover, the product page offers no download, and the server refuses it too.
- **Created by** is _Imported_ for products that came from the website / Master Catalogue. **Reviewed by** = the
  reviewers who approved in the round that led to the last approval. Datasheets delivered before the app show
  _Delivered before the app_ and the date they were generated.
- Downloads are logged in the audit log. **Search** covers product, category and people; a category filter; a
  count.
- People added in Settings also get links to the editor and to each datasheet's **History**.

### 5.12 History of a datasheet

Every datasheet and variant has a **History** page (`#/history/<id>`), opened from the link under its name on the
product page, on the review screen, or in Awaiting approval. It tells its story from the audit log:

- **Summary:** created by / when (or _imported_), last approved by / when, where it stands now, number of review
  rounds.
- **Changes since the last approval:** everything different in the datasheet now, compared with its last approved
  version (never approved: with how it started from the sources), change by change: _Hardware table · RAM:
  1 GB DDR4 → 2 GB DDR4_, rows added / removed, rows moved between tables, the changed part of long texts.
- **Every edit and every approval lists what it changed:** an edit (its saves together), and an approval compared
  with the previous approved version. Edits saved before this was added only name the sections they touched.
- **Review rounds** (newest first; the colour shows how each ended: approved, sent back, withdrawn, open): _Sent for
  review_ to whom (and whose approval was kept), each reviewer's answer with the **sections they checked** or their
  comments, edits during review and approval resets, reviewer changes, _Every reviewer approved_, and the final
  approval (with the files), _Approve anyway_ (with the reason), sent back (with the comments) or withdrawn.
- **Outside rounds:** created, reopened, edits (merged: _Edited (11 saves)_ with its changes),
  images, discards, variants created or rebuilt, taking over editing.
- **Filters:** Edits (on), **Emails** (off; each email shows under the step that sent it), Downloads (off).
  **Export (CSV)** for that datasheet, and a link to its raw audit log entries.

---

## 6. Architecture

### 6.1 On the server (production)

```mermaid
flowchart LR
    U["👤 Browser"] -->|"HTTPS :4000 → firewall → :8444"| N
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

### 6.3 What happens when management clicks _Approve & build_

```mermaid
sequenceDiagram
    autonumber
    actor A as Management
    participant UI as Frontend (React)
    participant API as Backend (FastAPI)
    participant R as render.py
    participant C as Chromium (subprocess)
    participant FS as Files
    participant MQ as Email outbox

    A->>UI: Approve & build
    UI->>API: POST /api/products/{id}/approve (record)
    API->>API: signed in? may approve this product? no open differences? not locked?
    API->>R: build_pdf (no page number: catalogues add it when they are built)
    R->>C: print HTML → A4 PDF
    C-->>R: PDF (density reduced if it overflowed)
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
│  │  ├─ auth.py                 Microsoft sign-in, allow-list + viewers (VIEWER_DOMAINS), session cookie, roles, Act as
│  │  ├─ roles.py                editor / reviewer / management (work/approvers.txt), admin
│  │  ├─ edit_locks.py           one person edits a datasheet at a time (in memory)
│  │  ├─ workflow.py             send for approval on / off (work/workflow.json)
│  │  ├─ audit.py                audit log (SQLite)
│  │  ├─ mailer.py               email outbox, background sender, console / graph / off, test redirect
│  │  ├─ notify.py               which email goes to whom, and the email templates
│  │  ├─ jobs.py                 background jobs (batch rebuild, Master build) with progress
│  │  ├─ state.py                shared state: products, records, statuses, locking
│  │  ├─ catalogue_data.py       the approved datasheets catalogues are built from (Master + custom)
│  │  └─ routers/
│  │     ├─ products.py          editor record, autosave, submit (one or a group) / withdraw / request changes /
│  │     │                       approve, reopen, images, downloads, new products, variant datasheets
│  │     │                       (list / create / fill in / rebuild / remove)
│  │     ├─ approvals.py         the Awaiting approval tab, group requests (review all, approve all, withdraw all)
│  │     ├─ dashboard.py         the Dashboard: approved datasheets and the Master Catalogue (viewers too)
│  │     ├─ mail.py              Settings → Email (status, test email)
│  │     ├─ approver_lists.py    Settings → Users and approvers (editors, approvers, management)
│  │     ├─ workflow.py          Settings → Approval workflow (on / off, the admin only)
│  │     ├─ records.py           live preview HTML, source-difference choices
│  │     ├─ library.py           icons, logos, compliance presets, categories, Master PDF page images
│  │     ├─ master.py            Master Catalogue settings, preview, build (approved main products only), download
│  │     ├─ catalogues.py        custom catalogues: choices, preview, build, saved list, rebuild, download, delete
│  │     ├─ admin.py             completed register, batch rebuild, shared footer, jobs, images
│  │     └─ audit_log.py         read and export the audit log
│  ├─ core/                      the datasheet engine (no web code)
│  │  ├─ sources.py              config, product JSONs, images, drafts/approved store, statuses
│  │  ├─ reviews.py              review requests: two stages, answers, kept approvals, edits, groups, sent-back copies
│  │  ├─ record_diff.py          what changed between two versions of a datasheet, field by field
│  │  ├─ variants.py             variant datasheets: register, inheritance (merge / diff), pre-fill, fingerprint
│  │  ├─ completed.py            completed register (locked products, approvals, approved folders)
│  │  ├─ timeutil.py             timestamps with their time zone
│  │  ├─ merge.py                website JSON + Master PDF → one record, finds differences
│  │  ├─ master_pdf.py           indexes and parses the Master Catalogue PDF
│  │  ├─ render.py               record → HTML → PDF, auto-fit to one page
│  │  ├─ pdf_worker.py           Chromium printing in a subprocess
│  │  ├─ docx_export.py          the Word version
│  │  ├─ assemble.py             catalogues: cover, index pages, page numbers, merge
│  │  ├─ catalogue_pages.py      prints each datasheet again with "Page NN" (pdf_batch_worker.py: many per browser)
│  │  ├─ custom_catalogues.py    the saved custom catalogues (work/custom_catalogues.json)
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
│  │  ├─ DashboardPage.tsx       the Dashboard (landing page; the only page for viewers)
│  │  ├─ HistoryPage.tsx         one datasheet's history as review rounds
│  │  ├─ editor/inherit.ts       variant markers: what a variant changes compared with its main product
│  │  ├─ editor/sections.tsx     the editor steps (Additional pages: editor/PagesSection.tsx)
│  │  ├─ NewProductWizard.tsx    new product wizard
│  │  ├─ MasterPage.tsx          Catalogues: Master Catalogue tab
│  │  ├─ CustomCatalogues.tsx    Catalogues: Custom catalogues tab (builder + saved catalogues)
│  │  ├─ SettingsPage.tsx        Settings (incl. the Email card)
│  │  ├─ AuditPage.tsx           Audit log
│  │  ├─ auth.tsx, api.ts        sign-in (keeps the #/… address through sign-in), API calls, India times
│  │  └─ components/             preview (with zoom / full screen), table editor (row markers), icon picker, logo
│  │                             library, VariantsPanel (create variants), GroupSend (send several together)
│  ├─ public/                    logo, favicons
│  └─ .env                       BACKEND_URL (copy of .env.example)
├─ deploy/                       server deployment
│  ├─ deploy.cmd                 ← double-click on your PC to install / update the server
│  ├─ deploy-to-server.ps1       what deploy.cmd runs (refuses to run from a branch other than main)
│  ├─ install.sh                 the installer (runs on the server)
│  ├─ catalogue-deploy.sh        becomes the server command "catalogue-deploy"
│  ├─ backup.sh                  becomes "catalogue-backup" (the nightly complete, encrypted backup)
│  ├─ restore.sh                 becomes "catalogue-restore" (restore it, also on a new server)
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
| `work/reviews.json`                                | Datasheets **being reviewed** or **sent back**: the stage, each picked reviewer's answer (sections checked, comments), edits during review, section fingerprints, what was asked last time | send / review / edit / change reviewers / withdraw / approve |
| `work/review_versions/`                            | Each datasheet as it was last **sent back**, so reviewers see what changed when it comes back (not in git) | a send-back |
| `work/review_groups.json`                          | **Group requests**: which datasheets were sent together, and each one's outcome | send together / approve / request changes / withdraw |
| `work/variants.json`                               | Which **variant datasheets** exist (main product, part number, the variant's row) | Variants panel |
| `work/allowed_users.txt`                           | The editors (not in git)                                              | Settings → Users and approvers       |
| `work/workflow.json`                               | Approval workflow on or off, who changed it and when (no file: on)    | Settings → Approval workflow (admin) |
| `work/approvers.txt`                               | Reviewers + management, two lines (not in git)                        | Settings → Users and approvers       |
| `work/mail_outbox.json`, `work/mail/`              | Emails waiting / sent / failed; console-mode copies                   | the email sender                     |
| `work/page_mappings.json`                          | Which Master PDF pages belong to which product                        | Sources step                         |
| `work/mc_settings.json`, `work/mc_last_build.json` | Master Catalogue settings, and the last build                         | Master Catalogue page                |
| `work/custom_catalogues.json`, `output/_catalogues/` | Saved custom catalogues (name, datasheets in order, cover, who / when) and their PDFs | Custom catalogues tab |
| `work/use_case_library.json`                       | Reusable use-case texts                                               | the editor                           |
| `work/audit_log.db`                                | The audit log                                                         | every action                         |
| `output/<NAME>/`                                   | Built PDFs, Word and HTML files (approved versions); variant datasheets in `variants/<PART>/` | Approve & build                      |
| `assets/logos/`                                    | Logo library                                                          | git, and Settings                    |
| `config.yaml`                                      | Folders, company, footer/QR, brand, categories, defaults              | git, and _Shared footer_ in Settings |

> **The live server holds the real data** (since 2026-12-18). The copies of `work/`, `output/` and `data/` in this
> repository are for development only. Deploying never overwrites the server's `work/` or `output/`. Changes to
> `data/` and `assets/logos/` that are **made in git** are copied in, and `config.yaml` is merged. See
> [docs/DEPLOY_LINUX.md §5](docs/DEPLOY_LINUX.md#5-data-what-an-update-changes-and-what-it-keeps).
> Review and group requests, the sent-back copies, the variant register, the email outbox and console emails are
> not in git (`.gitignore`). Who is editing a datasheet right now is kept in memory only.

---

## 9. Sign-in and access control

Two levels, both with a Microsoft work account (no client secret is involved in sign-in):

| Who                                                                   | Can use                                                     |
| --------------------------------------------------------------------- | ----------------------------------------------------------- |
| People added in **Settings → Users and approvers** (and the admin)    | the whole app, according to their role                      |
| Anyone else whose email is on **`VIEWER_DOMAINS`** (default `invendis.com`) | the **Dashboard** only (role _Viewer_): view and download approved datasheets and the Master Catalogue |
| Anyone else                                                           | nothing: _Access denied_                                    |

The server enforces it: every API route except sign-in and the Dashboard (`/api/dashboard…`) requires someone added
in Settings, so a viewer can't reach the rest even by typing the address. For viewers to get in, Microsoft must let
them sign in to the app: the enterprise application must **not** have _Assignment required_ turned on (or every
member of staff must be assigned).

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
    API->>API: in Settings (editor, reviewer, management) or admin? else on VIEWER_DOMAINS (viewer)?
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
| Redirect URIs           | `http://localhost:5173/` (dev), `https://productportal.invendis.com:4000/`, `https://182.76.82.101:4000/`, `https://172.16.1.159:8444/` (server) |
| Permissions             | _User.Read_ for sign-in; **Mail.Send (application)** for emails (see §4.5)                                |
| Certificates            | `graph-mail.cer` for sending email (see §4.5)                                                             |

The **Directory (tenant) ID** and **Application (client) ID** go into `backend/.env` (`AZURE_TENANT_ID`,
`AZURE_CLIENT_ID`). They are deliberately kept out of this public repository. If the app is ever opened at a new
address (for example a DNS name), add that address as a redirect URI too, ending in `/`.

### 9.2 The lists

| List                       | Your PC                     | Server                                       | Format                           |
| -------------------------- | --------------------------- | -------------------------------------------- | -------------------------------- |
| Editors                    | Settings → **Users and approvers** | the same                              | saved in `work/allowed_users.txt` |
| Reviewers + management     | Settings → **Users and approvers** | the same                              | saved in `work/approvers.txt` ([§3.3](#33-users-reviewers-and-the-admin)) |

Changes apply immediately, with no restart, and nothing has to be edited on the server.

Notes:

- On your PC, open the UI as **`http://localhost:5173`**, not `127.0.0.1`. The address must match a redirect URI
  exactly.
- A sign-in lasts 12 hours (`SESSION_HOURS`). **Sign out** is in the top-right corner.
- `AUTH_DISABLED=1` in `backend/.env` turns sign-in off for local work without Azure (you act as management).
  **Never on a server.**

---

## 10. Audit log

Everyone added in Settings can open **Audit log** in the top bar to see who did what, and when. For one datasheet's
story in readable form, open its **History** page instead ([§5.12](#512-history-of-a-datasheet)).

```
┌───────┬─────────────────────────┬──────────────┬─────────────────────┬──────────┬──────────────────────────────┐
│ SL.NO │ WHEN                    │ WHO          │ ACTION              │ PRODUCT  │ DETAILS                      │
├───────┼─────────────────────────┼──────────────┼─────────────────────┼──────────┼──────────────────────────────┤
│     1 │ 24-12-2026 19:25:03     │ Rahul Menon  │ [Approved & built]  │ RVXX     │ Built RVXX_Datasheet.pdf …   │
│     2 │ 24-12-2026 19:25:04     │ (email)      │ [Email sent]        │ RVXX     │ Approved: RVXX → priya@…     │
│     3 │ 24-12-2026 15:42:10     │ Priya Nair   │ [Sent for approval] │ RVXX     │ To rahul@…                   │
└───────┴─────────────────────────┴──────────────┴─────────────────────┴──────────┴──────────────────────────────┘
 Showing 1–25 of 412 · newest first   Rows per page [25 ▾]   « ‹ 1 2 [3] 4 5 … 17 › »   Go to [  ]
```

| Recorded         | Examples                                                                                                                                                 |
| ---------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Sign-in          | sign-ins, refused sign-ins, sign-outs                                                                                                                    |
| Products         | created, edited (which sections), **sent for review** (to whom, approvals kept), each **reviewer's answer** (sections checked, comments), **ready for final approval**, **edited during review: approval reset**, **reviewers changed**, **took over editing**, **sent back for changes** (with the comments), **approved & built**, **approved without waiting for every reviewer** (with the reason), withdrawn, reopened, kept delivered version, edits discarded, re-imported, images uploaded, deleted, downloaded |
| Variants         | variant datasheet **created** / **removed**, **rebuilt (main product changed)**; all product actions above also apply to variants |
| Email            | **email sent**, **email failed** (with the reason), test email                                                                                           |
| Workspace        | batch rebuilds, shared footer changes (old → new values), logos added/deleted, datasheets marked completed, failed background jobs                       |
| Master Catalogue | settings saved, builds, downloads                                                                                                                        |
| Custom catalogues | built, rebuilt, downloaded, deleted                                                                                                                     |

- **Columns:** Sl.No (1 = newest, continuing across pages), When, Who, Action, Product (link, plus _only this
  product_ to filter), Details. Click a row for everything else (first/last time, item id, IP address, full detail).
- **Details in words.** An edit lists **what changed**: _Hardware table · RAM: 1 GB DDR4 → 2 GB DDR4_,
  _Software table · row added: VPN = WireGuard_, _row removed: PPTP (was Yes)_, _Remote Management moved from
  Software table to Management Function table_, or the changed part of a long text (_…dependable connectivity.
  Extra sentence._). The row shows the first three; opened, every change as **Part · What · Before · After**, and
  other details (files built, reviewers, emails …) as labelled lines instead of raw data. The Excel export has the
  same, one change per line. **Approved & built** lists what the approval changed since the previous approved
  version. Edits saved before this was added only name the sections they changed; opening one shows what is
  different now from the last approved version instead.
- **Pagination:** first / previous / numbered pages / next / last, **rows per page** 25, 50 or 100 (remembered),
  and **Go to page**.
- **Filters:** search, person, action (single or group), product and dates. **Export to Excel (CSV)**.
- Autosave runs every few seconds, so one person's edits to one product within 30 minutes are merged into one
  "Edited" row (number of saves, first and last time); its changes add up: each keeps its first _before_ and latest
  _after_, and a change that was undone drops out.
- Stored in `backend/work/audit_log.db` (SQLite, path set by `AUDIT_DB`), times in UTC. Entries can't be edited or
  deleted from the app.

---

## 11. Testing other people's roles on your PC (Act as)

Testing the workflow needs several people: an editor sends, reviewers approve, management gives the final approval, the editor sees the result. On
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
   a colleague, **Reviewer** for two others, and **Management** for yourself.
2. **Act as** the editor → open a product → **Send for review…** → pick the two reviewers.
3. **Act as** each reviewer → **Awaiting approval** → **Review** → tick the sections checked and **Approve**, or
   request changes. Once both approved, **Act as** management → **Final approval**.
4. Open the emails in `backend/work/mail/` in your browser to see what each person would receive.

> **Test data stays out of git.** Every test approval rebuilds files that git tracks (`backend/output/`,
> `backend/work/approved/`). Commit only code folders (`backend/api`, `backend/core`, `frontend/src`, docs), never
> `git add -A`. A local pre-commit hook can enforce it (`.git/hooks/pre-commit`, not part of the repository). When
> you're done testing, put the official files back with `git restore backend/output backend/work` and remove new
> test files with `git clean -n backend/output backend/work` (look) then `-f`.

> On Windows, a PDF that's open in a viewer can't be replaced. If a build fails with _Permission denied_, close the
> PDF and build again.

---

## 13. The live server

|                  |                                                                                                       |
| ---------------- | ----------------------------------------------------------------------------------------------------- |
| **Website**      | **https://productportal.invendis.com:4000/** (the one to share; works inside and outside the office) |
| Other addresses  | `https://182.76.82.101:4000/` (public IP) · `https://172.16.1.159:8444/` (private IP, office network). The company firewall forwards public port **4000** to the server's **8444** (as it forwards 8443 for the Employee Portal). The IP addresses show a certificate warning: the certificate is for the name |
| Server           | Ubuntu 24.04, SSH alias `portal-server` (shared with the Employee Portal)                             |
| Backend          | systemd service `catalogue-builder`, FastAPI on `127.0.0.1:8010`                                      |
| Web server       | Nginx on 8444: HTTPS with the company's **`*.invendis.com` certificate** (the Employee Portal's, from `/etc/ssl/portal/`, copied to `/etc/catalogue-builder/tls/`; it expires **25-02-2027**: copy the renewed files there and run `sudo catalogue-deploy`) |
| Program and data | `/opt/catalogue-builder/app/backend`                                                                  |
| Settings         | `/etc/catalogue-builder/`: `catalogue.conf`, `graph-mail.pem`. Editors and approvers: in the app      |
| Backups          | `/var/backups/catalogue-builder`: a complete, encrypted backup nightly at 00:00 IST (daily 14 days, weekly 60 days; copied to OneDrive; restores a new server from one file, see docs/DEPLOY_LINUX.md), and a data copy before every update (5 kept) |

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
/usr/local/sbin/catalogue-backup   the complete backup now (--set-passphrase: set the backup passphrase)
/usr/local/sbin/catalogue-restore  restore a backup (also on a new server)
/etc/systemd/system/catalogue-backup.timer   nightly complete backup at 00:00 IST (+ OneDrive copy)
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
    E --> F["✅ Live on<br/>productportal.invendis.com:4000"]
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

- **Master Catalogue** (cover / index changes): open Catalogues → Master Catalogue and build again.
- **Custom catalogues**: Catalogues → Custom catalogues → **Rebuild** on the ones still in use.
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
| `APPROVERS_FILE`                     | Reviewers + management (edited in Settings → Users and approvers)          | `work/approvers.txt`                          |
| `ADMIN_EMAILS`                       | Admin(s), comma-separated: always sign in, edit the users and reviewers     | _(none)_; on the server from `catalogue.conf` |
| `VIEWER_DOMAINS`                     | Email domains whose people may use the **Dashboard** without being added in Settings (comma-separated) | `invendis.com` |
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
SITE=productportal.invendis.com   website address (DNS name or IP)
HTTP_PORT=8082           redirects to HTTPS
HTTPS_PORT=8444          the port Nginx listens on, on this server
PUBLIC_PORT=4000         the port people use (the firewall forwards it to HTTPS_PORT); empty = HTTPS_PORT
API_PORT=8010            backend, inside the server only
BRANCH=main              what catalogue-deploy installs
AZURE_TENANT_ID=…        Microsoft sign-in
AZURE_CLIENT_ID=…
SESSION_HOURS=12
```

After editing it, run `sudo catalogue-deploy`. The links in emails use `https://SITE:PUBLIC_PORT`. If `SITE` or a
port changes, add the new address in Azure. A real certificate goes in `/etc/catalogue-builder/tls/` as
`fullchain.pem` and `privkey.pem` (create the folder with `sudo install -d -m 700 /etc/catalogue-builder/tls`).

### 15.5 Branding

- **UI:** Invendis brand from the Employee Portal. Logo blue `#000099`, logo red `#FE0000` (accents only), Inter
  font. Colours are CSS tokens at the top of `frontend/src/styles.css` (status and role colours included).
- **Datasheets:** `brand` in `config.yaml` and the template `backend/templates/catalogue.html.j2`.
- **Master Catalogue cover:** the `COVER_*` colours at the top of `backend/core/assemble.py`.
- **Emails:** `backend/api/notify.py` (colours, layout) and `backend/assets/email/invendis-logo.png` (replace with a
  larger official logo for sharper images on high-resolution screens).

---

## 16. API reference

Every route is under `/api`. `/api/health` and `/api/auth/*` are public; `/api/dashboard…` needs any signed-in
user (viewers too); everything else needs someone added in Settings.
Interactive documentation: `http://localhost:8000/docs` when running locally.

| Area                 | Main routes                                                                                                                                                                                                                                                                         |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Auth**             | `GET /auth/config` · `POST /auth/login` · `GET /auth/me` (incl. role: editor / reviewer / management / viewer, `admin`) · `POST /auth/logout` · `GET/POST /auth/act-as` (local only) |
| **Dashboard**        | `GET /dashboard` (datasheets approved or in progress, variants nested, status, created / reviewed / approved by, Master Catalogue) · `GET /dashboard/download/{id}/{pdf\|docx}` (only while Approved) · `GET /dashboard/master` |
| **Products**         | `GET /products` · `GET /products/{id}` · `PUT /products/{id}/draft` (autosave) · `POST …/approve` · `POST …/reopen` · `POST …/keep-delivered` · `POST …/discard` · `POST …/reimport` · `GET …/download/{pdf\|`GET /dashboard` (datasheets approved or in progress, variants nested, status, created / reviewed / approved by, Master Catalogue) · `GET /dashboard/download/{id}/{pdf|docx}` (only while Approved) · `POST /products` (new) · `DELETE /products/{id}`              |
| **Review**           | `POST /products/{id}/submit` `{record, reviewers, note, fresh?}` · `POST …/submit-group` · `POST …/resend-preview` (whose approval would be kept) · `POST …/review-approve` `{sections, comment}` · `POST …/request-changes` `{comments, general}` · `POST …/reviewers` `{add, remove}` · `POST …/approve-anyway` `{record, reason}` · `POST …/withdraw` · `GET …/changes` (what changed since it was sent back) · `GET …/history` (the History page) · `GET/POST …/lock`, `POST …/unlock` (one editor at a time) · `GET /approvals` (`to_review`, `in_review`, `mine`) · `GET /approvals/groups/{gid}` · `POST /approvals/groups/{gid}/review-approve` · `POST /approvals/groups/{gid}/approve` (final, background job) · `POST /approvals/groups/{gid}/withdraw` |
| **Variants**         | `GET /products/{id}/variants` (the variants table + which have datasheets) · `POST /products/{id}/variants` (create: `parts`, `all` or `custom`) · `POST /products/{vid}/prefill` (fill in from the variant's row) · `POST /products/{vid}/rebuild` · `POST /products/{id}/rebuild-variants` (background job) · `DELETE /products/{vid}`. A variant's id is `<main>~<part>`, e.g. `rtsxx~rts04-1` |
| **Images**           | `GET /products/{id}/images` · `POST …/image` · `POST …/ordering-image` · `GET …/delivered.png` · `GET /file` (images only)                                                                                                                                                          |
| **Records**          | `POST /records/preview` (live preview HTML) · `POST /records/apply-conflict` · `POST /records/normalize`                                                                                                                                                                            |
| **Library**          | `GET /meta` · `GET /icons/{name}` · `GET/POST /logos` · `DELETE /logos/{name}` · `GET /master/page/{n}.png` · `POST /compliance/preset-row` · `POST /compliance/defaults`                                                                                                           |
| **Master Catalogue** | `GET /master-catalogue` · `PUT …/settings` · `POST …/preview` · `POST …/build` · `GET …/download` · `GET …/scan` (approved datasheets + left-out folders)                                                                                                                            |
| **Custom catalogues** | `GET /catalogues` (saved + choices) · `POST …/preview` · `POST …/build` · `POST …/{id}/rebuild` · `GET …/{id}/download` · `DELETE …/{id}` (creator or admin)                                                                                                                        |
| **Admin**            | `GET /completed` · `POST /completed/scan` · `POST /completed/mark` · `POST /jobs/rebuild` · `GET /jobs/{id}` · `GET/PUT /footer/shared`                                                                                                                                             |
| **Email**            | `GET /mail/status` · `POST /mail/test` (the admin only)                                                                                                                                                                                                                            |
| **Approval workflow** | `GET /settings/workflow` (everyone) · `PUT /settings/workflow` `{approval_required: true/false}` (the admin only) |
| **Users and approvers** | `GET /settings/approvers` · `PUT /settings/approvers` `{editors, reviewers, management}` (admin and management only; a list left out stays as it is) |
| **Audit log**        | `GET /audit` (filters, `limit`, `offset`) · `GET /audit/export.csv`                                                                                                                                                                                                                 |
| **Health**           | `GET /health` → `{"ok": true}`                                                                                                                                                                                                                                                      |

---

## 17. Troubleshooting

| Symptom                                                  | Cause / fix                                                                                                                                                                                 |
| -------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Sign-in fails with a _redirect URI_ error                | The address in the browser must match an Azure redirect URI exactly, including `https://`, the port and the final `/`. Locally, use `localhost`, not `127.0.0.1`                            |
| _Access denied_ after signing in                         | The email isn't on `VIEWER_DOMAINS` and nothing is ticked for it in Settings → Users and approvers (nor in `ADMIN_EMAILS`) |
| Someone only sees the Dashboard (badge _Viewer_)         | Expected for people not added in Settings. Tick **Editor**, **Reviewer** or **Management** for them and they get the rest after a refresh |
| Colleagues can't sign in to the Dashboard at all         | Microsoft stops them before the app: in Azure, the enterprise application has _Assignment required_ on. IT turns it off (or assigns everyone) |
| _Can't start · Backend error: Internal Server Error_     | The frontend can't get an answer from the backend: start it, or read the traceback in the backend terminal                                                                                  |
| My badge says Editor, but I should review                | You aren't ticked **Reviewer** in Settings → Users and approvers (or it's misspelt). Fix it and refresh |
| An editor or reviewer sees no Approve & build            | Expected: only management builds directly; everyone else **sends for review** |
| Someone isn't offered as a reviewer                      | They aren't ticked **Reviewer**, or they are the sender (nobody reviews their own datasheet) |
| A datasheet can't be edited                              | It's being reviewed: only its reviewers and management may edit (the sender withdraws it first); or **Being edited by X**: wait, or management takes over |
| The review screen says there's nothing for me to do      | You already answered, it moved to management, or it was withdrawn. It says where it stands |
| A reviewer was asked again although they had approved    | Someone changed a section they had checked (during review, or before sending it again). The screen and email say which |
| No "What changed since it was sent back" panel           | It only appears on a datasheet sent again after being sent back, from the first send-back after this feature was installed |
| No download buttons                                      | The product has never been approved. Files appear after **Approve & build**                                                                                                                 |
| A product is missing from the Master Catalogue           | It isn't approved (no approved PDF), or it is a variant (variants only go in custom catalogues). The Master Catalogue tab lists left-out folders                                         |
| A page in a catalogue has no page number                 | Its datasheet has no approved HTML beside the PDF (made outside the app); the build lists it. Approve & build it again in the app                                                       |
| No emails arrive                                         | Settings → Email: check the mode (`console` only saves files), any red problem message, and the last failure. The audit log shows _Email failed_ with the reason                           |
| Emails only reach me, with `[TEST]`                      | `MAIL_REDIRECT_TO` is set. Remove it to go live                                                                                                                                             |
| An email link opens Products instead of the review       | Make sure the link has `#/review/…`; sign-in keeps it. Check `PUBLIC_URL` points to the site                                                                                               |
| _Approve & build_ says to resolve source differences     | Open step 1 **Sources** and choose a value for each difference                                                                                                                              |
| Build fails with _Permission denied_ (Windows)           | The PDF is open in a viewer. Close it and build again                                                                                                                                       |
| A code change doesn't show locally                       | Backend changes need a backend restart; frontend changes reload by themselves                                                                                                               |
| The domain address is refused                            | The company firewall must forward 182.76.82.101:**4000** to 172.16.1.159:**8444**, and the server must listen on 8444 (`HTTPS_PORT=8444`, `PUBLIC_PORT=4000`) |
| The website doesn't open from a PC                       | `Test-NetConnection 172.16.1.159 -Port 8444` must succeed. If not, IT needs to open the port                                                                                                |
| Browser certificate warning                              | Expected with the self-signed certificate: **Advanced → Continue**. A real certificate removes it ([DEPLOY_LINUX.md §6](docs/DEPLOY_LINUX.md#6-settings-etccatalogue-buildercatalogueconf)) |
| `deploy.cmd` says you're on another branch               | The server installs `main`. `git switch main` (commit or stash first), or `-Version <commit>` on purpose                                                                                   |
| `deploy.cmd` says changes aren't committed / pushed      | Commit and push first, or use `-Force` to deploy GitHub's version anyway                                                                                                                    |
| Deploy stops with _The backend does not answer_          | Its log is printed above the message. Fix and push, or go back with `deploy\deploy.cmd -Version <previous commit>`                                                                         |
| _Fatal error in launcher_ when starting the backend      | The project folder was moved after `.venv` was created. Delete `backend\.venv` and repeat the backend setup (§12.1)                                                                         |
| `git push` from a tool says _could not read Username_    | Push from your own terminal, where your GitHub login is saved                                                                                                                               |
| A variant's preview still shows an ordering table        | The backend is running older code: restart it. Variants never print ordering information                                                                                                    |
| A variant shows **needs update**                         | Its main product was approved again with changes it inherits. Management clicks **Approve & rebuild** (on the variant) or **Approve & rebuild all** (on the main product), or someone reopens it and sends it for review |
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
| **Reviewer**                      | Product owner (hardware, software, support…) an editor picks to check a datasheet; all picked reviewers must approve |
| **Management**                    | Can review everything; copied on every approval email                                                          |
| **Send for approval / submission** | An editor's request for review; the product is locked while it waits                                          |
| **Awaiting approval**             | Status while a submission is with its reviewers or management                                                                |
| **Changes requested**             | Status after it was sent back with comments                                                           |
| **Withdraw**                      | Take a submission back before it is reviewed                                                                   |
| **Approved / completed**          | Built and delivered, with "Approved by … on …". Locked until reopened                                      |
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
    V --> R["✅ Two-stage review,<br/>Dashboard, History"]
    R --> S7["⏳ Existing products<br/>→ awaiting approval"] --> S8["⏳ Server setup<br/>& release"]
```

| Step                     | Status  | What                                                                                                                                                                 |
| ------------------------ | ------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1–6                      | Done    | Roles · send for approval · review & request changes · approved-only downloads · approved by (IST) · emails · audit log pagination                                   |
| Variant datasheets       | Done    | V1 variants in the app · V2 inheritance markers · V3 pre-fill · no ordering on variants · V4 individual approval · V5 group approval · V6 main product changed → needs update · V7 batch rebuild + docs. Also: preview zoom, full-width pages |
| Two-stage review         | Done    | Reviewer role · reviewer picker · all reviewers then management · approvals kept on re-send · editing during review, one at a time · change reviewers, approve anyway · what changed since it was sent back · History page · Dashboard for everyone at Invendis |
| 7. Existing products     | Done | **Require a review for every datasheet** (Settings, admin): all become _Needs review_; current files stay downloadable until re-approved ([§3.17](#317-reviewing-every-existing-datasheet)). Replaces the plan below: | The 53 current products become _Awaiting approval_, with **one summary email per approver**. Decision pending: whether their current files stay downloadable until re-approved |
| 8. Server and release    | In progress | Done: `ADMIN_EMAILS`, the shared mailbox, Mail.Send, the certificate, Graph email tested. Left: deploy; tick reviewers and management in Settings; check Azure _Assignment required_ is off for the Dashboard; test the flow with `MAIL_REDIRECT_TO`, then remove it |

**IT:** the shared mailbox, Mail.Send, the certificate and the access policy are done (§4.5). For the Dashboard,
the enterprise application must not require user assignment. The domain `productportal.invendis.com`, the public
address (182.76.82.101:4000 → 172.16.1.159:8444) and the `*.invendis.com` certificate are in place.

**The bigger picture.** Datasheet Builder is intended to become the first module of a wider **product lifecycle
portal**: management shares a block diagram with the hardware team for a new product → hardware design →
design and development → manufacturing → datasheet prepared, sent for approval and approved, which closes the
product's lifecycle. The roles, approval and email machinery built here are designed to be reused for those stages.

```mermaid
flowchart LR
    BD["🏛️ Management<br/>block diagram"] --> HW["🔧 Hardware team"] --> DD["💻 Design &<br/>development"] --> MF["🏭 Manufacturing"] --> DS["📄 Datasheet<br/>(this app)"] --> AP["✅ Approved:<br/>lifecycle complete"]
```
