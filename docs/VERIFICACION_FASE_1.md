# Evidencia de Fase 1

Fecha: **22 de noviembre de 2026**. Autorización: «Autorizo», seguida de «continuemos donde nos quedamos». Alcance: backend/BD, configuración, migraciones, autenticación y roles. Fase 2 sin iniciar.

## Resultado observado

| Comprobación | Resultado real |
|---|---|
| `docker compose up --build -d --wait` | Dos servicios healthy: api y db |
| HTTP desde Windows a `/health` | 200; status=ok, database=ok |
| `/openapi.json` | Rutas de salud, login, perfil, logout y usuarios |
| `alembic current` | `0002_identity (head)` |
| `python -m pip check` en api | No broken requirements found |
| PostgreSQL | 17.12 (Debian 17.12-1.pgdg12+1) |
| Suite final `docker compose exec -T api pytest -q` | **39 passed, 1 warning in 12.60s** |
| Usuarios en desarrollo tras la suite | **0**; administrador personal pendiente de alta interactiva |
| Esquemas `test_*` restantes | **0** |
| `docker compose config --quiet` y `python -m app.cli --help` | Configuración válida y ayuda del alta inicial ejecutable, sin crear cuentas |
| Revisión documental final | 21 documentos UTF-8 y 62 referencias locales válidas; `git diff --check` sin errores |
| Configuración secreta local | `.env` ignorado, `.env.example` permitido; los dos secretos generados no aparecen en archivos versionables |

Pruebas ejecutadas por el asistente en contenedores locales, distintas del hello-world de Fase 0 aportado por el usuario. No se imprimieron ni versionaron secretos de `.env`.

**Fase 1 completada (10 puntos). Avance total: 15 %**, sumando los 5 puntos de Fase 0. Fase 2 requiere nueva autorización. Los servicios se dejan ejecutándose localmente para la comprobación del usuario.

## Cobertura por archivo

| Archivo | Cobertura observada | Criterios |
|---|---|---|
| `tests/test_foundation.py` | Health/OpenAPI, BD caída, esquema ausente, migración repetida, downgrade/upgrade temporal, modelos contra migración, configuración y URL | Arranque, conexión y migración de Fase 1 |
| `tests/test_auth.py` | 401, contraseña inválida, perfil sin hash, Argon2id, logout, expiración token/BD, firma/audiencia/claims, usuario-sesión, validación sin secretos y cache-control | CA-SEC-05/06/10 en identidad implementada |
| `tests/test_users.py` | 403, altas únicas/paginación, auditoría, desactivación, revocación por cambio de rol, rol vigente, último ADM, bootstrap único, rollback, restricciones SQL y concurrencia | CA-SEC-08/09/10 en cuentas/sesiones; base RBAC |

No se afirma ejecución de CA-SEC-01/02/03/04/07/11/12/13 en sus operaciones empresariales: recepción, cancelación, aprobación doble, catálogo y demo de cinco cuentas corresponden a sus fases. No hay implementación/tests de inventario, BOM, IA, abastecimiento, notificaciones o Kotlin.

## Ejecuciones y correcciones

1. Primer bloque: API/BD y revisión `0001_baseline`, salud correcta. Punto inicial sin tablas empresariales.
2. Segundo bloque: `0002_identity` crea usuarios, sesiones y auditoría; no se alteró una migración aplicada para introducir las tablas.
3. Primera suite: **35 passed, 2 failed**. Dos comprobaciones mal formuladas: palabra `input` en texto en vez del campo JSON, y rol inválido de cuatro caracteres rechazado por longitud antes del CHECK de roles. Se corrigieron los tests para comprobar el campo y un rol inválido de tres caracteres.
4. Caché pytest movida a `/tmp` para usuario sin privilegios; dos casos añadidos de concurrencia administrativa. Suite final: 39 aprobadas.
5. Permanece aviso de deprecación Starlette por httpx/TestClient. No falló la ejecución y las versiones están fijadas. Revisar el cliente de pruebas al actualizar dependencias; no se ocultó el aviso.

## Decisiones y límites

Python 3.13, FastAPI 0.165.0, SQLAlchemy 2.0.58, psycopg 3.3.9 y Alembic 1.20.1. Dependencias directas/transitivas fijadas; imágenes Python/PostgreSQL por digest. Parámetros en [ADR 0001](adr/0001-base-y-sesiones.md).

La API corre como usuario sin privilegios y escucha en localhost. La cuenta PostgreSQL local sirve para aplicación/migraciones: privilegios separados, HTTPS y endurecimiento previo a publicación no están terminados. No hay rate limiting distribuido, MFA ni recuperación de cuentas; no publicar esta configuración en Internet.

PowerShell bloqueó el script local. Se autorizó una excepción solo para el proceso, sin alterar la política permanente. Docker necesitó acceso autorizado fuera del entorno restringido y la ruta de su auxiliar de credenciales en PATH; no se reinstalaron herramientas.

El administrador personal se deja al usuario para que elija contraseña sin compartirla. El flujo subyacente de bootstrap fue probado; no se ejecutó el comando interactivo en su nombre ni se creó cuenta oculta.

No hubo commits, pushes, despliegue público ni borrado de datos de desarrollo. Solo se limpiaron esquemas temporales de tests. [Guía reproducible](GUIA_FASE_1.md).
