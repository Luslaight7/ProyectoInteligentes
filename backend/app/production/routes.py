"""Catálogo de productos (ADM) y BOM versionadas (ADM/PRO)."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.accounts import audit
from app.database import get_db
from app.materials.models import Material
from app.models import Role, User
from app.production.models import BomLine, BomVersion, FinishedProduct
from app.production.schemas import BomActivation, BomCreate, BomView, ProductCreate, ProductUpdate, ProductView
from app.security import Identity, current_identity

router = APIRouter(tags=["Producción y BOM"])
Db = Annotated[Session, Depends(get_db)]
Authenticated = Annotated[Identity, Depends(current_identity)]


def require_roles(identity: Identity, *roles: Role) -> None:
    if identity.user.role not in roles:
        raise HTTPException(status_code=403, detail="Rol no autorizado para esta operación")


def lock_actor(db: Session, identity: Identity, *roles: Role) -> User:
    actor = db.scalar(select(User).where(User.id == identity.user.id)
                      .with_for_update(read=True).execution_options(populate_existing=True))
    if actor is None or not actor.is_active:
        raise HTTPException(status_code=401, detail="Credenciales inválidas o sesión expirada")
    require_roles(Identity(actor, identity.session), *roles)
    return actor


def product_snapshot(product: FinishedProduct) -> dict:
    return {"sku": product.sku, "name": product.name, "is_active": product.is_active}


def bom_snapshot(version: BomVersion) -> dict:
    return {"product_id": str(version.product_id), "version_number": version.version_number,
            "is_active": version.is_active,
            "lines": [{"material_id": str(line.material_id), "quantity": str(line.quantity),
                       "unit": line.unit.value} for line in version.lines]}


def load_bom(db: Session, version_id: UUID) -> BomVersion | None:
    return db.scalar(select(BomVersion).options(selectinload(BomVersion.lines))
                     .where(BomVersion.id == version_id))


@router.get("/products", response_model=list[ProductView], summary="Consultar productos terminados")
def list_products(identity: Authenticated, db: Db, limit: int = Query(50, ge=1, le=100),
                  offset: int = Query(0, ge=0), is_active: bool | None = None):
    query = select(FinishedProduct)
    if is_active is not None:
        query = query.where(FinishedProduct.is_active == is_active)
    return db.scalars(query.order_by(FinishedProduct.sku).limit(limit).offset(offset)).all()


@router.get("/products/{product_id}", response_model=ProductView, summary="Consultar producto terminado")
def get_product(product_id: UUID, identity: Authenticated, db: Db):
    product = db.get(FinishedProduct, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return product


@router.post("/products", response_model=ProductView, status_code=201, summary="Crear producto terminado (ADM)")
def create_product(data: ProductCreate, identity: Authenticated, request: Request, db: Db):
    actor = lock_actor(db, identity, Role.ADM)
    product = FinishedProduct(**data.model_dump())
    db.add(product)
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        if getattr(getattr(error.orig, "diag", None), "constraint_name", None) == "uq_finished_products_sku":
            raise HTTPException(status_code=409, detail="Ya existe un producto con ese código") from None
        raise
    audit(db, actor, "products.create", product.id, "Alta de producto terminado",
          request.state.request_id, after=product_snapshot(product))
    db.commit()
    return product


@router.patch("/products/{product_id}", response_model=ProductView, summary="Modificar producto terminado (ADM)")
def update_product(product_id: UUID, data: ProductUpdate, identity: Authenticated, request: Request, db: Db):
    actor = lock_actor(db, identity, Role.ADM)
    product = db.scalar(select(FinishedProduct).where(FinishedProduct.id == product_id).with_for_update())
    if product is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    before = product_snapshot(product)
    for key, value in data.model_dump(exclude_unset=True, exclude={"reason"}).items():
        setattr(product, key, value)
    after = product_snapshot(product)
    if before != after:
        product.updated_at = datetime.now(UTC)
        audit(db, actor, "products.update", product.id, data.reason, request.state.request_id,
              before=before, after=after)
    db.commit()
    return product


@router.get("/products/{product_id}/bom-versions", response_model=list[BomView], summary="Consultar versiones de BOM")
def list_boms(product_id: UUID, identity: Authenticated, db: Db):
    if db.get(FinishedProduct, product_id) is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return db.scalars(select(BomVersion).options(selectinload(BomVersion.lines))
                      .where(BomVersion.product_id == product_id)
                      .order_by(BomVersion.version_number)).all()


@router.get("/products/{product_id}/bom-versions/{version_id}", response_model=BomView, summary="Consultar una BOM")
def get_bom(product_id: UUID, version_id: UUID, identity: Authenticated, db: Db):
    version = load_bom(db, version_id)
    if version is None or version.product_id != product_id:
        raise HTTPException(status_code=404, detail="Versión de BOM no encontrada")
    return version


@router.post("/products/{product_id}/bom-versions", response_model=BomView, status_code=201,
             summary="Crear y sellar una versión de BOM (ADM/PRO)")
def create_bom(product_id: UUID, data: BomCreate, identity: Authenticated, request: Request, db: Db):
    actor = lock_actor(db, identity, Role.ADM, Role.PRO)
    product = db.scalar(select(FinishedProduct).where(FinishedProduct.id == product_id).with_for_update())
    if product is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    if not product.is_active:
        raise HTTPException(status_code=409, detail="No se puede crear una BOM para un producto inactivo")
    materials = {m.id: m for m in db.scalars(select(Material).where(
        Material.id.in_([line.material_id for line in data.lines])).with_for_update()).all()}
    for line in data.lines:
        material = materials.get(line.material_id)
        if material is None or not material.is_active:
            raise HTTPException(status_code=409, detail="La BOM contiene un material inexistente o inactivo")
        if line.unit != material.unit:
            raise HTTPException(status_code=409, detail="La unidad de la BOM no coincide con la unidad base del material")
    number = (db.scalar(select(func.max(BomVersion.version_number))
                        .where(BomVersion.product_id == product_id)) or 0) + 1
    version = BomVersion(product_id=product_id, version_number=number, created_by=actor.id)
    version.lines = [BomLine(**line.model_dump()) for line in data.lines]
    db.add(version)
    db.flush()
    version.sealed_at = datetime.now(UTC)
    db.flush()
    audit(db, actor, "bom.create", version.id, data.reason, request.state.request_id,
          after=bom_snapshot(version))
    db.commit()
    return load_bom(db, version.id)


@router.post("/products/{product_id}/bom-versions/{version_id}/activate", response_model=BomView,
             summary="Activar una versión sellada de BOM (ADM/PRO)")
def activate_bom(product_id: UUID, version_id: UUID, data: BomActivation,
                 identity: Authenticated, request: Request, db: Db):
    actor = lock_actor(db, identity, Role.ADM, Role.PRO)
    product = db.scalar(select(FinishedProduct).where(FinishedProduct.id == product_id).with_for_update())
    if product is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    if not product.is_active:
        raise HTTPException(status_code=409, detail="No se puede activar una BOM de un producto inactivo")
    version = db.scalar(select(BomVersion).where(BomVersion.id == version_id,
        BomVersion.product_id == product_id).with_for_update())
    if version is None:
        raise HTTPException(status_code=404, detail="Versión de BOM no encontrada")
    if version.is_active:
        return load_bom(db, version.id)
    if version.sealed_at is None:
        raise HTTPException(status_code=409, detail="La versión de BOM no está sellada")
    previous = db.scalar(select(BomVersion).where(BomVersion.product_id == product_id,
        BomVersion.is_active.is_(True)).with_for_update())
    before = {"active_version_id": str(previous.id) if previous else None}
    if previous is not None:
        previous.is_active = False
        # Liberar primero el índice único parcial antes de activar la nueva.
        db.flush()
    version.is_active = True
    version.activated_by = actor.id
    version.activated_at = datetime.now(UTC)
    audit(db, actor, "bom.activate", version.id, data.reason, request.state.request_id,
          before=before, after={"active_version_id": str(version.id)})
    db.commit()
    return load_bom(db, version.id)
