# Guía de Fase 1 — arrancar y comprobar el backend

API/BD, migraciones y autenticación implementadas. La interfaz de negocio llegará en Fase 8; ahora usamos la documentación interactiva de FastAPI.

## 1. Abrir la carpeta

Con Docker Desktop funcionando, abrir PowerShell:

```powershell
Set-Location 'C:\Users\LuSlaight\Documents\ProyectoInteligentes'
```

Si no aparece `docker`, abrir una terminal nueva. En este equipo también se encontró en `%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin`. El asistente usó esa ruta porque su PATH conservaba el estado previo a la instalación.

## 2. Configuración local (ya generada en este equipo)

En otra copia del repositorio, generar secretos con:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\deploy\init-local.ps1
```

La excepción afecta solo ese proceso; no cambia la política permanente de Windows. En esta sesión se autorizó antes de usarla. El script es revisable, crea `.env`, conserva uno existente y no muestra sus valores. No compartir ni versionar `.env`.

| Variable | Uso |
|---|---|
| POSTGRES_DB / POSTGRES_USER | BD y cuenta local del servicio; no son cuentas de la app |
| POSTGRES_PASSWORD | Secreto de conexión aleatorio |
| JWT_SECRET | Clave distinta para firmar tokens |
| ACCESS_TOKEN_MINUTES | Caducidad, valor técnico inicial 30 |
| API_PORT | Puerto local, valor inicial 8000 |

Cambiar POSTGRES_PASSWORD en `.env` después de inicializar el volumen no cambia la contraseña ya guardada por PostgreSQL. No regenerar configuración ni borrar volúmenes para resolver errores sin revisar su causa. Cambiar JWT_SECRET invalida tokens anteriores.

## 3. Arrancar

```powershell
docker compose up --build -d --wait
docker compose ps
```

`--build` prepara la imagen, `-d` deja servicios en segundo plano y `--wait` espera sus verificaciones de salud. Deben aparecer api y db healthy. Abrir [salud de la API](http://127.0.0.1:8000/health):

```json
{"status":"ok","database":"ok"}
```

También desde PowerShell:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
docker compose exec -T api alembic current
```

Revisión al cierre de Fase 1: `0002_identity`; catálogo: `0003_materials`; movimientos: `0004_inventory`. Con compras/recepciones, la revisión actual es `0005_purchasing (head)`. Health comprueba disponibilidad de BD/esquema; los comportamientos de negocio se verifican mediante sus pruebas.

## 4. Crear tu primer administrador

Una instalación nueva está inicialmente sin usuarios. En este equipo el usuario ya creó su administrador; no debe repetir este paso. Solo en una instalación sin cuentas:

```powershell
docker compose exec api python -m app.cli bootstrap-admin
```

Elegir nombre de 3–32 caracteres, empezando por letra minúscula y usando letras minúsculas sin acentos, números o guion bajo. Elegir contraseña propia de 12–128 caracteres y repetirla. No se muestra al escribir: es normal. No pasarla como argumento ni enviarla al chat.

Solo funciona antes de que exista cualquier usuario. Después, las altas requieren una sesión ADM. Contraseñas distintas no crean cuenta. No hay cuentas predeterminadas ni recuperación automática implementada.

## 5. Probar con Swagger UI

1. Abrir [documentación interactiva](http://127.0.0.1:8000/docs).
2. Expandir `POST /auth/login`, pulsar **Try it out** y sustituir username/password por los propios.
3. Pulsar **Execute**. La respuesta 200 contiene `access_token`, `token_type` y `expires_in`.
4. Copiar solo el valor del token; es una credencial temporal, no compartirlo.
5. Pulsar **Authorize** arriba, pegar el token en el campo Bearer y confirmar.
6. Ejecutar `GET /auth/me`: usuario activo y rol ADM, sin contraseña ni hash.
7. Ejecutar `GET /users`: listado de cuentas sin secretos.

Crear otra cuenta con `POST /users`: username, password y role (`ADM`, `COM`, `ALM` o `PRO`). No se sembraron usuarios de demo en desarrollo.

Para probar permisos, crear COM, iniciar sesión con ella y sustituir el token en Authorize. Consultar `/users` devuelve **403**. Token ausente, inválido, expirado o revocado devuelve **401**.

`POST /auth/logout` devuelve **204**, sin cuerpo. Reutilizar su token en `/auth/me` da 401. Desactivar una cuenta o cambiar rol revoca sus sesiones; reactivarla requiere login nuevo.

## 6. Pruebas

```powershell
docker compose exec -T api pytest -q
```

Usuarios y claves temporales se generan en esquemas separados y se eliminan al terminar; no se tocan cuentas de desarrollo. Evidencia y límites en [VERIFICACION_FASE_1.md](VERIFICACION_FASE_1.md).

## 7. Consultar y detener

```powershell
docker compose logs --tail 50 api
docker compose stop
docker compose start --wait
```

Detener conserva el volumen. No usar opciones de eliminación de volúmenes: contienen datos persistentes. Ante health 503, revisar Docker Desktop, db y logs de api; no equivale a contraseña de usuario incorrecta.

No se requiere instalar PostgreSQL ni dependencias Python globalmente en Windows. La API es local; conectar Android desde otro dispositivo requiere el trabajo posterior de red y seguridad.
