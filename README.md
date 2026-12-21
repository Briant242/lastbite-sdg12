# Last Bite (SDG 12)

Aplikasi penyelamatan makanan surplus: merchant menjual makanan dengan harga rescue, pembeli reservasi dan ambil dengan QR pass.

## Menjalankan (lokal)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py          # DB SQLite dibuat/dimigrasi otomatis, data demo di-seed
```

DB lama di `instance/lastbite.db` otomatis di-stamp dan dimigrasi (harga dikali 1000, kolom audit ditambah).

## Environment variable

| Variabel | Keterangan |
|---|---|
| `APP_ENV` | `production` mewajibkan `SECRET_KEY` dan mengaktifkan cookie Secure |
| `SECRET_KEY` | wajib di production |
| `DATABASE_URL` | Postgres/SQLite (`postgres://` otomatis diubah) |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | membuat akun admin saat start (production) |
| `SEED_DEMO` | `1`/`0`, default hanya aktif di non-production |

## Perintah

```bash
flask db upgrade                 # jalankan migrasi
flask seed                       # data demo
flask create-admin EMAIL PASSWORD
pip install -r requirements-dev.txt && pytest -q
```

## Aturan penting

- Status merchant: `pending→approved|rejected`, `approved→pending`, `rejected→pending`. Approved↔Rejected langsung dilarang; reject wajib alasan.
- Stok dikurangi atomik; order bisa dibatalkan/kedaluwarsa (24 jam) dan stok dikembalikan.
- Foto produk diubah ke WebP maks 800px dan disimpan di DB.
- Semua form memakai CSRF; logout via POST.

## Frontend (Tailwind, desain dari Google Stitch)

CSS sudah dikompilasi di `static/css/app.css` (di-commit), jadi Node **tidak** dibutuhkan untuk menjalankan app.
Jika mengubah class di template, build ulang:

```bash
cd frontend && npm install && npm run build
```

## Akun & alur mitra

- `/partner` — pilih "Daftar sebagai mitra" atau "Masuk sebagai mitra".
- `/merchant/register` — publik; tamu mengisi email, password, dan data toko. Status awal *pending*; setelah disetujui admin, login mitra langsung ke dashboard.
- `/account` — ganti nama, email (verifikasi password), password, nonaktifkan akun (bisa diaktifkan lagi dengan login), dan hapus permanen (persetujuan + ketik `HAPUS` + password).
- Migrasi `0003_user_is_active` menambah kolom `users.is_active` (`flask db upgrade`).

## Motion and guest mode

- Cross-document View Transitions (`@view-transition` in `frontend/input.css`): product image morph (card to detail), a sliding active-tab pill, and a soft page enter. Browsers without support navigate normally. `prefers-reduced-motion` disables all of it.
- Guests see a "Tamu · Masuk" pill and a dismissible strip. Pass/Profil tabs and "Buat QR Pass" open a bottom sheet (`partials/guest_sheet.html`) instead of redirecting; sign-in/sign-up keep `?next=`.
