# Verificación de salidas vinculadas a planes

El bloque F3-03 implementa D22 con `POST /production-plans/{plan_id}/consumptions`. Administración y Almacén registran materiales de la BOM del plan mientras esté Planificado o En proceso. La migración `0012_production_consumption` agrega la referencia al plan en el libro de movimientos. El alta y la auditoría se confirman en la misma transacción que el descuento del saldo. La ruta de inventario permite filtrar los movimientos por `production_plan_id`.

El detalle del plan separa lo requerido según la BOM, lo entregado físicamente, el pendiente y el exceso. Una entrega de 25 piezas cuando quedan 20 pendientes requiere stock para las 25, deja pendiente cero y agrega 5 de exceso. Si se cambia la BOM y sale de ella un material ya entregado, el historial conserva su consumo. Tampoco se acredita material al cancelar un plan.

La prueba de CA-PRO-02 entrega 50 kg sobre 200 requeridos, consulta 150 pendientes y comprueba el descuento físico. Las pruebas también cubren reintentos, conflictos de clave, consumos ordinarios que no se atribuyen a planes, cambios de BOM, cancelación, permisos, stock insuficiente, protección en PostgreSQL y salidas concurrentes. El flujo de aprobación de cambios en planes En proceso y la conciliación quedan para sus bloques correspondientes.

Las 23 pruebas de consumos, planes y migraciones pasaron en esquemas temporales mediante `docker compose run --rm --build api pytest -q tests/test_production_consumption.py tests/test_production_plans.py tests/test_foundation.py`.

La suite completa mediante `docker compose run --rm api pytest -q` obtuvo **282 pruebas aprobadas** y el aviso conocido de deprecación de Starlette/TestClient.

Con autorización del usuario, `docker compose up -d --build api` actualizó la API local. `alembic current` confirmó `0012_production_consumption (head)`. La API y PostgreSQL devolvieron estado `ok` en `/health`. Swagger respondió con HTTP 200 y OpenAPI mostró `POST /production-plans/{plan_id}/consumptions`. Ver [guía de Swagger](GUIA_FASE_3_CONSUMOS.md).

## Práctica manual en Swagger

El usuario completó las seis pruebas con el plan `3b12f603-d08e-482c-a925-c364bd7c23a9` de un tablero y 10 tornillos requeridos. Con el plan Planificado, registró una primera salida de 4 piezas y el saldo bajó de 210 a 206. El reintento devolvió el mismo movimiento y el detalle del plan confirmó 4 consumidos, 6 pendientes y 0 de exceso. La segunda salida fue de 8 piezas y dejó el saldo en 198 con versión 12. La consulta final del plan confirmó 12 consumidos, 0 pendientes y 2 de exceso.
