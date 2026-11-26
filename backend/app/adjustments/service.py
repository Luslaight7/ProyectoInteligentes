"""Solicitud y resolución atómicas; los conflictos conservan Pendiente y auditoría."""
from hashlib import sha256
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.accounts import audit
from app.adjustments.models import Adjustment, AdjustmentOperation
from app.adjustments.schemas import AdjustmentView
from app.inventory.models import StockBalance, StockMovement
from app.materials.models import Material
from app.models import Role


def snapshot(row):
    return AdjustmentView.model_validate(row).model_dump(mode="json")


def mutate(db, actor, operation, data, key, correlation, adjustment_id=None):
    db.refresh(actor, with_for_update={"read": True})
    roles = (Role.ADM, Role.ALM) if operation == "create" else (Role.ADM,)
    if not actor.is_active or actor.role not in roles:
        raise HTTPException(403, "Permiso vigente insuficiente para esta operación")
    payload = data.model_dump(mode="json") | {"adjustment_id": str(adjustment_id) if adjustment_id else None}
    lock_key = int.from_bytes(sha256(key.bytes).digest()[:8], "big", signed=True)
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key})
    previous = db.get(AdjustmentOperation, key)
    if previous:
        if previous.actor_id != actor.id or previous.operation != operation or previous.payload != payload:
            raise HTTPException(409, "Clave de idempotencia usada para otra operación")
        audit(db, actor, "inventory.adjustment.replayed", UUID(previous.result.get("id", str(adjustment_id or data.material_id))),
              "Reintento sin nuevos efectos", correlation, after={"idempotency_key": str(key)})
        db.commit()
        return previous.result, 200 if previous.status_code == 201 else previous.status_code, True

    try:
        if operation == "create":
            material, balance = lock_stock(db, data.material_id)
            if not material.is_active:
                raise HTTPException(409, "Material inactivo")
            if material.unit != data.unit:
                raise HTTPException(422, "Unidad incompatible con el material")
            if balance.version != data.observed_version:
                raise HTTPException(409, "El stock cambió desde el conteo; revisar y contar nuevamente")
            if balance.quantity == data.counted_quantity:
                raise HTTPException(422, "El conteo coincide con el saldo; no hay diferencia que ajustar")
            row = Adjustment(**data.model_dump(), expected_quantity=balance.quantity, requester_id=actor.id)
            db.add(row)
            db.flush()
            result, code = snapshot(row), 201
            audit(db, actor, "inventory.adjustment.requested", row.id, data.reason, correlation, after=result)
        else:
            row = db.scalar(select(Adjustment).where(Adjustment.id == adjustment_id).with_for_update())
            if row is None:
                raise HTTPException(404, "Solicitud no encontrada")
            if row.requester_id == actor.id:
                raise HTTPException(403, "Otra persona administradora debe resolver la solicitud")
            if row.status != "Pendiente":
                raise HTTPException(409, "La solicitud ya fue resuelta")
            before = snapshot(row)
            conflict = None
            if operation == "approve":
                material, balance = lock_stock(db, row.material_id)
                if balance.version != row.observed_version:
                    conflict = "El stock cambió desde el conteo; revisar el conteo y crear otra solicitud"
                elif not material.is_active or material.unit != row.unit:
                    conflict = "Material inactivo o unidad modificada; revisar antes de aprobar"
            if conflict:
                # Se confirma SOLO la evidencia del intento. La solicitud y stock siguen intactos.
                result, code = {"detail": conflict, "id": str(row.id), "status": "Pendiente"}, 409
                audit(db, actor, "inventory.adjustment.conflict", row.id, data.reason, correlation,
                      before=before, after=result | {"conflict": conflict})
            else:
                row.status = "Aprobada" if operation == "approve" else "Rechazada"
                row.reviewer_id, row.review_reason, row.decision_key = actor.id, data.reason, key
                db.flush()  # SQL crea la compensación, revalida versión y prohíbe autoaprobación.
                db.refresh(row)
                result, code = snapshot(row), 200
                audit(db, actor, "inventory.adjustment." + operation, row.id, data.reason, correlation,
                      before=before, after=result)
                if row.movement_id:
                    movement = db.get(StockMovement, row.movement_id)
                    audit(db, actor, "inventory.adjustment.movement", movement.id, data.reason, correlation,
                          before={"quantity": str(movement.balance_before), "version": movement.stock_version - 1},
                          after={"quantity": str(movement.balance_after), "version": movement.stock_version,
                                 "adjustment_id": str(row.id), "kind": movement.kind.value})
        db.add(AdjustmentOperation(key=key, actor_id=actor.id, operation=operation, payload=payload,
                                   result=result, status_code=code))
        db.commit()
        return result, code, False
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Conflicto de integridad; no se aplicó el ajuste") from None


def lock_stock(db, material_id):
    material = db.scalar(select(Material).where(Material.id == material_id).with_for_update())
    if material is None:
        raise HTTPException(404, "Material no encontrado")
    balance = db.scalar(select(StockBalance).where(StockBalance.material_id == material_id).with_for_update())
    if balance is None:
        raise HTTPException(503, "Falta el registro de existencias")
    return material, balance
