# CampusPrint

QR-based printing and Xerox order management for a college campus.

Students register with their college **USN** (e.g. NN25MCA020), scan a QR code and place an order on one page: files, settings, shop and price. Shopkeepers handle each order with one button per step. Administrators manage shops (with their shopkeepers and QR codes), orders, students and complaints.

**Stack:** Django 5.1 · PostgreSQL 16 · Bootstrap 5 (self-hosted) · Celery + Redis · PyMuPDF · Docker · GitHub Actions

---

## Contents

1. [Quick start (Docker)](#quick-start-docker)
2. [Local development without Docker](#local-development-without-docker)
3. [How it works](#how-it-works)
4. [Project structure](#project-structure)
5. [Pricing rules](#pricing-rules)
6. [Security](#security)
7. [Production deployment](#production-deployment)
8. [Database migrations](#database-migrations)
9. [Backups](#backups)
10. [Tests and CI](#tests-and-ci)
11. [Adding an online payment gateway](#adding-an-online-payment-gateway)
12. [Design decisions and limits](#design-decisions-and-limits)

---

## Quick start (Docker)

```bash
cp .env.example .env
# Edit .env: set DJANGO_SECRET_KEY, POSTGRES_PASSWORD, DJANGO_ALLOWED_HOSTS, SITE_URL.
# For a local trial set DJANGO_DEBUG=1, DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1 and SITE_URL=http://localhost:8000

docker compose up --build -d
docker compose exec web python manage.py createsuperuser      # your administrator account
```

Open http://localhost:8000. Migrations run automatically when the `web` container starts.

Optional demo data (only when `DJANGO_DEBUG=1`):

```bash
docker compose exec -e DEMO_PASSWORD='choose-a-password' web python manage.py seed_demo
```

That creates `admin@campusprint.test`, `shop1@campusprint.test`, `shop2@campusprint.test` and `student@campusprint.test` with the password you chose, plus two shops with default rates.

## Local development without Docker

The quickest way to run CampusPrint while learning: no Docker and no database server needed.

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows   (Mac/Linux: source .venv/bin/activate)
pip install -r requirements.txt
```

Create a file named `.env` next to `manage.py`:

```
DJANGO_DEBUG=1
DEMO_PASSWORD=Demo@12345
```

```bash
python manage.py migrate         # creates db.sqlite3
python manage.py seed_demo       # sample shops + accounts (student USN NN25MCA020)
python manage.py runserver       # open http://127.0.0.1:8000
```

Without a `DATABASE_URL` line the app uses SQLite. Add `DATABASE_URL=postgres://user:pass@localhost:5432/campusprint` to use PostgreSQL, as in production. Redis is optional too: without `REDIS_URL`, background jobs run inline, and `python manage.py purge_documents` applies the file-retention policy by hand.

---

## How it works

### Order lifecycle (kept short on purpose)

```
New ──► Printing ──► Ready ──► Collected
 │          │
 ├──────────┴──► Rejected   (by the shop, with a reason)
 └──► Cancelled             (by the student, only while still New)
```

* **The price the student sees when sending the order is the price.** It's recalculated on the server from the shop's rates, so there's no quotation or confirmation step. If something is different (for example extra pages), the shop can change the price with a reason, and the student is notified.
* **Shopkeeper: one button per order, right in the list:** *Start printing → Ready → Collected*. Every file has a download link and a one-line summary such as "12 pages · 2 copies · Colour pages 1 · Double-sided", so the shop rarely needs to open an order. Marking a cash order *Collected* also records the payment.
* All status changes go through `orders/services.py`. That module checks the allowed steps and who is acting, and locks the row so a double click can't apply a step twice. It also records history and sends notifications. Students are told when printing starts, when the order is ready, about rejections and about price changes. Shops are told about new and cancelled orders.
* Pages refresh their status automatically (polling).

### Student flow (one page)

1. **Files:** tap or drag to upload, with a progress bar and previews.
2. **How to print:** copies, one side or both, and *Black & white / Colour / Mixed* (Mixed asks which pages are colour). Page range, paper size, binding and a note for the shop are under "More options". These settings apply to every file in the order.
3. **Choose a shop:** each shop shows the **live price** for the current options, its queue, and an approximate wait time when there's enough history. Then **Send order · ₹64.00**.

Choices are remembered if the page reloads (for example after adding another file).

### Students and USN

Each student account is tied to a unique **USN** (University Seat Number). It's checked against `USN_PATTERN` (default: 2 letters, 2 digits, 2–4 letters, 3 digits, e.g. `NN25MCA020`, `NN26BA090`), stored in capitals, and shown next to the student's name everywhere. Shopkeepers and admins can search orders by USN. If your college uses a different format, change `USN_PATTERN` in `.env`.

### QR codes

* **Campus QR** points to `/` (the landing page), where students choose any shop.
* **Shop QR** points to `/s/<token>/`, which opens the order page with that shop preselected. Tokens are random 128-bit values and can be regenerated; old printed codes then stop working.
* Admin → Shops → QR shows each code and offers PNG download and a printable poster. The Campus QR button is on the overview page.

### Turnaround estimate

The approximate waiting time is the **median time from Confirmed to Ready across at least 5 orders from the last 30 days**. With fewer data points nothing is shown, so the app never invents an estimate. It is always labelled "approx.".

---

## Project structure

```
config/            settings, URLs, Celery app
accounts/          custom User (email login, role), Student/Shopkeeper profiles, role decorators
shops/             Shop model, QR generation, shopkeeper portal URLs
pricing/           ShopPricing model + pricing engine (services.py)
documents/         Document model, upload validation, secure download/preview, retention
orders/            PrintOrder, PrintSettings, PageInstruction, Quotation (price changes), StatusHistory, Complaint,
                   page-range parser, order services (state machine), student + shopkeeper views, API
payments/          Payment, PaymentTransaction ledger, gateway interface, webhook
notifications/     in-app notifications, optional email via Celery
dashboard/         landing page, role routing, student home, admin portal, error pages, seed_demo
templates/         base layout, components/, one folder per portal
static/            app.css (design system), app.js (progressive enhancement), vendor/ (Bootstrap, Lucide, Inter)
docker/            container entrypoint
```

Business logic lives in `services.py` / `pagespec.py` / `retention.py` modules. Views only parse input and call those functions.

## Pricing rules

Implemented in `pricing/services.py` and covered by `pricing/tests/`.

* Prices are **per printed side** on A4. Each selected page is charged **once per copy**, at either the colour rate or the B&W rate, never both.
* **Double-sided** uses the shop's per-side duplex rate when set, otherwise the single-sided rate. It reduces the sheet count (`ceil(pages / 2)`), not the number of sides charged.
* **Paper size** multiplies the page rates (A3 defaults to ×2).
* **Binding** (stapling or spiral) is charged once per copy of each document. The **service charge** is charged once per order.
* Amounts are `Decimal`s rounded half-up to 0.01.
* The estimate is always recomputed on the server when an order is sent. Prices sent by the browser are never trusted.

Example: 45-page report, page 1 in colour, 2 copies, stapled, at ₹2 B&W / ₹10 colour / ₹2 stapling:
`(1×10 + 44×2) × 2 + 2×2 = ₹200.00`

## Security

* Passwords are hashed by Django (PBKDF2) and checked by Django's password validators. Students log in with their USN or email; staff use email.
* CSRF protection covers all forms. Every state-changing action is a POST.
* **Role-based access:** decorators `student_required`, `shopkeeper_required` and `admin_required`. Wrong role → 403.
* **Order and document isolation:**
  * Students see only their own orders and files.
  * Shopkeepers see only orders of their own shop, and never drafts.
  * Administrators see order details but **cannot open student files**.
  * Inaccessible objects return 404, so nobody can probe which order numbers or files exist.
* **Private storage:** uploads go to `PRIVATE_MEDIA_ROOT`, which is outside any web-served directory. Files get random UUID names and are streamed only through permission-checked views, with `Cache-Control: private, no-store` and `nosniff`.
* **Upload validation:** checks the extension, file size, empty files and incomplete uploads. It also checks the real content: the PDF signature and that PyMuPDF can open the file; Pillow verifies images and the image format must match the extension. Password-protected PDFs and decompression bombs are rejected. Duplicate files within one order are rejected.
* **Retention:** files are deleted `DOCUMENT_RETENTION_DAYS` after an order is closed. Abandoned drafts are removed after `ORPHAN_UPLOAD_HOURS`. Celery beat runs this hourly.
* When `DEBUG` is off: HTTPS redirect, HSTS, secure cookies and proxy SSL header support are enabled. Secrets come only from environment variables, and the app refuses to start without `DJANGO_SECRET_KEY`.
* **Errors:** friendly 403/404/500 pages; internal errors are logged, never shown. Redirect targets (`next`, `back`) are checked so they can't send users off-site.

## Production deployment

1. Provision a server with Docker. Point DNS (for example `print.yourcollege.edu`) at it.
2. `cp .env.example .env` and set real values: a long random `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`, host names, `SITE_URL` (this is what the QR codes encode, so set it before printing them), `POSTGRES_PASSWORD`, and SMTP settings if you enable emails.
3. `docker compose up --build -d`, then `docker compose exec web python manage.py createsuperuser`.
4. Put an HTTPS reverse proxy in front of port 8000. With Caddy (automatic certificates):

   ```
   print.yourcollege.edu {
       reverse_proxy 127.0.0.1:8000
       request_body {
           max_size 25MB
       }
   }
   ```

   With nginx, set `client_max_body_size 25m;` and forward `X-Forwarded-Proto`.
5. Log in as the administrator: add shops → add a shopkeeper for each → print each shop's QR poster plus the campus QR. Shopkeepers should review their prices before going live.

Static files are served by WhiteNoise with hashed names. Logs go to stdout (`docker compose logs -f web worker`); set `LOG_LEVEL` to tune them.

## Database migrations

```bash
docker compose exec web python manage.py migrate              # runs automatically on web start, too
python manage.py makemigrations                               # after changing models (development)
python manage.py makemigrations --check --dry-run             # CI fails if a migration is missing
```

Deploy new versions with `git pull && docker compose up --build -d`. The web container migrates before it starts serving.

## Backups

* **Database (nightly, keep 14+ days):**
  `docker compose exec -T db pg_dump -U campusprint -Fc campusprint > backup-$(date +%F).dump`
  Restore with `pg_restore -U campusprint -d campusprint --clean backup.dump`.
* **Uploaded files** (`private_media` volume) are short-lived because of the retention policy. Backing them up is optional; if you do, encrypt the copy, since these are students' private documents.
* Store backups off the server and test a restore at least once a term.
* Keep `.env` in a password manager or secret store, not in Git.

## Tests and CI

```bash
python manage.py test            # 80 tests (SQLite locally; CI runs them on PostgreSQL)
```

The tests cover the pricing engine, page-range parsing, the order flow and its one-click shop actions, live prices, duplicate submission, cancellation rules, price changes, upload validation (fake, empty, mismatched or encrypted files and size limits), document access isolation between students, shops and admins, the retention purge, uncollected-order reminders, QR tokens, role routing and online-payment verification.

`.github/workflows/ci.yml` runs migrations-check, `manage.py check` and the test suite against a PostgreSQL 16 service on every push and pull request, then builds the Docker image.

## Adding an online payment gateway

Online payment is designed in but **switched off**: students see only "Cash at collection" until a gateway is configured.

1. Subclass `payments.gateways.BaseGateway`:
   * `create_checkout()` returns a redirect URL and the gateway's reference.
   * `verify_callback()` must verify the gateway's signature or query its API **on the server**.
2. Set `PAYMENT_GATEWAY=yourapp.gateways.RazorpayGateway`.
3. Point the gateway's webhook at `/payments/webhook/`.

A payment becomes **Paid** only through `apply_gateway_result()`, after successful verification and only if the verified amount equals the amount due. Each attempt is recorded in `PaymentTransaction`. `payments/tests/` shows the expected behaviour with a fake gateway.

## Design decisions and limits

* **Polling instead of WebSockets.** Updates come from light polling of small JSON endpoints, as the spec allowed. This avoids running Django Channels and an ASGI server for what is a low-frequency workflow. If you need it later, Channels can push the same events that `notifications.services.notify()` already produces.
* **The `Draft` status is internal.** It is the order being built on the order page. Drafts are invisible to shops and admins and are cleaned up automatically.
* **One set of print options per order** keeps the form short. Page range and colour pages are still per file, because page numbers differ between files.
* **No automatic printing or file modification**, as required for the first version.
* **Self-hosted front-end assets** (Bootstrap 5.3.3, Lucide 0.460, Inter). The site works on campus networks that block CDNs.
