"""Automated order lifecycle simulator: placed -> confirmed -> preparing -> out_for_delivery -> delivered."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session

from backend.app.db.database import SessionLocal
from backend.app.models.commerce import Order, OrderEvent

TRANSITIONS: list[tuple[str, str, int, str]] = [
    ("placed", "confirmed", 8, "Restaurant accepted your order."),
    ("confirmed", "preparing", 12, "Kitchen is preparing your dishes."),
    ("preparing", "out_for_delivery", 15, "Delivery partner picked up your order and is on the way."),
    ("out_for_delivery", "delivered", 15, "Order delivered. Enjoy your meal!"),
]


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def advance_due_orders(db: Session, now: datetime | None = None) -> int:
    current_time = now or datetime.now(timezone.utc)
    updated_count = 0
    active_orders = (
        db.query(Order)
        .filter(Order.status.in_(["placed", "confirmed", "preparing", "out_for_delivery"]))
        .all()
    )
    for order in active_orders:
        for src, dst, delay_s, msg in TRANSITIONS:
            if order.status == src:
                if current_time - _ensure_utc(order.updated_at) >= timedelta(seconds=delay_s):
                    order.status = dst
                    order.updated_at = current_time
                    db.add(
                        OrderEvent(
                            order_id=order.id,
                            status=dst,
                            message=msg,
                            created_at=current_time,
                        )
                    )
                    updated_count += 1
                break
    if updated_count:
        db.commit()
    return updated_count


def advance_single_order(db: Session, order_id: str) -> Order | None:
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        return None
    for src, dst, _, msg in TRANSITIONS:
        if order.status == src:
            now = datetime.now(timezone.utc)
            order.status = dst
            order.updated_at = now
            db.add(OrderEvent(order_id=order.id, status=dst, message=msg, created_at=now))
            db.commit()
            db.refresh(order)
            return order
    return order


async def run_lifecycle_loop(poll_interval_s: float = 4.0) -> None:
    while True:
        try:
            db = SessionLocal()
            try:
                advance_due_orders(db)
            finally:
                db.close()
        except Exception:
            pass
        await asyncio.sleep(poll_interval_s)
