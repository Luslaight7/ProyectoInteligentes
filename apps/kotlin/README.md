# Clientes Android y escritorio

La aplicación de Fase 8 usa Kotlin y Compose Multiplatform. El proyecto de Android Studio se abre desde esta carpeta. `shared` contiene la pantalla y las llamadas a FastAPI. `androidApp` y `desktopApp` inician sus respectivas aplicaciones. [Organización recomendada por Kotlin](https://kotlinlang.org/docs/multiplatform/multiplatform-project-recommended-structure.html)

## Inicio de sesión local

Con Docker y la API en ejecución, abre `apps/kotlin` en Android Studio. Selecciona la configuración `androidApp` y un emulador. La variante de depuración usa `http://10.0.2.2:8000`, la dirección con la que el emulador accede al backend de la computadora. La app de escritorio usa `http://127.0.0.1:8000`.

Desde PowerShell, en la carpeta `apps/kotlin`, puedes ejecutar:

```powershell
.\gradlew.bat :androidApp:assembleDebug :desktopApp:assemble :shared:jvmTest
.\gradlew.bat :desktopApp:run
```

La aplicación obtiene un token de `POST /auth/login` y consulta `GET /auth/me` para mostrar el rol que devuelve el servidor. El token se conserva en memoria y la sesión se revoca con `POST /auth/logout`. Las reglas de inventario y los permisos siguen aplicándose en FastAPI. [Matriz de permisos](../../MATRIZ_PERMISOS.md)

Las tres pruebas de `shared:jvmTest` aprobaron. Cubren el inicio de sesión, consulta del rol, revocación, credenciales inválidas, servicio no disponible y rol desconocido. El APK compiló y mostró la pantalla de acceso en `Pixel_Firebase_36`, donde una solicitud con credenciales ficticias recibió el rechazo del backend local. El 1 de diciembre de 2026 se confirmó el inicio de sesión con una cuenta local en Windows y en el emulador Android. Ambos clientes mostraron el rol **Administración**.

La compilación usa Gradle 9.3.1, Kotlin 2.4.21, Compose Multiplatform 1.10.3 y el SDK Android 36.1 instalado. El acceso HTTP por el emulador se limita al host de desarrollo en la variante de depuración. La versión de distribución requerirá una URL HTTPS configurada.

## Consulta de materiales y existencias

En **Materiales → Nuevo material**, Administración puede registrar un número de parte a la vez. Captura el código, el nombre y la unidad base. Al guardar se abre su ficha con saldo inicial de cero. Para incorporar la cantidad que llegó, registra una entrada en la ficha o confirma la recepción en **Pedidos externos** si forma parte de un pedido.

Después de iniciar sesión, **Materiales** muestra el catálogo con su existencia física. La app lee las páginas de `GET /inventory/balances` y busca por código o nombre en los resultados. Al abrir una ficha, consulta el saldo vigente mediante `GET /inventory/balances/{material_id}`. **Actualizar** vuelve a pedir el saldo al servidor. Kotlin conserva la cantidad decimal tal como la devuelve FastAPI.

El 1 de diciembre de 2026 se compilaron ambos clientes y pasaron cinco pruebas de Kotlin. Las dos pruebas nuevas verifican la lectura de varias páginas, la consulta del detalle, la precisión de la cantidad y la respuesta a una sesión expirada. El 2 de diciembre se confirmó que la ficha de `TORNILLO-M6` mostró **198 pza** con datos locales tanto en `Pixel_Firebase_36` como en Windows.

## Consulta de recomendaciones

En **Materiales → Abastecimiento** se consulta la situación actual. Selecciona un color del semáforo y después un número de parte para abrir su detalle. Administración y Compras pueden entrar a **Historial de reportes** desde la misma pantalla. Los avisos de riesgo se consultan en **Avisos**.

La ficha del material y los reportes de la bandeja muestran el semáforo de la prioridad que calcula FastAPI. **Alta** se muestra en rojo si la fecha límite de compra es hoy o anterior, **Media** en amarillo si faltan de uno a siete días y **Preventiva** en verde si faltan ocho días o más. El gris acompaña el texto **Sin prioridad calculable** o **Sin prioridad de compra**, según el estado del cálculo. La alerta crítica por faltantes sigue siendo independiente.

En Fase 9 se compilaron Android y Windows y pasaron **42 pruebas de Kotlin**. La prueba del cliente comprobó la presentación de las prioridades recibidas. En Docker pasaron **9 pruebas y 3 subpruebas** del motor de recomendaciones, incluidos los límites del semáforo.

En la ficha de un material, **Consultar recomendación** solicita a FastAPI el cálculo operativo para 30 días mediante `GET /replenishment/recommendations`. La pantalla indica la fecha del cálculo, el estado, la cantidad cuando está disponible, el plazo y las advertencias. Si FastAPI devuelve una cantidad de cero con estado parcial, la app la muestra como resultado con los datos disponibles. Si el servidor no puede estimar la cantidad, la app muestra **No calculable**.

El 2 de diciembre de 2026 se compilaron Android y Windows y pasaron ocho pruebas de Kotlin con `gradlew.bat --offline --console=plain :androidApp:assembleDebug :desktopApp:assemble :shared:jvmTest`. Las tres nuevas cubren la consulta operativa autenticada, el cero parcial, una cantidad no calculable, la precisión decimal y la sesión expirada. La consulta con una cuenta local mostró **0 pza** y **Recomendación parcial** para `TORNILLO-M6` tanto en `Pixel_Firebase_36` como en Windows.

## Registro de entradas y salidas

En la ficha de un material activo, Administración y Almacén pueden abrir **Registrar entrada o salida**. El formulario pide tipo, cantidad, referencia y motivo. La unidad base proviene de la ficha y la cantidad viaja como texto decimal exacto en `POST /inventory/movements`. FastAPI valida los permisos y el saldo; tras la confirmación, la app vuelve a consultar la existencia.

Ante una respuesta incierta, **Reintentar registro** envía los mismos datos con el mismo UUID en `Idempotency-Key`. La app conserva el intento en memoria por cuenta y material, incluso si se vuelve a iniciar sesión en el mismo proceso. Si se cierra la aplicación antes de obtener confirmación, consulta el saldo y el historial del servidor antes de registrar de nuevo.

El 2 de diciembre de 2026 se compilaron Android y Windows y pasaron 11 pruebas Kotlin con `gradlew.bat --offline --console=plain :androidApp:assembleDebug :desktopApp:assemble :shared:jvmTest`. Las tres pruebas nuevas cubren validación, reintentos con el mismo cuerpo y la misma clave, y rechazo por existencias insuficientes. En `Pixel_Firebase_36` se confirmó la entrada de una pieza de `TORNILLO-M6` con referencia `F8-ANDROID-ENT-01` y saldo de **199 pza**. En Windows se confirmó la salida de una pieza con referencia `F8-WINDOWS-SAL-01` y saldo de **198 pza**. Una segunda salida por 199 piezas fue rechazada. Una consulta de solo lectura en PostgreSQL confirmó el saldo de **198 pza** y cero movimientos con la referencia rechazada `F8-WINDOWS-SAL-02`.

## Registro de pedidos externos

Administración y Compras pueden abrir **Registrar pedido externo** desde **Pedidos externos**. El formulario pide la referencia externa, el proveedor previamente elegido, la fecha del pedido, el motivo y una o más partidas. Cada partida usa la unidad base del material y permite dejar vacía la fecha prevista. `POST /purchase-orders` devuelve el estado **Registrado** sin afectar existencias.

Si hay una respuesta incierta, **Reintentar registro** usa los mismos datos y el mismo UUID mientras la aplicación siga abierta. La referencia externa es única en PostgreSQL. Si la aplicación se cerró durante el registro, verifica si la referencia ya existe antes de intentar registrar el mismo pedido.

El 2 de diciembre de 2026 se compilaron Android y Windows y pasaron 15 pruebas Kotlin con `gradlew.bat --offline --console=plain :androidApp:assembleDebug :desktopApp:assemble :shared:jvmTest`. Las cuatro nuevas cubren proveedores activos, envío de varias partidas, reintentos, errores y validación del formulario. En `Pixel_Firebase_36` se registró `F8-PEDIDO-001` para `PROV-001`. Una consulta de solo lectura en PostgreSQL confirmó que el pedido sigue sin activarse, la partida de `TORNILLO-M6` tiene **10 pza pendientes** y **0 recibidas**, y el saldo físico sigue en **198 pza**. La activación y la recepción física corresponden a siguientes incrementos.

## Consulta y activación de pedidos

Desde **Materiales**, Administración, Compras y Almacén pueden abrir **Pedidos externos** y buscar por referencia o proveedor. Al abrir un pedido, se consulta el estado vigente y cada partida muestra cantidad pedida, recibida, pendiente, cancelada y fecha prevista si existe. Administración y Compras pueden pulsar **Activar pedido** en un pedido **Registrado**. La API requiere el motivo y devuelve **Pendiente**. Una respuesta incierta se puede reintentar con los mismos datos y la misma clave mientras la app siga abierta. Si se cerró antes de confirmar, vuelve a consultar el estado del pedido.

El 2 de diciembre de 2026 se compilaron Android y Windows y pasaron 18 pruebas Kotlin con `gradlew.bat --offline --console=plain :androidApp:assembleDebug :desktopApp:assemble :shared:jvmTest`. Las tres nuevas cubren lista y detalle autenticados, reintento con el mismo motivo y clave, rechazo de una activación incompatible y visibilidad por rol. En Windows se activó `F8-PEDIDO-001`. Una consulta de solo lectura en PostgreSQL confirmó la activación, **10 pza pendientes**, **0 recibidas** y el saldo físico de **198 pza** para `TORNILLO-M6`.

## Recepción física de pedidos

En la ficha de un pedido **Pendiente** o **Parcialmente recibido**, Administración y Almacén pueden pulsar **Registrar recepción** y elegir una partida con saldo pendiente. El formulario pide la cantidad efectivamente recibida, la referencia y el motivo. `POST /purchase-orders/{order_id}/receipts` confirma la recepción y crea una entrada de inventario en la misma transacción. La app vuelve a consultar las partidas y las existencias después de la confirmación.

**Reintentar recepción** conserva la misma clave y los mismos datos mientras la app siga abierta. Si la app se cerró antes de confirmar, abre el pedido y pulsa **Consultar recepciones** para buscar la referencia antes de intentar un nuevo registro.

El 2 de diciembre de 2026 se compilaron Android y Windows y pasaron 22 pruebas Kotlin con `gradlew.bat --offline --console=plain :androidApp:assembleDebug :desktopApp:assemble :shared:jvmTest`. Las cuatro nuevas cubren recepción parcial, reintento, historial, conflicto por saldo pendiente y validación de cantidades, roles y estados. El APK actualizado se instaló y abrió en `Pixel_Firebase_36`. En la prueba local se confirmó la recepción parcial de **4 pza** de `TORNILLO-M6` para `F8-PEDIDO-001`, con referencia `F8-RECEP-001`. Una consulta de solo lectura en PostgreSQL comprobó **6 pza pendientes**, una recepción y una entrada asociada, y el aumento del saldo físico de **198 a 202 pza**.

## Consulta de planes de producción

Los cuatro roles pueden abrir **Producción** desde **Materiales**. La lista permite buscar por producto, estado o ID del plan. La ficha pide a FastAPI el detalle vigente y muestra la versión de la BOM vinculada al plan, la cantidad planificada y las cantidades por producto, requeridas, consumidas, pendientes y excedentes de cada material. Los importes se muestran con la precisión que devuelve el servidor.

El 2 de diciembre de 2026 se compilaron Android y Windows y pasaron 25 pruebas Kotlin con `gradlew.bat --offline --console=plain :androidApp:assembleDebug :desktopApp:assemble :shared:jvmTest`. Las tres nuevas cubren la asociación de versiones de BOM, la lectura del detalle con precisión decimal y la sesión vencida. En `Pixel_Firebase_36`, la ficha del plan **En proceso**, de 2 unidades y **BOM v2**, mostró para `TORNILLO-M6` **20 requeridas, 12 consumidas y 8 pendientes**. En Windows, la ficha del plan **Completado**, de 20 unidades, mostró la **BOM v1** y **160 piezas requeridas**. Ambos resultados coinciden con la consulta de solo lectura en PostgreSQL.

## Creación de planes de producción

Desde **Producción → Crear plan**, Administración y Producción eligen un producto activo e indican cantidad, fecha y motivo. El formulario muestra la BOM vigente que consultó para ese producto. `POST /production-plans` asigna la versión vigente en el momento de guardar. La ficha muestra la versión con la que quedó **Planificado** y los requerimientos que calculó FastAPI. Crear el plan conserva la existencia física.

**Reintentar creación** conserva la clave y los datos mientras la app siga abierta. Si se cerró durante el guardado, revisa la lista de planes antes de volver a crearlo.

El 2 de diciembre de 2026 se compilaron Android y Windows y pasaron 28 pruebas Kotlin con `gradlew.bat --offline --console=plain :androidApp:assembleDebug :desktopApp:assemble :shared:jvmTest`. Las tres nuevas cubren la consulta de versiones de BOM, el registro y su reintento, la falta de BOM vigente y la validación del formulario por rol. En Windows se creó el plan `1661f50d-0a35-4d7d-9137-644c98ceef94` para 3 unidades de `TAB-DEMO-001`, con fecha prevista del 3 de diciembre. Una consulta de solo lectura en PostgreSQL confirmó el estado **Planificado**, la **BOM v2**, **30 pza requeridas** de `TORNILLO-M6`, cero movimientos vinculados y la existencia física de **202 pza**.

## Cambios de estado de producción

En la ficha de un plan, Administración y Producción pueden **Iniciar plan** o **Cancelar plan** desde **Planificado**, y **Completar plan** desde **En proceso**. El diálogo muestra la transición y pide el motivo. FastAPI vuelve a validar el estado y el rol. Después de la confirmación, la app recarga la ficha. El cambio de estado conserva la BOM y el saldo físico.

Si la respuesta se interrumpe, **Reintentar cambio de estado** envía el mismo motivo y la misma clave mientras la app siga abierta. Si se cerró, consulta el estado vigente antes de intentar otro cambio.

El 2 de diciembre de 2026 se compilaron Android y Windows y pasaron 31 pruebas Kotlin con `gradlew.bat --offline --console=plain :androidApp:assembleDebug :desktopApp:assemble :shared:jvmTest`. Las tres nuevas verifican las acciones por rol y estado, el envío y reintento de las tres transiciones y un cambio incompatible con el estado vigente. En Windows se inició el plan `1661f50d-0a35-4d7d-9137-644c98ceef94`. PostgreSQL confirmó el estado **En proceso**, la **BOM v2**, un registro de inicio, cero movimientos vinculados al plan y **202 pza** de `TORNILLO-M6` en existencia física.

## Solicitudes y revisión de cambios de producción

En la ficha de un plan, **Solicitudes de cambio** muestra las propuestas y sus resoluciones. Administración y Producción pueden solicitar cambios de cantidad, fecha o BOM, o pedir la cancelación de un plan **En proceso**. La solicitud queda **Pendiente**. Solo Administración puede resolverla y debe usar una cuenta distinta de la solicitante. La aprobación aplica la propuesta en el servidor y la app vuelve a consultar el plan. Si el plan cambió desde la solicitud, FastAPI registra el conflicto y conserva la solicitud pendiente.

Las solicitudes y revisiones con respuesta incierta se pueden reintentar con la misma clave mientras la app siga abierta. Si se cerró, vuelve a consultar la lista y el estado antes de enviar otra operación.

El 2 de diciembre de 2026 se compilaron Android y Windows y pasaron 35 pruebas Kotlin con `gradlew.bat --offline --console=plain :androidApp:assembleDebug :desktopApp:assemble :shared:jvmTest`. Las cuatro nuevas cubren modificación y cancelación, clave de reintento, permisos de revisión, aprobación, rechazo y conflicto por revisión del plan. En Windows se registró la solicitud `e6cb7886-0e52-428d-bbef-34339a1bd912` para pasar de 3 a 4 tableros. Con la solicitud **Pendiente**, el plan conservó las **3 unidades**. Tras la aprobación con una cuenta administradora distinta, PostgreSQL confirmó **4 unidades**, estado **En proceso**, **BOM v2**, **40 piezas requeridas** y **202 piezas en existencia física** de `TORNILLO-M6`. El plan conservó cero movimientos físicos vinculados.

## Bandeja personal de avisos

Administración y Compras pueden abrir **Avisos** desde **Materiales**. La bandeja consulta `GET /notifications` con la sesión de la cuenta. El detalle de una alerta muestra el material, la fecha prevista del primer faltante, la cantidad y el estado del incidente. El detalle de un reporte muestra su fecha, las recomendaciones del corte y los incidentes activos en el reporte. Las horas de evaluación se muestran en UTC. Si la cuenta carece de entregas, la pantalla muestra **Todavía no hay avisos para tu cuenta**.

El 2 de diciembre de 2026 se compilaron Android y Windows con `gradlew.bat --offline --console=plain :androidApp:assembleDebug :desktopApp:assemble :shared:jvmTest` y pasaron 38 pruebas Kotlin. La prueba de FastAPI `docker compose run --rm --no-deps api pytest -q tests/test_notification_inbox.py` también pasó en un esquema temporal de PostgreSQL. Confirmó la entrega personal, la lectura de reportes y alertas y el aislamiento entre cuentas. Pytest reportó un aviso de deprecación de Starlette TestClient. La base local no tenía avisos asignados a las dos cuentas administradoras. Con `admincompras` se confirmó el mensaje **Todavía no hay avisos para tu cuenta** tanto en `Pixel_Firebase_36` como en Windows. Queda pendiente el vínculo de notificaciones push con la app principal de Android.

## Avisos push en la app principal de Android

En el proyecto **Inventario Inteligente** de Firebase, abre **Configuración del proyecto → General → Tus apps**, registra una app Android con el paquete `mx.inventariointeligente` y coloca su `google-services.json` en `apps/kotlin/androidApp/google-services.json`. El archivo se excluye de Git. Gradle aplica el complemento Google Services cuando está presente. [Configuración oficial de Firebase para Android](https://firebase.google.com/docs/android/setup)

En Android, inicia sesión con Administración o Compras y abre **Avisos → Activar avisos push**. Cuando Android concede el permiso, la app obtiene un token de registro de Firebase y lo asocia con la sesión mediante `PUT /notifications/devices`. **Desvincular avisos push** revoca el registro. Al tocar un aviso, la app lee su tipo e identificador y solicita el detalle a FastAPI con la cuenta autenticada. [Recepción de mensajes en Android](https://firebase.google.com/docs/cloud-messaging/android/receive-messages)

El 2 de diciembre de 2026 se compilaron Android y Windows con `gradlew.bat --console=plain :androidApp:assembleDebug :desktopApp:assemble :shared:jvmTest`. Pasaron 41 pruebas Kotlin, incluidas la validación del destino, la vinculación y la revocación. Se verificó que el archivo descargado correspondía al paquete principal y al proyecto de Firebase, se procesó con `:androidApp:processDebugGoogleServices` y el APK se instaló y abrió en `Pixel_Firebase_36`. La compilación avisa que la API de token está deprecada. Se conserva ese método de compatibilidad porque la entrega comprobada en la Fase 7 se realizó por token.

Con la cuenta de práctica `admincompras` se verificó el vínculo de la instalación. Se generó un reporte de prueba con un corte operativo del 2 de diciembre, asignado únicamente a esa cuenta y con una sola instalación elegible. La cola registró un intento aceptado por Firebase. ADB confirmó el aviso con la etiqueta del reporte en la bandeja de Android. Al tocar ese aviso se abrió el detalle autenticado en la app principal y apareció **Fecha del reporte · 2026-12-02**.

Como cierre de la fase, se verificaron las compilaciones de Android con Firebase y Windows. La suite dirigida de FastAPI en esquemas temporales de PostgreSQL obtuvo **139 pruebas aprobadas** y un aviso de deprecación de Starlette TestClient. Se ejecutaron `test_inventory.py`, `test_purchasing.py`, `test_production_bom.py`, `test_production_plans.py`, `test_production_changes.py`, `test_production_consumption.py`, `test_notification_inbox.py` y `test_notification_android_delivery.py`. La comprobación de solo lectura de los recorridos locales confirmó 202 tornillos en existencia, 4 recibidos y 6 pendientes en el pedido de práctica, 4 tableros planificados con BOM v2 y 40 tornillos requeridos, y una sola entrega Android.

La [app auxiliar de Firebase de Fase 7](push-smoke/README.md) se abre como proyecto independiente. Su paquete es distinto del de la aplicación de Fase 8.
