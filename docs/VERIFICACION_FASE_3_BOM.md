# Verificación F3-01 — productos terminados y BOM versionadas

**Fecha:** 24 de noviembre de 2026  
**Estado:** verificado automáticamente; Fase 3 continúa en curso.

## Alcance entregado

- Catálogo de productos terminados sin unidad ni stock físico, mantenido solo por Administración.
- BOM de un nivel creadas por Administración o Producción.
- Creación completa y sellado atómico: una versión sellada no permite editar, agregar o borrar partidas.
- Numeración consecutiva por producto y una sola versión vigente.
- Activación de v2 sin modificar el contenido de v1 y sin generar movimientos de inventario.
- Unidades compatibles con el material y cantidades exactas: piezas enteras; kg/m hasta tres decimales.
- Consulta para los cuatro roles, auditoría de altas/cambios/activaciones y bloqueo 401/403.

## Archivos principales

- `backend/app/production/models.py`, `schemas.py`, `routes.py`
- `backend/migrations/versions/0010_products_bom.py`
- `backend/tests/test_production_bom.py`
- Registro del router en `backend/app/main.py` y de modelos en `backend/migrations/env.py`

## Pruebas reales

```text
docker compose run --rm --build api pytest -q
268 passed, 1 warning in 177.86s
```

La suite usa PostgreSQL real y un esquema aislado por prueba. Cubre migración y correspondencia con modelos, permisos, auditoría, rollback, versiones concurrentes, validación de unidades/cantidades, sello inmutable, activación v1→v2 y ausencia de movimientos físicos. El único aviso es la deprecación ya conocida de `TestClient` de Starlette/httpx; no es una falla funcional.

## Verificación en el entorno local

Con autorización del usuario, `docker compose up -d --build api` actualizó la API local. `docker compose exec -T api alembic current` confirmó `0010_products_bom (head)`. `/health` devolvió `{"status":"ok","database":"ok"}`, `/docs` respondió con HTTP 200 y `/openapi.json` incluyó el catálogo de productos y las rutas de consulta, creación y activación de BOM.

## Práctica manual en Swagger

El usuario completó las siete pruebas del catálogo y las BOM del producto `TAB-DEMO-001`. La consulta final mostró la v1 inactiva con 8 tornillos M6 por tablero y la v2 vigente con 10. Ambas versiones seguían disponibles y conservaban sus cantidades. La práctica verifica el historial de la BOM. La conservación de una versión por un plan se comprobará cuando se implementen los planes.

## Reglas y criterios

- RN-PRO-03: crear catálogo/BOM no mueve stock.
- RN-PRO-04: BOM de un nivel, cantidades positivas, unidades compatibles, una vigente e historial inmutable.
- RN-PRO-05: la activación de otra versión no sobrescribe versiones previas.
- Matriz: ADM mantiene productos; ADM/PRO crea y activa BOM; todos consultan.
- Cobertura parcial de CA-PRO-03; su comprobación completa llegará cuando los planes conserven v1.

## Pendiente de la fase

No se implementaron todavía planes, estados, salidas vinculadas, solicitudes de cambio ni conciliación de demanda. P05 permanece abierto hasta el bloque que lo necesita. No hay IA, abastecimiento ni interfaz en este incremento.
