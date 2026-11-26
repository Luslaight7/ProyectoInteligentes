# Verificación de Fase 2 — existencias y movimientos ordinarios

**Fecha:** 22 de noviembre de 2026. **Hito:** F2-02. Continuación autorizada por el usuario tras comprobar personalmente el catálogo (POST 201 y GET 200). No se inició Fase 3.

Informe histórico de esa entrega. Después el usuario confirmó la práctica de movimientos: dos entradas de 100, reintento sin duplicación, salida de 30 y rechazo de salida 250; GET confirmó saldo 170 y versión 3. La entrega siguiente se documenta en [F2-03 compras](VERIFICACION_FASE_2_COMPRAS.md). Los pendientes y porcentajes siguientes corresponden al cierre original de F2-02.

## Fase y objetivo

Registrar entradas/salidas ordinarias de materiales, consultar saldos e historial y garantizar cantidades exactas, no negativos, permisos, idempotencia y auditoría atómica. No incluye compras, recepciones de pedidos, ajustes, devoluciones ni correcciones autorizadas.

**Resultado final: 143 pruebas aprobadas, 1 aviso, en 47.86 s.** Son las 81 pruebas previas más 62 casos nuevos parametrizados de inventario. Se ejecutaron realmente en PostgreSQL, con esquemas temporales aislados.

## Archivos creados/modificados

| Archivo | Responsabilidad |
|---|---|
| `backend/app/inventory/__init__.py` | Módulo de inventario |
| `backend/app/inventory/models.py` | Saldo, versión y libro de movimientos; tipos numéricos y restricciones |
| `backend/app/inventory/schemas.py` | Entrada/salida HTTP; cantidades exactas y campos explícitos |
| `backend/app/inventory/service.py` | Revalidación de permisos, clave idempotente, operación/auditoría en transacción |
| `backend/app/inventory/routes.py` | Consultas paginadas y registro ADM/ALM |
| `backend/app/main.py`, `backend/migrations/env.py` | Registro de rutas y entidades |
| `backend/migrations/versions/0004_inventory.py` | Tablas, inicialización de saldos, triggers y restricciones PostgreSQL |
| `backend/tests/test_inventory.py` | 62 casos nuevos de API, BD, concurrencia, rollback y migración |
| `backend/tests/test_foundation.py` | Tablas/revisión esperadas actualizadas; comprobación de metadatos conservada |
| `docs/GUIA_FASE_2_MOVIMIENTOS.md` | Práctica guiada y conceptos nuevos |
| README raíz/backend, AGENTS, plan, criterios, tablero y guías | Estado, contratos, enlaces y alcance actualizado |

No se cambiaron las dependencias ni las revisiones 0001–0003 ya aplicadas. La revisión 0004 se probó antes de aplicarla al entorno personal.

## Explicación para estudiante: cómo y por qué funciona

El saldo es un resumen del libro de movimientos. Crear un material genera una fila de saldo cero; todavía no ha entrado nada al almacén registrado. Al insertar un movimiento, un trigger —una función que PostgreSQL ejecuta automáticamente— comprueba el material, la unidad, el actor y la cantidad, bloquea las filas necesarias, calcula el nuevo saldo y aumenta su versión. La API guarda la auditoría y confirma todo junto. Si algo falla, también se revierte lo hecho por el trigger.

Una salida no puede consumir un saldo leído antes de otra salida concurrente: debe esperar el bloqueo y revisar el saldo vigente. El historial original no se puede editar, eliminar ni truncar mediante operaciones SQL ordinarias. No se puede editar el saldo directamente para saltarse el libro.

Las cantidades usan `Decimal` en Python y `NUMERIC` sin escala coercitiva en PostgreSQL. Se valida `scale(quantity) <= 3`, además de rango, signo y piezas enteras. Así no se usa `float` ni se redondea una captura inválida antes de comprobarla. Por API se envían textos como `"0.125"` o enteros JSON.

Cada movimiento confirmado conserva un UUID único de idempotencia. El mismo actor puede repetir la misma petición con esa clave: se devuelve el movimiento original y se audita el reintento sin cambiar stock. Cambiar sus datos o su actor con esa clave da 409. La respuesta de un reintento conserva el saldo histórico de la operación; el saldo actual se consulta en `/inventory/balances`.

## Comandos ejecutados y entorno local

Se usó Docker Desktop con el ejecutable de `%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin` y ese directorio agregado al PATH del proceso del asistente. Equivalentes habituales desde la raíz:

```powershell
docker compose --progress plain build api
docker compose run --rm --no-deps api pytest -q --tb=short
docker compose --progress plain up --build -d --wait
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/openapi.json
git diff --check
```

Se realizaron consultas de conteos y revisión con `docker compose exec -T db psql`; no se consultaron contraseñas ni se pidió el token del usuario.

| Comprobación | Antes de actualizar | Después |
|---|---|---|
| Usuarios / administradores activos | 1 / 1 | 1 / 1 |
| Materiales del usuario | 1 | 1 |
| Migración | 0003_materials | 0004_inventory |
| Registros de saldo | Aún no existía tabla | 1, cantidad 0, versión 0 |
| Movimientos | Aún no existía tabla | 0 |

Compose dejó **api y db healthy**. Health devolvió `{"status":"ok","database":"ok"}`. OpenAPI expuso las cuatro rutas de inventario y el encabezado requerido `Idempotency-Key`. GET `/inventory/balances` sin sesión devolvió **401**. Los flujos autenticados fueron probados con usuarios temporales; la práctica personal de movimientos queda pendiente. No se registraron movimientos ficticios en la base personal.

`git diff --check` terminó sin errores de espacios; Git mostró su aviso de conversión futura LF/CRLF para README. Las revisiones downgrade/upgrade se ejecutaron únicamente en esquemas temporales, nunca contra la base personal.

## Resultados reales de pruebas

Primera ejecución: **141 aprobadas, 1 fallida**. Falló el ayudante que construye el cuerpo de prueba porque recibió `material_id` dos veces al preparar el caso de material inexistente. Se corrigió su nombre de parámetro y la suite completa pasó: **142 aprobadas**. En revisión posterior se hizo explícito el límite de escala en PostgreSQL, incluyendo ceros adicionales (`1.0000`), y se añadió su caso SQL. La suite completa final arrojó **143 aprobadas, 1 aviso, en 47.86 s**.

El aviso es el ya conocido de Starlette TestClient sobre deprecación de `httpx` en favor de `httpx2`; no es un fallo de inventario. No se actualizó el conjunto de dependencias en este incremento.

Todos los nombres siguientes están en `backend/tests/test_inventory.py`, salvo indicación explícita:

| Regla/criterio | Pruebas ejecutadas | Resultado comprobado |
|---|---|---|
| RN-INV-01; CA-INV-01 | `test_entry_exit_audit_and_zero_stock`, `test_insufficient_stock_has_no_partial_effect` | Entrada/salida exactas; llegar a cero permitido; salida 150 sobre 100 rechazada sin efectos |
| CA-INV-02 | `test_concurrent_outflows_cannot_overdraw`, `test_database_concurrency_also_protects_stock` | Sobre 100, salidas simultáneas de 70 y 50: exactamente una aceptada, tanto por API como directamente en PostgreSQL |
| RN-INV-06; CA-INV-03 | `test_idempotent_retry_returns_original_and_audits_replay`, `test_concurrent_same_key_applies_once`, `test_key_cannot_be_reused_with_changed_data_or_actor` | Reintentos secuenciales/simultáneos no duplican; auditoría del reintento; clave incompatible da 409 |
| RN-INV-03; CA-INV-04/05 | `test_invalid_movement_rejected_without_change`, `test_decimal_quantities_are_exact_and_never_rounded`, `test_postgres_rejects_invalid_movements_without_api` | Rechaza cero/negativos/fracción de pieza, unidad equivocada, exceso de decimales, NaN/infinito y fuera de rango; kg/m exactos |
| RN-INV-02/04; CA-INV-11 | `test_inactive_material_preserves_history_blocks_new_but_allows_retry`, `test_postgres_protects_ledger_and_balance`, `test_postgres_rejects_actor_inactive_material_and_duplicate_key` | Inactivo conserva ficha/saldo/historia; bloquea nuevas entradas/salidas; historial inmutable; no cambia unidad con historia |
| RBAC, CA-SEC-05/06 | `test_inventory_roles`, `test_no_session_and_disabled_account_rejected` | Consulta por cuatro roles; escritura ADM/ALM; 401 sin sesión o deshabilitado y 403 para COM/PRO |
| CA-SEC-08 | `test_entry_exit_audit_and_zero_stock`, `test_idempotent_retry_returns_original_and_audits_replay` | Actor/rol, operación, fecha, motivo, referencia, antes/después y correlación auditados |
| Atomicidad; principio de CA-SEC-09 | `test_movements_and_audit_rollback_together_and_key_can_retry` | Fallo después de aplicar trigger revierte saldo, versión y movimiento; la misma clave puede reintentarse |
| Base para RN-INV-07 | `test_stock_version_detects_intermediate_changes` | Saldo vuelve al mismo número, pero versión aumenta; aún no implementa aprobación del ajuste |
| API y límites | `test_queries_filters_pagination_and_no_mutation_routes`, `test_missing_invalid_key_and_unknown_material`, `test_capacity_overflow_has_no_effect` | Filtros/paginación, 404, encabezado obligatorio, sin PATCH/DELETE y sin desbordamiento |
| Migración | `test_migration_initializes_existing_materials_without_fabricating_movements` y `test_foundation.py` | Conserva catálogo; inicializa cero sin inventar entradas; migraciones reversibles en pruebas, repetibles y sin diferencias ORM/esquema |
| Regresión previa | `test_auth.py`, `test_users.py`, `test_materials.py`, `test_foundation.py` | Las 81 pruebas anteriores siguen aprobadas |

## Parámetros y decisiones técnicas iniciales

- Cantidad/saldo máximo: `999999999999.999`; para piezas se exige valor entero. Este límite técnico no determina coberturas, mínimos o plazos de abastecimiento.
- Clave UUID global para movimientos confirmados, asociada al actor y los datos normalizados por el contrato. No caduca en este incremento. La clave de un intento fallido no queda reservada. Nuevo movimiento devuelve 201; reintento reconocido, 200 y `Idempotency-Replayed: true`.
- El bloqueo asesor usa 64 bits de SHA-256 de la clave; una colisión solo serializaría dos claves distintas, no las confundiría. La comparación y unicidad persistente usan el UUID completo.
- Orden de bloqueos: usuario (`FOR SHARE`), clave idempotente, material y saldo (`FOR UPDATE`). La revalidación conserva los permisos durante la escritura y coordina con la desactivación del material.
- Libro inmutable por triggers; el saldo solo se inicializa desde el alta de material o cambia desde inserciones de movimientos. La versión aumenta una vez por movimiento, nunca por reintento.
- Referencia de 1–100 caracteres, motivo de 3–300, sin espacios exteriores. Fecha del servidor, instante con zona horaria; sin captura retroactiva en esta API.
- Listados limitados por defecto a 50, máximo 100. Historial ordenado por fecha descendente e ID de desempate; la versión por material conserva la secuencia de cambios.

## Casos pendientes y límites

No están implementados ajustes, autorizaciones de doble intervención, correcciones, devoluciones, compras/recepciones ni relaciones con planes. No se declara superado CA-INV-06 a CA-INV-10, CA-INV-12/13, ni los criterios empresariales de compras/producción. F2-04 debe usar la versión de saldo para rechazar conteos desactualizados sin autoaprobar ni editar originales.

Las rutas actuales registran movimientos ordinarios; no sustituyen los futuros flujos de corrección o recepción de pedidos. La referencia es texto trazable, no una relación con un pedido/plan. La IA todavía no consume estos datos; no se equipara una salida a toda la demanda solicitada.

P03/P04 siguen pendientes antes de sus bloques afectados. No hay nuevas librerías de ML, proveedor externo ni interfaz Kotlin. No hubo commits, pushes, borrado de volumen ni despliegue remoto.

## Próximo incremento y avance

Práctica personal: consultar el saldo, registrar entrada y salida con claves diferentes, repetir una petición con su clave original y verificar el historial. [Guía paso a paso](GUIA_FASE_2_MOVIMIENTOS.md).

F2-02 aporta **4 puntos** al proyecto. Fase 2 acumula **7/15 = 46.7 %**; avance total **22 %**. Siguiente implementación: F2-03, proveedores, pedidos externos y recepciones parciales. Fase 2 continúa abierta y Fase 3 requiere aprobación posterior.
