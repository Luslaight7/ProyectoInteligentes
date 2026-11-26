# Entorno de desarrollo — Fase 0

Revisión: **22 de noviembre de 2026**. Objetivo cumplido: preparación básica de herramientas; API, PostgreSQL y modelos no se implementan en esta fase. El usuario instaló WSL/Docker y aportó las salidas de verificación. Las instrucciones se conservan para reproducir el entorno.

Este documento conserva la preparación de **Fase 0**. Para el backend ya implementado en Fase 1, consultar [su guía](GUIA_FASE_1.md).

## Estado observado

| Componente | Evidencia | Estado |
|---|---|---|
| Windows | Windows 11 Home, 64 bits, versión 10.0.26200 | Detectado; RAM no inventariada explícitamente. La prueba real confirma ejecución de un contenedor Linux; no mide rendimiento de la aplicación futura |
| Git | `git --version`: `2.56.0.windows.4` | Ejecutable; repositorio existente en main |
| Python | `py -3.13 --version`: `Python 3.13.4` | Ejecutable; sin entorno virtual ni dependencias del proyecto todavía |
| Android Studio | Ejecutable encontrado en ubicación habitual | Instalado; compilación no probada |
| Java de Android Studio | Runtime OpenJDK 25.0.2 ejecutó `-version` en revisión previa | Detectado; compatibilidad con Gradle/Compose pendiente |
| Android SDK | `adb.exe` encontrado en platform-tools | Detectado; dispositivo/emulador no probado |
| WSL | Captura del usuario: versión 3.0.5.0, kernel 6.18.58.1-1, versión predeterminada 2 | Instalado; evidencia de configuración y posterior ejecución de Docker |
| Docker Desktop / Engine | Salida del usuario: Desktop 4.99.0 (245822), cliente/servidor 29.9.3, contexto desktop-linux, servidor linux/amd64 | Comunicación cliente/servidor verificada |
| Docker Compose | Salida del usuario: v5.7.0 | Comando disponible |
| Contenedor de prueba | `docker run --rm hello-world`: descarga correcta y «Hello from Docker!» | Ejecutado exitosamente por el usuario; no prueba todavía servicios del proyecto |

Python inicialmente devolvió «Acceso denegado» desde el entorno restringido del asistente. Una comprobación de solo lectura autorizada fuera de ese entorno confirmó su versión. No es evidencia de que Python esté averiado ni motivo para reinstalarlo.

## 1. Comprobar Windows antes de instalar

En Configuración → Sistema → Acerca de, revisar RAM y tipo de sistema. En Administrador de tareas → Rendimiento → CPU, comprobar «Virtualización». Docker documenta al menos 8 GB de RAM, virtualización habilitada y WSL 2.1.5 o posterior para este backend. Revisar los requisitos vigentes en [Docker para Windows](https://docs.docker.com/desktop/setup/install/windows-install/).

Si virtualización aparece deshabilitada, registrar modelo del equipo antes de indicar cambios de BIOS/UEFI. No se ha modificado esa configuración.

## 2. Instalar WSL

**Paso realizado por el usuario.** La captura recibida muestra un aviso de falta de soporte para WSL 1. Para el backend WSL 2 elegido no hace falta habilitar WSL 1; ese aviso no acredita un fallo de WSL 2. Posteriormente el usuario inició Docker y ejecutó correctamente el contenedor de ejemplo. Las instrucciones siguientes se conservan para reproducir la preparación en otro equipo.

Guardar el trabajo abierto. Buscar PowerShell en Inicio, elegir «Ejecutar como administrador» y ejecutar:

```powershell
wsl --install --no-distribution
```

La opción evita instalar una distribución adicional como Ubuntu. Reiniciar si Windows lo solicita; luego abrir PowerShell y comprobar:

```powershell
wsl --version
wsl --status
```

Si hace falta actualizar WSL:

```powershell
wsl --update
```

Registrar la salida real. Una lista sin distribuciones de usuario es compatible con haber usado `--no-distribution`. Referencias: [instalación de WSL](https://learn.microsoft.com/en-us/windows/wsl/install) y [comandos y opciones](https://learn.microsoft.com/en-us/windows/wsl/basic-commands).

## 3. Instalar y abrir Docker Desktop

Desde [la página oficial de Windows](https://docs.docker.com/desktop/setup/install/windows-install/), descargar el instalador x86_64 para este equipo. Ejecutarlo, elegir WSL 2 cuando ofrezca backend y seguir el asistente. Abrir Docker Desktop desde Inicio y revisar sus términos antes de aceptarlos. Esperar a que el motor esté listo.

En Settings → General, revisar «Use WSL 2 based engine» si aparece; puede estar seleccionado automáticamente. Usaremos contenedores Linux. Docker puede funcionar desde Windows sin instalar Ubuntu por separado. Referencia: [motor WSL 2 de Docker](https://docs.docker.com/desktop/features/wsl/).

## 4. Verificar Docker y Compose

Abrir una PowerShell nueva, con Docker Desktop funcionando:

```powershell
docker version
docker compose version
docker run --rm hello-world
```

La primera orden debe mostrar cliente y servidor; la segunda, una versión de Compose. La tercera descarga una imagen de demostración y ejecuta un contenedor que se elimina al salir; la imagen puede quedar en caché. No inicia nuestra API ni nuestra BD. Si hay error, conservar el mensaje completo y resolverlo antes de marcar F0-05.

## 5. Herramientas de fases posteriores

La Fase 1 ya define dependencias, `.env.example`, servicios y pruebas dentro de Docker; no requiere instalación global Python/PostgreSQL en Windows. Kotlin/Android se revisará al concretar la interfaz; no instalar otro JDK por anticipación.

Las versiones y hello-world están registrados en [la verificación de Fase 0](VERIFICACION_FASE_0.md). Esa fase quedó completada; Fase 1 fue autorizada y su [evidencia](VERIFICACION_FASE_1.md) se conserva por separado.
