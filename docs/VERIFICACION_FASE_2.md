# Verificación de Fase 2 — catálogo de materiales

**Fecha:** 22 de noviembre de 2026. **Alcance:** F2-01; la Fase 2 completa sigue en curso. Autorización del usuario registrada antes de implementar este incremento.

Este informe conserva la evidencia de la entrega del catálogo. Posteriormente el usuario confirmó su práctica de alta (201) y consulta (200). La versión actual y las pruebas del siguiente bloque se documentan en [movimientos F2-02](VERIFICACION_FASE_2_MOVIMIENTOS.md); los pendientes y porcentajes siguientes corresponden al momento de F2-01.

## Objetivo y resultado

Catálogo de materiales con código único, nombre, unidad base y activación. Los cuatro roles pueden consultar; solo ADM crea/modifica. Auditoría y cambios se confirman juntos. No existen todavía saldos, movimientos, pedidos o recepciones.

**Resultado final: 81 pruebas aprobadas, 1 aviso, en 42.44 s.** Incluye las 39 pruebas de la base anterior y 42 casos nuevos parametrizados. Ejecutadas con PostgreSQL real en esquemas temporales aislados; no se vació la base de desarrollo.

Primera ejecución: 80 aprobadas y 1 fallida. La prueba SQL con unidad `caja` esperaba `IntegrityError`, pero PostgreSQL rechazaba primero la longitud de VARCHAR(3), dando `DataError`. Se cambió ese caso a `l`, que cabe en el campo pero no es una unidad permitida, para comprobar específicamente la restricción de unidades. La API también prueba y rechaza `caja`. Después se ejecutó de nuevo la suite completa, con el resultado aprobado indicado arriba.

## Archivos y responsabilidades

| Archivos | Cambio |
|---|---|
| `backend/app/materials/__init__.py`, `models.py`, `schemas.py`, `routes.py` | Nuevo módulo: persistencia, validaciones, consultas y cambios protegidos |
| `backend/app/accounts.py` | Revalidación opcional con bloqueo compartido del administrador durante una mutación del catálogo |
| `backend/app/main.py` | Registro del router de materiales |
| `backend/migrations/env.py` | Registro de metadatos del nuevo módulo |
| `backend/migrations/versions/0003_materials.py` | Tabla nueva; no modifica tablas de identidad |
| `backend/tests/test_materials.py` | Permisos, integridad, auditoría, concurrencia y preservación de identidad |
| `backend/tests/test_foundation.py` | Verificación de revisión/tablas actualizada; comparación ORM/migraciones existente |
| README raíz/backend, AGENTS, plan, criterios, tablero y guías | Estado de la fase, contrato, práctica y evidencia |

No se cambiaron las dependencias ni las migraciones 0001/0002 previamente aplicadas. No se implementó IA ni interfaz Kotlin.

## Comandos ejecutados

Desde la raíz del proyecto, usando el ejecutable de Docker en `%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin` porque el PATH del asistente no lo incluía. Equivalentes para una terminal donde `docker` está disponible:

```powershell
docker compose --progress plain build api
docker compose run --rm --no-deps api pytest -q
docker compose --progress plain up --build -d --wait
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/openapi.json
```

También se consultó mediante `docker compose exec -T db psql` únicamente el conteo de cuentas/administradores, revisión Alembic y conteo de materiales. Antes: **1 usuario, 1 ADM activo**. Después: **1 usuario, 1 ADM activo**, revisión **0003_materials**, **0 materiales**. No se crearon materiales de demostración en la base del usuario: la primera alta queda como práctica guiada.

Compose dejó **api y db healthy**. Desde Windows, health respondió `{"status":"ok","database":"ok"}`; OpenAPI publicó `/materials`, `/materials/units` y `/materials/{material_id}`. GET `/materials` sin token respondió **401**. Los flujos autenticados se verificaron automáticamente con cuentas temporales, sin utilizar la contraseña del usuario.

## Cobertura ejecutada

Todos los casos de la tabla pasaron. Los nombres se encuentran en `backend/tests/test_materials.py`, salvo donde se indica otro archivo.

| Regla o criterio | Pruebas | Alcance comprobado |
|---|---|---|
| Matriz de consulta; CA-SEC-11, parte materiales | `test_all_roles_can_read`, `test_non_admin_cannot_change_catalogue`, `test_catalogue_requires_session` | Los cuatro roles consultan; COM/ALM/PRO reciben 403 al crear/editar, sin efectos; sin sesión 401 |
| RN-INV-04, unidad base | `test_create_audited_unique_material`, `test_invalid_create_has_no_effect`, `test_database_rejects_invalid_material` | Unidades pza/kg/m, código único y formatos válidos en API/PostgreSQL |
| RN-INV-04; parte de CA-INV-11 | `test_update_deactivate_and_reactivate_preserve_history` | Desactivar/reactivar conserva ficha y eventos; no DELETE ni reutilización de código inactivo |
| Contrato explícito de cambios | `test_invalid_update_has_no_effect`, `test_filter_pagination_and_missing_material` | Motivo obligatorio, rechazo de null/campos extra y edición de unidad/código; filtros, paginación y 404 |
| CA-SEC-08, parte catálogo | `test_create_audited_unique_material`, `test_update_deactivate_and_reactivate_preserve_history` | Autor/rol, fecha, entidad, motivo, antes/después y correlación |
| Atomicidad del catálogo; principio de CA-SEC-09 | `test_audit_failure_rolls_back_catalogue` | Fallo tras escritura deshace alta o cambio; ninguna auditoría parcial |
| Integridad concurrente | `test_concurrent_duplicate_creates_one_material_and_audit`, `test_concurrent_updates_have_continuous_audit` | Alta duplicada: 201/409, una ficha y evento; dos ediciones: historial continuo |
| Permiso vigente durante escritura | `test_admin_role_locked_during_catalogue_transaction` | Cambio de rol bloqueado mientras se ejecuta la transacción; revalidación rechaza rol ya retirado |
| Evolución del esquema | `test_migration_preserves_existing_admin_and_audit`; `test_foundation.py` | Conserva identidad/auditoría; upgrade repetido, downgrade/upgrade solo en esquemas temporales y metadatos sin diferencias |
| Regresión Fase 1 | `test_auth.py`, `test_users.py`, `test_foundation.py` | Sesiones, revocación, permisos, último ADM, concurrencia de cuentas, errores y configuración |

## Decisiones técnicas iniciales

- Código `sku` de 1–40 caracteres, mayúsculas ASCII/números/guion/guion bajo, empezando por letra o número. No hay normalización silenciosa del código; una minúscula se rechaza.
- Nombre de 1–120 caracteres y motivo de edición de 3–300, después de quitar espacios exteriores. Código, longitud, unicidad y unidad están protegidos en PostgreSQL; el motivo forma parte del contrato API y de la auditoría.
- Unidad representada por un Enum con restricción CHECK. GET `/materials/units` comunica la precisión aprobada; todavía no acepta cantidades.
- Actualización disponible de nombre/activación; código y unidad no se editan en este incremento. No existe eliminación. Esta limitación no define un procedimiento futuro de conversión de unidades.
- Bloqueos de filas: `FOR SHARE` para conservar el permiso administrativo durante la escritura y `FOR UPDATE` para serializar las ediciones de un material. Restricción UNIQUE para altas simultáneas. Un PATCH sin diferencia real no genera un evento ficticio.
- Listas ordenadas por código, filtros opcionales por unidad y activación; límite por defecto 50, máximo 100. Fechas con zona horaria; escrituras de actualización en UTC.

## Pendientes y límites

- No se verificaron cantidades, stock negativo, idempotencia de movimientos, recepciones, ajustes ni aprobaciones: aún no existen. CA-INV-11 sigue parcial porque falta bloquear movimientos sobre materiales inactivos cuando esos movimientos se implementen. CA-SEC-11 sigue pendiente para productos de Fase 3.
- No existe consulta general de auditoría por API ni pantalla Kotlin. Los eventos se verifican directamente en PostgreSQL en las pruebas.
- La práctica manual autenticada de creación/consulta queda para el usuario; no se declara realizada por él.
- P03 (reaperturas/devoluciones) y P04 (configuración por material) siguen pendientes antes del código afectado. No se añadieron mínimos, coberturas ni plazos inventados.
- Continúa el aviso conocido de Starlette: su TestClient depreca `httpx` y sugiere `httpx2`. No falló ninguna prueba; la actualización de dependencias se tratará por separado.
- No hubo commits, pushes ni despliegues remotos. Se actualizó únicamente el entorno local autorizado.

**Hito F2-01 verificado: 3 puntos. Fase 2: 3/15 = 20 %. Proyecto: 18 %.** Cierre de Fase 2 y autorización para Fase 3 aún pendientes. Siguiente incremento: existencias y movimientos físicos.
