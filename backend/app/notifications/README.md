# Notificaciones

## Decidir cuándo avisar

[`incidents.py`](incidents.py) examina las proyecciones de abastecimiento. El criterio de riesgo es el primer día con demanda que queda sin atender. Un saldo de cero con toda la demanda atendida, una reserva incumplida o una fecha de compra vencida por sí solos carecen de faltante y no abren incidentes.

Para comparar avisos, el módulo suma el faltante desde el primer día afectado hasta el día de la siguiente recepción fiable, inclusive. Esa recepción se agrega al cierre del día. Si no hay una llegada fiable dentro del horizonte, la suma usa los días disponibles. El plazo de una compra hipotética sigue perteneciendo a la recomendación de abastecimiento.

La primera detección abre el incidente. Los cortes sucesivos se comparan con la última alerta emitida. La fecha que se adelanta al menos un día y el faltante que crece al menos 25 % son motivos independientes para alertar de nuevo. Como parámetro técnico inicial, el aumento de cantidad debe alcanzar la resolución operativa de la unidad del material: 1 pieza o 0.001 kg/m. Un faltante que pasa de cero a positivo se evalúa directamente. Tras un corte completo sin faltante, el incidente se cierra. Si la proyección está incompleta y carece de un faltante conocido, el módulo conserva el estado anterior hasta tener evidencia del cierre.

Las reglas de dominio se probaron con `docker compose run --rm --build api pytest -q tests/test_notification_incidents.py tests/replenishment tests/test_replenishment_api.py tests/test_replenishment_tracking.py`. Resultado: **53 pruebas y 14 subpruebas aprobadas**, con un aviso de deprecación de Starlette TestClient. Se verifican las decisiones de CA-NOT-03 a CA-NOT-09 y CA-NOT-12. La entrega, la deduplicación entre procesos, el filtro de destinatarios y el calendario se verificarán al conectar este módulo a la persistencia y a los avisos.

## Incidentes y avisos guardados en PostgreSQL

La migración `0018_risk_incidents` agrega `risk_incidents`, `risk_incident_events` y `risk_alert_deliveries`. Un índice único parcial limita a uno los incidentes activos por material. Cada apertura, agravamiento y cierre deja un evento con la fecha del corte y sus motivos. El siguiente corte compara con el último evento que generó un aviso. La clave compuesta de los avisos evita repetir un mismo evento para un destinatario.

[`evaluation.py`](evaluation.py) toma un bloqueo transaccional antes de leer un corte operativo consistente de 90 días. El siguiente proceso espera su turno, obtiene un corte propio y compara contra lo que ya quedó guardado. Cada evento y sus avisos para usuarios activos de Administración y Compras se guardan juntos. Ante un error, la transacción revierte todos los cambios y se puede volver a intentar. Las publicaciones simuladas mantienen su propio alcance.

Con la migración activa, `docker compose exec api python -m app.notifications` ejecuta un corte manual y devuelve los conteos de incidentes abiertos, agravados, cerrados y avisos en cola. Los registros quedan disponibles para conectar el calendario, la bandeja en la app y el transporte push.

En Docker, el comando `docker compose run --rm --build api pytest -q tests/test_notification_evaluation.py tests/test_notification_incidents.py tests/test_foundation.py tests/test_replenishment_history.py tests/test_replenishment_tracking.py tests/test_replenishment_forecasts.py tests/test_replenishment_api.py tests/replenishment` obtuvo **69 pruebas y 14 subpruebas aprobadas**. Dos evaluaciones concurrentes crearon un incidente y dos avisos en total, uno para cada destinatario elegible de la prueba. Un fallo forzado al guardar avisos revirtió el incidente y sus eventos. El reintento guardó el conjunto una vez.

Con autorización se aplicó `0018_risk_incidents` al entorno local. Alembic informó la revisión activa y `/health` confirmó API y PostgreSQL disponibles. En el corte local del 29 de noviembre de 2026, el evaluador devolvió `opened: 0`, `escalated: 0`, `closed: 0` y `queued: 0`.

## Evaluación y reportes programados

Los faltantes notificados en una misma evaluación forman un aviso de bandeja y una entrega Android por instalación elegible. Cada incidente y evento individual conserva su historial. Al abrir el aviso agrupado se muestran los números de parte por prioridad actual, junto con la fecha y cantidad de faltante que originaron el aviso.

El servicio `notifications` de Compose espera a que la API haya aplicado las migraciones y consulta el calendario cada 30 segundos mediante `python -m app.notifications --watch`. Usa la zona `America/Mexico_City`. La evaluación diaria queda habilitada desde las 07:00 y el reporte agrupado desde las 10:00 los martes y jueves. Si el servicio arranca tarde, ejecuta los horarios pendientes del mismo día. Los reportes históricos permanecen asociados al corte que los generó.

La migración `0019_notification_schedule` registra cada horario una sola vez por fecha local y tipo. Los cambios confirmados de stock, producción, compras, configuración, historial y pronósticos operativos dejan una solicitud de reevaluación en la misma transacción. El programador procesa juntas las solicitudes que ya encontró al comenzar el corte. Un fallo conserva el trabajo pendiente para reintentar. Las publicaciones de simulación no disparan evaluaciones operativas.

Cada reporte guarda una lista de recomendaciones con cantidad positiva o riesgo crítico, además de los incidentes activos. Registra una entrega por usuario activo de Administración y Compras. Incluir un incidente en el resumen no genera un nuevo aviso extraordinario. La bandeja y el envío push siguen pendientes.

La suite dirigida en Docker obtuvo **78 pruebas y 14 subpruebas aprobadas**. Se verificaron las horas locales, las solicitudes por cambios confirmados, el reporte de dos materiales para cada destinatario elegible y el reintento concurrente sin duplicar reportes ni avisos.

Con autorización se ejecutó `docker compose up -d --build --wait --wait-timeout 90 api notifications`. Alembic reportó `0019_notification_schedule` como revisión activa, `/health` confirmó API y PostgreSQL, y `docker compose ps notifications` mostró el servicio en ejecución. Al arrancar, el programador completó la evaluación pendiente del domingo 29 de noviembre de 2026 y PostgreSQL mostró una sola ejecución de ese horario. Los reportes del martes y jueves se verificaron en las pruebas con reloj controlado.

## Bandeja personal

El módulo [`routes.py`](routes.py) añade tres consultas al grupo **Notificaciones** de Swagger. `GET /notifications` lista las entregas de la cuenta autenticada, con paginación. `GET /notifications/risk/{notice_id}` muestra el material, el faltante y su fecha, el motivo y la fecha de cierre si el incidente ya terminó. `GET /notifications/report/{notice_id}` muestra las recomendaciones agrupadas y los incidentes activos al generar el reporte.

Administración y Compras consultan los avisos asignados a su cuenta. Una cuenta añadida después recibe los avisos futuros que le correspondan. Intentar abrir una entrega ajena responde 404. Almacén y Producción conservan el acceso a recomendaciones y obtienen 403 en las rutas de bandeja. Una solicitud sin sesión obtiene 401.

Con `docker compose run --rm --build api pytest -q tests/test_notification_inbox.py tests/test_notification_schedule.py tests/test_notification_evaluation.py tests/test_notification_incidents.py tests/test_foundation.py tests/test_replenishment_api.py tests/replenishment` aprobaron **72 pruebas y 14 subpruebas**. Se consultaron un reporte y un aviso generados por el programador en un esquema de prueba y se verificaron los permisos, la paginación y el aislamiento entre cuentas.

Con autorización se reinició la API local. La comprobación de salud devolvió `{"status":"ok","database":"ok"}`, Swagger respondió HTTP 200 y OpenAPI incluyó las tres rutas. Una consulta local de la bandeja sin sesión devolvió HTTP 401. El usuario confirmó HTTP 200 en la consulta autenticada `GET /notifications`.

## Firebase Cloud Messaging para Android

La decisión D27 adopta Firebase Cloud Messaging directo. [`firebase.py`](firebase.py) prepara la solicitud HTTP v1 para el identificador de instalación de Firebase (FID). Envía un texto genérico, el tipo y el identificador del aviso. El detalle se abre en la bandeja autenticada. Como parámetros técnicos iniciales, el aviso vence en una hora y usa su identificador como etiqueta de Android. Un fallo de red deja el resultado incierto para que el procesamiento de la cola pueda tratarlo explícitamente. [Referencia de Google para el mensaje HTTP v1](https://firebase.google.com/docs/reference/fcm/rest/v1/projects.messages)

El comando `docker compose run --rm --build api pytest -q tests/test_notification_firebase.py tests/test_notification_inbox.py tests/test_notification_schedule.py tests/test_notification_evaluation.py tests/test_notification_incidents.py` obtuvo **35 pruebas aprobadas**, con respuestas Firebase simuladas. Los resultados cubren mensajes aceptados, instalaciones desregistradas, errores temporales, rechazo y una respuesta incierta.

### Autenticación del backend

[`firebase_auth.py`](firebase_auth.py) usa la biblioteca oficial de Google para obtener credenciales temporales de OAuth con el alcance `firebase.messaging`. [`compose.firebase.yaml`](../../../compose.firebase.yaml) monta el JSON fuera de la imagen, como secreto de Docker Compose disponible solo para el servicio `notifications`. `FCM_PROJECT` recibe un ID o número de proyecto y `FCM_CREDENTIALS_FILE` apunta al archivo externo. [Autenticación HTTP v1 de Firebase](https://firebase.google.com/docs/cloud-messaging/send/v1-api#authorize_http_v1_send_requests) · [Secretos en Docker Compose](https://docs.docker.com/compose/how-tos/use-secrets/)

Al incorporar las pruebas de autenticación aprobaron **37 pruebas**. En un contenedor temporal, `python -m app.notifications --check-firebase` también obtuvo una credencial OAuth de Google con el archivo local de la cuenta de servicio. La comprobación confirmó la autenticación sin mostrar la clave ni la credencial temporal. El permiso efectivo de envío y la recepción en Android se comprobarán al conectar la cola y registrar una instalación.

### Registro y cola de Android

La migración `0020_android_delivery` agrega instalaciones Android y entregas por instalación. Una cuenta de Administración o Compras vincula su FID con `PUT /notifications/devices`. Repetir la operación devuelve el mismo vínculo activo. La aplicación conserva el identificador devuelto por el backend para desvincularlo mediante `DELETE /notifications/devices/{device_id}`. El FID queda fuera de la respuesta y de la auditoría. Un vínculo está asociado a un inicio de sesión; expirar el token de acceso permite que sigan llegando avisos en segundo plano, mientras que cerrar sesión, desactivar la cuenta o cambiar su rol impide nuevos envíos con ese vínculo.

Con la configuración de Firebase, el programador agrega a la cola los avisos de bandeja que correspondan a instalaciones elegibles. Cada aviso se registra una vez por instalación y vence una hora después del corte original. Un dispositivo solo recibe avisos generados desde su alta. El proceso vuelve a comprobar el destinatario y el vínculo al enviar. Los reintentos explícitos de Firebase respetan la espera indicada y se limitan a cinco intentos dentro de la hora. Un intento sin resultado confirmado queda como incierto para evitar el reenvío automático. Si Firebase indica que una instalación ya no está registrada, se inhabilita el vínculo.

En Docker aprobaron **50 pruebas** de notificaciones, autenticación y migraciones. Se verificaron los permisos de vínculo, el aislamiento por cuenta, el despacho concurrente de un aviso de riesgo y un reporte, la espera de reintento, el cierre de sesión y los intentos inciertos.

Con autorización se aplicó `0020_android_delivery` y se activó el programador con `compose.firebase.yaml`. Alembic confirmó la revisión activa, `/health` devolvió `{"status":"ok","database":"ok"}` y OpenAPI incluyó las dos rutas de dispositivos. Se comprobó la autenticación OAuth desde el programador y el montaje de solo lectura de la clave en ese servicio. Para recrear el servicio con Firebase, usar ambos archivos Compose y definir `FCM_PROJECT` y `FCM_CREDENTIALS_FILE` en la sesión de PowerShell. Falta verificar la recepción en una instalación Android registrada. El emulador local `Pixel_8_Pro` tiene una imagen con Google Play.

### Compatibilidad durante la prueba en el emulador

El Pixel confirmó el registro por token tras obtener un error interno de Google Play al registrar por FID. La migración `0021_android_target` conserva los FID y permite vincular un token de compatibilidad. `PUT /notifications/devices` recibe un solo campo: `installation_id` para FID o `registration_token` para el token. La prueba dirigida de ambos métodos en Docker obtuvo **53 pruebas aprobadas**. [Destinos del mensaje de Firebase](https://firebase.google.com/docs/reference/fcm/rest/v1/projects.messages)

La primera prueba de envío desde un esquema temporal de PostgreSQL devolvió HTTP 403 con motivo `IAM_PERMISSION_DENIED`. Tras asignar el rol `roles/firebasecloudmessaging.admin`, Google confirmó el permiso efectivo y Firebase aceptó el aviso con un identificador de envío. La prueba `test_notification_android_live.py` requiere un token de emulador suministrado en un entorno de prueba explícito. [Permiso de envío de Firebase](https://firebase.google.com/docs/reference/fcm/rest/v1/projects.messages/send#iam_permissions)

Firebase aceptó envíos con el token de compatibilidad usando ambos formatos de configuración de Android. El transporte final usa `android_v2` para FID y `android` para el token. El Pixel de prueba con Android 17 no mostró la etiqueta del aviso en la bandeja del sistema, ni con la app abierta ni en segundo plano. Tenía concedido el permiso y respondió a la prueba de conectividad TCP de FCM.

El 30 de noviembre de 2026 se verificó la entrega de extremo a extremo en `Pixel_Firebase_36` (API 36.1, Google Play). La aplicación confirmó el registro por token. La prueba creó un incidente con un faltante ficticio en un esquema temporal de PostgreSQL y procesó un único aviso al dispositivo registrado. Firebase aceptó el envío y ADB encontró en la bandeja de Android la misma etiqueta de aviso generada por el backend. La prueba de entrega aprobó y el segundo intento de consumir la cola no generó un envío adicional.

Se aplicó `0021_android_target` en el entorno local con autorización. Alembic confirmó la revisión activa, `/health` devolvió `{"status":"ok","database":"ok"}`, y OpenAPI expuso los dos campos de vinculación Android. El programador arrancó con Firebase y el comando `--check-firebase` verificó el acceso a Google.

## Aceptación integrada de Fase 7

| Criterios | Evidencia |
|---|---|
| CA-NOT-01, 02 y 10 | [Programador](../../tests/test_notification_schedule.py). Horarios de Ciudad de México y un reporte agrupado por cuenta con incidentes activos, sin nuevos avisos extraordinarios por incluirlos. |
| CA-NOT-03 a 09, 11 y 12 | [Reglas de incidentes](../../tests/test_notification_incidents.py), [concurrencia en PostgreSQL](../../tests/test_notification_evaluation.py) y [entregas Android](../../tests/test_notification_android_delivery.py). Avisos solo por faltantes, reaviso medido, cierre, reversión ante fallos y exclusión de duplicados. |
| CA-NOT-13 | [Bandeja y roles](../../tests/test_notification_inbox.py). Administración y Compras consultan sus avisos. Almacén y Producción conservan acceso a recomendaciones. |
| Entrega real en Android | [Prueba con Firebase](../../tests/test_notification_android_live.py) y comprobación por ADB en `Pixel_Firebase_36`. El token de compatibilidad es el método comprobado en la entrega real. |

La suite completa de cierre con `docker compose run --rm api pytest -q` obtuvo **419 pruebas y 32 subpruebas aprobadas**. La prueba que requiere credenciales y un emulador se omitió en la suite general y ya había aprobado en una ejecución separada. La suite mostró un aviso de deprecación de Starlette TestClient.
