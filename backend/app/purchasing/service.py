"""Estados derivados de partidas; ningún pedido acredita existencias por sí solo."""

from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from uuid import UUID

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.accounts import audit
from app.inventory.models import MAX_QUANTITY, StockBalance, StockMovement
from app.materials.models import Material
from app.purchasing.models import (GoodsReceipt, OrderReopening, PurchaseEvent, PurchaseLine,
    PurchaseOrder, ReceiptCorrection, ReplacementAgreement, ReplacementReceipt,
    Supplier, SupplierReturn)


def today(db):
    return db.scalar(text("SELECT (CURRENT_TIMESTAMP AT TIME ZONE 'America/Mexico_City')::date"))


def remaining(line):
    return line.ordered_quantity - line.received_quantity - line.cancelled_quantity


def status(lines, activated):
    # Nunca sumar cantidades de unidades distintas; solo evaluar cada partida.
    pending = any(remaining(line) > 0 for line in lines)
    received = any(line.received_quantity > 0 for line in lines)
    cancelled = any(line.cancelled_quantity > 0 for line in lines)
    if pending:
        return "Parcialmente recibido" if received else ("Pendiente" if activated else "Registrado")
    if not received:
        return "Cancelado"
    return "Cerrado con saldo cancelado" if cancelled else "Recibido"


def supplier_view(supplier):
    return jsonable_encoder({"id": supplier.id, "code": supplier.code, "name": supplier.name,
                            "is_active": supplier.is_active, "created_at": supplier.created_at})


def order_view(db, order):
    lines = db.scalars(select(PurchaseLine).where(PurchaseLine.order_id == order.id)
                      .order_by(PurchaseLine.id).execution_options(populate_existing=True)).all()
    local_date = today(db)
    items = []
    for line in lines:
        pending = remaining(line)
        overdue = bool(order.activated_at and pending > 0 and line.expected_on and line.expected_on < local_date)
        reliable = line.expected_on if order.activated_at and pending > 0 and line.expected_on and not overdue else None
        items.append({"id": line.id, "material_id": line.material_id, "unit": line.unit,
            "ordered_quantity": str(line.ordered_quantity), "received_quantity": str(line.received_quantity),
            "cancelled_quantity": str(line.cancelled_quantity), "pending_quantity": str(pending),
            "expected_on": line.expected_on, "is_overdue": overdue, "reliable_expected_on": reliable,
            "status": status([line], order.activated_at), "last_received_at": line.last_received_at,
            "completed_delivery_at": line.last_received_at if line.received_quantity == line.ordered_quantity
                                      and line.cancelled_quantity == 0 else None})
    return jsonable_encoder({"id": order.id, "external_reference": order.external_reference,
        "supplier_id": order.supplier_id, "supplier_name": order.supplier_name, "ordered_on": order.ordered_on,
        "activated_at": order.activated_at, "status": status(lines, order.activated_at),
        "is_overdue": any(item["is_overdue"] for item in items), "lines": items,
        "created_by": order.created_by, "created_at": order.created_at})


def mutate(db, actor, key, operation, payload, correlation_id, roles, action):
    """Confirma la acción, su evento para reintentos y auditoría en un solo commit."""
    db.refresh(actor, with_for_update={"read": True})
    if not actor.is_active or actor.role not in roles:
        raise HTTPException(403, "Permiso ya no disponible para esta operación")
    lock_key = int.from_bytes(sha256(key.bytes).digest()[:8], "big", signed=True)
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key})
    previous = db.get(PurchaseEvent, key)
    if previous:
        if previous.actor_id != actor.id or previous.operation != operation or previous.request != payload:
            raise HTTPException(409, "La clave de idempotencia ya identifica otra operación")
        audit(db, actor, "purchasing.replayed", previous.entity_id, "Reintento sin repetir efectos", correlation_id,
              after={"idempotency_key": str(key), "operation": operation})
        db.commit()
        return previous.after, True
    try:
        entity_id, before, result, reason = action()
        result = jsonable_encoder(result)
        db.add(PurchaseEvent(idempotency_key=key, actor_id=actor.id, operation=operation,
                            entity_id=entity_id, request=payload, before=before, after=result))
        audit(db, actor, operation, entity_id, reason, correlation_id, before=before, after=result)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Referencia o clave duplicada, o cambio incompatible con el estado actual") from None
    return result, False


def locked_order(db, order_id):
    order = db.scalar(select(PurchaseOrder).where(PurchaseOrder.id == order_id).with_for_update())
    if order is None:
        raise HTTPException(404, "Pedido no encontrado")
    return order


def locked_line(db, order_id, line_id):
    line = db.scalar(select(PurchaseLine).where(PurchaseLine.id == line_id,
                      PurchaseLine.order_id == order_id).with_for_update())
    if line is None:
        raise HTTPException(404, "Partida no encontrada en este pedido")
    if remaining(line) <= 0:
        raise HTTPException(409, "Partida cerrada; requiere el procedimiento de revisión correspondiente")
    return line


def valid_unit(quantity, unit):
    if unit == "pza" and quantity != quantity.to_integral_value():
        raise HTTPException(422, "Las piezas deben ser enteras")


def material_for_line(db, material_id, unit):
    material = db.scalar(select(Material).where(Material.id == material_id).with_for_update(read=True))
    if material is None:
        raise HTTPException(404, "Material no encontrado")
    if not material.is_active:
        raise HTTPException(409, "Material inactivo")
    if material.unit != unit:
        raise HTTPException(422, "Unidad incompatible con el material")
    return material


def create_order(db, actor, data):
    if data.ordered_on > today(db):
        raise HTTPException(422, "La fecha del pedido externo no puede ser futura")
    supplier = db.scalar(select(Supplier).where(Supplier.id == data.supplier_id).with_for_update(read=True))
    if supplier is None:
        raise HTTPException(404, "Proveedor no encontrado")
    if not supplier.is_active:
        raise HTTPException(409, "Proveedor inactivo; no admite pedidos nuevos")
    order = PurchaseOrder(external_reference=data.external_reference, supplier_id=supplier.id,
                          supplier_name=supplier.name, ordered_on=data.ordered_on, created_by=actor.id)
    db.add(order)
    db.flush()
    for data_line in data.lines:
        material_for_line(db, data_line.material_id, data_line.unit)
        valid_unit(data_line.ordered_quantity, data_line.unit)
        if data_line.expected_on and data_line.expected_on < data.ordered_on:
            raise HTTPException(422, "La fecha prevista no puede ser anterior al pedido")
        db.add(PurchaseLine(order_id=order.id, **data_line.model_dump()))
    db.flush()
    return order.id, None, order_view(db, order), data.reason


def activate_order(db, order_id, data):
    order = locked_order(db, order_id)
    before = order_view(db, order)
    if before["status"] != "Registrado":
        raise HTTPException(409, "Solo se puede confirmar como pendiente un pedido registrado")
    order.activated_at = datetime.now(UTC)
    db.flush()
    return order.id, before, order_view(db, order), data.reason


def amend_line(db, order_id, line_id, data):
    order = locked_order(db, order_id)
    before = order_view(db, order)
    line = locked_line(db, order_id, line_id)
    if data.ordered_quantity is not None:
        valid_unit(data.ordered_quantity, line.unit)
        if data.ordered_quantity < line.received_quantity + line.cancelled_quantity:
            raise HTTPException(409, "La cantidad debe cubrir lo recibido y lo cancelado previamente")
        line.ordered_quantity = data.ordered_quantity
    if "expected_on" in data.model_fields_set:
        if data.expected_on and data.expected_on < order.ordered_on:
            raise HTTPException(422, "La fecha prevista no puede ser anterior al pedido")
        line.expected_on = data.expected_on
    db.flush()
    return order.id, before, order_view(db, order), data.reason


def cancel_line(db, order_id, line_id, data):
    order = locked_order(db, order_id)
    before = order_view(db, order)
    line = locked_line(db, order_id, line_id)
    valid_unit(data.quantity, line.unit)
    if data.quantity > remaining(line):
        raise HTTPException(409, "La cancelación supera el saldo pendiente")
    line.cancelled_quantity += data.quantity
    db.flush()
    return order.id, before, order_view(db, order), data.reason


def receive(db, actor, order_id, key, data, correlation_id):
    order = locked_order(db, order_id)
    before = order_view(db, order)
    if before["status"] not in ("Pendiente", "Parcialmente recibido"):
        raise HTTPException(409, "El pedido no admite recepciones en su estado actual")
    line = locked_line(db, order_id, data.line_id)
    if data.unit != line.unit:
        raise HTTPException(422, "Unidad incompatible con la partida")
    valid_unit(data.quantity, data.unit)
    if data.quantity > remaining(line):
        raise HTTPException(409, "La recepción supera el saldo pendiente")
    # Orden -> partida -> material -> saldo. No usar record_movement: ese servicio
    # confirma movimientos ordinarios; aquí toda la recepción comparte el commit.
    material = db.scalar(select(Material).where(Material.id == line.material_id).with_for_update())
    if not material.is_active:
        raise HTTPException(409, "Material inactivo; revisar antes de recibir")
    stock = db.scalar(select(StockBalance).where(StockBalance.material_id == material.id).with_for_update())
    if stock is None:
        raise HTTPException(503, "Falta el registro de existencias")
    if stock.quantity + data.quantity > MAX_QUANTITY:
        raise HTTPException(409, "El saldo excedería la capacidad numérica del sistema")
    receipt = GoodsReceipt(**data.model_dump(), actor_id=actor.id, idempotency_key=key)
    db.add(receipt)
    db.flush()  # El trigger crea entrada, actualiza partida y conserva su vínculo.
    movement = db.get(StockMovement, receipt.movement_id)
    audit(db, actor, "inventory.receipt.created", movement.id, data.reason, correlation_id,
          before={"quantity": str(movement.balance_before), "version": movement.stock_version - 1},
          after={"quantity": str(movement.balance_after), "version": movement.stock_version,
                 "material_id": str(material.id), "receipt_id": str(receipt.id),
                 "line_id": str(line.id), "order_id": str(order.id), "idempotency_key": str(key)})
    result = {"receipt": receipt_view(receipt), "order": order_view(db, order)}
    return order.id, before, result, data.reason


def receipt_view(receipt):
    return jsonable_encoder({"id": receipt.id, "line_id": receipt.line_id, "quantity": str(receipt.quantity),
        "unit": receipt.unit, "reference": receipt.reference, "reason": receipt.reason,
        "actor_id": receipt.actor_id, "idempotency_key": receipt.idempotency_key,
        "movement_id": receipt.movement_id, "received_at": receipt.received_at})


def reopening_view(row):
    return jsonable_encoder({"id": row.id, "order_id": row.order_id, "opened_by": row.opened_by,
                             "reason": row.reason, "opened_at": row.opened_at,
                             "closed_at": row.closed_at})


def reopen_for_correction(db, actor, order_id, data):
    order = locked_order(db, order_id)
    before = order_view(db, order)
    if before["status"] not in ("Recibido", "Cerrado con saldo cancelado"):
        raise HTTPException(409, "Solo un pedido cerrado con recepciones admite revisión para corrección")
    existing = db.scalar(select(OrderReopening).where(
        OrderReopening.order_id == order.id, OrderReopening.closed_at.is_(None)).with_for_update())
    if existing is not None:
        raise HTTPException(409, "El pedido ya tiene una revisión de corrección abierta")
    row = OrderReopening(order_id=order.id, opened_by=actor.id, reason=data.reason)
    db.add(row)
    db.flush()
    result = {"reopening": reopening_view(row), "order": order_view(db, order)}
    return order.id, before, result, data.reason


def return_view(row):
    return jsonable_encoder({"id": row.id, "receipt_id": row.receipt_id,
        "quantity": str(row.quantity), "unit": row.unit, "reference": row.reference,
        "reason": row.reason, "actor_id": row.actor_id,
        "idempotency_key": row.idempotency_key, "movement_id": row.movement_id,
        "returned_at": row.returned_at})


def replacement_view(db, row):
    received = db.scalar(select(func.coalesce(func.sum(ReplacementReceipt.quantity), 0))
                         .where(ReplacementReceipt.replacement_id == row.id))
    return jsonable_encoder({"id": row.id, "return_id": row.return_id,
        "quantity": str(row.quantity), "received_quantity": str(received),
        "pending_quantity": str(row.quantity - received), "unit": row.unit,
        "reference": row.reference, "reason": row.reason,
        "registered_by": row.registered_by, "idempotency_key": row.idempotency_key,
        "registered_at": row.registered_at})


def replacement_receipt_view(row):
    return jsonable_encoder({"id": row.id, "replacement_id": row.replacement_id,
        "quantity": str(row.quantity), "unit": row.unit, "reference": row.reference,
        "reason": row.reason, "actor_id": row.actor_id,
        "idempotency_key": row.idempotency_key, "movement_id": row.movement_id,
        "received_at": row.received_at})


def create_return(db, actor, receipt_id, key, data, correlation_id):
    receipt = db.scalar(select(GoodsReceipt).where(GoodsReceipt.id == receipt_id).with_for_update())
    if receipt is None:
        raise HTTPException(404, "Recepción no encontrada")
    line = db.scalar(select(PurchaseLine).where(PurchaseLine.id == receipt.line_id).with_for_update(read=True))
    if data.unit != receipt.unit:
        raise HTTPException(422, "Unidad incompatible con la recepción")
    valid_unit(data.quantity, data.unit)
    effective = receipt.quantity + db.scalar(select(func.coalesce(
        func.sum(ReceiptCorrection.corrected_quantity - ReceiptCorrection.expected_quantity), 0))
        .where(ReceiptCorrection.receipt_id == receipt.id, ReceiptCorrection.status == "Aprobada"))
    returned = db.scalar(select(func.coalesce(func.sum(SupplierReturn.quantity), 0))
                         .where(SupplierReturn.receipt_id == receipt.id))
    if returned + data.quantity > effective:
        raise HTTPException(409, "La devolución supera la cantidad efectiva de la recepción")
    material = db.scalar(select(Material).where(Material.id == line.material_id).with_for_update())
    stock = db.scalar(select(StockBalance).where(StockBalance.material_id == line.material_id).with_for_update())
    if material is None or not material.is_active or stock is None:
        raise HTTPException(409, "Material o existencias no disponibles para la devolución")
    if data.quantity > stock.quantity:
        raise HTTPException(409, "Existencias insuficientes para la devolución")
    row = SupplierReturn(receipt_id=receipt.id, **data.model_dump(), actor_id=actor.id,
                         idempotency_key=key)
    db.add(row); db.flush(); db.refresh(row)
    movement = db.get(StockMovement, row.movement_id)
    audit(db, actor, "inventory.supplier_return.created", movement.id, data.reason, correlation_id,
          before={"quantity": str(movement.balance_before), "version": movement.stock_version - 1},
          after={"quantity": str(movement.balance_after), "version": movement.stock_version,
                 "material_id": str(line.material_id), "receipt_id": str(receipt.id),
                 "return_id": str(row.id), "idempotency_key": str(key)})
    return row.id, None, return_view(row), data.reason


def create_replacement(db, actor, return_id, key, data):
    returned = db.scalar(select(SupplierReturn).where(SupplierReturn.id == return_id).with_for_update())
    if returned is None:
        raise HTTPException(404, "Devolución no encontrada")
    if data.unit != returned.unit:
        raise HTTPException(422, "Unidad incompatible con la devolución")
    valid_unit(data.quantity, data.unit)
    agreed = db.scalar(select(func.coalesce(func.sum(ReplacementAgreement.quantity), 0))
                       .where(ReplacementAgreement.return_id == returned.id))
    if agreed + data.quantity > returned.quantity:
        raise HTTPException(409, "Las reposiciones registradas superan la devolución")
    row = ReplacementAgreement(return_id=returned.id, **data.model_dump(),
                               registered_by=actor.id, idempotency_key=key)
    db.add(row); db.flush(); db.refresh(row)
    return row.id, None, replacement_view(db, row), data.reason


def receive_replacement(db, actor, replacement_id, key, data, correlation_id):
    agreement = db.scalar(select(ReplacementAgreement)
        .where(ReplacementAgreement.id == replacement_id).with_for_update())
    if agreement is None:
        raise HTTPException(404, "Reposición no encontrada")
    if data.unit != agreement.unit:
        raise HTTPException(422, "Unidad incompatible con la reposición")
    valid_unit(data.quantity, data.unit)
    received = db.scalar(select(func.coalesce(func.sum(ReplacementReceipt.quantity), 0))
                         .where(ReplacementReceipt.replacement_id == agreement.id))
    if received + data.quantity > agreement.quantity:
        raise HTTPException(409, "La recepción supera la reposición pendiente")
    returned = db.get(SupplierReturn, agreement.return_id)
    receipt = db.get(GoodsReceipt, returned.receipt_id)
    line = db.get(PurchaseLine, receipt.line_id)
    material = db.scalar(select(Material).where(Material.id == line.material_id).with_for_update())
    stock = db.scalar(select(StockBalance).where(StockBalance.material_id == line.material_id).with_for_update())
    if material is None or not material.is_active or stock is None:
        raise HTTPException(409, "Material o existencias no disponibles para la reposición")
    if stock.quantity + data.quantity > MAX_QUANTITY:
        raise HTTPException(409, "El saldo excedería la capacidad numérica del sistema")
    row = ReplacementReceipt(replacement_id=agreement.id, **data.model_dump(),
                             actor_id=actor.id, idempotency_key=key)
    db.add(row); db.flush(); db.refresh(row)
    movement = db.get(StockMovement, row.movement_id)
    audit(db, actor, "inventory.replacement_receipt.created", movement.id, data.reason, correlation_id,
          before={"quantity": str(movement.balance_before), "version": movement.stock_version - 1},
          after={"quantity": str(movement.balance_after), "version": movement.stock_version,
                 "material_id": str(line.material_id), "replacement_id": str(agreement.id),
                 "replacement_receipt_id": str(row.id), "idempotency_key": str(key)})
    result = {"receipt": replacement_receipt_view(row),
              "replacement": replacement_view(db, agreement)}
    return agreement.id, None, result, data.reason
