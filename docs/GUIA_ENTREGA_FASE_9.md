# Demostración local de la Fase 9

La demostración usa la API local y las aplicaciones de Windows y Android. La API comparte los mismos datos de PostgreSQL entre ambos clientes. El [ensayo reproducible de IA](../CRITERIOS_ACEPTACION.md#escenarios-reproducibles-de-la-fase-9) usa su propio historial simulado.

## Preparar las aplicaciones

1. Abre Docker Desktop. Desde la raíz del repositorio, comprueba la API con `Invoke-RestMethod http://127.0.0.1:8000/health`. Debe mostrar `status = ok` y `database = ok`. Si los servicios están detenidos, usa `docker compose up --build -d --wait`. En una instalación nueva, prepara primero `.env` y la primera cuenta siguiendo la [guía del backend](GUIA_FASE_1.md).
2. Para Android, abre `apps/kotlin` en Android Studio. Selecciona el módulo `androidApp`, el emulador `Pixel_Firebase_36` y pulsa **Run**. El emulador se conecta a la API mediante `10.0.2.2:8000`. Para reproducir el envío de un aviso real, usa la [configuración de Firebase de la app principal](../apps/kotlin/README.md#avisos-push-en-la-app-principal-de-android).
3. Para Windows, desde `apps/kotlin` ejecuta `.\gradlew.bat :desktopApp:run`. El cliente se conecta a `127.0.0.1:8000`. Si PowerShell necesita la ruta de Java o del SDK, usa las de tu instalación. En este equipo son las siguientes.

```powershell
$env:JAVA_HOME = 'C:\Program Files\Android\Android Studio\jbr'
$env:ANDROID_HOME = Join-Path $env:LOCALAPPDATA 'Android\Sdk'
Set-Location 'C:\Users\LuSlaight\Documents\ProyectoInteligentes\apps\kotlin'
.\gradlew.bat :desktopApp:run
```

## Prueba 1 de 3. Completar las cuentas de práctica

La demo requiere dos cuentas de Administración y una de cada rol restante. En este equipo las cinco ya están activas, incluida `produccion_demo` con rol `PRO`.

1. Entra en [Swagger](http://127.0.0.1:8000/docs). Ejecuta `POST /auth/login` con una cuenta de Administración. Pulsa **Authorize** y pega el valor de `access_token`.
2. Ejecuta `GET /users`. Si ya existe una cuenta activa `PRO`, úsala. Si falta, abre `POST /users`, pulsa **Try it out** y envía el siguiente cuerpo con una contraseña propia de 12 a 128 caracteres.

```json
{
  "username": "produccion_demo",
  "password": "ESCRIBE_AQUI_TU_CONTRASENA",
  "role": "PRO"
}
```

3. Si creaste la cuenta, espera **201**, `role: PRO` e `is_active: true` en **Server response**. Ejecuta `GET /users` para verificar las cinco cuentas activas. Registra los conteos por rol y conserva la contraseña y el token en tu equipo.

## Prueba 2 de 3. Consultar un plan como Producción en Android

1. Abre **Inventario Inteligente** en el emulador e inicia sesión con la cuenta de Producción. Si había otra sesión, usa **Cerrar sesión** primero.
2. Confirma que la cabecera muestra **Producción**. Abre **Producción**, selecciona un plan de práctica y anota su cantidad y la versión de la BOM, que es la lista de materiales con la que se calculó el plan.
3. Regresa a **Materiales**, abre `TORNILLO-M6` y confirma el saldo. La cuenta de Producción puede consultar existencias y planes. La ficha del material oculta **Registrar entrada o salida** para este rol.

## Prueba 3 de 3. Comparar los datos desde Windows

1. En **Inventario Inteligente** de Windows, entra como Administración. Abre `TORNILLO-M6` y compara su saldo con Android. Actualiza la lista si hubo movimientos entre las dos consultas.
2. Pulsa **Consultar recomendación**. Anota el estado y el texto junto al semáforo. Si la recomendación es parcial, revisa la advertencia que explica qué dato falta. El color depende de la fecha límite que calcule la API.
3. Abre **Pedidos externos** y consulta `F8-PEDIDO-001`. En la práctica ya verificada quedaron **4 piezas recibidas y 6 pendientes**. Comprueba los valores actuales mientras recorres la ficha.

Estos pasos reutilizan el pedido y los planes de práctica para que puedas comparar los clientes con el mismo inventario. El [cierre de la Fase 8](../apps/kotlin/README.md#avisos-push-en-la-app-principal-de-android) reúne la evidencia de las operaciones que sí registraron movimientos y de la recepción del aviso en Android.

## Verificación técnica de este incremento

- Docker confirmó API y PostgreSQL saludables. La revisión de Alembic fue `0021_android_target (head)` y `/health` respondió `{"status":"ok","database":"ok"}`.
- `gradlew.bat --offline --console=plain :androidApp:assembleDebug :desktopApp:assemble :shared:jvmTest` terminó correctamente. `gradlew.bat --offline --console=plain :shared:jvmTest --rerun` ejecutó 42 pruebas, todas aprobadas.
- El APK actualizado se instaló y la actividad principal se abrió en el emulador. Windows tenía abierta la aplicación.

## Resultados de la demostración

| Prueba | Resultado observado |
|---|---|
| 1 de 3. Cuentas | PostgreSQL confirmó cinco cuentas activas: dos `ADM`, una `COM`, una `ALM` y una `PRO`. |
| 2 de 3. Android | Con la cuenta de Producción se consultó un plan de 4 unidades con BOM v2. La ficha de `TORNILLO-M6` mostró 202 pza y versión de saldo 15. |
| 3 de 3. Windows | El usuario confirmó el mismo saldo de 202 pza y una recomendación sin prioridad visible. El pedido `F8-PEDIDO-001` mostró 4 pza recibidas y 6 pendientes. |
