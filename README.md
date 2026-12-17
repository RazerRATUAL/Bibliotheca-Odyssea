# Bibliotheca Odyssea — Full-Stack Implementation

A modular client-server web application built with **Django 5**, **PostgreSQL 16**, **Bootstrap 5.3 + Google Stitch Design System**, **Three.js (WebGL)**, **Blender `.glb`**, and **openpyxl / xlrd** Excel integration.

## Key Features
- **4-Role Access Control (RBAC)**: Guest (read-only catalog view, registration & email verification), Registered User (search, 3D location, borrow/return max 1 active book), Library Manager (inventory CRUD, borrowing monitor, Excel import/export, legacy loan reconciliation), Administrator (account approval/rejection, role management, 3D spatial mapping, Django Admin).
- **Relational Integrity (No Due Dates)**: PostgreSQL partial unique constraints enforce at most **one `ACTIVE` borrowing per user** and **one `ACTIVE` borrowing per book**, with `@transaction.atomic` + `select_for_update()`.
- **Excel Import & Two-Way Sync**: Direct ingestion of `Database/biblioteca.xls` (`.xls` via `xlrd` and `.xlsx` via `openpyxl`), dry-run diff preview, idempotent re-imports, and `.xlsx` catalog export.
- **Interactive 3D Library (Three.js + Blender `.glb`)**: Search-to-3D shelf highlighting, Slide 5 `TARGET SHELF` HUD overlay, clickable shelf drawer, Admin 3D coordinate mapping (`Mod Mapare 3D`), starter `.glb` generator, and 2D SVG fallback.
- **Asistent Cărți AI (Hybrid Catalog RAG + Live Web)**: Floating chat drawer matching the Google Stitch design that answers questions about book locations, authors, recommendations, statistics, and borrowing rules using the live database plus **free zero-key Wikipedia RO/EN, Open Library, and DuckDuckGo** lookups with one-click Google Search links (and optional `GEMINI_API_KEY` or local `OLLAMA_URL` synthesis).

---

## Quick Start (Local Development `.venv`)

```bash
cd Cod_proiect
.venv/bin/python manage.py migrate
.venv/bin/python manage.py import_excel "../Database/biblioteca.xls"
.venv/bin/python manage.py enrich_catalog
.venv/bin/python manage.py generate_starter_glb
.venv/bin/python manage.py seed_demo_users
.venv/bin/python manage.py runserver
```

Open **http://127.0.0.1:8000/** in your browser.

---

## Production / PostgreSQL 16 (Docker Compose)

1. Copy `.env.example` to `.env` and update `SECRET_KEY` and `POSTGRES_PASSWORD`.
2. Build and start **PostgreSQL 16 + Django (Gunicorn)**:
   ```bash
   cd Cod_proiect
   docker compose up --build -d
   ```
3. Import the real library catalog and seed demo accounts inside the `web` container:
   ```bash
   docker compose exec web python manage.py import_excel /data/biblioteca.xls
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
| `pending_guest` | `Guest1234!` | Registered User | `PENDING` (for testing admin approval) |

---

## Uploading Custom Blender `.glb` Room Models

1. In **Blender**, export each room as **glTF 2.0 Binary (`.glb`)** with `+Y Up`, metric scale, and shelf meshes named `SHELF_<CODE>` (e.g., `SHELF_40_JOS`).
2. Log in as `admin`, navigate to **Administrare (`/accounts/manage/`)** or **Django Admin (`/admin/`)**, and upload the `.glb` file to the corresponding `Room`.
3. Open **Explorează 3D (`/explore-3d/`)** and enable **Mod Mapare 3D** to fine-tune `(X, Y, Z)` shelf coordinates and `mesh_name` bindings.

---

## Running Automated Tests

```bash
cd Cod_proiect
.venv/bin/python manage.py test apps --verbosity=2
```
