# Verificación de Fase 2 — ajustes, correcciones, devoluciones y reposiciones

**Fecha:** 23 de noviembre de 2026. **Hito:** F2-04 verificado. Los incrementos cubren ajustes de inventario, reaperturas, correcciones de recepción, devoluciones físicas y reposiciones separadas.

## Fase y objetivo

Registrar un conteo físico sin alterar inmediatamente el stock, y permitir que un administrador diferente del solicitante apruebe o rechace la diferencia. Una aprobación crea un movimiento compensatorio inmutable; un rechazo no mueve existencias.

## Reglas y pruebas involucradas

Se verificaron RN-INV-01/02/03/05/06/07 y CA-INV-06 a CA-INV-10, CA-INV-12/13, además de CA-SEC-04/07/08/09/12 para este flujo. Las pruebas cubren:

- solicitud por ADM/ALM y consulta por los cuatro roles;
- aprobación exclusiva de otro ADM y prohibición de autoaprobación;
- rechazo sin movimiento;
- conteos exactos, piezas enteras, unidades y versiones;
- bloqueo si hubo un movimiento intermedio, incluso cuando el saldo volvió al valor observado;
- movimientos `ajuste_entrada`/`ajuste_salida`, distintos del consumo para IA;
- idempotencia, aprobación concurrente, auditoría, rollback y defensas PostgreSQL.

## Archivos creados o modificados

- `backend/app/adjustments/`: modelos, esquemas, servicio y rutas.
- `backend/migrations/versions/0006_adjustments.py`: tablas, tipos de movimiento y triggers de doble intervención.
- `backend/tests/test_adjustments.py`: 26 pruebas del incremento.
- `backend/app/inventory/`: vínculo del movimiento con su solicitud y tipos de ajuste.
- `backend/app/main.py` y `backend/migrations/env.py`: registro del módulo.

## Explicación para estudiante

La versión del saldo funciona como el número de edición del inventario. La solicitud guarda el saldo y la versión observados durante el conteo. Si alguien registra una entrada o salida después, la versión cambia. La aprobación se bloquea aunque el saldo vuelva al mismo número, porque existió actividad entre el conteo y la revisión.

La diferencia no se escribe directamente en el saldo. PostgreSQL crea un movimiento `ajuste_entrada` o `ajuste_salida`, actualiza el saldo y aumenta su versión dentro de la misma transacción. Así se conserva qué ocurrió, quién lo solicitó, quién lo aprobó y por qué.

## Comandos y resultados reales

```powershell
docker compose --progress plain build api
docker compose run --rm --no-deps api pytest -q tests/test_adjustments.py --tb=short
docker compose run --rm --no-deps api pytest -q --tb=short
docker compose --progress plain up --build -d --wait
```

La primera ejecución encontró dos errores de la migración antes de ejecutar casos funcionales: nombre duplicado por la convención de Alembic y una expresión `CASE` ambigua. Se corrigieron. Después, las 26 pruebas nuevas pasaron.

La primera suite completa terminó con **199 aprobadas y 2 fallidas**; ambas pruebas antiguas tenían expectativas fijas del esquema `0005`. Se actualizaron para `0006` y para consultar mediante SQL al degradar deliberadamente a un esquema histórico. La ejecución final fue:

```text
201 passed, 1 warning in 123.21s
```

El aviso es la deprecación conocida de Starlette TestClient respecto de `httpx`; no representa un fallo del dominio.

## Actualización local y conservación

Antes: revisión `0005_purchasing`, un material, cuatro movimientos, un pedido, una recepción y saldo **210/version 4**. Después: revisión `0006_adjustments`, los mismos conteos y el mismo saldo; cero solicitudes de ajuste iniciales. API y BD quedaron saludables, `/health` devolvió `{"status":"ok","database":"ok"}` y OpenAPI publicó cuatro rutas de ajustes.

## Incremento posterior: reapertura administrativa

Se añadió `0007_order_reopenings` y las rutas para abrir y consultar una revisión de corrección. La reapertura solo puede hacerla ADM sobre un pedido cerrado con recepciones; no cambia cantidades, no mueve stock y no habilita recepciones ordinarias. Es idempotente, auditable, inmutable y solo puede existir una ventana activa por pedido.

Las 10 comprobaciones focalizadas pasaron y la suite completa finalizó con **209 aprobadas, 1 aviso, en 133.48 s**. Al actualizar el entorno local se conservaron un pedido, una recepción y el saldo **210/version 4**; la revisión avanzó a `0007_order_reopenings` y no se creó ninguna reapertura ficticia en los datos del usuario.

## Incremento posterior: correcciones de recepción

Se añadió `0008_receipt_corrections`. ADM o ALM puede solicitar sustituir la cantidad efectiva de una recepción; otro ADM debe aprobar o rechazar. La recepción original permanece inmutable y una aprobación genera un movimiento `correccion_entrada` o `correccion_salida`. En pedidos cerrados se exige una reapertura activa creada previamente por ADM, que se consume al resolver la solicitud.

Las pruebas verifican permisos, prohibición de autoaprobación, disminuciones y aumentos, stock nunca negativo, capacidad de la partida, cantidades efectivas tras correcciones sucesivas, consultas, inmutabilidad SQL, idempotencia, aprobación concurrente, auditoría y rollback. También se comprobó que un conflicto conserva la solicitud Pendiente y no produce efectos parciales.

La ejecución final fue **228 aprobadas y 1 aviso en 171.87 s**. El aviso es la deprecación conocida de Starlette TestClient respecto de `httpx`; no es un fallo funcional. Antes de actualizar el entorno personal: `0007_order_reopenings`, saldo 210/version 4, un pedido y una recepción. Después: `0008_receipt_corrections`, los mismos valores, cero reaperturas y cero correcciones creadas artificialmente. API y PostgreSQL quedaron saludables y `/health` devolvió `{"status":"ok","database":"ok"}`.

## Incremento final: devoluciones y reposiciones

Se añadió `0009_returns_replacements`. ADM o ALM registra directamente una devolución física vinculada a una recepción; el movimiento `devolucion_proveedor` descuenta existencias una sola vez y no modifica la entrega ni el estado del pedido. ADM o Compras puede registrar después una reposición acordada externamente; ese registro no mueve stock. ADM o ALM confirma sus entregas parciales o completas mediante movimientos `reposicion_proveedor`.

Las 21 pruebas nuevas cubren permisos D19–D20, cantidades y unidades, stock insuficiente, límites de la recepción efectiva, devoluciones concurrentes, idempotencia, reposiciones parciales, exceso sobre lo acordado, consultas, historial SQL inmutable, auditoría y rollback. También impiden que una corrección posterior reduzca la recepción efectiva por debajo de lo ya devuelto.

La suite integrada finalizó con **249 aprobadas y 1 aviso en 204.92 s**. Antes del despliegue: `0008_receipt_corrections`, saldo 210/version 4, un pedido y una recepción. Después: `0009_returns_replacements`, los mismos valores, cero reaperturas, correcciones, devoluciones, reposiciones y recepciones de reposición creadas artificialmente. API y PostgreSQL quedaron saludables.

## Pendientes

F2-04 quedó verificado y acreditó sus 3 puntos. El cierre posterior de F2-05 está documentado en [VERIFICACION_CIERRE_FASE_2.md](VERIFICACION_CIERRE_FASE_2.md); la Fase 2 completa alcanza 15/15 y el proyecto 30 %. No se inicia Fase 3 sin aprobación.
