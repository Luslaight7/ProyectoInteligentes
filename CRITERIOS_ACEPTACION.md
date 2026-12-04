# Criterios de aceptación y plan de pruebas para Codex

**Versión:** 1.0 · **Fecha:** 19 de noviembre de 2026  
**Estado:** batería propuesta para verificar las reglas de negocio **aprobadas**; Codex deberá implementarla y ejecutarla, no darla por aprobada sin resultados.

**Revisión local:** 23 de noviembre de 2026; [decisiones ratificadas](docs/DECISIONES.md). Ningún caso funcional de este documento se implementó o ejecutó durante Fase 0; las actualizaciones siguientes distinguen los casos probados posteriormente.

**Actualización Fase 1:** base de identidad y permisos probada contra PostgreSQL. Cobertura parcial de criterios de seguridad descrita en [evidencia](docs/VERIFICACION_FASE_1.md); no confundir con ejecución de todos los casos empresariales de este documento.

**Actualización Fase 2, bloque F2-01:** catálogo de materiales verificado; CA-SEC-11 cubierto para materiales, CA-INV-11 únicamente en conservación de ficha/historial. Movimientos y productos siguen pendientes. [Evidencia, pruebas y límites](docs/VERIFICACION_FASE_2.md).

**Actualización posterior, bloque F2-02:** CA-INV-01 a CA-INV-05 y CA-INV-11 verificados para movimientos ordinarios; bloqueo de permisos, auditoría y rollback probados. El contador para detectar cambios intermedios existe, pero CA-INV-06 a CA-INV-10 y CA-INV-12/13 necesitan el flujo de ajustes de F2-04. Productos, compras y recepciones permanecen pendientes. [Resultados y límites del bloque](docs/VERIFICACION_FASE_2_MOVIMIENTOS.md).

**Actualización F2-04:** CA-INV-06 a CA-INV-10, CA-INV-12/13 y CA-COM-10 a CA-COM-13/18–23 verificados con doble intervención, compensación, reapertura explícita, devolución física, reposición separada, idempotencia, concurrencia y rollback. F2-04 verificado; el cierre integrado corresponde a F2-05. [Evidencia](docs/VERIFICACION_FASE_2_AJUSTES.md).

**Actualización F2-03:** proveedores según D17, pedidos, cambios de pendientes, cancelaciones, fechas atrasadas y recepciones parciales verificados. Este bloque por sí solo no cubría correcciones/reaperturas ni proyección de Fase 6; las primeras se verificaron después en F2-04. [Evidencia y correspondencia de pruebas](docs/VERIFICACION_FASE_2_COMPRAS.md).

**Cierre F2-05:** integración de inventario y compras aceptada mediante recorrido manual con roles separados y suite final de 249 pruebas. Fase 2 verificada; producción, IA, abastecimiento, alertas e interfaz permanecen en sus fases. [Evidencia de cierre](docs/VERIFICACION_CIERRE_FASE_2.md).

**Actualización F3-01:** catálogo de productos y núcleo de BOM versionadas verificados con 268 pruebas. RN-PRO-03/04 y permisos están cubiertos para este bloque; CA-PRO-03 queda parcial hasta comprobar que un plan iniciado conserva v1. Planes, consumos y autorizaciones permanecen pendientes. [Evidencia](docs/VERIFICACION_FASE_3_BOM.md).

**Cierre de Fase 3:** CA-PRO-01 a CA-PRO-07, CA-PRO-11 y CA-PRO-13 verificados mediante las pruebas de producción y la aceptación local. Los criterios de conciliación con pronósticos CA-PRO-08/09/10/12 corresponden a la Fase 6. La suite completa obtuvo 288 aprobadas. [Evidencia de cierre](docs/VERIFICACION_FASE_3_CAMBIOS.md).

**Cierre de Fase 4.** CA-IA-01 y CA-IA-02 verificados con exportaciones idénticas, desabasto con demanda real positiva y observaciones censuradas. Las particiones cronológicas y el filtro de disponibilidad preparan CA-IA-08. La comprobación completa de filtración durante el entrenamiento corresponde a la Fase 5. Pasaron 29 pruebas de simulación. [Evidencia y comandos](simulations/README.md#exportación-y-cierre-de-fase-4).

**Cierre de Fase 5.** Se verificaron los algoritmos propios, los cortes cronológicos, las métricas por horizonte, el registro local de versiones, el respaldo y el ensayo operativo (CA-IA-03 a CA-IA-16). La preservación de demanda confirmada cuando falta un pronóstico se integrará con el abastecimiento de Fase 6. Pasaron 43 pruebas de IA. [Evidencia y comandos](backend/app/ai/README.md#versiones-respaldo-y-cierre-de-fase-5).

**Cierre de Fase 6.** Se verificaron la conciliación de demanda, la proyección diaria, la reserva de seguridad, las prioridades y el seguimiento de compras. La suite completa obtuvo 375 pruebas y 32 subpruebas aprobadas. Los criterios que requieren enviar alertas corresponden a la Fase 7. [Evidencia y comandos](backend/app/replenishment/README.md#aceptación-integrada-de-fase-6).

**Cierre de Fase 7.** Se verificaron los horarios, el reporte agrupado, los riesgos críticos, la deduplicación, la bandeja por cuenta y la recepción de un aviso real por Firebase en Android API 36.1. La suite completa obtuvo 419 pruebas y 32 subpruebas aprobadas, con la prueba de envío real ejecutada por separado. [Evidencia de aceptación](backend/app/notifications/README.md#aceptación-integrada-de-fase-7).

## 1. Definición de «terminado» para cada fase

Para marcar una funcionalidad como terminada: (a) código y migraciones; (b) validaciones backend y mensajes claros; (c) pruebas automáticas deterministas positivas, negativas y concurrentes cuando aplique; (d) prueba de autorización/auditoría; (e) evidencias reproducibles en un informe; (f) documentación de parámetros y limitaciones. No afirmar «probado» si solo se redactó el caso.

Fase 0 es preparatoria: verificar documentos, enlaces, exclusiones de Git y herramientas; no exigir código de aplicación ni migraciones. API/BD y pruebas funcionales comienzan en Fase 1. El cierre de cada fase requiere evidencia y el avance a otra, aprobación del usuario.

Convenciones: **fecha local** `America/Mexico_City`; existencias físicas nunca negativas; proyección de demanda no cubierta **separada**; `SS=stock de seguridad`; `L=plazo entrega`; todo pedido externo se registra manualmente.

En los criterios de alertas, «fecha de agotamiento» designa el primer día con demanda no atendible antes de recibir material, no el primer saldo exactamente cero. Este significado aplica también a la comparación de adelantos en un incidente activo.

## 2. Inventario y unidades

| ID | Dado / Cuando | Resultado obligatorio |
|---|---|---|
| CA-INV-01 | Stock 100 piezas; salida 150 | Rechazar, stock permanece 100 |
| CA-INV-02 | Stock 100; dos solicitudes concurrentes de 70 y 50 | A lo sumo una aceptada; stock ≥0; historial consistente |
| CA-INV-03 | Dos llamadas idénticas con misma clave idempotente | Una sola salida/entrada y auditoría del duplicado |
| CA-INV-04 | Intentar salida 0, −1, fracción de pieza | Rechazar cada operación |
| CA-INV-05 | Material en kg con más de 3 decimales | Rechazar o exigir corrección; no redondear silenciosamente entrada manual |
| CA-INV-06 | ALM solicita ajuste de −20 sobre stock 500 | Sin aprobación permanece 500 |
| CA-INV-07 | ADM diferente aprueba | Stock 480; movimiento compensatorio y auditoría únicos |
| CA-INV-08 | Solicitante ADM intenta autoaprobar | Denegar y conservar solicitud sin ejecutar |
| CA-INV-09 | Un ajuste aprobado dejaría stock negativo por movimientos nuevos | No aplicar; mostrar conflicto y conservar historia |
| CA-INV-10 | Ajuste administrativo de −20 | No agregar 20 como consumo real a series de IA |
| CA-INV-11 | Material con historial se desactiva | Mantener historial y bloquear nuevos movimientos ordinarios no autorizados |
| CA-INV-12 | Conteo 90 contra saldo 100; luego salida legítima de 20 | Bloquear aprobación del ajuste, saldo permanece 80, solicitud Pendiente y conflicto auditado; revisar conteo |
| CA-INV-13 | Stock cambia y vuelve al valor que tenía al contar | Detectar cambio intermedio y bloquear aprobación del ajuste; no comparar solo saldo numérico |

## 3. Compras externas, recepciones y estados

| ID | Dado / Cuando | Resultado obligatorio |
|---|---|---|
| CA-COM-01 | COM registra orden de 500 kg externa | Stock **no** cambia; estado registrado/pendiente según flujo |
| CA-COM-02 | ALM recibe físicamente 200 de 500 | Stock +200, saldo pendiente 300, estado parcial |
| CA-COM-03 | ALM recibe 301 cuando solo quedan 300 | Rechazar, sin stock adicional |
| CA-COM-04 | COM reduce cantidad vigente de 500 a 350 tras recibir 200 | Nuevas pendientes 150; recepción 200 intacta; auditoría de enmienda |
| CA-COM-05 | COM cancela los 150 pendientes del caso anterior | No entradas futuras por 150; conserva 200 recibidos y cierre con saldo cancelado |
| CA-COM-06 | COM intenta reducir cantidad a 199 tras recibir 200 | Rechazar |
| CA-COM-07 | Almacén confirma dos veces recepción con misma clave | Solo una entrada física |
| CA-COM-08 | Pedido contiene dos materiales; uno recibido y otro pendiente | Estado por partida correcto; global derivado sin declarar todo recibido |
| CA-COM-09 | Fecha esperada ya venció y no fue actualizada | Condición atrasada; no inyectar recepción de fecha inventada |
| CA-COM-10 | ALM solicita corregir recepción de 300 a 280 | Sin aprobar stock y saldo no cambian |
| CA-COM-11 | ADM diferente aprueba corrección anterior; stock suficiente | Movimiento compensatorio −20, historial original inmutable, saldo corregido |
| CA-COM-12 | Corrección −20 produciría stock físico negativo | No aplicar ni reabrir silenciosamente; error de conciliación |
| CA-COM-13 | Corrección de pedido cerrado alteraría su situación final | Solicitar revisión/reapertura administrativa explícita y auditar decisión |
| CA-COM-14 | COM cambia fecha de entrega 10→15 | Recalcular proyección; no modificar stock real |
| CA-COM-15 | Intentar saltar de pedido Cancelado a Pendiente sin procedimiento | Rechazar transición ordinaria |
| CA-COM-16 | Entrega parcial con remanente cancelado | **No** contarla como entrega completa para P80 |
| CA-COM-17 | Una partida completada con dos entregas (días 8 y 12) | Historial de plazo usa el día 12 como fecha final de cumplimiento |

Casos añadidos por D18–D20: **CA-COM-18 a CA-COM-23 verificados en F2-04**.

| ID | Dado / Cuando | Resultado obligatorio |
|---|---|---|
| CA-COM-18 | Corrección de recepción en pedido cerrado | Reapertura previa explícita por ADM con motivo; después solicitud y aprobación por otro ADM, sin autoaprobación; reapertura sola no mueve stock |
| CA-COM-19 | ALM/ADM devuelve 10 de una recepción de 40, con stock suficiente | Stock −10, movimiento de devolución trazable; entrega original y estado del pedido conservados; sin segundo aprobador |
| CA-COM-20 | COM/PRO intenta registrar devolución física | 403, sin efectos |
| CA-COM-21 | Reintento o devoluciones concurrentes que agotarían stock | Una aplicación por clave; nunca stock negativo ni efectos parciales |
| CA-COM-22 | COM/ADM registra reposición acordada vinculada a devolución | Registro separado; no reabrir pedido original, no incrementar stock ni generar acuerdo externo automáticamente |
| CA-COM-23 | ALM/ADM recibe reposición; repite misma solicitud | Una sola entrada; COM/PRO no puede confirmar; entrega original permanece intacta |

## 4. Producción y BOM

| ID | Dado / Cuando | Resultado obligatorio |
|---|---|---|
| CA-PRO-01 | Plan 100 tableros con BOM 2 kg solera por unidad | Necesidad planificada 200 kg; **sin salida física automática** |
| CA-PRO-02 | ALM registra salida de 50 kg vinculada al plan | Stock −50; consumo histórico ligado al plan; pendiente correctamente recalculado |
| CA-PRO-03 | Activar BOM v2 que modifica tornillos 8→10 | Planes iniciados con v1 conservan v1 e historial inmutable |
| CA-PRO-04 | Planificado cambia de BOM v1 a v2 explícitamente | Cambio permitido y auditado; nuevos requerimientos correctos |
| CA-PRO-05 | PRO intenta cambiar plan en proceso directamente | Rechazar o crear solicitud sin aplicar |
| CA-PRO-06 | ADM diferente aprueba cambio 100→130 tras consumos válidos | Demanda pendiente se actualiza; consumos anteriores intactos y no duplicados |
| CA-PRO-07 | Cancelación de plan en proceso autorizada | No devolver material consumido automáticamente |
| CA-PRO-08 | Mismo producto y día: IA predice 150, planes confirmados 100 | Demanda total 150, adicional 50; **no 250** |
| CA-PRO-09 | Mismo producto y día: IA predice 150, planes confirmados 180 | Demanda total 180, adicional 0; conservar fecha del plan |
| CA-PRO-10 | Material con uso 100 en producción y 30 directo | Demanda reconciliada 130 (si no hay solapamiento), no duplicar salidas históricas |
| CA-PRO-11 | Finalizar plan de producto terminado | Sin stock ni movimientos físicos de producto terminado; V1 controla solo materiales |
| CA-PRO-12 | Pronóstico lunes 100/martes 0; plan martes 100 | Conciliar días por separado: lunes 100 estimadas, martes 100 confirmadas; no compensar entre días |
| CA-PRO-13 | Plan explícito de producción un sábado | Permitido; conserva fecha y necesidades, aunque calendario habitual sea lunes a viernes |

## 5. Plazos y stock de seguridad

| ID | Dado / Cuando | Resultado obligatorio |
|---|---|---|
| CA-LEAD-01 | 4 entregas completas válidas; plazo manual 9 días | Usar 9 días, no calcular P80 operativo |
| CA-LEAD-02 | Entregas completas: [8, 9, 10, 11, 12] días | P80 lineal = 11.2; plazo entero = **12 días**; marcar provisional |
| CA-LEAD-03 | Solo 4 entregas y falta plazo manual | `PLAZO_DESCONOCIDO`, no inventar fecha de compra |
| CA-LEAD-04 | Pedido ya emitido con fecha esperada registrada | Usar fecha de ese pedido en proyección, no sustituirla por 12 días |
| CA-LEAD-05 | Viernes con plazo de 3 días | Plazo termina lunes en días naturales; no saltar fin de semana |
| CA-SS-01 | 11 meses válidos, CV=10 % | **SS=0** |
| CA-SS-02 | 12 meses consecutivos válidos, CV=20 % | Elegible |
| CA-SS-03 | 12 meses válidos, CV=20.1 % | **SS=0** |
| CA-SS-04 | 12 meses pero falta un mes de datos (no cero real) | No elegible |
| CA-SS-05 | Elegible: mínimo 20, dinámico 35 | **SS=35**, no 55 |
| CA-SS-06 | Elegible: mínimo 100, dinámico 75 | **SS=100** |
| CA-SS-07 | Elegible sin sigma de errores, mínimo 20 | **SS=20** y advertencia |
| CA-SS-08 | No elegible y mínimo configurado 10 | **SS=0**, seguir recomendando por demanda |
| CA-SS-09 | Elegible sin mínimo ni dinámica | `CONFIGURACIÓN_INCOMPLETA`; no inventar reserva |
| CA-SS-10 | Material pieza; SS calculado 14.2 | Redondear recomendación de reserva hacia arriba a 15 piezas |
| CA-SS-11 | Elegible, dinámica 35 y mínimo no configurado | SS=35 con advertencia de configuración incompleta, sin mínimo inventado |

## 6. Proyección diaria, cantidades y fechas

| ID | Dado / Cuando | Resultado obligatorio |
|---|---|---|
| CA-ABS-01 | Inventario cubre demanda y SS de 90 días | No recomendar compra innecesaria |
| CA-ABS-02 | Recepción prevista día 5, con o sin hora; consumo del día 5 | Descontar consumo **antes** de sumar la recepción |
| CA-ABS-03 | Stock 25, demanda 10/día, recepción 30 fin día 3 | Día 1 saldo 15; día 2 saldo 5; día 3 demanda no cubierta 5; fin día 3 stock 30; alerta crítica |
| CA-ABS-04 | Una compra llegará después del agotamiento | Indicar que compra convencional no cubre déficit previo; no afirmar solución completa |
| CA-ABS-05 | Pedido 80 que llega a tiempo | Ajustar cantidad sugerida solo desde la fecha de recepción; no restar 80 del stock actual |
| CA-ABS-06 | Pedido 80 que llega tarde | Mostrar faltante anterior; no contabilizar disponibilidad anticipada |
| CA-ABS-07 | Plazo + cobertura 105 días con horizonte 90 | Recomendación **parcial**, 15 días sin cobertura y advertencia |
| CA-ABS-08 | Fecha límite de compra = hoy | Prioridad **Alta** |
| CA-ABS-09 | Fecha límite a 1 día o a 7 días | Prioridad **Media** |
| CA-ABS-10 | Fecha límite a 8 días | Prioridad **Preventiva** |
| CA-ABS-11 | Riesgo de romper solo SS, sin agotamiento | No enviar push extraordinaria |
| CA-ABS-12 | Demanda proyectada no atendible antes de recibir | Alerta crítica extraordinaria; prioridad calculada separadamente según fecha límite, no forzada a Alta |
| CA-ABS-13 | Compras registra parte de cantidad recomendada | Mantener historial, recalcular restante sin doble conteo |
| CA-ABS-14 | Recomendación «Gestionada» pero pedido aún pendiente | No sumar stock físico por el estado «Gestionada» |
| CA-ABS-15 | Datos de demanda desconocidos sin pronóstico ni plan | No asumir demanda cero verificada; marcar pronóstico no confiable |
| CA-ABS-16 | Dos productos terminados comparten material en sus BOM | Sumar las necesidades de ambos productos sin duplicar un mismo plan ni consumo |
| CA-ABS-17 | No existe plazo calculable | Informar fecha desconocida en vez de fecha límite inventada |
| CA-ABS-18 | Cantidad necesaria resulta negativa por exceso disponible | Cantidad recomendada = 0; no generar orden negativa |
| CA-ABS-19 | Recepción al final del lunes y cobertura de 3 días | Cubrir martes, miércoles y jueves completos; consumo del lunes anterior a recepción |
| CA-ABS-20 | Material sin cobertura configurada | Cantidad no calculable y explicación; mostrar riesgos conocidos, sin cobertura general implícita |
| CA-ABS-21 | Recepción física confirmada a media mañana | Stock real se actualiza en ese momento; pendiente baja y siguiente proyección no duplica esa entrada |

## 7. Alertas y agenda

| ID | Dado / Cuando | Resultado obligatorio |
|---|---|---|
| CA-NOT-01 | Martes/jueves 10:00 hora CDMX | Un reporte agrupado por usuario ADM/COM elegible, no una push por material |
| CA-NOT-02 | Evaluación diaria 07:00 | Nuevas proyecciones y recomendación actualizada |
| CA-NOT-03 | Primera detección de demanda que no podrá atenderse antes de recepción | Crear incidente activo único por material y emitir push extraordinaria a ADM/COM |
| CA-NOT-04 | Riesgo idéntico al último alertado | No repetir push extraordinaria |
| CA-NOT-05 | Día de agotamiento pasa de viernes a jueves | Volver a avisar (adelanto ≥1 día) |
| CA-NOT-06 | Faltante sube de 100 a 125 unidades (cambio material) | Volver a avisar (≥25 %) |
| CA-NOT-07 | Faltante sube de 100 a 110, día igual | No reenviar por regla de 25 % |
| CA-NOT-08 | Faltante previo 0, nuevo >0 y hay agotamiento | No dividir entre 0; tratar cambio material como nuevo agravamiento documentado |
| CA-NOT-09 | Llega material y desaparece riesgo | Cerrar incidente; nuevo episodio posterior puede alertar |
| CA-NOT-10 | Incidente crítico activo aparece en reporte ordinario | Incluir en reporte sin duplicar push extraordinaria |
| CA-NOT-11 | Dos procesos detectan el mismo riesgo simultáneamente | Solo un incidente y una entrega de notificación idempotente |
| CA-NOT-12 | Stock 10; demanda 10; ninguna otra demanda antes de recepción | Saldo cero sin faltante: no alerta crítica extraordinaria |
| CA-NOT-13 | Usuario ALM/PRO | Puede consultar recomendaciones en la aplicación; no recibe reportes ni alertas destinados a ADM/COM |

## 8. IA propia y datos simulados

| ID | Dado / Cuando | Resultado obligatorio |
|---|---|---|
| CA-IA-01 | Dos ejecuciones del generador con misma semilla/versión | Historias simuladas equivalentes |
| CA-IA-02 | Hay agotamiento, pero demanda real simulada positiva | Conservar demanda insatisfecha, no convertir consumo cero en demanda cero |
| CA-IA-03 | Regresión desde cero con relación lineal conocida | Pérdida cae y pesos se aproximan a valores esperados |
| CA-IA-04 | Prueba de gradientes por diferencias finitas | Concordancia con gradientes analíticos dentro de tolerancia |
| CA-IA-05 | Árbol propio con segmentos de salida conocidos | Genera divisiones y predice valores esperados |
| CA-IA-06 | Tendencias al alza, a la baja, estable | Detector propio produce etiquetas correctas en datos sintéticos controlados |
| CA-IA-07 | Patrones semanales y anomalía aislada | Detecta recurrencia y pico sin etiquetarlo como crecimiento permanente |
| CA-IA-08 | División cronológica 16/5/3 meses | No usa etiquetas futuras, normalizaciones ni features filtradas |
| CA-IA-09 | Predicciones diarias para días 7, 30, 60, 90 | Métricas MAE/WAPE/sesgo por horizonte y segmento |
| CA-IA-10 | Denominador de WAPE =0 | Resultado «no definido», sin dividir entre cero |
| CA-IA-11 | Nuevo entrenamiento falla | Mantiene último modelo validado compatible |
| CA-IA-12 | No existe modelo compatible, pero sí historial válido para promedio | Usa baseline propio con etiqueta visible |
| CA-IA-13 | No existe historial útil | Sin pronóstico confiable, mantiene demanda confirmada |
| CA-IA-14 | Inspección del núcleo de IA | Regresión, árbol y detector de patrones son algoritmos **propios**; no importan estimadores ya implementados ni llaman API externa |
| CA-IA-15 | Comparación operativa simulada | Reporta faltantes, exceso y desempeño sin suponer que ML siempre gana |
| CA-IA-16 | Reentrenar con mismos datos y semilla | Resultados estables dentro de tolerancia documentada |

## 9. RBAC, auditoría y aceptación final

| ID | Dado / Cuando | Resultado obligatorio |
|---|---|---|
| CA-SEC-01 | Compras intenta confirmar recepción | 403; no efecto |
| CA-SEC-02 | Almacén intenta cancelar pedido externo | 403; no efecto |
| CA-SEC-03 | Producción intenta aprobar cambio de plan | 403; no efecto |
| CA-SEC-04 | Administrador intenta aprobar solicitud propia | 403; no efecto |
| CA-SEC-05 | Usuario no autenticado intenta modificar stock | 401; no efecto |
| CA-SEC-06 | Token expirado o usuario deshabilitado | Rechazar acceso |
| CA-SEC-07 | Aprobación concurrente de la misma solicitud | Solo una transición y un movimiento |
| CA-SEC-08 | Se ejecuta cualquier operación crítica | Auditoría íntegra de quién/cuándo/qué/cambio/motivo |
| CA-SEC-09 | Fallo de BD a mitad de recepción/corrección | Transacción revierte todos los efectos |
| CA-SEC-10 | Contraseñas, tokens o secretos | Nunca aparecen en repositorio ni logs |
| CA-SEC-11 | COM/ALM/PRO intenta mantener catálogo de materiales/productos | 403 y sin cambios; solo ADM autorizado |
| CA-SEC-12 | Cambian condiciones y falla aprobación | Solicitud Pendiente con conflicto auditado y sin efectos parciales; no rechazo automático |
| CA-SEC-13 | Demo con dos ADM y una cuenta por cada otro rol | Cinco identidades; segundo ADM puede revisar solicitud del primero, sin autoaprobación ni contraseñas en Git |
| CA-SEC-14 (D17) | ADM/COM mantiene fichas de proveedores; ALM/PRO intenta hacerlo | ADM/COM permitido y auditado; ALM/PRO 403 sin cambios |

## 10. Evidencia de cierre requerida por Codex

1. Resultado de pruebas unitarias/integración, versión y comando usado.
2. Resumen por prueba: ID, archivo que la implementa, resultado real, evidencia si falla.
3. Demostración con datos simulados reproducibles de al menos un **crecimiento**, una **caída**, una **anomalía**, una **falta de stock**, una **recepción parcial** y una **alerta no duplicada**.
4. Tabla comparativa de dos modelos propios y baselines por horizonte, sin leakage ni triunfalismo.
5. Registro de migraciones, decisiones técnicas configurables y limitaciones que permanezcan.
6. Lista explícita de pruebas **no ejecutadas**, si las hubiera. Nunca afirmar cobertura total sin ejecutarlas.

### Escenarios reproducibles de la Fase 9

Usa el historial de simulación v1 con semilla `20261125`, del 1 de enero de 2024 al 31 de diciembre de 2025. El [generador y la validación del manifiesto](simulations/README.md#exportación-y-cierre-de-fase-4) preparan el mismo conjunto de datos para la demostración. Los casos de PostgreSQL automatizados usan esquemas temporales.

| Escenario | Qué mostrar | Resultado verificado | Evidencia |
|---|---|---|---|
| Crecimiento | P02, corte 1 de mayo de 2025 | Tendencia creciente, pendiente de +0.033203 piezas por día | [Detector propio](backend/app/ai/patterns.py) y [pruebas de patrones](backend/tests/ai/test_patterns.py) |
| Caída | P03, corte 1 de mayo de 2025 | Tendencia decreciente, pendiente de −0.025901 piezas por día | [Detector propio](backend/app/ai/patterns.py) y [pruebas de patrones](backend/tests/ai/test_patterns.py) |
| Anomalía | P05, observación del 1 de agosto de 2025, disponible al corte del día siguiente | 32 piezas frente a 8 típicas; el detector marca un pico alto | [Evidencia de patrones](backend/app/ai/README.md#detección-propia-de-patrones) |
| Falta de stock | P04, 1 de enero de 2024, limitado por M18 | 7 piezas solicitadas, 0 atendidas y 7 faltantes. La observación queda censurada. | [Prueba de exportación](simulations/test_export.py) y archivos `truth/product_service.csv` y `model_inputs/product_observations.csv` del historial |
| Recepción parcial | Pedido local `F8-PEDIDO-001` | 4 piezas recibidas, 6 pendientes y saldo físico de 198 a 202; una entrada vinculada | [Práctica local](apps/kotlin/README.md#recepción-física-de-pedidos) y [pruebas de compras](backend/tests/test_purchasing.py) |
| Alerta sin duplicados | Dos trabajadores intentan enviar el mismo aviso al destinatario registrado | Una sola entrega bajo concurrencia en el escenario de prueba | [Prueba de entregas Android](backend/tests/test_notification_android_delivery.py) |

Desde `backend`, se puede generar una nueva evaluación y repetir la comparación de inventario con un destino de salida libre.

```powershell
py -3.13 -B -m app.ai.evaluation ../simulations/generated/historial-v1-semilla-20261125 --output ../simulations/generated/evaluacion-fase9.json
py -3.13 -B -m app.ai.operational ../simulations/generated/historial-v1-semilla-20261125 ../simulations/generated/evaluacion-fase9.json --output ../simulations/generated/ensayo-fase9.json
```

El informe de las **36 series** coincidió con el de Fase 5 a una tolerancia de `1e-9`. Para P01, estos son los errores absolutos en piezas del corte de prueba del **1 de octubre de 2025**. Cada celda evalúa una fecha de ese horizonte. El informe completo conserva MAE, WAPE, sesgo y número de muestras. La selección usa cortes de validación anteriores al corte de prueba.

| Método | Día 7 | Día 30 | Día 60 | Día 90 |
|---|---:|---:|---:|---:|
| Último valor | 4.000 | 0.000 | 3.000 | 4.000 |
| Promedio móvil | 3.920 | 0.080 | 3.080 | 3.920 |
| Regresión propia recursiva | 2.321 | 0.592 | 0.739 | 2.247 |
| Regresión propia directa | 2.247 | 0.688 | 0.589 | 2.012 |
| Árbol propio recursivo | 1.887 | 0.772 | 1.750 | 2.375 |
| Árbol propio directo | 1.920 | 1.036 | 1.781 | 3.222 |

El último valor acertó exactamente el día 30 de P01. En el ensayo operativo de octubre, el método elegido por serie dejó 12 997 piezas de M27 al cierre, frente a 14 921 con último valor y 13 158 con promedio móvil. En las tres estrategias, M27 tuvo cero faltantes. El contraste corresponde al escenario simulado.

### Evidencia para la aceptación final

| Alcance | Resultado verificado |
|---|---|
| API, inventario, pedidos, producción y permisos | La suite completa de FastAPI reportó 419 pruebas y 32 subpruebas aprobadas. PostgreSQL quedó en la migración `0021_android_target` y la consulta confirmó las cinco cuentas activas. [Resultados del tablero](docs/TABLERO.md#hitos-de-fase-9--10-puntos-del-proyecto) |
| Pronósticos y abastecimiento | Se reprodujeron los seis escenarios, la comparación por horizonte y el ensayo de inventario. El ciclo programado generó y publicó dos series de 90 días en una base aislada. Pasaron 18 pruebas y 3 subpruebas dirigidas a agenda, publicación y prioridades. [Ensayo integrado de IA](backend/app/ai/README.md#ensayo-integrado-de-fase-9) |
| Android y Windows | Ambos clientes compilaron, pasaron 42 pruebas Kotlin y los recorridos mostraron el mismo saldo. Se comprobó el acceso de Producción en Android y el detalle de un pedido en Windows. [Resultados de la demostración](docs/GUIA_ENTREGA_FASE_9.md#resultados-de-la-demostración) |
| Avisos en Android | La ejecución general omitió el envío real que requiere Firebase y un emulador. El envío y la apertura autenticada en el cliente principal se comprobaron por separado en la Fase 8. [Evidencia de Firebase](apps/kotlin/README.md#avisos-push-en-la-app-principal-de-android) |

El ensayo de agenda usó las 02:00 para el entrenamiento dominical y las 06:00 para la publicación diaria en `America/Mexico_City`. Ambas horas son parámetros configurables. La demostración usa historial sintético. El uso con inventario real requiere un historial revisado y una cuenta administrativa responsable de las publicaciones.

El **3 de diciembre de 2026**, el usuario dio su aprobación explícita para cerrar la Fase 9 y aceptar la V1 del alcance acordado. La versión aceptada corresponde al commit `c024c70` de `deploy/backend`. La comprobación local del mismo día confirmó que `GET /health` respondió `{"status":"ok","database":"ok"}`.
