# Verificación de solicitudes de cambio en producción

El bloque F3-04 incorpora `/production-plans/{plan_id}/change-requests` y la migración `0013_plan_change_requests`. Producción o Administración solicita un cambio de cantidad, fecha, BOM o cancelación de un plan En proceso. Un administrador distinto del solicitante toma la decisión. La creación de la solicitud conserva intacto el plan.

El número de revisión del plan cambia con su cantidad, fecha, BOM o estado. Una aprobación con una revisión desactualizada devuelve conflicto, conserva la solicitud Pendiente y audita el intento. Las entregas físicas registradas después de solicitar el cambio se incluyen al recalcular el pendiente en una aprobación válida. La aprobación guarda los valores anteriores y posteriores, conserva los movimientos y aplica el cambio una sola vez.

## Resultados

`docker compose run --rm --build api pytest -q tests/test_production_changes.py tests/test_production_plans.py tests/test_production_consumption.py tests/test_foundation.py` obtuvo **29 pruebas aprobadas** en esquemas aislados de PostgreSQL y el aviso conocido de Starlette/TestClient. Se verificaron CA-PRO-05/06/07 y CA-SEC-03/04 para planes, además de permisos, reintentos, revisión concurrente, cancelación sin reposición y conservación de consumos al cambiar la BOM. Los criterios de conciliación con pronóstico corresponden al motor de la Fase 6.

P05 quedó decidido mediante D22 y D23. Para la demanda adicional del pronóstico, la Fase 6 usará la BOM vigente al generar la proyección y guardará su identificador. Si falta, notificará que los materiales de esa demanda no son calculables.

Con autorización del usuario, `docker compose up -d --build api` actualizó la API local. `alembic current` confirmó `0013_plan_change_requests (head)`. `/health` devolvió estado `ok` para la API y la base de datos. Swagger respondió con HTTP 200 y OpenAPI incluyó las tres rutas de solicitudes de cambio.

## Aceptación manual en Swagger

El usuario completó las cinco pruebas. Inició el plan `3b12f603-d08e-482c-a925-c364bd7c23a9` y solicitó cambiar de uno a dos tableros. La API bloqueó la autoaprobación con HTTP 403. La cuenta `admin_revision` aprobó la solicitud `074eccd0-f985-4375-a8db-1cf8873a494b`. La consulta final mostró el plan En proceso con BOM v2, 20 tornillos requeridos, 12 consumidos, 8 pendientes y 0 de exceso.

Una consulta de solo lectura confirmó que solicitante y revisor son distintos, que la solicitud está Aprobada y que el saldo físico quedó en 198 piezas con versión 12. Los movimientos vinculados suman 12 piezas y se conservaron al modificar el plan. Ver [recorrido guiado](GUIA_FASE_3_CAMBIOS.md).

## Cierre integrado de Fase 3

El 25 de noviembre de 2026, `docker compose run --rm --build api pytest -q` terminó con **288 pruebas aprobadas** en 200.67 s y el aviso conocido del cliente HTTP de pruebas. Las cuatro entregas de la fase quedan verificadas mediante sus pruebas y las prácticas locales de [BOM](VERIFICACION_FASE_3_BOM.md), [planes](VERIFICACION_FASE_3_PLANES.md), [consumos](VERIFICACION_FASE_3_CONSUMOS.md) y solicitudes. El avance acreditado es 10 de 10 puntos de la fase y 40 % del proyecto. La Fase 4 queda pendiente de autorización.
