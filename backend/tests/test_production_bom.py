"""F3-01: productos sin stock y BOM de un nivel selladas y versionadas."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.inventory.models import StockMovement
from app.models import AuditEvent
from app.production.models import BomVersion

PRODUCT = {"sku": "TAB-CTRL", "name": "Tablero de control"}


def create_material(system, *, sku="SOLERA", unit="kg"):
    response = system.client.post("/materials", headers=system.headers(),
        json={"sku": sku, "name": "Material de producción", "unit": unit})
    assert response.status_code == 201, response.text
    return response.json()


def create_product(system):
    response = system.client.post("/products", headers=system.headers(), json=PRODUCT)
    assert response.status_code == 201, response.text
    return response.json()


def create_bom(system, product_id, material, *, username="produccion", quantity="2"):
    response = system.client.post(f"/products/{product_id}/bom-versions",
        headers=system.headers(username), json={"reason": "Nueva composición", "lines": [{
            "material_id": material["id"], "quantity": quantity, "unit": material["unit"]}]})
    assert response.status_code == 201, response.text
    return response


@pytest.mark.parametrize("username", ["admin", "compras", "almacen", "produccion"])
def test_all_roles_read_products_and_bom(system, username):
    product, material = create_product(system), create_material(system)
    version = create_bom(system, product["id"], material).json()
    headers = system.headers(username)
    assert system.client.get("/products", headers=headers).json()[0]["id"] == product["id"]
    assert system.client.get(f'/products/{product["id"]}', headers=headers).status_code == 200
    versions = system.client.get(f'/products/{product["id"]}/bom-versions', headers=headers)
    assert versions.status_code == 200 and versions.json()[0]["id"] == version["id"]


@pytest.mark.parametrize("username", ["compras", "almacen", "produccion"])
def test_only_admin_maintains_product_catalogue(system, username):
    assert system.client.post("/products", headers=system.headers(username), json=PRODUCT).status_code == 403
    product = create_product(system)
    response = system.client.patch(f'/products/{product["id"]}', headers=system.headers(username),
        json={"is_active": False, "reason": "Intento no autorizado"})
    assert response.status_code == 403


def test_product_is_catalogue_only_and_audited(system):
    response = system.client.post("/products", headers=system.headers(),
                                  json={"sku": "TAB-CTRL", "name": "  Tablero de control  "})
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Tablero de control" and "stock" not in body and "unit" not in body
    assert system.client.post("/products", headers=system.headers(), json=PRODUCT).status_code == 409
    changed = system.client.patch(f'/products/{body["id"]}', headers=system.headers(),
        json={"is_active": False, "reason": "Retiro del catálogo"})
    assert changed.status_code == 200 and changed.json()["is_active"] is False
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(StockMovement)) == 0
        events = db.scalars(select(AuditEvent).where(AuditEvent.entity_id == UUID(body["id"]))).all()
        assert [event.operation for event in events] == ["products.create", "products.update"]


@pytest.mark.parametrize("username", ["compras", "almacen"])
def test_only_admin_or_production_manage_bom(system, username):
    product, material = create_product(system), create_material(system)
    body = {"reason": "Intento no autorizado", "lines": [{
        "material_id": material["id"], "quantity": "1", "unit": material["unit"]}]}
    assert system.client.post(f'/products/{product["id"]}/bom-versions',
                              headers=system.headers(username), json=body).status_code == 403
    version = create_bom(system, product["id"], material).json()
    assert system.client.post(f'/products/{product["id"]}/bom-versions/{version["id"]}/activate',
        headers=system.headers(username), json={"reason": "Intento no autorizado"}).status_code == 403


def test_versions_switch_active_without_changing_history_or_stock(system):
    product, material = create_product(system), create_material(system)
    v1 = create_bom(system, product["id"], material, quantity="2").json()
    result = system.client.post(f'/products/{product["id"]}/bom-versions/{v1["id"]}/activate',
        headers=system.headers("produccion"), json={"reason": "Liberar primera versión"})
    assert result.status_code == 200 and result.json()["is_active"] is True
    v2 = create_bom(system, product["id"], material, quantity="2.500").json()
    result = system.client.post(f'/products/{product["id"]}/bom-versions/{v2["id"]}/activate',
        headers=system.headers(), json={"reason": "Liberar segunda versión"})
    assert result.status_code == 200 and result.json()["is_active"] is True
    versions = system.client.get(f'/products/{product["id"]}/bom-versions', headers=system.headers()).json()
    assert [(v["version_number"], v["is_active"], v["lines"][0]["quantity"])
            for v in versions] == [(1, False, "2"), (2, True, "2.500")]
    # Activar de nuevo la vigente no inventa otro evento.
    assert system.client.post(f'/products/{product["id"]}/bom-versions/{v2["id"]}/activate',
        headers=system.headers(), json={"reason": "Reintento de activación"}).status_code == 200
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(StockMovement)) == 0
        assert db.scalar(select(func.count()).select_from(BomVersion).where(BomVersion.is_active)) == 1
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.operation == "bom.activate")) == 2


@pytest.mark.parametrize("change,expected", [
    ({"quantity": "0"}, 422), ({"quantity": "1.001", "unit": "pza"}, 422),
    ({"unit": "m"}, 409), ({"material_id": "00000000-0000-0000-0000-000000000001"}, 409),
])
def test_bom_rejects_invalid_lines(system, change, expected):
    product, material = create_product(system), create_material(system, unit="pza")
    line = {"material_id": material["id"], "quantity": "1", "unit": "pza", **change}
    response = system.client.post(f'/products/{product["id"]}/bom-versions',
        headers=system.headers("produccion"), json={"reason": "Composición inválida", "lines": [line]})
    assert response.status_code == expected
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(BomVersion)) == 0


def test_duplicate_material_and_inactive_entities_rejected(system):
    product, material = create_product(system), create_material(system)
    line = {"material_id": material["id"], "quantity": "1", "unit": "kg"}
    assert system.client.post(f'/products/{product["id"]}/bom-versions', headers=system.headers("produccion"),
        json={"reason": "Material duplicado", "lines": [line, line]}).status_code == 422
    system.client.patch(f'/materials/{material["id"]}', headers=system.headers(),
        json={"is_active": False, "reason": "Desactivar para prueba"})
    assert system.client.post(f'/products/{product["id"]}/bom-versions', headers=system.headers("produccion"),
        json={"reason": "Material inactivo", "lines": [line]}).status_code == 409
    system.client.patch(f'/products/{product["id"]}', headers=system.headers(),
        json={"is_active": False, "reason": "Desactivar para prueba"})
    assert system.client.post(f'/products/{product["id"]}/bom-versions', headers=system.headers("produccion"),
        json={"reason": "Producto inactivo", "lines": [line]}).status_code == 409


def test_database_seal_makes_bom_content_immutable(system):
    product, material = create_product(system), create_material(system)
    version = create_bom(system, product["id"], material).json()
    for statement in ["UPDATE bom_lines SET quantity=3 WHERE bom_version_id=:id",
                      "DELETE FROM bom_lines WHERE bom_version_id=:id"]:
        with system.engine.begin() as connection:
            with pytest.raises(DBAPIError):
                connection.execute(text(statement), {"id": version["id"]})
    saved = system.client.get(f'/products/{product["id"]}/bom-versions/{version["id"]}',
                              headers=system.headers()).json()
    assert saved["lines"][0]["quantity"] == "2"


def test_concurrent_versions_receive_distinct_numbers(system):
    product, material = create_product(system), create_material(system)
    headers, barrier = system.headers("produccion"), Barrier(2)

    def submit(quantity):
        barrier.wait(timeout=5)
        return system.client.post(f'/products/{product["id"]}/bom-versions', headers=headers,
            json={"reason": "Creación concurrente", "lines": [{"material_id": material["id"],
                  "quantity": quantity, "unit": "kg"}]})

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(submit, ["1", "2"]))
    assert [r.status_code for r in responses] == [201, 201]
    assert sorted(r.json()["version_number"] for r in responses) == [1, 2]


def test_product_and_bom_require_session_and_missing_resources(system):
    product, material = create_product(system), create_material(system)
    version = create_bom(system, product["id"], material).json()
    assert system.client.get("/products").status_code == 401
    assert system.client.post(f'/products/{product["id"]}/bom-versions', json={}).status_code == 401
    missing = "00000000-0000-0000-0000-000000000001"
    assert system.client.get(f"/products/{missing}", headers=system.headers()).status_code == 404
    assert system.client.get(f'/products/{product["id"]}/bom-versions/{missing}', headers=system.headers()).status_code == 404
    assert system.client.get(f'/products/{missing}/bom-versions/{version["id"]}', headers=system.headers()).status_code == 404
