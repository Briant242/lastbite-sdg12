"""Logika bisnis yang harus atomik & konsisten (status merchant, order, stok)."""
from datetime import timedelta

from flask import current_app
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from models import Merchant, Order, OrderItem, Product, User, db, new_order_code, utcnow


class ServiceError(Exception):
    """Pesan aman untuk ditampilkan ke user."""


# ---------------------------------------------------------------------------
# Verifikasi merchant: state machine
#   pending  -> approved | rejected
#   approved -> pending  (revoke / tinjau ulang)
#   rejected -> pending  (reopen)
# approved <-> rejected TIDAK boleh langsung; harus lewat pending.
# ---------------------------------------------------------------------------
MERCHANT_TRANSITIONS = {
    "pending": {"approved", "rejected"},
    "approved": {"pending"},
    "rejected": {"pending"},
}


def transition_merchant(merchant_id: int, new_status: str, admin_id: int, reason: str | None = None) -> Merchant:
    merchant = db.session.get(Merchant, merchant_id)
    if merchant is None:
        raise ServiceError("Merchant tidak ditemukan.")
    old = merchant.status
    if new_status not in MERCHANT_TRANSITIONS.get(old, set()):
        raise ServiceError(f"Tidak bisa mengubah status dari '{old}' ke '{new_status}'.")
    reason = (reason or "").strip()[:255] or None
    if new_status == "rejected" and not reason:
        raise ServiceError("Alasan penolakan wajib diisi.")

    # UPDATE bersyarat: jika admin lain sudah mengubah status duluan, rowcount = 0
    result = db.session.execute(
        update(Merchant)
        .where(Merchant.id == merchant_id, Merchant.status == old)
        .values(
            status=new_status,
            reviewed_by_id=admin_id,
            reviewed_at=utcnow(),
            rejection_reason=reason if new_status == "rejected" else None,
        )
    )
    if result.rowcount != 1:
        db.session.rollback()
        raise ServiceError("Status merchant sudah diubah admin lain. Muat ulang halaman.")
    db.session.commit()
    db.session.refresh(merchant)
    return merchant


# ---------------------------------------------------------------------------
# Order
# ---------------------------------------------------------------------------
def place_order(buyer_id: int, cart: dict) -> Order:
    """Buat order dari cart. Semua-atau-tidak-sama-sekali; stok dikurangi atomik."""
    wanted: list[tuple[Product, int]] = []
    for pid_str, qty in cart.items():
        try:
            product = db.session.get(Product, int(pid_str))
            qty = int(qty)
        except (TypeError, ValueError):
            continue
        if product is None or qty < 1:
            continue
        if not product.is_available:
            raise ServiceError(f"'{product.name}' sudah tidak tersedia. Hapus dari tas reservasi.")
        wanted.append((product, qty))

    if not wanted:
        raise ServiceError("Tas reservasi kosong atau item sudah tidak tersedia.")
    if len({p.merchant_id for p, _ in wanted}) > 1:
        raise ServiceError("Satu reservasi hanya boleh dari satu toko. Selesaikan atau kosongkan tas dulu.")

    merchant_id = wanted[0][0].merchant_id
    for _ in range(5):  # retry jika order_code kebetulan bentrok
        order = Order(
            order_code=new_order_code(), buyer_id=buyer_id, merchant_id=merchant_id,
            total_price=0, total_saved=0, total_weight_kg=0.0, status="reserved",
        )
        db.session.add(order)
        try:
            db.session.flush()
            break
        except IntegrityError:
            db.session.rollback()
    else:
        raise ServiceError("Gagal membuat kode order. Coba lagi.")

    total_price = total_saved = 0
    total_weight = 0.0
    for product, qty in wanted:
        # Pengurangan stok atomik: gagal bila stok sudah diambil pembeli lain
        res = db.session.execute(
            update(Product)
            .where(Product.id == product.id, Product.stock_qty >= qty, Product.is_active.is_(True))
            .values(stock_qty=Product.stock_qty - qty)
        )
        if res.rowcount != 1:
            db.session.rollback()
            raise ServiceError(f"Stok '{product.name}' tidak cukup (baru saja habis/berkurang).")
        db.session.add(OrderItem(
            order_id=order.id, product_id=product.id, product_name=product.name, quantity=qty,
            unit_price=product.rescue_price, unit_original_price=product.original_price,
            unit_weight_kg=product.weight_kg,
        ))
        total_price += product.rescue_price * qty
        total_saved += (product.original_price - product.rescue_price) * qty
        total_weight += product.weight_kg * qty

    order.total_price = total_price
    order.total_saved = total_saved
    order.total_weight_kg = round(total_weight, 2)
    db.session.commit()
    return order


def _close_order(order_id: int, new_status: str, restock: bool, merchant_id: int | None = None,
                 buyer_id: int | None = None) -> bool:
    """Ubah reserved -> completed/cancelled/expired secara atomik. True jika berhasil."""
    cond = [Order.id == order_id, Order.status == "reserved"]
    if merchant_id is not None:
        cond.append(Order.merchant_id == merchant_id)
    if buyer_id is not None:
        cond.append(Order.buyer_id == buyer_id)
    values = {"status": new_status}
    values["completed_at" if new_status == "completed" else "cancelled_at"] = utcnow()
    res = db.session.execute(update(Order).where(*cond).values(**values))
    if res.rowcount != 1:
        db.session.rollback()
        return False
    if restock:
        for item in db.session.query(OrderItem).filter_by(order_id=order_id).all():
            db.session.execute(
                update(Product).where(Product.id == item.product_id)
                .values(stock_qty=Product.stock_qty + item.quantity)
            )
    db.session.commit()
    return True


def complete_order(order: Order, merchant_id: int) -> bool:
    return _close_order(order.id, "completed", restock=False, merchant_id=merchant_id)


def cancel_order(order: Order, *, merchant_id: int | None = None, buyer_id: int | None = None) -> bool:
    return _close_order(order.id, "cancelled", restock=True, merchant_id=merchant_id, buyer_id=buyer_id)


def expire_stale_orders() -> int:
    """Order 'reserved' yang lewat batas waktu dikembalikan stoknya. Dipanggil saat halaman order dibuka."""
    hours = current_app.config.get("ORDER_EXPIRY_HOURS", 24)
    cutoff = utcnow() - timedelta(hours=hours)
    stale = db.session.query(Order.id).filter(Order.status == "reserved", Order.created_at < cutoff).all()
    return sum(1 for (oid,) in stale if _close_order(oid, "expired", restock=True))


# ------------------------------------------------------------------ hapus akun
def delete_account(user: User) -> None:
    """Hapus akun secara permanen (tidak bisa dipulihkan).

    - Reservasi aktif dibatalkan dulu (stok kembali ke toko).
    - Pembeli: semua riwayat pesanannya ikut dihapus, lalu barisnya dihapus.
    - Mitra: toko yang belum punya riwayat order ikut dihapus. Toko yang sudah punya riwayat
      order dari pembeli lain dianonimkan (tanpa pemilik, produk dimatikan, foto dihapus) agar
      riwayat pembeli lain tidak rusak.
    """
    uid = user.id
    merchant = user.merchant

    # 1) reservasi aktif -> batalkan agar stok kembali
    mine = Order.query.filter_by(buyer_id=uid, status="reserved").all()
    if merchant is not None:
        mine += Order.query.filter_by(merchant_id=merchant.id, status="reserved").all()
    for order in mine:
        _close_order(order.id, "cancelled", restock=True)
    db.session.expire_all()

    # 2) riwayat pesanan milik user sebagai pembeli
    for order in Order.query.filter_by(buyer_id=uid).all():
        db.session.delete(order)  # items ikut (cascade)
    db.session.flush()

    # 3) toko
    merchant = db.session.get(Merchant, merchant.id) if merchant is not None else None
    if merchant is not None:
        if Order.query.filter_by(merchant_id=merchant.id).count() == 0:
            db.session.delete(merchant)  # produk ikut (cascade)
        else:
            merchant.owner_id = None
            merchant.business_email = f"deleted-{merchant.id}@deleted.invalid"
            merchant.status = "rejected"
            merchant.rejection_reason = "Akun mitra telah dihapus"
            for p in merchant.products:
                p.is_active = False
                p.stock_qty = 0
                p.image_data = None
                p.image_hash = None
    db.session.flush()

    # 4) tinjauan admin yang menunjuk user ini (jika ada) dilepas
    Merchant.query.filter_by(reviewed_by_id=uid).update({"reviewed_by_id": None})
    db.session.delete(db.session.get(User, uid))
    db.session.commit()
