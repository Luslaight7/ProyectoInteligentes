# Backend — Fases 1 y 2

API FastAPI con PostgreSQL, migraciones Alembic, usuarios, cuatro roles y sesiones revocables. Fase 2 incorpora catálogo, existencias, movimientos, proveedores, pedidos externos, recepciones parciales, ajustes, reaperturas, correcciones, devoluciones y reposiciones separadas. Producción, predicción y recomendaciones se desarrollarán en fases posteriores.

## Responsabilidades

| Archivo | Función |
|---|---|
| `app/config.py` | Variables y secretos validados; conexión sin concatenar contraseñas |
| `app/database.py` | Motor SQLAlchemy y sesión transaccional por petición |
| `app/main.py` | Arranque, health, OpenAPI, correlación y errores sanitizados |
| `app/models.py` | Usuarios, sesiones y auditoría de identidad |
| `app/schemas.py` | Entradas/salidas HTTP; los hashes nunca se exponen |
| `app/security.py` | Firma JWT, cuenta activa, sesión y permisos |
| `app/accounts.py` | Alta inicial, creación y auditoría compartidas por CLI/API |
| `app/routes.py` | Login, perfil, logout y administración de usuarios |
| `app/cli.py` | Primer administrador interactivo, sin contraseña predeterminada |
| `app/materials/models.py` | Material, código único y unidad base; restricciones PostgreSQL |
| `app/materials/schemas.py` | Contratos HTTP, validación de campos y motivo obligatorio de edición |
| `app/materials/routes.py` | Consultas por los cuatro roles; altas/cambios ADM con auditoría atómica |
| `app/inventory/models.py` / `schemas.py` | Saldos, movimientos y contratos de cantidades exactas |
| `app/inventory/service.py` | Permisos vigentes, reintentos, transacción y auditoría |
| `app/inventory/routes.py` | Consultas de saldo/historial y registro ADM/ALM |
| `migrations/versions/0004_inventory.py` | Tablas, restricciones y triggers de integridad del libro/saldos |
| `app/purchasing/models.py`, `schemas.py`, `service.py`, `routes.py` | Proveedores, pedidos, partidas, eventos idempotentes y recepciones |
| `migrations/versions/0005_purchasing.py` | Esquema y triggers de recepción atómica; conserva el libro previo |
| `migrations/versions/0006_adjustments.py` | Solicitudes de conteo, doble intervención y movimientos compensatorios |
| `migrations/versions/0007_order_reopenings.py` | Ventana administrativa para revisar correcciones de pedidos cerrados |
| `migrations/versions/0008_receipt_corrections.py` | Solicitud, doble intervención y compensación inmutable de recepciones |
| `migrations/versions/0009_returns_replacements.py` | Devolución física, reposición separada y entradas parciales de reposición |
| `migrations/` y `alembic.ini` | Historia del esquema; se aplica antes de arrancar |
| `requirements.in` / `requirements.txt` | Dependencias directas y versiones exactas resueltas |
| `Dockerfile` / `.dockerignore` | Entorno reproducible sin archivos secretos locales |
| `tests/` / `pyproject.toml` | Pruebas PostgreSQL en esquemas temporales |

## Contrato disponible

| Método / ruta | Acceso | Resultado |
|---|---|---|
| GET `/health` | Público local | 200 si BD/esquema listos; 503 si no |
| GET `/docs`, `/openapi.json` | Público local | Documentación y contrato |
| POST `/auth/login` | Credenciales personales | JWT firmado con expiración |
| GET `/auth/me` | Sesión válida | Identidad y rol actuales |
| POST `/auth/logout` | Sesión válida | Revocación; siguientes usos devuelven 401 |
| GET `/users?limit=50&offset=0` | ADM | Listado paginado; máximo 100 |
| POST `/users` | ADM | Alta con username, password y rol ADM/COM/ALM/PRO |
| PATCH `/users/{id}` | ADM | Rol/activación con motivo; cambios revocan sesiones |
| GET `/materials/units` | Sesión válida | Unidades pza/kg/m y precisión prevista |
| GET `/materials` | Sesión válida | Lista por código, filtros unit/is_active, limit 1–100 y offset ≥0 |
| GET `/materials/{id}` | Sesión válida | Ficha, incluidos materiales inactivos |
| POST `/materials` | ADM | Alta con sku, name y unit; 201 o 409 si código duplicado |
| PATCH `/materials/{id}` | ADM | Nombre/activación con reason; no borra historia |
| GET `/inventory/balances` | Sesión válida | Saldos por código; filtro is_active, limit/offset |
| GET `/inventory/balances/{material_id}` | Sesión válida | Saldo registrado y versión de cambios |
| GET `/inventory/movements` | Sesión válida | Historial paginado; filtros material_id/kind |
| GET `/inventory/movements/{movement_id}` | Sesión válida | Movimiento inmutable |
| POST `/inventory/movements` | ADM/ALM | Entrada/salida con Idempotency-Key UUID; 201 nuevo, 200 reintento |
| GET `/suppliers` | ADM/COM/ALM | Proveedores paginados; filtro is_active |
| POST `/suppliers`, PATCH `/suppliers/{id}` | ADM/COM | Mantenimiento aprobado por D17; clave idempotente |
| GET `/purchase-orders`, GET `/purchase-orders/{id}` | ADM/COM/ALM | Pedido y saldos/estado por partida, atraso y fecha fiable |
| POST `/purchase-orders` | ADM/COM | Registrar pedido externo sin movimiento físico |
| POST `/purchase-orders/{id}/activate` | ADM/COM | Registrado → Pendiente, sin stock ni comunicación externa |
| PATCH `/purchase-orders/{id}/lines/{line_id}` | ADM/COM | Cantidad vigente/fecha no recibidas, con motivo |
| POST `/purchase-orders/{id}/lines/{line_id}/cancellations` | ADM/COM | Cancelar cantidad pendiente sin alterar stock |
| POST `/purchase-orders/{id}/receipts` | ADM/ALM | Recepción de una partida, movimiento y saldos atómicos |
| GET `/purchase-orders/{id}/receipts` | ADM/COM/ALM | Historial paginado de recepciones inmutables |
| POST `/purchase-orders/{id}/reopen-for-correction` | ADM | Abre revisión explícita de un pedido cerrado, sin mover stock |
| GET `/purchase-orders/{id}/reopenings` | ADM/COM/ALM | Historial de ventanas de revisión |
| POST `/receipts/{id}/corrections` | ADM/ALM | Solicita corregir la cantidad efectiva; aún no mueve stock |
| POST `/receipt-corrections/{id}/approve` | ADM distinto | Aplica una sola compensación y conserva el original |
| POST `/receipt-corrections/{id}/reject` | ADM distinto | Rechaza sin cambiar existencias |
| GET `/receipt-corrections/{id}`, GET `/receipts/{id}/corrections` | ADM/COM/ALM | Consulta solicitudes e historial |
| POST/GET `/receipts/{id}/returns` | ADM/ALM para registrar; ADM/COM/ALM consulta | Devolución física trazable sin modificar el pedido |
| GET `/supplier-returns/{id}` | ADM/COM/ALM | Consulta una devolución inmutable |
| POST/GET `/supplier-returns/{id}/replacements` | ADM/COM para registrar; ADM/COM/ALM consulta | Acuerdo externo separado, sin mover stock |
| POST/GET `/replacements/{id}/receipts` | ADM/ALM para recibir; ADM/COM/ALM consulta | Entradas físicas parciales idempotentes |

El rol se toma de la BD. Los cambios conservan al menos un administrador activo; no se aceptan privilegios extra del cliente. No hay registro público.

## Recorrido de datos

1. Cliente envía nombre/contraseña al login; se valida sin registrar el cuerpo.
2. PostgreSQL devuelve el hash; Argon2id comprueba la contraseña.
3. Sesión y auditoría se guardan en una transacción; se devuelve JWT con caducidad.
4. En `/users`, se verifican firma, caducidad, sesión, cuenta activa y rol vigente.
5. COM/ALM/PRO reciben 403; ADM puede operar. Operación y auditoría se confirman juntas o se revierten ante fallo.

Las bibliotecas criptográficas protegen la seguridad; los algoritmos propios de IA corresponden a Fase 5. No hay biblioteca de ML añadida.

El catálogo usa `FOR SHARE` sobre el usuario administrador al revalidar su permiso y `FOR UPDATE` sobre el material al modificarlo. Así, el permiso permanece estable durante la escritura y dos ediciones conservan una cadena de auditoría consistente. El código único en PostgreSQL impide duplicados incluso con altas simultáneas.

No existe DELETE de materiales ni edición de código/unidad en este incremento. Una petición que repite el estado actual no cambia fechas ni añade un evento de modificación. Crear material inicializa un registro de saldo cero; no crea movimiento ni existencias positivas. Los parámetros de cobertura, plazo y reserva se añadirán tras resolver P04.

## Garantías del bloque de movimientos

Se usan `Decimal` y `NUMERIC` sin escala coercitiva, con validaciones explícitas de rango y escala. `NUMERIC(p,3)` podría redondear una entrada antes del CHECK; aquí se rechazan cantidades con más de tres decimales. Piezas enteras, unidad base coincidente y cantidades positivas son requisitos tanto de API como de PostgreSQL. Cantidad/saldo máximos iniciales: 999999999999.999; no es configuración de abastecimiento.

La API bloquea en orden usuario, clave idempotente, material y saldo. El bloqueo asesor por hash de UUID serializa reintentos; la unicidad de la clave en la tabla es la garantía persistente. La clave es global a estos movimientos y queda asociada al actor y los datos validados. Un reintento del mismo actor/datos devuelve el original y audita el reintento; otra operación con esa clave recibe 409. No se guarda una clave de una operación fallida.

El trigger de inserción revalida actor ADM/ALM activo, unidad, material activo, cantidad y saldo; incrementa la versión y rellena saldos anterior/posterior en el movimiento. Triggers adicionales impiden UPDATE/DELETE/TRUNCATE del libro y cambios directos del saldo. El inicializador crea balances a cero para materiales nuevos; la migración hace lo mismo para el catálogo existente sin fabricar movimientos. La unidad de un material con historia queda protegida también en SQL.

Movimiento, saldo, versión y auditoría se confirman juntos por el servicio. No hay edición de historial ni ruta para ajustar el saldo directamente. El flujo `/inventory/adjustments` guarda conteo y versión; otro administrador aprueba o rechaza. Cualquier movimiento intermedio bloquea la aprobación aunque el saldo vuelva a coincidir. Las correcciones conservan el registro original y compensan mediante movimientos separados. Las devoluciones descuentan stock sin reabrir el pedido; registrar una reposición no mueve stock y cada recepción física posterior crea una entrada independiente.

## Ejecución y pruebas

Las escrituras de compras requieren `Idempotency-Key`. `purchase_events` conserva actor, operación, datos de la petición (distinguiendo campos omitidos y null), antes/después y resultado original. Las consultas exponen contratos explícitos en OpenAPI. Los estados son derivados, nunca un campo editable.

La recepción inserta `goods_receipts`; un trigger revalida actor/unidad/saldo pendiente, crea una entrada en `stock_movements` y actualiza lo recibido de la partida. La auditoría y el evento idempotente se confirman en el mismo commit. No se llama al servicio ordinario que confirmaría una transacción independiente. El nombre del proveedor se conserva en el pedido como instantánea; desactivarlo bloquea nuevos pedidos, no la recepción de pedidos anteriores.

Las migraciones posteriores no reescriben 0001–0005 ni recalculan existencias previas. No hay edición de recepciones: la corrección conserva el original, exige doble intervención y genera una compensación; si el pedido está cerrado, requiere primero una reapertura administrativa explícita. Devolución y reposición permanecen separadas del saldo recibido del pedido. La [guía de compras](../docs/GUIA_FASE_2_COMPRAS.md) describe el recorrido base. [Evidencia actual de F2-04](../docs/VERIFICACION_FASE_2_AJUSTES.md).

Seguir [la guía de Fase 1](../docs/GUIA_FASE_1.md) desde la raíz. Ejecutar:

```powershell
docker compose exec -T api pytest -q
```

Cada prueba crea un esquema `test_<UUID>`, aplica migraciones y lo elimina al terminar. No se vacía `public`, no se sustituye PostgreSQL por SQLite ni se usa `create_all`. Evidencia histórica en [Fase 1](../docs/VERIFICACION_FASE_1.md), [catálogo](../docs/VERIFICACION_FASE_2.md) y [movimientos](../docs/VERIFICACION_FASE_2_MOVIMIENTOS.md); resultado actual en [compras](../docs/VERIFICACION_FASE_2_COMPRAS.md). Prácticas de [catálogo](../docs/GUIA_FASE_2.md), [movimientos](../docs/GUIA_FASE_2_MOVIMIENTOS.md) y [compras](../docs/GUIA_FASE_2_COMPRAS.md).
