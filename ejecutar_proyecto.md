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

## Preparación técnica de la red local

Estos pasos son para preparar por primera vez la computadora que aloja Inventario Inteligente. Los usuarios de las aplicaciones solo configuran la dirección del servidor.

1. Conecta el servidor a una red de confianza. En Windows abre **Configuración → Red e Internet**, entra en las propiedades de la conexión y comprueba que el perfil sea **Privado**. Anota la IPv4 de esa conexión. Si puedes administrar el router, reserva esa IPv4 para la computadora. Los clientes deben poder comunicarse con ella dentro de la misma red.
2. En PowerShell como administrador, abre la carpeta del proyecto y ejecuta el siguiente bloque. Cambia la IPv4 de ejemplo por la del servidor. El script comprueba el perfil de la conexión y la política entrante del firewall antes de habilitar HTTPS para la subred local.

   ```powershell
   $env:LAN_BIND_IP = '192.168.1.20'
   .\deploy\allow-lan.ps1 -ServerAddress $env:LAN_BIND_IP
   docker compose -f compose.yaml -f compose.lan.yaml up -d --no-deps gateway
   docker compose -f compose.yaml -f compose.lan.yaml cp gateway:/data/caddy/pki/authorities/local/root.crt .\inventario-lan.crt
   Get-FileHash .\inventario-lan.crt -Algorithm SHA256
   ```

   El comando presupone que la API principal ya está en ejecución. En una instalación con Firebase o la IA configurada, el comando del proxy conserva los contenedores actuales. Caddy guarda su autoridad de certificación en el volumen `lan_tls_data`. Conserva ese volumen al actualizar o respaldar el servidor.

3. Comparte por un medio de confianza únicamente el certificado público `inventario-lan.crt`. Comprueba la huella SHA-256 antes de confiar en el archivo. En Windows, usa **Instalar certificado → Usuario actual → Entidades de certificación raíz de confianza**. En Android, busca **Instalar un certificado → Certificado de CA** en los ajustes de seguridad del dispositivo. Las rutas pueden variar según el fabricante. [Cómo Android configura la confianza TLS](https://developer.android.com/privacy-and-security/security-config)
4. En ambas aplicaciones abre **Servidor**, introduce `https://192.168.1.20:8443` con la IPv4 del servidor, pulsa **Probar conexión** y, si la conexión se verifica, pulsa **Guardar**. Usa las credenciales de la instalación principal. Si se cambia la dirección en el futuro, actualízala en la configuración del servidor y luego en cada dispositivo.

La API de desarrollo y Swagger siguen disponibles desde la computadora servidora en el puerto configurado para desarrollo. Los equipos de la LAN usan HTTPS por el puerto `8443`. PostgreSQL queda dentro de la red de Docker. [HTTPS local en Caddy](https://caddyserver.com/docs/automatic-https#local-https)

Para probar la app de escritorio contra la LAN desde el entorno de desarrollo, usa un JDK de Windows que incluya el módulo `jdk.crypto.mscapi`. Ese módulo permite leer los certificados de confianza de Windows. El instalador de escritorio deberá incluirlo en su entorno Java empaquetado.

## Servidor local y respaldos

1. En el equipo servidor copia `deploy/servidor.env.example` a `.env.servidor` en la raíz. Indica la IPv4, la carpeta que contiene el `observations.csv` revisado y la cuenta de Administración que firmará las publicaciones diarias. Si ya usas push, conserva el proyecto Firebase y la ruta al JSON privado fuera del repositorio.
2. Prepara las imágenes una vez con Internet. Desde la raíz, con Docker Desktop abierto, ejecuta `docker compose build api`, `docker compose pull db` y `docker compose --env-file .env --env-file .env.servidor -f compose.yaml -f compose.lan.yaml pull gateway`. El panel usa las imágenes locales al iniciar.
3. Configura el acceso directo una vez con `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\deploy\servidor-local.ps1 -Accion InstalarAccesos`. Desde entonces, abre **Servidor de Inventario Inteligente** en el escritorio. Al iniciar sesión en Windows, el acceso de inicio abre Docker Desktop si hace falta y levanta el sistema. Mantén fija la carpeta del proyecto.
4. Pulsa **Iniciar** o **Detener** según corresponda. **Estado** muestra los procesos y su estado de salud cuando está disponible. Al detener el sistema se conservan los volúmenes de PostgreSQL, modelos y certificados.
5. Pulsa **Respaldar** para guardar la base de datos, el registro de modelos y el historial revisado en `dist/servidor-local/respaldos`. Pulsa **Probar respaldo** para restaurar la copia más reciente en una instancia temporal aislada. Guarda las copias en un lugar privado. Para una recuperación completa en otro equipo, conserva también la configuración privada y el volumen de la autoridad TLS bajo acceso restringido.

El inventario, las recomendaciones y el trabajo programado local pueden ejecutarse con Internet desconectado. La entrega push mediante Firebase requiere Internet.

## Clientes instalables 1.0.0

Los paquetes de entrega se guardan en `dist/entrega-1.0.0` junto con sus huellas SHA-256. Cada dispositivo necesita acceso a la red privada del servidor y el certificado público `inventario-lan.crt` de esa instalación.

- **Windows x64.** Abre `Inventario-Inteligente-Windows-1.0.0.exe` y completa el asistente. Luego abre **Inventario Inteligente** desde el acceso directo o el menú Inicio. El entorno Java viene incluido. En **Servidor**, usa la dirección HTTPS de tu instalación y pulsa **Probar conexión** y **Guardar**.
- **Android 8.0 o superior.** Abre `Inventario-Inteligente-Android-1.0.0.apk` desde el dispositivo. Habilita la instalación desde la aplicación que abre el archivo si Android lo solicita. Si el dispositivo tiene instalada la compilación de desarrollo, Android puede rechazar la actualización porque sus firmas son distintas. Usa un dispositivo limpio para la primera prueba o desinstala la compilación de desarrollo si ya no la necesitas. Después configura **Servidor** del mismo modo que en Windows.

Para reconstruir los clientes, usa un JDK completo de Windows con `jpackage` y `jdk.crypto.mscapi`, y el SDK de Android del proyecto. Define `WIX_PATH` con la carpeta de WiX 3.14.1 y `INVENTARIO_ANDROID_SIGNING_DIR` con la carpeta privada que contiene `inventario-android.p12` y `password.txt`. Desde `apps/kotlin` ejecuta `gradlew.bat :androidApp:assembleRelease :desktopApp:packageExe`. Conserva esa llave y su contraseña en un respaldo privado para que Android acepte futuras actualizaciones. [Empaquetado de Compose](https://kotlinlang.org/docs/multiplatform/compose-native-distribution.html) · [Firma de Android](https://developer.android.com/studio/publish/app-signing)
