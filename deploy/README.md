# Entorno local — Fase 1

`init-local.ps1` crea `.env` en la raíz desde `.env.example`, con dos secretos aleatorios distintos. Conserva un archivo existente y no muestra sus valores. La contraseña de PostgreSQL no es la contraseña de una cuenta de la app.

`compose.yaml` define dos servicios: API y PostgreSQL. La API publica solo `127.0.0.1:8000`; la BD queda en red privada. El volumen `inventario-inteligente_postgres_data` conserva datos al detener/recrear contenedores. Imágenes Python/PostgreSQL fijadas por digest.

La API aplica `alembic upgrade head` antes de arrancar, con un solo proceso en desarrollo. Si falla la migración, no publica el servicio. `/health` valida conexión y revisión de esquema.

Guías: [preparación Windows](../docs/ENTORNO_DESARROLLO.md), [arranque y uso](../docs/GUIA_FASE_1.md). Configuración local de desarrollo: HTTPS, privilegios separados de BD y endurecimiento previo a publicación corresponden a entrega; no se afirma que este entorno sea un despliegue de producción.
