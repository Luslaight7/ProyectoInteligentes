# ADR 0001 — Base técnica y sesiones de Fase 1

Estado: decisión técnica dentro de Fase 1 autorizada. Fecha: 22 de noviembre de 2026. No modifica reglas de negocio ni añade servicios externos.

## Base elegida

Python 3.13, FastAPI, Pydantic Settings, SQLAlchemy 2.0 con psycopg 3 y Alembic. PostgreSQL 17 con imagen oficial y volumen propio. Las versiones resueltas en Linux se fijan en `backend/requirements.txt`; no se afirma que sean las únicas compatibles ni se exige la familia más reciente.

Acceso síncrono a PostgreSQL para simplificar sesiones y transacciones. Una sesión por petición, commit explícito de operaciones completas y rollback ante fallos. Nunca `create_all` como sustituto de migraciones.

Dos servicios Compose, API y BD. Solo la API publica puerto, enlazado a `127.0.0.1`; PostgreSQL queda en red privada. Una cuenta de BD local para migraciones y aplicación durante desarrollo; no es configuración endurecida de producción. No escalar el arranque simultáneo de migraciones a varios workers sin separar antes su ejecución.

## Sesiones y permisos del segundo bloque

JWT firmado HS256 con clave aleatoria local; duración configurable inicial 30 minutos. Incluye identificadores de usuario/sesión, caducidad, emisor y audiencia, nunca contraseña. Sesión persistida para logout/revocación. Rol vigente y activación se consultan en PostgreSQL, no se confían al cliente ni a un rol antiguo del token.

Argon2id mediante pwdlib protege contraseñas; la exigencia de algoritmos propios corresponde a IA, no a reinventar criptografía. Alta inicial por comando local con contraseña oculta y confirmación; sin cuenta predeterminada. No hay registro público, refresh token, recuperación por correo ni MFA. Al expirar se requiere nuevo login. Desactivar una cuenta o cambiar rol revoca sesiones. Se protege al último administrador activo para evitar perder acceso administrativo.

JWT sin estado reduciría consultas, pero impediría revocación inmediata. Tokens opacos serían posibles; se elige JWT por el contrato de firma. No se añaden servicios OAuth externos: el login JSON con Bearer no pretende implementar un servidor OAuth completo.

Errores y logs omiten valores sensibles. Auditoría mínima de cuentas y sesiones; auditoría empresarial en sus fases. La protección contra fuerza bruta distribuida y HTTPS se revisarán antes de publicar; este incremento escucha solo localmente.

## Verificación

Arranque real, `/health` con conexión y revisión Alembic, OpenAPI, migraciones repetibles y tests PostgreSQL en esquema temporal. Probar 401/403, expiración, firma inválida, logout, desactivación, rol vigente, restricciones de BD y rollback de auditoría/operación. No modificar datos de desarrollo con tests.

Referencias: [seguridad FastAPI](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/), [psycopg/SQLAlchemy](https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#module-sqlalchemy.dialects.postgresql.psycopg), [Alembic](https://alembic.sqlalchemy.org/en/latest/tutorial.html), [imagen PostgreSQL](https://hub.docker.com/_/postgres).
