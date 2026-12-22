# Last Bite (SDG 12)

A food-rescue app: stores sell surplus food at a lower price, buyers reserve it and collect it with a QR pass.

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

The SQLite database is created or migrated on start, and demo data is added outside production.
An existing `instance/lastbite.db` is upgraded in place. Back it up first.

## Environment variables

| Variable | Meaning |
|---|---|
| `APP_ENV` | `production` requires `SECRET_KEY`, turns on Secure cookies and trusts one proxy |
| `SECRET_KEY` | required in production |
| `DATABASE_URL` | PostgreSQL or SQLite (`postgres://` is converted) |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | creates the admin account at the first start; later starts leave its password alone |
| `SEED_DEMO` | `1` or `0`; on by default outside production |
| `APP_TIMEZONE` | timezone for pickup times, default `Asia/Jakarta` |

## Commands

```bash
flask db upgrade
flask seed
flask create-admin EMAIL      # asks for the password
pip install -r requirements-dev.txt && pytest -q
```

## Rules

- **Listings last one day.** A product can be reserved on the day it is listed, until its pickup end time.
  The vendor uses **Relist today** to list it again. In development the demo stores relist themselves.
- A buyer can hold at most **2 open reservations**. An unpicked reservation expires at the pickup end time
  and the stock returns.
- "Food saved" counts collected orders only.
- Store status: `pending → approved | rejected`, `approved → pending`, `rejected → pending`. Rejecting needs
  a reason. Sending an approved store back to pending cancels its open reservations, as does deactivating or
  deleting the vendor. A deleted store cannot be approved again.
- Password checks are limited to 5 failed attempts per account and address in 15 minutes. The counter is kept in
  memory, so it assumes one server process (as in `Procfile`).
- **Forgotten password:** an admin opens *Users*, creates a reset link (single use, 1 hour) and sends it to
  the person. No email service is used. Admin passwords are reset with `flask create-admin`.
- All forms use CSRF tokens. Uploaded photos are resized to WebP (longest side 1280 px) and stored in the database.

## Front end

The compiled CSS is in `static/css/app.css`, so Node is not needed to run the app.
After changing classes in templates or scripts, rebuild it:

```bash
cd frontend && npm install && npm run build
```

- One navigation (`templates/partials/nav.html`): a tab bar on phones, a top bar from 768 px.
- Loading states (`static/js/loading.js`): a shimmer behind images, a page skeleton when a page takes more
  than 200 ms, and a spinner on buttons while a form is being sent.
- Page transitions use cross-document View Transitions (a short fade). Only the tapped photo moves. Browsers without
  support, and users who prefer reduced motion, navigate normally.

## Deploy on PythonAnywhere

Set these in the WSGI file, above the line that imports the app, then press **Reload**:

```python
import os
os.environ["APP_ENV"] = "production"
os.environ["SECRET_KEY"] = "a long random text that is not in the code"
```

`instance/lastbite.db` holds all data. Back it up before an update and never replace it.
