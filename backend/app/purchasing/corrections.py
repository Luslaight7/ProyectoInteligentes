"""Solicitudes de corrección con doble intervención e idempotencia."""
from hashlib import sha256
from uuid import UUID

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.accounts import audit
from app.inventory.models import MAX_QUANTITY, StockBalance, StockMovement
from app.models import Role
from app.purchasing.models import (CorrectionOperation, GoodsReceipt, OrderReopening,
                                   PurchaseLine, ReceiptCorrection)
from app.purchasing.schemas import CorrectionView


def view(row):
    return jsonable_encoder(CorrectionView.model_validate(row, from_attributes=True))


def current_quantity(db, receipt):
    approved = db.scalar(select(func.coalesce(func.sum(
        ReceiptCorrection.corrected_quantity - ReceiptCorrection.expected_quantity), 0)).where(
        ReceiptCorrection.receipt_id == receipt.id, ReceiptCorrection.status == "Aprobada"))
    return receipt.quantity + approved


def mutate(db, actor, operation, data, key, correlation, *, receipt_id=None, correction_id=None):
    db.refresh(actor, with_for_update={"read": True})
    roles = (Role.ADM, Role.ALM) if operation == "create" else (Role.ADM,)
    if not actor.is_active or actor.role not in roles:
        raise HTTPException(403, "Permiso vigente insuficiente para la corrección")
    payload = data.model_dump(mode="json") | {"receipt_id": str(receipt_id) if receipt_id else None,
                                                "correction_id": str(correction_id) if correction_id else None}
    lock = int.from_bytes(sha256(key.bytes).digest()[:8], "big", signed=True)
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock})
    previous = db.get(CorrectionOperation, key)
    if previous:
        if previous.actor_id != actor.id or previous.operation != operation or previous.payload != payload:
            raise HTTPException(409, "Clave de idempotencia usada para otra operación")
        audit(db, actor, "purchasing.correction.replayed", UUID(previous.result["id"]),
              "Reintento sin nuevos efectos", correlation, after={"idempotency_key": str(key)})
        db.commit()
        return previous.result, 200 if previous.status_code == 201 else previous.status_code, True
    try:
        if operation == "create":
            receipt = db.scalar(select(GoodsReceipt).where(GoodsReceipt.id == receipt_id).with_for_update())
            if receipt is None:
                raise HTTPException(404, "Recepción no encontrada")
            line = db.scalar(select(PurchaseLine).where(PurchaseLine.id == receipt.line_id).with_for_update())
            expected = current_quantity(db, receipt)
            if data.corrected_quantity == expected:
                raise HTTPException(422, "La cantidad corregida coincide con la vigente")
            if receipt.unit == "pza" and data.corrected_quantity != data.corrected_quantity.to_integral_value():
                raise HTTPException(422, "Las piezas deben ser enteras")
            if line.received_quantity - expected + data.corrected_quantity + line.cancelled_quantity > line.ordered_quantity:
                raise HTTPException(409, "La corrección excedería la cantidad del pedido")
            closed = line.ordered_quantity == line.received_quantity + line.cancelled_quantity
            reopening = None
            if closed:
                reopening = db.scalar(select(OrderReopening).where(
                    OrderReopening.order_id == line.order_id, OrderReopening.closed_at.is_(None)).with_for_update())
                if reopening is None:
                    raise HTTPException(409, "Pedido cerrado; requiere reapertura administrativa previa")
            row = ReceiptCorrection(receipt_id=receipt.id, reopening_id=reopening.id if reopening else None,
                expected_quantity=expected, corrected_quantity=data.corrected_quantity, unit=receipt.unit,
                requester_id=actor.id, reason=data.reason)
            db.add(row); db.flush(); result, code = view(row), 201
            audit(db, actor, "purchasing.correction.requested", row.id, data.reason, correlation, after=result)
        else:
            row = db.scalar(select(ReceiptCorrection).where(ReceiptCorrection.id == correction_id).with_for_update())
            if row is None: raise HTTPException(404, "Solicitud de corrección no encontrada")
            if row.requester_id == actor.id: raise HTTPException(403, "Otro administrador debe resolver la corrección")
            if row.status != "Pendiente": raise HTTPException(409, "La corrección ya fue resuelta")
            before = view(row)
            receipt = db.scalar(select(GoodsReceipt).where(GoodsReceipt.id == row.receipt_id).with_for_update())
            line = db.scalar(select(PurchaseLine).where(PurchaseLine.id == receipt.line_id).with_for_update())
            stock = db.scalar(select(StockBalance).where(StockBalance.material_id == line.material_id).with_for_update())
            delta = row.corrected_quantity - row.expected_quantity
            conflict = None
            if operation == "approve":
                if current_quantity(db, receipt) != row.expected_quantity: conflict = "La recepción cambió desde la solicitud"
                elif delta < 0 and stock.quantity < -delta: conflict = "Stock insuficiente para aplicar la corrección"
                elif delta > 0 and stock.quantity + delta > MAX_QUANTITY: conflict = "El saldo excedería la capacidad"
            if conflict:
                result, code = {"id": str(row.id), "status": "Pendiente", "detail": conflict}, 409
                audit(db, actor, "purchasing.correction.conflict", row.id, data.reason, correlation,
                      before=before, after=result | {"conflict": conflict})
            else:
                row.status = "Aprobada" if operation == "approve" else "Rechazada"
                row.reviewer_id, row.review_reason, row.decision_key = actor.id, data.reason, key
                db.flush(); db.refresh(row); result, code = view(row), 200
                audit(db, actor, "purchasing.correction." + operation, row.id, data.reason, correlation,
                      before=before, after=result)
                if row.movement_id:
                    movement = db.get(StockMovement, row.movement_id)
                    audit(db, actor, "inventory.receipt.correction", movement.id, data.reason, correlation,
                          before={"quantity": str(movement.balance_before), "version": movement.stock_version-1},
                          after={"quantity": str(movement.balance_after), "version": movement.stock_version,
                                 "correction_id": str(row.id)})
        db.add(CorrectionOperation(key=key, actor_id=actor.id, operation=operation,
                                   payload=payload, result=result, status_code=code))
        db.commit(); return result, code, False
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "Conflicto de integridad; no se aplicó la corrección") from None
