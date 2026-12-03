# Ejecutar Inventario Inteligente en Windows

Esta guía levanta FastAPI y PostgreSQL en Docker y conecta las aplicaciones de Windows y Android a la misma base local. Una instalación nueva empieza con la base vacía y usa credenciales propias.

## 1. Instalar las herramientas

1. Instala Git para Windows y abre una terminal nueva de PowerShell. [Descargar Git](https://git-scm.com/install/windows)
2. Para instalar WSL si aún falta, abre PowerShell como administrador y ejecuta `wsl --install --no-distribution`. Reinicia Windows si se solicita. Luego ejecuta `wsl --update` y `wsl --status`. [Guía de Microsoft](https://learn.microsoft.com/es-es/windows/wsl/install)
3. Instala Docker Desktop para Windows según la arquitectura de tu equipo, selecciona el motor WSL 2 y abre Docker Desktop. Espera a que esté listo. [Instalación oficial de Docker](https://docs.docker.com/desktop/setup/install/windows-install/)
4. Instala Android Studio y completa su asistente inicial. Usa el Java que incluye. En **SDK Manager**, activa **Show Package Details** y comprueba que esté instalada la plataforma **Android SDK 36.1**. En **SDK Tools**, instala **Android SDK Platform-Tools** y **Android Emulator**. El proyecto trae su Gradle Wrapper y descarga Gradle 9.3.1 en la primera compilación. [Instalación de Android Studio](https://developer.android.com/studio/install) · [SDK Manager](https://developer.android.com/studio/intro/update#sdk-manager)

En PowerShell, verifica Git, el motor de Docker y Compose.

~~~powershell
git --version
docker version
docker compose version
~~~

## 2. Descargar el proyecto

En PowerShell, ve a la carpeta donde quieras guardar el código. Si GitHub solicita acceso, inicia sesión con tu cuenta autorizada.

~~~powershell
git clone --branch deploy/backend https://github.com/Luslaight7/ProyectoInteligentes.git
Set-Location ProyectoInteligentes
~~~

Si descargaste un ZIP, elige la rama **deploy/backend**, extráelo y abre PowerShell en la carpeta que contiene `compose.yaml`.

## 3. Arrancar FastAPI y PostgreSQL

Desde la raíz del proyecto, con Docker Desktop abierto:

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\deploy\init-local.ps1
docker compose up --build -d --wait
docker compose ps
Invoke-RestMethod http://127.0.0.1:8000/health
~~~

El script genera un `.env` local con secretos aleatorios y conserva el archivo si ya existe. La excepción de PowerShell dura solo lo que tarda ese comando. Docker trae Python y PostgreSQL. La API aplica las migraciones automáticamente y la respuesta de salud debe mostrar `status = ok` y `database = ok`. Conserva el puerto **8000** para usar las direcciones de desarrollo que traen las aplicaciones.

## 4. Crear el primer usuario y un material de práctica

Ejecuta una vez el alta inicial para la base nueva.

~~~powershell
docker compose exec api python -m app.cli bootstrap-admin
~~~

Elige un usuario de 3 a 32 caracteres que empiece por letra minúscula y use letras minúsculas, números o guion bajo. Escribe dos veces una contraseña de 12 a 128 caracteres. Es normal que las contraseñas se escriban de forma oculta.

1. En Swagger, abre **POST /auth/login**, pulsa **Try it out**, escribe tus credenciales y pulsa **Execute**. Copia el valor de `access_token` a **Authorize**. [Swagger local](http://127.0.0.1:8000/docs)
2. Abre **POST /materials** y envía el cuerpo siguiente. Espera un **201** en **Server response**.

~~~json
{
  "sku": "TORNILLO-M6",
  "name": "Tornillo galvanizado M6",
  "unit": "pza"
}
~~~

3. Para repetir la demostración de permisos, crea las demás cuentas desde **POST /users**. Usa un usuario y contraseña propios por cuenta, y uno de los roles `ADM`, `COM`, `ALM` o `PRO`. El recorrido completo usa dos administradores y una cuenta por cada rol restante. [Guía de cuentas y Swagger](docs/GUIA_FASE_1.md#5-probar-con-swagger-ui)

## 5. Abrir la aplicación de Windows

Abre una segunda ventana de PowerShell en la raíz. Si Android Studio se instaló en otra carpeta, ajusta `JAVA_HOME` a su carpeta `jbr`.

~~~powershell
$env:JAVA_HOME = 'C:\Program Files\Android\Android Studio\jbr'
Set-Location .\apps\kotlin
.\gradlew.bat :desktopApp:run
~~~

Mantén la terminal abierta mientras usas la aplicación. Inicia sesión con el usuario recién creado y comprueba que **Materiales** muestra `TORNILLO-M6` con **0 pza**. Windows se conecta a `http://127.0.0.1:8000`.

## 6. Abrir la aplicación de Android

1. Abre Android Studio y elige **Open**. Selecciona la carpeta `apps/kotlin` del repositorio y espera a que termine Gradle Sync. Acepta las licencias del SDK si se solicitan.
2. En **Device Manager**, crea un teléfono virtual, por ejemplo un Pixel. Elige una imagen de Android 16 con **Google Play** si vas a probar notificaciones push. Inicia el dispositivo desde su botón de reproducción. [Guía de dispositivos virtuales](https://developer.android.com/studio/run/managing-avds)
3. Elige el módulo **androidApp**, la variante **debug** y el emulador recién iniciado. Pulsa **Run**. Android accede al backend de tu equipo mediante `http://10.0.2.2:8000`.
4. Inicia sesión con la misma cuenta y verifica el mismo saldo en **Materiales**. Para continuar la práctica con una entrada y una salida, sigue la guía de movimientos. [Práctica de inventario](docs/GUIA_FASE_2_MOVIMIENTOS.md)

## 7. Reproducir la IA y habilitar servicios adicionales

**Ensayo de IA.** Instala Python 3.13 con el lanzador `py` si quieres reproducir las pruebas de simulación en Windows. Desde la raíz, genera y verifica el historial ficticio y luego ejecuta la evaluación. Usa un nombre de archivo de salida nuevo si repites el comando.

~~~powershell
py -3.13 -B -m simulations.export generate
py -3.13 -B -m simulations.export verify simulations/generated/historial-v1-semilla-20261125
Set-Location .\backend
py -3.13 -B -m app.ai.evaluation ../simulations/generated/historial-v1-semilla-20261125 --output ../simulations/generated/evaluacion-local.json
~~~

**Trabajador de pronósticos.** Para activarlo con datos operativos, prepara tu propio `observations.csv` revisado y una cuenta administrativa activa responsable. Configura las variables en PowerShell, desde la raíz. La hora de ejemplo es de Ciudad de México. [Formato del CSV y verificación del trabajador](backend/app/ai/README.md#reentrenamiento-dominical)

~~~powershell
$env:AI_REVIEWED_HISTORY_DIR = 'C:\ruta\al\historial-revisado'
$env:AI_PUBLISHER_USERNAME = 'tu_usuario_administrador'
$env:AI_SUNDAY_TIME = '02:00'
$env:AI_DAILY_TIME = '06:00'
docker compose -f compose.yaml -f compose.ai.yaml up -d --no-deps ai-training
docker compose -f compose.yaml -f compose.ai.yaml logs ai-training
~~~

**Notificaciones push de Android.** En tu proyecto de Firebase, registra el paquete `mx.inventariointeligente`. Descarga su `google-services.json`, guárdalo en `apps/kotlin/androidApp` y vuelve a compilar Android. Habilita Cloud Messaging HTTP v1 y configura una cuenta de servicio con permiso de envío. Conserva el JSON privado de esa cuenta fuera del repositorio. Desde la raíz, configura el trabajador con esos datos. [Configuración de Firebase en Android](https://firebase.google.com/docs/android/setup) · [Autenticación para el envío](https://firebase.google.com/docs/cloud-messaging/send/v1-api#authorize_http_v1_send_requests)

~~~powershell
$env:FCM_PROJECT = 'id-de-tu-proyecto-firebase'
$env:FCM_CREDENTIALS_FILE = 'C:\ruta-privada\credencial-firebase.json'
docker compose -f compose.yaml -f compose.firebase.yaml up -d --no-deps notifications
~~~

En el emulador, entra como Administración o Compras y usa **Avisos → Activar avisos push**. En los arranques posteriores conserva los archivos Compose adicionales de los servicios que hayas configurado. [Verificación de avisos en Android](apps/kotlin/README.md#avisos-push-en-la-app-principal-de-android)

## 8. Detener y volver a iniciar

`docker compose stop` detiene los servicios y conserva los datos. Cuando quieras volver, abre Docker Desktop y, desde la raíz, ejecuta `docker compose up -d --wait`. Si configuraste los servicios adicionales, aplica también sus archivos Compose y vuelve a definir sus variables en la terminal.
