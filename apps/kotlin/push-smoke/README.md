# Prueba de recepción Android

Esta aplicación auxiliar verifica la recepción en Android para la Fase 7. Su identificador técnico es `mx.inventariointeligente.pushdemo`. La recepción se verificó con el emulador `Pixel_Firebase_36`, API 36.1 con Google Play.

## Configuración

1. En el proyecto Firebase **Inventario Inteligente**, entra en **Configuración del proyecto → General → Tus apps** y agrega una app **Android**.
2. Registra el paquete `mx.inventariointeligente.pushdemo` y descarga `google-services.json`.
3. Guarda ese archivo en `apps/kotlin/push-smoke/app/google-services.json`. El JSON de la cuenta de servicio se conserva en el equipo y se monta únicamente en el contenedor del backend.
4. Abre `apps/kotlin/push-smoke` en Android Studio y selecciona el emulador de prueba.
5. Acepta el permiso de notificaciones cuando Android lo solicite. Si la pantalla indica **Instalación registrada**, el botón copia el identificador para usarlo en `PUT /notifications/devices` con una sesión de Administración o Compras.

Para compilar desde PowerShell, abre la carpeta `apps/kotlin/push-smoke` y ejecuta `.\gradlew.bat :app:assembleDebug`. El wrapper usa Gradle 9.3.1. La comprobación de compilación sin el archivo admite `-PsmokeWithoutFirebase`. La prueba de recepción requiere compilar con la configuración del proyecto.

El modo predeterminado usa FID. Para reproducir la recepción comprobada, compila con `-PsmokeWithFcmToken`, que selecciona el registro por token admitido por Firebase durante la transición. En el primer Pixel, con Android 17, el registro por FID devolvió el código interno 8 de Google Play. El Pixel con API 36.1 recibió el aviso enviado al token mediante la cola de prueba.

[Registro de la app Android en Firebase](https://firebase.google.com/docs/android/setup#step_2_register_your_app_with_firebase) · [Registro FID de Cloud Messaging](https://firebase.google.com/docs/cloud-messaging/android/get-started)
