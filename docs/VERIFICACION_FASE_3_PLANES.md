# Verificación de planes de producción

El bloque F3-02 añade `/production-plans` y la migración `0011_production_plans`. El plan registra producto, cantidad entera de unidades, fecha y la versión vigente de BOM en el momento del alta. Si el plan está Planificado, se puede seleccionar explícitamente otra BOM sellada del mismo producto. La base de datos comprueba que la versión pertenezca al producto.

La API multiplica la cantidad de cada material por unidad de producto por la cantidad de productos del plan. Por ejemplo, 100 tableros con 2 kg por tablero requieren 200 kg. Se usa aritmética decimal exacta y cada material conserva su unidad. Las necesidades son teóricas y el stock físico se registra en el libro de movimientos.

D21 se aplica en el servidor. Administración y Producción pueden crear, editar un plan Planificado, iniciarlo, completarlo o cancelarlo mientras siga Planificado. Almacén y Compras tienen acceso de consulta. La edición o cancelación directa de un plan En proceso se rechaza. Su flujo de solicitud y aprobación corresponde a F3-04.

La API conserva el resultado de cada operación para los reintentos con la misma clave de idempotencia. Los cambios y su auditoría se confirman en una transacción. El bloqueo del plan permite que solo una transición incompatible se aplique cuando llegan dos a la vez.

Las pruebas del bloque cubren CA-PRO-01, CA-PRO-03, CA-PRO-04, la ruta de rechazo de CA-PRO-05 y CA-PRO-11 y CA-PRO-13. El flujo de aprobación, los consumos vinculados y la conciliación se verifican en sus respectivos bloques. Ver [práctica en Swagger](GUIA_FASE_3_PLANES.md).

El comando `docker compose run --rm --build api pytest -q` dio **276 pruebas aprobadas** en PostgreSQL con esquemas aislados. La suite verifica la migración, la correspondencia con los modelos, los permisos, la idempotencia, la auditoría y las transiciones concurrentes. Apareció el aviso conocido de deprecación de Starlette/TestClient.

Con autorización del usuario se actualizó la API local con `docker compose up -d --build api`. `alembic current` confirmó `0011_production_plans (head)`. La API y PostgreSQL devolvieron estado `ok` en `/health`. Swagger respondió con HTTP 200 y OpenAPI incluyó las tres rutas de planes.

## Práctica manual en Swagger

El usuario completó las cinco pruebas del plan `d1a16f54-b8ca-49ff-8a5e-ea4762e6b0b4` para 20 tableros. Registró el plan con la BOM v2 y 200 tornillos requeridos. Cambió explícitamente a la BOM v1 mientras el plan seguía Planificado y verificó que el requisito bajó a 160. Después confirmó el estado En proceso y el mensaje de rechazo al intentar editar la cantidad directamente. Por último confirmó el estado Completado.
