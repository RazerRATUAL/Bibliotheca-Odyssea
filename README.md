<div align="center">

# Bibliotheca Odyssea

**Find the book. See the shelf. Track the journey.**

*A full-stack digital library platform pairing a relational Django + PostgreSQL catalog, an interactive Three.js 3D digital twin of physical rooms, two-way Excel synchronization, printable QR shelf labels, and a live Catalog-RAG AI assistant.*

[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-5.2-092E20?style=for-the-badge&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Three.js](https://img.shields.io/badge/Three.js-WebGL_3D-000000?style=for-the-badge&logo=threedotjs&logoColor=white)](https://threejs.org/)
[![Bootstrap](https://img.shields.io/badge/Bootstrap-5.3-7952B3?style=for-the-badge&logo=bootstrap&logoColor=white)](https://getbootstrap.com/)
[![GSAP](https://img.shields.io/badge/GSAP_%2B_Lenis-Motion-88CE02?style=for-the-badge&logo=greensock&logoColor=white)](https://gsap.com/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://www.docker.com/)
[![Tests](https://img.shields.io/badge/Tests-49_Passing-15803D?style=for-the-badge)](#automated-testing)

<br />

<img src="docs/preview.png" alt="Bibliotheca Odyssea — Catalog Preview" width="900" />

</div>

---

## Tech Stack

| Layer | Technologies | Purpose |
|---|---|---|
| **Backend** | Python 3.12+, Django 5.2, Django ORM, Django Admin, Gunicorn | MVC/MVT business logic, RBAC, atomic borrowing transactions, REST JSON APIs |
| **Database** | PostgreSQL 16, `psycopg[binary]` | UUID primary keys across all 6 entities, partial unique constraints, transactional row locking (`select_for_update`) |
| **Frontend & Motion** | HTML5, CSS3 (Liquid Glass + Light/Dark Mode), Bootstrap 5.3, GSAP 3.12 + ScrollTrigger, Lenis 1.1 | Editorial typography (`Plus Jakarta Sans`, `Instrument Serif`, `Inter`, `JetBrains Mono`), smooth inertia scroll, live search autocomplete |
| **3D Digital Twin** | Three.js (`GLTFLoader`, `OrbitControls`), Blender (`.glb`) | Studio-lit architectural bookcases with hardcover spines, camera fly-to, shelf highlighting, Admin 3D coordinate mapper, 2D SVG fallback |
| **Data & Utilities** | `openpyxl`, `xlrd`, `segno`, `Pillow`, `WhiteNoise`, `requests` | Dual-engine `.xls`/`.xlsx` import & export, UTF-8 CSV export, printable A4 SVG QR shelf labels, cover caching, static asset serving |
| **AI & Knowledge** | Hybrid Catalog RAG + Wikipedia RO/EN, Open Library, DuckDuckGo | Typo-tolerant book & author assistant with zero-key live web lookup + optional `GEMINI_API_KEY` or local `OLLAMA_URL` synthesis |
| **Deployment** | Docker, Docker Compose, `.env` configuration | Portable containerized runtime (`web` + `db` PostgreSQL 16 with healthchecks and persistent media volumes) |

---

## Key Features

- **4-Role Access Control (RBAC)**:
  - **Guest**: Read-only catalog browsing, self-registration (`PENDING`), and signed email verification.
  - **Registered User**: Full search & category filtering, live autocomplete, interactive 3D shelf location, and borrowing/returning (max 1 active loan).
  - **Library Manager**: Book CRUD, metadata enrichment, Excel/CSV import & export, borrowing monitor, printable QR shelf labels, and legacy Excel loan reconciliation.
  - **Administrator**: Pending account approval/rejection, role management, Room & Shelf CRUD, `.glb` uploads, 3D spatial mapping, and `ActivityLog` audit trail.
- **Strict Relational Integrity (No Due Dates)**: PostgreSQL partial unique constraints enforce **at most 1 `ACTIVE` borrowing per user** and **at most 1 `ACTIVE` borrowing per book**, with `@transaction.atomic` + `select_for_update()` preventing race conditions.
- **Excel Import & Two-Way Sync**: Idempotent ingestion of legacy `.xls` (`xlrd`) and modern `.xlsx` (`openpyxl`) workbooks with dry-run diff preview, shelf code normalization, legacy loan tracking, and `.xlsx` / UTF-8-BOM `.csv` export.
- **Interactive 3D Library & QR Labels**: Search-to-3D shelf highlighting, Slide 5 `TARGET SHELF` HUD overlay, clickable shelf book drawer, Admin `Mod Mapare 3D` coordinate editor, starter `.glb` generator, and printable A4 QR shelf labels (`/explore-3d/labels/`).
- **Asistent Cărți AI**: Floating Liquid Glass chat drawer with fuzzy typo matching (`difflib`), real-time catalog & shelf lookups, borrowing rules, recommendations, and live Wikipedia / Open Library / DuckDuckGo summaries without requiring an API key.

---

## Architecture & Design Diagrams

### 1. System Architecture

```mermaid
flowchart TB
    subgraph Presentation["Presentation Layer"]
        UI["Django Templates + Bootstrap 5.3 + Liquid Glass CSS"]
        Motion["GSAP 3.12 + Lenis Smooth Scroll + AI Chat Drawer"]
        Three["Three.js WebGL 3D Viewer + Admin Shelf Mapper"]
    end

    subgraph Application["Application Layer (5 Django Apps)"]
        Accounts["apps/accounts (Auth, Approval, RBAC, ActivityLog)"]
        Catalog["apps/catalog (Search, CRUD, AI Assistant, Metadata)"]
        Spatial["apps/spatial (Rooms, Shelves, 3D Layout API, QR Labels)"]
        Borrowing["apps/borrowing (Atomic Borrow/Return, Legacy Reconcile)"]
        Importer["apps/importer (xlrd + openpyxl Sync, CSV Export)"]
    end

    subgraph Integration["Data & Persistence"]
        PG[("PostgreSQL 16 (6 UUID Tables)")]
        Excel["Legacy .xls / .xlsx Workbooks"]
        GLB["Blender .glb Room Models & Covers"]
        WebAPI["Wikipedia RO/EN + Open Library + DuckDuckGo"]
    end

    UI --> Accounts & Catalog & Borrowing & Importer
    Motion --> Catalog
    Three --> Spatial
    Accounts & Catalog & Spatial & Borrowing & Importer --> PG
    Importer --> Excel
    Spatial --> GLB
    Catalog --> WebAPI
```

### 2. Relational Database Schema

> **Constraints enforced at DB level**: Unique `username` & `email` · Unique `(room_id, shelf_code)` · At most **1 `ACTIVE` borrowing per user** · At most **1 `ACTIVE` borrowing per book** · **No `due_date` field**.

```mermaid
erDiagram
    USER_ACCOUNT ||--o{ BORROWING_RECORD : "creates (0..*)"
    USER_ACCOUNT ||--o{ ACTIVITY_LOG : "generates (0..*)"
    ROOM ||--o{ SHELF : "contains (1..*)"
    SHELF ||--o{ BOOK : "stores (0..*)"
    BOOK ||--o{ BORROWING_RECORD : "has history (0..*)"

    USER_ACCOUNT {
        uuid id PK
        varchar username UK
        varchar email UK
        varchar role
        varchar account_status
        boolean email_verified
        timestamp date_joined
    }
    ROOM {
        uuid id PK
        varchar name UK
        varchar slug UK
        varchar excel_sheet_name
        varchar model_3d_url
    }
    SHELF {
        uuid id PK
        uuid room_id FK
        varchar shelf_code
        decimal position_x
        decimal position_y
        decimal position_z
        varchar mesh_name
    }
    BOOK {
        uuid id PK
        uuid shelf_id FK
        varchar title
        varchar author
        varchar isbn
        varchar category
        integer publication_year
        varchar status
        varchar legacy_loan_note
    }
    BORROWING_RECORD {
        uuid id PK
        uuid user_id FK
        uuid book_id FK
        timestamp borrow_date
        timestamp return_date "NULL"
        varchar status
    }
    ACTIVITY_LOG {
        uuid id PK
        uuid user_id FK
        varchar action
        timestamp timestamp
        text details
    }
```

### 3. Search, 3D Location & Borrowing Flow

```mermaid
sequenceDiagram
    actor Reader as Registered User
    participant UI as Django UI / Three.js
    participant Cat as Catalog & Spatial API
    participant Bor as BorrowingService
    participant DB as PostgreSQL

    Reader->>UI: Search book & click "3D"
    UI->>Cat: GET /api/books/{id}/location/
    Cat->>DB: Query Book + Shelf + Room (.glb URL & X/Y/Z)
    DB-->>Cat: Location payload
    Cat-->>UI: JSON {book, shelf, room}
    UI->>Reader: Fly camera to shelf, highlight & show HUD

    Reader->>UI: Click "Împrumută"
    UI->>Bor: POST /borrowing/borrow/{book_id}/
    Bor->>DB: SELECT FOR UPDATE (User ACTIVE? Book AVAILABLE? 0 active loans?)
    DB-->>Bor: Validated -> Create BorrowingRecord(ACTIVE) & Book(BORROWED)
    Bor-->>UI: Confirmation ("Împrumutat din DD.MM.YYYY")
```

---

## Roles & Access Rights

| Capability | Guest | Registered User | Library Manager | Administrator |
|---|:---:|:---:|:---:|:---:|
| Register (`PENDING`) & Verify Email | Yes | — | — | — |
| Browse Read-Only Book List | Yes | Yes | Yes | Yes |
| Search, Filter, Autocomplete & AI Assistant | — *(basic AI)* | Yes | Yes | Yes |
| Explore 3D Library & Locate Shelf | — | Yes | Yes | Yes |
| Borrow (max 1) & Return Own Book | — | Yes | Yes | Yes |
| Manage Books, Metadata & Excel/CSV Sync | — | — | Yes | Yes |
| Print QR Shelf Labels (`/explore-3d/labels/`) | — | — | Yes | Yes |
| Approve Accounts, Roles & 3D Shelf Mapping | — | — | — | Yes |

---

## Project Structure

```text
Cod_proiect/
├── manage.py
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── config/
│   ├── urls.py
│   └── settings/          # base.py, dev.py, prod.py
├── apps/
│   ├── accounts/          # UserAccount, ActivityLog, AuthService, RBAC, Manage console
│   ├── catalog/           # Book, CatalogService, MetadataEnrichment, AI Assistant, enrich_catalog
│   ├── spatial/           # Room, Shelf, SpatialService, QR labels, generate_starter_glb
│   ├── borrowing/         # BorrowingRecord, atomic BorrowingService, Tracker views
│   └── importer/          # ExcelImportService (.xls/.xlsx), ExcelExportService, CSV export
├── templates/             # Bootstrap 5 + Liquid Glass templates (Light & Dark mode)
└── static/
    ├── css/stitch.css     # Editorial Liquid Glass design system + Light/Dark tokens
    └── js/                # motion.js (GSAP+Lenis), three_viewer.js, shelf_mapper.js, ai_assistant.js, catalog_ui.js
```

---

## Quick Start

### Option 1: Local Development (`.venv`)

```bash
cd Cod_proiect
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

.venv/bin/python manage.py migrate
.venv/bin/python manage.py import_excel "../Database/biblioteca.xls"
.venv/bin/python manage.py enrich_catalog
.venv/bin/python manage.py generate_starter_glb
.venv/bin/python manage.py seed_demo_users
.venv/bin/python manage.py runserver
```

Open **http://127.0.0.1:8000/** in your browser.

### Option 2: Production Stack with PostgreSQL 16 (Docker Compose)

1. Copy `.env.example` to `.env` and set `SECRET_KEY` and `POSTGRES_PASSWORD`.
2. Build and start **PostgreSQL 16 + Django (Gunicorn)**:
   ```bash
   cd Cod_proiect
   docker compose up --build -d
   ```
3. Import the library catalog, enrich metadata, and seed demo accounts:
   ```bash
   docker compose exec web python manage.py import_excel /data/biblioteca.xls
   docker compose exec web python manage.py enrich_catalog
   docker compose exec web python manage.py generate_starter_glb
   docker compose exec web python manage.py seed_demo_users
   ```

---

## Demo Accounts (`seed_demo_users`)

| Username | Password | Role | Status |
|---|---|---|---|
| `admin` | `Admin1234!` | Administrator | `ACTIVE` |
| `manager` | `Manager1234!` | Library Manager | `ACTIVE` |
| `alex` | `Reader1234!` | Registered User | `ACTIVE` |
| `pending_guest` | `Guest1234!` | Registered User | `PENDING` *(for testing admin approval)* |

---

## Custom Blender `.glb` Models & Printable QR Shelf Labels

- **Blender `.glb` Rooms**: Export each room as **glTF 2.0 Binary (`.glb`)** (`+Y Up`, metric scale, shelf meshes named `SHELF_<CODE>`, e.g., `SHELF_40_JOS`). Upload via **Administrare (`/accounts/manage/`)** or **Django Admin (`/admin/`)**, then fine-tune coordinates with **Mod Mapare 3D** inside `/explore-3d/`.
- **QR Shelf Labels**: Managers and Administrators can open **`/explore-3d/labels/`** to filter by room and print A4 QR code shelf stickers that link directly to each shelf in the 3D viewer.

---

## Automated Testing

```bash
cd Cod_proiect
.venv/bin/python manage.py test apps --verbosity=2
```

Runs **49 automated tests** covering account registration/approval, RBAC, PostgreSQL borrowing constraints, Excel `.xls`/`.xlsx` import & export, metadata enrichment, AI assistant & web fallback, 3D spatial APIs, `.glb` generation, and QR shelf labels.
