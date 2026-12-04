"""API manual: mantener proveedores no significa elegirlos automáticamente."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Role
from app.purchasing import service
from app.purchasing import corrections
from app.purchasing.models import (GoodsReceipt, OrderReopening, PurchaseLine, PurchaseOrder,
    ReceiptCorrection, ReplacementAgreement, ReplacementReceipt, Supplier, SupplierReturn)
from app.purchasing.schemas import (Cancellation, LineAmendment, OrderCreate, ReasonInput,
                                    ReceiptCreate, SupplierCreate, SupplierUpdate,
                                    SupplierView, OrderView, ReceiptView, ReceiptResult,
                                    ReopeningView)
from app.purchasing.schemas import CorrectionCreate, CorrectionView
from app.purchasing.schemas import (ReplacementCreate, ReplacementReceiptCreate,
    ReplacementReceiptResult, ReplacementReceiptView, ReplacementView, ReturnCreate, ReturnView)
from app.security import Identity, current_identity

router = APIRouter(tags=["Compras externas"])
Db = Annotated[Session, Depends(get_db)]
Key = Annotated[UUID, Header(alias="Idempotency-Key", description="UUID por operación; conservar al reintentar")]
Authenticated = Annotated[Identity, Depends(current_identity)]
BUYERS = (Role.ADM, Role.COM)
RECEIVERS = (Role.ADM, Role.ALM)
READERS = (Role.ADM, Role.COM, Role.ALM)


def buyer(identity: Authenticated):
    if identity.user.role not in BUYERS:
        raise HTTPException(403, "Operación reservada a Administración y Compras")
    return identity


def receiver(identity: Authenticated):
    if identity.user.role not in RECEIVERS:
        raise HTTPException(403, "Recepción reservada a Administración y Almacén")
    return identity


def reader(identity: Authenticated):
    if identity.user.role not in READERS:
        raise HTTPException(403, "Sin permiso para consultar compras externas")
    return identity


Buyer = Annotated[Identity, Depends(buyer)]
Receiver = Annotated[Identity, Depends(receiver)]
Reader = Annotated[Identity, Depends(reader)]


def run(db, identity, key, operation, data, request, response, action, *, target=None,
        roles=BUYERS, created=False):
    payload = {"target": str(target) if target else None, "data": data.model_dump(mode="json", exclude_unset=True)}
    result, replayed = service.mutate(db, identity.user, key, operation, payload,
        request.state.request_id, roles, action)
    response.status_code = 201 if created and not replayed else 200
    response.headers["Idempotency-Replayed"] = str(replayed).lower()
    return result


@router.get("/suppliers", response_model=list[SupplierView], summary="Consultar proveedores registrados")
def list_suppliers(identity: Reader, db: Db, limit: int = Query(50, ge=1, le=100),
                   offset: int = Query(0, ge=0), is_active: bool | None = None):
    query = select(Supplier)
    if is_active is not None:
        query = query.where(Supplier.is_active == is_active)
    return [service.supplier_view(s) for s in db.scalars(query.order_by(Supplier.code).limit(limit).offset(offset))]


@router.post("/suppliers", response_model=SupplierView, status_code=201, summary="Registrar proveedor elegido externamente (ADM/COM)")
def create_supplier(data: SupplierCreate, identity: Buyer, key: Key, request: Request, response: Response, db: Db):
    def action():
        supplier = Supplier(**data.model_dump())
        db.add(supplier)
        db.flush()
        return supplier.id, None, service.supplier_view(supplier), "Alta manual de proveedor"
    return run(db, identity, key, "suppliers.create", data, request, response, action, created=True)


@router.patch("/suppliers/{supplier_id}", response_model=SupplierView, summary="Modificar proveedor (ADM/COM)")
def update_supplier(supplier_id: UUID, data: SupplierUpdate, identity: Buyer, key: Key,
                    request: Request, response: Response, db: Db):
    def action():
        supplier = db.scalar(select(Supplier).where(Supplier.id == supplier_id).with_for_update())
        if supplier is None:
            raise HTTPException(404, "Proveedor no encontrado")
        before = service.supplier_view(supplier)
        for field, value in data.model_dump(exclude_unset=True, exclude={"reason"}).items():
            setattr(supplier, field, value)
        db.flush()
        return supplier.id, before, service.supplier_view(supplier), data.reason
    return run(db, identity, key, "suppliers.update", data, request, response, action, target=supplier_id)


@router.post("/purchase-orders", response_model=OrderView, status_code=201, summary="Registrar pedido externo sin aumentar stock (ADM/COM)")
def create_order(data: OrderCreate, identity: Buyer, key: Key, request: Request, response: Response, db: Db):
    return run(db, identity, key, "orders.create", data, request, response,
               lambda: service.create_order(db, identity.user, data), created=True)


@router.get("/purchase-orders", response_model=list[OrderView], summary="Consultar pedidos externos")
def list_orders(identity: Reader, db: Db, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    return [service.order_view(db, order) for order in db.scalars(
        select(PurchaseOrder).order_by(PurchaseOrder.created_at.desc(), PurchaseOrder.id).limit(limit).offset(offset))]


@router.get("/purchase-orders/{order_id}", response_model=OrderView, summary="Consultar pedido y saldos por partida")
def get_order(order_id: UUID, identity: Reader, db: Db):
    order = db.get(PurchaseOrder, order_id)
    if order is None:
        raise HTTPException(404, "Pedido no encontrado")
    return service.order_view(db, order)


@router.post("/purchase-orders/{order_id}/activate", response_model=OrderView, summary="Confirmar pedido como pendiente (ADM/COM)")
def activate(order_id: UUID, data: ReasonInput, identity: Buyer, key: Key,
             request: Request, response: Response, db: Db):
    return run(db, identity, key, "orders.activate", data, request, response,
               lambda: service.activate_order(db, order_id, data), target=order_id)


@router.patch("/purchase-orders/{order_id}/lines/{line_id}", response_model=OrderView, summary="Modificar cantidad no recibida o fecha (ADM/COM)")
def amend(order_id: UUID, line_id: UUID, data: LineAmendment, identity: Buyer, key: Key,
          request: Request, response: Response, db: Db):
    return run(db, identity, key, "orders.amend", data, request, response,
               lambda: service.amend_line(db, order_id, line_id, data), target=f"{order_id}/{line_id}")


@router.post("/purchase-orders/{order_id}/lines/{line_id}/cancellations", response_model=OrderView, summary="Cancelar saldo pendiente (ADM/COM)")
def cancel(order_id: UUID, line_id: UUID, data: Cancellation, identity: Buyer, key: Key,
           request: Request, response: Response, db: Db):
    return run(db, identity, key, "orders.cancel", data, request, response,
               lambda: service.cancel_line(db, order_id, line_id, data), target=f"{order_id}/{line_id}")


@router.post("/purchase-orders/{order_id}/receipts", response_model=ReceiptResult, status_code=201,
             summary="Confirmar recepción física de una partida (ADM/ALM)")
def receive(order_id: UUID, data: ReceiptCreate, identity: Receiver, key: Key,
            request: Request, response: Response, db: Db):
    return run(db, identity, key, "orders.receive", data, request, response,
        lambda: service.receive(db, identity.user, order_id, key, data, request.state.request_id),
        target=order_id, roles=RECEIVERS, created=True)


@router.get("/purchase-orders/{order_id}/receipts", response_model=list[ReceiptView], summary="Consultar recepciones de un pedido")
def receipts(order_id: UUID, identity: Reader, db: Db, limit: int = Query(50, ge=1, le=100),
             offset: int = Query(0, ge=0)):
    if db.get(PurchaseOrder, order_id) is None:
        raise HTTPException(404, "Pedido no encontrado")
    return [service.receipt_view(receipt) for receipt in db.scalars(select(GoodsReceipt)
        .join(PurchaseLine, PurchaseLine.id == GoodsReceipt.line_id).where(PurchaseLine.order_id == order_id)
        .order_by(GoodsReceipt.received_at.desc(), GoodsReceipt.id).limit(limit).offset(offset))]


@router.post("/purchase-orders/{order_id}/reopen-for-correction",
             summary="Abrir revisión de corrección de pedido cerrado (ADM)")
def reopen_for_correction(order_id: UUID, data: ReasonInput, identity: Authenticated, key: Key,
                          request: Request, response: Response, db: Db):
    if identity.user.role != Role.ADM:
        raise HTTPException(403, "La reapertura para corrección requiere Administración")
    return run(db, identity, key, "orders.reopen_for_correction", data, request, response,
        lambda: service.reopen_for_correction(db, identity.user, order_id, data),
        target=order_id, roles=(Role.ADM,), created=True)


@router.get("/purchase-orders/{order_id}/reopenings", response_model=list[ReopeningView],
            summary="Consultar revisiones administrativas del pedido")
def reopenings(order_id: UUID, identity: Reader, db: Db):
    if db.get(PurchaseOrder, order_id) is None:
        raise HTTPException(404, "Pedido no encontrado")
    return [service.reopening_view(row) for row in db.scalars(select(OrderReopening)
        .where(OrderReopening.order_id == order_id)
        .order_by(OrderReopening.opened_at.desc(), OrderReopening.id))]


def correction_response(result):
    from fastapi.responses import JSONResponse
    body, code, replayed = result
    return JSONResponse(content=body, status_code=code,
                        headers={"Idempotency-Replayed": str(replayed).lower()})


@router.post("/receipts/{receipt_id}/corrections", response_model=CorrectionView, status_code=201)
def request_correction(receipt_id: UUID, data: CorrectionCreate, identity: Receiver, key: Key,
                       request: Request, db: Db):
    return correction_response(corrections.mutate(db, identity.user, "create", data, key,
        request.state.request_id, receipt_id=receipt_id))


@router.post("/receipt-corrections/{correction_id}/approve", response_model=CorrectionView)
def approve_correction(correction_id: UUID, data: ReasonInput, identity: Authenticated, key: Key,
                       request: Request, db: Db):
    return correction_response(corrections.mutate(db, identity.user, "approve", data, key,
        request.state.request_id, correction_id=correction_id))


@router.post("/receipt-corrections/{correction_id}/reject", response_model=CorrectionView)
def reject_correction(correction_id: UUID, data: ReasonInput, identity: Authenticated, key: Key,
                      request: Request, db: Db):
    return correction_response(corrections.mutate(db, identity.user, "reject", data, key,
        request.state.request_id, correction_id=correction_id))


@router.get("/receipt-corrections/{correction_id}", response_model=CorrectionView)
def get_correction(correction_id: UUID, identity: Reader, db: Db):
    row = db.get(ReceiptCorrection, correction_id)
    if row is None:
        raise HTTPException(404, "Solicitud de corrección no encontrada")
    return corrections.view(row)


@router.get("/receipts/{receipt_id}/corrections", response_model=list[CorrectionView])
def list_corrections(receipt_id: UUID, identity: Reader, db: Db):
    if db.get(GoodsReceipt, receipt_id) is None:
        raise HTTPException(404, "Recepción no encontrada")
    return [corrections.view(row) for row in db.scalars(select(ReceiptCorrection)
        .where(ReceiptCorrection.receipt_id == receipt_id)
        .order_by(ReceiptCorrection.created_at.desc(), ReceiptCorrection.id))]


@router.post("/receipts/{receipt_id}/returns", response_model=ReturnView, status_code=201,
             summary="Registrar devolución física al proveedor (ADM/ALM)")
def create_return(receipt_id: UUID, data: ReturnCreate, identity: Receiver, key: Key,
                  request: Request, response: Response, db: Db):
    return run(db, identity, key, "returns.create", data, request, response,
        lambda: service.create_return(db, identity.user, receipt_id, key, data, request.state.request_id),
        target=receipt_id, roles=RECEIVERS, created=True)


@router.get("/receipts/{receipt_id}/returns", response_model=list[ReturnView],
            summary="Consultar devoluciones de una recepción")
def list_returns(receipt_id: UUID, identity: Reader, db: Db):
    if db.get(GoodsReceipt, receipt_id) is None:
        raise HTTPException(404, "Recepción no encontrada")
    return [service.return_view(row) for row in db.scalars(select(SupplierReturn)
        .where(SupplierReturn.receipt_id == receipt_id)
        .order_by(SupplierReturn.returned_at.desc(), SupplierReturn.id))]


@router.get("/supplier-returns/{return_id}", response_model=ReturnView)
def get_return(return_id: UUID, identity: Reader, db: Db):
    row = db.get(SupplierReturn, return_id)
    if row is None:
        raise HTTPException(404, "Devolución no encontrada")
    return service.return_view(row)


@router.post("/supplier-returns/{return_id}/replacements", response_model=ReplacementView,
             status_code=201, summary="Registrar reposición acordada externamente (ADM/COM)")
def create_replacement(return_id: UUID, data: ReplacementCreate, identity: Buyer, key: Key,
                       request: Request, response: Response, db: Db):
    return run(db, identity, key, "replacements.create", data, request, response,
        lambda: service.create_replacement(db, identity.user, return_id, key, data),
        target=return_id, roles=BUYERS, created=True)


@router.get("/supplier-returns/{return_id}/replacements", response_model=list[ReplacementView])
def list_replacements(return_id: UUID, identity: Reader, db: Db):
    if db.get(SupplierReturn, return_id) is None:
        raise HTTPException(404, "Devolución no encontrada")
    return [service.replacement_view(db, row) for row in db.scalars(select(ReplacementAgreement)
        .where(ReplacementAgreement.return_id == return_id)
        .order_by(ReplacementAgreement.registered_at.desc(), ReplacementAgreement.id))]


@router.get("/replacements/{replacement_id}", response_model=ReplacementView)
def get_replacement(replacement_id: UUID, identity: Reader, db: Db):
    row = db.get(ReplacementAgreement, replacement_id)
    if row is None:
        raise HTTPException(404, "Reposición no encontrada")
    return service.replacement_view(db, row)


@router.post("/replacements/{replacement_id}/receipts", response_model=ReplacementReceiptResult,
             status_code=201, summary="Confirmar recepción física de reposición (ADM/ALM)")
def receive_replacement(replacement_id: UUID, data: ReplacementReceiptCreate,
                        identity: Receiver, key: Key, request: Request,
                        response: Response, db: Db):
    return run(db, identity, key, "replacements.receive", data, request, response,
        lambda: service.receive_replacement(db, identity.user, replacement_id, key, data,
                                            request.state.request_id),
        target=replacement_id, roles=RECEIVERS, created=True)


@router.get("/replacements/{replacement_id}/receipts", response_model=list[ReplacementReceiptView])
def list_replacement_receipts(replacement_id: UUID, identity: Reader, db: Db):
    if db.get(ReplacementAgreement, replacement_id) is None:
        raise HTTPException(404, "Reposición no encontrada")
    return [service.replacement_receipt_view(row) for row in db.scalars(select(ReplacementReceipt)
        .where(ReplacementReceipt.replacement_id == replacement_id)
        .order_by(ReplacementReceipt.received_at.desc(), ReplacementReceipt.id))]
