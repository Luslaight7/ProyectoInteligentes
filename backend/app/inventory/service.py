"""Un movimiento y su auditoría se confirman en una misma transacción."""

from hashlib import sha256
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.accounts import audit
from app.inventory.models import MAX_QUANTITY, MovementKind, StockBalance, StockMovement
from app.inventory.schemas import MovementCreate
from app.materials.models import Material
from app.models import Role, User
from app.production.models import BomLine, PlanStatus, ProductionPlan


def record_movement(db: Session, actor: User, data: MovementCreate, key: UUID,
                    correlation_id: str, *, production_plan_id: UUID | None = None) -> tuple[StockMovement, bool]:
    # Orden común: usuario, clave idempotente, plan si corresponde, material y saldo.
    db.refresh(actor, with_for_update={"read": True})
    if not actor.is_active or actor.role not in (Role.ADM, Role.ALM):
        raise HTTPException(status_code=403, detail="Se requiere permiso vigente de Administración o Almacén")
    lock_key = int.from_bytes(sha256(key.bytes).digest()[:8], "big", signed=True)
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key})
    previous = db.scalar(select(StockMovement).where(StockMovement.idempotency_key == key))
    if previous is not None:
        same = previous.actor_id == actor.id and previous.production_plan_id == production_plan_id and all(
            getattr(previous, field) == value for field, value in data.model_dump().items())
        if not same:
            raise HTTPException(status_code=409, detail="La clave de idempotencia ya corresponde a otra operación")
        audit(db, actor, "inventory.movement.replayed", previous.id, "Reintento sin nuevo movimiento",
              correlation_id, after={"movement_id": str(previous.id), "idempotency_key": str(key)})
        db.commit()
        return previous, True

    if production_plan_id is not None:
        plan = db.scalar(select(ProductionPlan).where(ProductionPlan.id == production_plan_id).with_for_update())
        if plan is None:
            raise HTTPException(404, "Plan de producción no encontrado")
        if data.kind != MovementKind.salida or plan.status not in (PlanStatus.planned, PlanStatus.in_progress):
            raise HTTPException(409, "El plan solo admite salidas mientras esté Planificado o En proceso")
        line = db.scalar(select(BomLine).where(BomLine.bom_version_id == plan.bom_version_id,
                                              BomLine.material_id == data.material_id))
        if line is None:
            raise HTTPException(409, "El material no pertenece a la BOM del plan")

    material = db.scalar(select(Material).where(Material.id == data.material_id).with_for_update())
    if material is None:
        raise HTTPException(status_code=404, detail="Material no encontrado")
    if not material.is_active:
        raise HTTPException(status_code=409, detail="Material inactivo; no admite movimientos nuevos")
    if material.unit != data.unit:
        raise HTTPException(status_code=422, detail="La unidad debe coincidir con la unidad base del material")
    balance = db.scalar(select(StockBalance).where(StockBalance.material_id == material.id).with_for_update())
    if balance is None:
        raise HTTPException(status_code=503, detail="Falta el registro de existencias; revisar integridad de datos")
    following = balance.quantity + (data.quantity if data.kind == MovementKind.entrada else -data.quantity)
    if following < 0:
        raise HTTPException(status_code=409, detail="Existencias insuficientes; no se registró la salida")
    if following > MAX_QUANTITY:
        raise HTTPException(status_code=409, detail="El saldo excedería la capacidad numérica del sistema")

    movement = StockMovement(**data.model_dump(), actor_id=actor.id, idempotency_key=key,
                             production_plan_id=production_plan_id)
    db.add(movement)
    # PostgreSQL revalida y actualiza el saldo/version al insertar el movimiento.
    db.flush()
    audit(db, actor, "inventory.movement.created", movement.id, data.reason, correlation_id,
          before={"quantity": str(movement.balance_before), "version": movement.stock_version - 1},
          after={"material_id": str(material.id), "quantity": str(movement.balance_after),
                 "version": movement.stock_version, "kind": movement.kind.value,
                 "movement_quantity": str(movement.quantity), "unit": movement.unit.value,
                 "reference": movement.reference, "idempotency_key": str(key),
                 **({"production_plan_id": str(production_plan_id)} if production_plan_id else {})})
    db.commit()
    return movement, False
