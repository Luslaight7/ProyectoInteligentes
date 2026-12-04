# Tablero y avance verificable

Actualizado el **3 de diciembre de 2026**. **Fases 0 a 9 verificadas. El usuario aprobó la entrega del alcance acordado de la V1.** Los estados son Pendiente, En curso y Verificado. Cerrar una fase requiere cumplir sus hitos y revisar sus resultados.

## Método de cálculo

Avance total = suma de puntos porcentuales de hitos terminados y verificados. Cada fase tiene un peso fijo; antes de implementarla se desglosan sus hitos sin cambiar su peso ni contar dos veces un trabajo. No se usa porcentaje de líneas, tiempo consumido o número de archivos.

100 % exige aplicación integrada conforme al alcance, criterios críticos ejecutados y aprobados, demo Android/escritorio y ninguna corrección conocida pendiente. Detectar un incumplimiento reabre el hito afectado y ajusta el porcentaje. Nuevas funcionalidades se gestionan como cambios de alcance.

| Fase | Peso total | Estado | Puntos acreditados |
|---|---:|---|---:|
| 0 — Planeación y preparación | 5 % | Verificado (completada) | 5 % |
| 1 — Backend y BD | 10 % | Verificado (completada) | 10 % |
| 2 — Inventario y compras externas | 15 % | Verificado (completada) | 15 % |
| 3 — Producción y BOM | 10 % | Verificado (completada) | 10 % |
| 4 — Simulación y datos | 10 % | Verificado (completada) | 10 % |
| 5 — IA propia y evaluación | 15 % | Verificado (completada) | 15 % |
| 6 — Abastecimiento | 10 % | Verificado (completada) | 10 % |
| 7 — Notificaciones | 5 % | Verificado (completada) | 5 % |
| 8 — Android y escritorio | 10 % | Verificado (completada) | 10 % |
| 9 — Integración, pruebas y entrega | 10 % | Verificado (completada) | 10 % |
| **Total** | **100 %** | **Completado** | **100 %** |

## Hitos de Fase 0

| Hito | Peso dentro del proyecto | Estado | Evidencia |
|---|---:|---|---|
| F0-01 — Revisión del paquete y 16 decisiones ratificadas | 1 % | Verificado | [Decisiones](DECISIONES.md) y seis documentos revisados |
| F0-02 — Estructura documental, alcance, ejemplos, glosario y plan de pruebas | 1 % | Verificado | [README](../README.md), [casos](CASOS_DE_USO.md), [criterios](../CRITERIOS_ACEPTACION.md) |
| F0-03 — Coherencia documental, enlaces y política de exclusiones comprobados | 1 % | Verificado | [Informe de verificación](VERIFICACION_FASE_0.md) |
| F0-04 — Git/Python comprobados e inventario de herramientas documentado | 1 % | Verificado | [Entorno](ENTORNO_DESARROLLO.md) |
| F0-05 — WSL 2, Docker y Compose disponibles; prueba básica de contenedor | 1 % | Verificado | Evidencia aportada por el usuario: WSL 3.0.5.0/predeterminado 2, Docker Desktop 4.99.0, Engine 29.9.3, Compose v5.7.0 y hello-world exitoso |

**Fases 0 a 9 al 100 %. Avance total del proyecto del 100 % para el alcance acordado de la V1.**

## Hitos de Fase 1 — 10 puntos del proyecto

| Hito | Peso | Estado | Evidencia prevista |
|---|---:|---|---|
| F1-01 — Configuración y arranque API/PostgreSQL, health y OpenAPI | 2 % | Verificado | Dos servicios healthy; HTTP real desde Windows |
| F1-02 — Migración inicial y persistencia consistente | 2 % | Verificado | 0002_identity; upgrade repetido, downgrade/upgrade temporal y comparación de modelos |
| F1-03 — Login, expiración/revocación y roles en servidor | 3 % | Verificado | Suite de autenticación y 401/403, rol vigente y sesiones revocadas |
| F1-04 — Integración, rollback y errores sin secretos | 2 % | Verificado | 39 pruebas aprobadas en PostgreSQL; incluye concurrencia de cuentas |
| F1-05 — Guía, parámetros y resultados explicados | 1 % | Verificado | [Guía](GUIA_FASE_1.md), [evidencia](VERIFICACION_FASE_1.md), [ADR](adr/0001-base-y-sesiones.md) |

## Hitos de Fase 2 — 15 puntos del proyecto

Desglose fijado al iniciar la fase autorizada, antes de acreditar implementación.

| Hito | Peso | Estado | Evidencia requerida |
|---|---:|---|---|
| F2-01 — Catálogo de materiales, unidades y permisos | 3 % | Verificado | [Evidencia](VERIFICACION_FASE_2.md): 81 pruebas aprobadas; 0003_materials; API local healthy; [guía](GUIA_FASE_2.md) |
| F2-02 — Existencias y movimientos físicos | 4 % | Verificado | [Evidencia](VERIFICACION_FASE_2_MOVIMIENTOS.md): 143 pruebas aprobadas, decimales, no negativos, concurrencia, idempotencia y 0004_inventory |
| F2-03 — Proveedores, pedidos externos y recepciones parciales | 4 % | Verificado | [Evidencia](VERIFICACION_FASE_2_COMPRAS.md): 175 pruebas aprobadas, 0005_purchasing, stock previo preservado, D17 y guía |
| F2-04 — Ajustes, correcciones y devoluciones | 3 % | Verificado | [Evidencia](VERIFICACION_FASE_2_AJUSTES.md): 249 pruebas aprobadas, migraciones 0006–0009, D18–D20 y datos personales preservados |
| F2-05 — Integración y cierre de inventario/compras | 1 % | Verificado | [Cierre](VERIFICACION_CIERRE_FASE_2.md): 249 pruebas, recorrido manual con roles separados, `0009` head, health correcto y saldo final 210/version 10 |

## Hitos de Fase 3 — 10 puntos del proyecto

Desglose fijado al iniciar la fase autorizada. No incluye IA, simulación, abastecimiento ni interfaz.

| Hito | Peso | Estado | Evidencia requerida |
|---|---:|---|---|
| F3-01 — Productos terminados y BOM versionadas | 2 % | Verificado | [Evidencia](VERIFICACION_FASE_3_BOM.md): migración `0010`, versiones selladas, una vigente, RBAC y 268 pruebas aprobadas |
| F3-02 — Planes, estados y adopción explícita de BOM | 3 % | Verificado | [Evidencia](VERIFICACION_FASE_3_PLANES.md) de 276 pruebas aprobadas, incluida la migración `0011` en PostgreSQL de prueba |
| F3-03 — Salidas físicas vinculadas y necesidad pendiente | 3 % | Verificado | [Evidencia](VERIFICACION_FASE_3_CONSUMOS.md) de 282 pruebas aprobadas, incluida la migración `0012` en esquemas de prueba |
| F3-04 — Solicitudes de cambio en proceso y cierre integrado | 2 % | Verificado | [Cierre integrado](VERIFICACION_FASE_3_CAMBIOS.md), 288 pruebas aprobadas, P05 decidida, migración `0013` y cinco pruebas manuales completadas |

## Hitos de Fase 4 — 10 puntos del proyecto

| Hito | Peso | Estado | Evidencia requerida |
|---|---:|---|---|
| F4-01 — Catálogo, BOM y calendario de simulación | 2 % | Verificado | D24 y [ocho pruebas de catálogo](../simulations/README.md#verificación-del-catálogo) |
| F4-02 — Demanda diaria reproducible y escenarios | 3 % | Verificado | [16 pruebas](../simulations/README.md#demanda-diaria), 4 386 registros de productos y 21 930 de demanda directa |
| F4-03 — Planes, inventario y compras simulados | 3 % | Verificado | [22 pruebas](../simulations/README.md#operaciones-e-inventario), saldos reconciliados, faltantes separados y compras trazables |
| F4-04 — Validación de calidad, exportación y cierre | 2 % | Verificado | [29 pruebas y exportación reproducible](../simulations/README.md#exportación-y-cierre-de-fase-4) |

## Hitos de Fase 5 — 15 puntos del proyecto

| Hito | Peso | Estado | Evidencia requerida |
|---|---:|---|---|
| F5-01 — Series, corte temporal y métodos de referencia | 3 % | Verificado | [7 pruebas y ejecución con historial simulado](../backend/app/ai/README.md) |
| F5-02 — Regresión múltiple propia por descenso del gradiente | 3 % | Verificado | [14 pruebas y ajuste en P01](../backend/app/ai/README.md#regresión-lineal-múltiple-propia) |
| F5-03 — Árbol de regresión propio | 3 % | Verificado | [21 pruebas y ajuste en P01](../backend/app/ai/README.md#árbol-de-regresión-propio) |
| F5-04 — Detector propio de patrones | 2 % | Verificado | [28 pruebas y comprobación de picos simulados](../backend/app/ai/README.md#detección-propia-de-patrones) |
| F5-05 — Evaluación, versiones, pronóstico y cierre | 4 % | Verificado | [43 pruebas, 36 selecciones versionadas, respaldo y ensayo operativo](../backend/app/ai/README.md#versiones-respaldo-y-cierre-de-fase-5) |

## Hitos de Fase 6 — 10 puntos del proyecto

| Hito | Peso | Estado | Evidencia requerida |
|---|---:|---|---|
| F6-01 — Conciliación diaria y trazabilidad de BOM | 2 % | Verificado | [8 pruebas de conciliación](../backend/app/replenishment/README.md) |
| F6-02 — Proyección diaria, recepciones fiables y faltantes | 2 % | Verificado | [17 pruebas de dominio y decisión D25](../backend/app/replenishment/README.md#corte-intradiario-y-proyección-de-saldos) |
| F6-03 — Plazo y stock de seguridad | 2 % | Verificado | [26 pruebas](../backend/app/replenishment/README.md#plazo-de-entrega-y-stock-de-seguridad) con P80, respaldo manual, CV y reserva híbrida |
| F6-04 — Recomendaciones de cantidades, fechas y prioridades | 2 % | Verificado | [35 pruebas de dominio](../backend/app/replenishment/README.md#recomendaciones-cobertura-y-prioridad) con cobertura, faltantes y fechas |
| F6-05 — Integración y cierre de abastecimiento | 2 % | Verificado | [375 pruebas y aceptación integrada](../backend/app/replenishment/README.md#aceptación-integrada-de-fase-6). Seguimiento y stock de seguridad consultados en Swagger local con la migración del historial aplicada |

## Hitos de Fase 7 — 5 puntos del proyecto

| Hito | Peso | Estado | Evidencia requerida |
|---|---:|---|---|
| F7-01 — Reglas de detección, agravamiento y cierre | 1 % | Verificado | [53 pruebas dirigidas con decisiones de incidentes](../backend/app/notifications/README.md#decidir-cuándo-avisar) |
| F7-02 — Persistencia de incidentes y deduplicación | 1 % | Verificado | [69 pruebas dirigidas, con concurrencia y reversión de la transacción en PostgreSQL](../backend/app/notifications/README.md#incidentes-y-avisos-guardados-en-postgresql) |
| F7-03 — Evaluación y reportes programados | 1 % | Verificado | [78 pruebas dirigidas y programador activo con evaluación diaria registrada en local](../backend/app/notifications/README.md#evaluación-y-reportes-programados) |
| F7-04 — Bandeja y permisos | 1 % | Verificado | [72 pruebas dirigidas con lectura, permisos y asignación personal](../backend/app/notifications/README.md#bandeja-personal) |
| F7-05 — Push Android y aceptación integrada | 1 % | Verificado | [419 pruebas, recepción real en API 36.1 y migración de compatibilidad activa](../backend/app/notifications/README.md#aceptación-integrada-de-fase-7) |

## Hitos de Fase 8 — 10 puntos del proyecto

| Hito | Peso | Estado | Evidencia requerida |
|---|---:|---|---|
| F8-01 — App compartida e inicio de sesión | 2 % | Verificado | [Tres pruebas automatizadas y acceso con rol Administración confirmado en Windows y Android](../apps/kotlin/README.md#inicio-de-sesión-local) |
| F8-02 — Catálogos, existencias y recomendaciones | 2 % | Verificado | [Materiales y existencias](../apps/kotlin/README.md#consulta-de-materiales-y-existencias) y [recomendación parcial](../apps/kotlin/README.md#consulta-de-recomendaciones) confirmados con datos locales en Android y Windows. Ocho pruebas de Kotlin aprobadas. |
| F8-03 — Inventario operativo y compras | 2 % | Verificado | [Movimientos verificados](../apps/kotlin/README.md#registro-de-entradas-y-salidas), [pedido registrado en Android](../apps/kotlin/README.md#registro-de-pedidos-externos) y [activado en Windows](../apps/kotlin/README.md#consulta-y-activación-de-pedidos). [Recepción parcial y entrada asociada verificadas en PostgreSQL](../apps/kotlin/README.md#recepción-física-de-pedidos). 22 pruebas de Kotlin aprobadas. |
| F8-04 — Producción y autorizaciones | 2 % | Verificado | [Planes y BOM consultados en Android y Windows](../apps/kotlin/README.md#consulta-de-planes-de-producción), [creación](../apps/kotlin/README.md#creación-de-planes-de-producción) e [inicio](../apps/kotlin/README.md#cambios-de-estado-de-producción) verificados. [Solicitud y aprobación por cuentas distintas confirmadas en PostgreSQL](../apps/kotlin/README.md#solicitudes-y-revisión-de-cambios-de-producción). 35 pruebas de Kotlin aprobadas. |
| F8-05 — Avisos y aceptación en ambos clientes | 2 % | Verificado | [Bandeja verificada en Android y Windows](../apps/kotlin/README.md#bandeja-personal-de-avisos). [Vínculo, entrega real de Firebase, apertura autenticada y recorridos locales verificados](../apps/kotlin/README.md#avisos-push-en-la-app-principal-de-android). 41 pruebas Kotlin y 139 pruebas dirigidas de FastAPI aprobadas. |

## Hitos de Fase 9 — 10 puntos del proyecto

| Hito | Peso | Estado | Evidencia requerida |
|---|---:|---|---|
| F9-01 — Verificación de la base de entrega | 2 % | Verificado | 419 pruebas y 32 subpruebas de FastAPI aprobadas. Android y Windows recompilados. 41 pruebas de Kotlin aprobadas y revisión de la base local completada. |
| F9-02 — Cierre de brechas del alcance | 3 % | Verificado | [Ensayo aislado de Compose](../backend/app/ai/README.md#ensayo-integrado-de-fase-9) con historial sintético y cuenta de prueba. Reentrenamiento, publicación de 90 días y consulta de abastecimiento confirmados. [Semáforo con pruebas aprobadas](../apps/kotlin/README.md#consulta-de-recomendaciones). |
| F9-03 — Reproducción de IA y escenarios de demostración | 2 % | Verificado | [Seis escenarios, comparación por horizonte y ensayo de inventario reproducido](../CRITERIOS_ACEPTACION.md#escenarios-reproducibles-de-la-fase-9). |
| F9-04 — Documentación de entrega y demostración | 2 % | Verificado | [Guía y recorridos confirmados en Android y Windows](GUIA_ENTREGA_FASE_9.md#resultados-de-la-demostración), API saludable, dos compilaciones correctas, 42 pruebas Kotlin aprobadas y cinco cuentas activas verificadas en PostgreSQL. |
| F9-05 — Aceptación final | 1 % | Verificado | [Resultados por alcance y aprobación del 3 de diciembre de 2026](../CRITERIOS_ACEPTACION.md#evidencia-para-la-aceptación-final). |

PostgreSQL confirmó `0021_android_target` y las cinco cuentas activas para la demostración de CA-SEC-13: dos ADM, una COM, una ALM y una PRO. El servicio de Compose de RN-IA-04 se verificó con historial sintético y un administrador de prueba en una base independiente. Su configuración para inventario real requiere un CSV operativo revisado y una cuenta responsable designada.

La suite completa ejecutó `pytest -q -p no:cacheprovider` en un contenedor temporal de Docker Compose, con el código actual de `backend` montado en solo lectura y esquemas temporales de PostgreSQL. Terminó en 9 min 8 s sin fallos. Se omitió una prueba que requiere credenciales y un emulador para enviar por Firebase. La entrega y la apertura en la app principal se verificaron [en la prueba en vivo de Fase 8](../apps/kotlin/README.md#avisos-push-en-la-app-principal-de-android). Pytest informó avisos sobre Starlette TestClient y la opción de caché deshabilitada.

F9-03 verificó los 11 archivos del historial y aprobó 29 pruebas de simulación. Reprodujo el pronóstico de 90 días de P01, el informe de 36 series y el ensayo de inventario. Se confirmaron los seis resultados de demostración, con 12 pruebas y 3 subpruebas dirigidas para patrones, compras y entregas Android.

## Integración LAN y empaquetado 1.0.0

Este avance corresponde a la entrega instalable en red local. Cada tramo se acredita al verificar su resultado.

| Fase | Peso | Acumulado al cerrar | Estado |
|---|---:|---:|---|
| 0. Diagnóstico y plan | 10 % | 10 % | Completada. Se eligió iniciar el servidor al iniciar sesión en Windows. |
| 1. Conexión por LAN y configuración en ambas aplicaciones | 25 % | 35 % | Verificada el 3 de diciembre de 2026. HTTPS respondió en el servidor principal, pasaron 50 pruebas Kotlin, el emulador Android guardó la dirección y se confirmó el acceso desde Windows y la persistencia al reabrir la app. Las pruebas con dispositivos físicos externos se realizan en la Fase 4. |
| 2. Arranque autónomo, respaldo y recuperación | 25 % | 60 % | Verificada el 3 de diciembre de 2026. Se comprobó el panel, se detuvieron los servicios y el acceso de inicio los recuperó por HTTPS con los mismos saldos. El proceso de IA completó la publicación diaria. El respaldo restauró 9 materiales en un PostgreSQL temporal. La prueba de reiniciar Windows completo queda para la Fase 4. |
| 3. Instalador de Windows y APK firmado | 20 % | 80 % | Verificada el 3 de diciembre de 2026. EXE 1.0.0 generado con WiX 3.14.1. Se abrió la imagen de la aplicación y se comprobó que cargó su Java incluido. APK 1.0.0 firmado y verificado con apksigner. Ambos se entregan con huellas SHA-256. |
| 4. Pruebas y entrega final | 20 % | 100 % | Cerrada el 4 de diciembre de 2026 con el alcance aprobado por el usuario. Pruebas verificadas con Windows instalado en el equipo servidor y Android en el emulador de aceptación. |

| Prueba final | Evidencia |
|---|---|
| 1 de 6. Paquetes, HTTPS y regresión de backend | Coinciden las huellas del EXE y APK. La suite aislada aprobó 431 pruebas y 32 subpruebas, con una prueba push omitida que se verificó por separado. Se corrigió el vencimiento del certificado del servidor y se comprobó la renovación automática en un proxy local temporal usando la misma autoridad de ese ensayo. El acceso principal devuelve 200 en salud y 401 en una ruta protegida sin sesión. |
| 2 de 6. APK en Android | Verificada en el emulador limpio `Inventario_Aceptacion` el 4 de diciembre de 2026. Se instaló el APK firmado 1.0.0, se guardó la dirección HTTPS y se confirmó el inicio de sesión al consultar TORNILLO-M6. |
| 3 de 6. EXE en Windows sin herramientas de desarrollo | Instalado en el equipo servidor. El acceso directo abrió la versión 1.0.0 con el Java del paquete. |
| 4 de 6. Uso simultáneo y consulta de abastecimiento | Verificada el 4 de diciembre de 2026 en Windows instalado y en el APK firmado del emulador. El usuario confirmó 202 piezas de TORNILLO-M6, los mismos conteos del semáforo (3 rojas, 2 amarillas, 2 verdes y 2 grises) y la coincidencia de la cantidad sugerida y fecha límite del mismo número de parte en rojo. La base principal contiene 8 publicaciones operativas. |
| 5 de 6. Operación local sin Internet | Verificada el 4 de diciembre de 2026 con reglas temporales por programa en Windows. Docker dejó de alcanzar Internet y el emulador no recibió respuesta HTTP pública. La API y PostgreSQL siguieron accesibles por HTTPS en la LAN. El usuario confirmó que ambas apps actualizaron existencias (202 piezas) y el semáforo. Se verificó la retirada de las reglas y la recuperación de la salida a Internet. |
| 6 de 6. Reinicio completo de Windows | Verificada el 4 de diciembre de 2026. Windows inició de nuevo a las 01:18. Tras iniciar sesión, los cinco servicios estaban activos sin pulsar Iniciar, HTTPS y PostgreSQL respondieron y el certificado público conservó su huella. TORNILLO-M6 conservó 202 piezas y la versión 15 del saldo. La app instalada abrió desde su acceso directo. |

El 4 de diciembre de 2026, con autorización del usuario, Firebase aceptó un único envío al APK firmado de `Inventario_Aceptacion`. El aviso agrupado existente de **7 materiales con riesgo de faltante** apareció en la bandeja de Android. Al tocarlo se abrió su detalle autenticado con el semáforo de prioridades. La verificación no creó un incidente ni modificó existencias.

El usuario autorizó omitir las pruebas de instalación en una segunda PC y en un dispositivo Android físico. La aceptación de la versión 1.0.0 cubre el equipo servidor de Windows y el emulador de aceptación. La compatibilidad en equipos físicos adicionales queda fuera de la verificación realizada.

## Evidencia de los recorridos de práctica

El usuario confirmó catálogo y movimientos: dos entradas de 100, reintento sin duplicación, salida de 30 y rechazo de salida 250; saldo final 170, versión 3. También completó la práctica de compras: pedido `PEDIDO-DEMO-001` de 100 piezas, activación, recepción de 40, reintento con respuesta 200 sin duplicación y cancelación de las 60 pendientes. Compartió el pedido cerrado con saldo cancelado y el saldo final de 210 piezas, versión 4, sin cambio tras la cancelación. Es evidencia manual y no suma puntos ya acreditados.

En `F8-PEDIDO-001` se verificaron el registro, la activación y la recepción de 4 piezas. El pedido tiene 6 piezas pendientes y el saldo físico de `TORNILLO-M6` pasó de 198 a 202. Una solicitud aprobada por otra cuenta cambió el plan de 3 a 4 tableros y elevó su requerimiento a 40 tornillos. Android recibió un reporte real por Firebase y abrió su detalle autenticado. En Fase 9 quedaron verificados la base de entrega, el ciclo programado de la IA y el recorrido de demostración.

El aviso de deprecación del cliente HTTP de pruebas y los límites del entorno local quedan documentados; no se inventan garantías de producción.

El código y la guía de ejecución de la versión aceptada se publicaron en el commit `c024c70` de la rama `deploy/backend`.
