# Last Bite — Flask + SQLAlchemy

Web app food rescue berbasis **Python (Flask)** dan **SQLAlchemy (SQLite)**.

## Cara Menjalankan

```bash
# 1. Buat & aktifkan virtual environment
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

# 2. Install dependency
pip install -r requirements.txt

# 3. Jalankan server (otomatis create tables & seed data)
python app.py
```

Buka `http://127.0.0.1:5000` di browser.

> Database SQLite tersimpan otomatis di `instance/lastbite.db`. Untuk pindah ke PostgreSQL/MySQL, cukup set environment variable `DATABASE_URL`.

## Akun Demo (dari `seed.py`)

| Role | Email | Password |
| :--- | :--- | :--- |
| Buyer | `buyer@lastbite.id` | `buyer123` |
| Vendor | `vendor@lastbite.id` | `vendor123` |
| Admin | `admin@lastbite.id` | `admin123` |

## Struktur Project

```text
app.py              # Flask app factory & entrypoint
config.py           # Konfigurasi SECRET_KEY & SQLALCHEMY_DATABASE_URI
models.py           # SQLAlchemy models (User, Merchant, Product, Order, OrderItem)
seed.py             # Seeder data awal (akun demo, merchant, produk, order LB-2048)
routes/
  __init__.py       # Helper session & decorator login_required / role_required
  auth.py           # Welcome, Sign Up, Sign In, Logout
  buyer.py          # Explore, Nearby, Detail, Cart, Order, QR Pass, Impact Profile
  vendor.py         # Register, Pending, Dashboard, Add Product, Stock/Toggle API, QR Scanner
  admin.py          # Partner Verification (filter tab, Approve/Reject)
templates/          # Template Jinja2
static/             # CSS modular (tokens/base/components/pages), JS, dan images
```
