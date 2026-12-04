"""Catálogo consultable por los cuatro roles y mantenido solo por ADM."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.accounts import audit, recheck_admin
from app.database import get_db
from app.materials.models import Material, Unit
from app.materials.schemas import MaterialCreate, MaterialUpdate, MaterialView, UnitView
from app.security import Identity, current_identity, require_admin

router = APIRouter(prefix="/materials", tags=["Materiales"])
Db = Annotated[Session, Depends(get_db)]
Authenticated = Annotated[Identity, Depends(current_identity)]
Admin = Annotated[Identity, Depends(require_admin)]


def snapshot(material: Material) -> dict:
    return {"sku": material.sku, "name": material.name,
            "unit": material.unit.value, "is_active": material.is_active}


@router.get("/units", response_model=list[UnitView], summary="Consultar unidades base")
def list_units(identity: Authenticated):
    # RN-INV-03: precisión que deberán validar los futuros movimientos.
    return [UnitView(code=Unit.pza, name="Pieza", decimal_places=0),
            UnitView(code=Unit.kg, name="Kilogramo", decimal_places=3),
            UnitView(code=Unit.m, name="Metro", decimal_places=3)]


@router.get("", response_model=list[MaterialView], summary="Consultar catálogo de materiales")
def list_materials(identity: Authenticated, db: Db, limit: int = Query(50, ge=1, le=100),
                   offset: int = Query(0, ge=0), is_active: bool | None = None,
                   unit: Unit | None = None):
    query = select(Material)
    if is_active is not None:
        query = query.where(Material.is_active == is_active)
    if unit is not None:
        query = query.where(Material.unit == unit)
    return db.scalars(query.order_by(Material.sku).limit(limit).offset(offset)).all()


@router.get("/{material_id}", response_model=MaterialView, summary="Consultar ficha de material")
def get_material(material_id: UUID, identity: Authenticated, db: Db):
    material = db.get(Material, material_id)
    if material is None:
        raise HTTPException(status_code=404, detail="Material no encontrado")
    return material


@router.post("", response_model=MaterialView, status_code=201, summary="Crear material (Administrador)")
def create_material(data: MaterialCreate, identity: Admin, request: Request, db: Db):
    recheck_admin(db, identity.user, lock=True)
    material = Material(**data.model_dump())
    db.add(material)
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        if getattr(getattr(error.orig, "diag", None), "constraint_name", None) == "uq_materials_sku":
            raise HTTPException(status_code=409, detail="Ya existe un material con ese código") from None
        raise
    audit(db, identity.user, "materials.create", material.id, "Alta de material",
          request.state.request_id, after=snapshot(material))
    db.commit()
    return material


@router.patch("/{material_id}", response_model=MaterialView, summary="Modificar material (Administrador)")
def update_material(material_id: UUID, data: MaterialUpdate, identity: Admin, request: Request, db: Db):
    recheck_admin(db, identity.user, lock=True)
    # Cada modificación ve el estado confirmado por la anterior; auditoría atómica.
    material = db.scalar(select(Material).where(Material.id == material_id).with_for_update())
    if material is None:
        raise HTTPException(status_code=404, detail="Material no encontrado")
    before = snapshot(material)
    for key, value in data.model_dump(exclude_unset=True, exclude={"reason"}).items():
        setattr(material, key, value)
    after = snapshot(material)
    if before != after:
        material.updated_at = datetime.now(UTC)
        audit(db, identity.user, "materials.update", material.id, data.reason,
              request.state.request_id, before=before, after=after)
    db.commit()
    return material
