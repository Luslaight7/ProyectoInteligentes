# Tablero y avance verificable

Actualizado el **25 de noviembre de 2026**. **Fases 0 a 5 completadas y verificadas. Fase 6 pendiente de autorización.** Los estados son Pendiente, En curso y Verificado. Cerrar una fase requiere cumplir sus hitos y revisar sus resultados.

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
| 6 — Abastecimiento | 10 % | Pendiente | 0 % |
| 7 — Notificaciones | 5 % | Pendiente | 0 % |
| 8 — Android y escritorio | 10 % | Pendiente | 0 % |
| 9 — Integración, pruebas y entrega | 10 % | Pendiente | 0 % |
| **Total** | **100 %** | **En desarrollo** | **65 %** |

## Hitos de Fase 0

| Hito | Peso dentro del proyecto | Estado | Evidencia |
|---|---:|---|---|
| F0-01 — Revisión del paquete y 16 decisiones ratificadas | 1 % | Verificado | [Decisiones](DECISIONES.md) y seis documentos revisados |
| F0-02 — Estructura documental, alcance, ejemplos, glosario y plan de pruebas | 1 % | Verificado | [README](../README.md), [casos](CASOS_DE_USO.md), [criterios](../CRITERIOS_ACEPTACION.md) |
| F0-03 — Coherencia documental, enlaces y política de exclusiones comprobados | 1 % | Verificado | [Informe de verificación](VERIFICACION_FASE_0.md) |
| F0-04 — Git/Python comprobados e inventario de herramientas documentado | 1 % | Verificado | [Entorno](ENTORNO_DESARROLLO.md) |
| F0-05 — WSL 2, Docker y Compose disponibles; prueba básica de contenedor | 1 % | Verificado | Evidencia aportada por el usuario: WSL 3.0.5.0/predeterminado 2, Docker Desktop 4.99.0, Engine 29.9.3, Compose v5.7.0 y hello-world exitoso |

**Fases 0 a 5 al 100 %. Avance total del proyecto del 65 %.** Las pruebas de IA, la evaluación cronológica, el versionado y el ensayo operativo cerraron la Fase 5.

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

## Próximo trabajo

El usuario confirmó catálogo y movimientos: dos entradas de 100, reintento sin duplicación, salida de 30 y rechazo de salida 250; saldo final 170, versión 3. También completó la práctica de compras: pedido `PEDIDO-DEMO-001` de 100 piezas, activación, recepción de 40, reintento con respuesta 200 sin duplicación y cancelación de las 60 pendientes. Compartió el pedido cerrado con saldo cancelado y el saldo final de 210 piezas, versión 4, sin cambio tras la cancelación. Es evidencia manual y no suma puntos ya acreditados.

La Fase 5 concluyó con 43 pruebas, evaluación de 36 series y un pronóstico local versionado y reproducible. El siguiente bloque, sujeto a aprobación, es la Fase 6. Incluye conciliar demanda por día, mapearla a materiales y calcular faltantes proyectados.

El aviso de deprecación del cliente HTTP de pruebas y los límites del entorno local quedan documentados; no se inventan garantías de producción.

No hay commits ni pushes realizados por esta entrega.
