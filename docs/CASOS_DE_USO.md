# Casos de uso prioritarios

CU01 ya tiene base implementada en Fase 1; los recorridos empresariales restantes son futuros. Las reglas completas están en [REGLAS_NEGOCIO.md](../REGLAS_NEGOCIO.md) y la batería en [CRITERIOS_ACEPTACION.md](../CRITERIOS_ACEPTACION.md).

| Caso | Actor y recorrido | Fase / aceptación |
|---|---|---|
| CU01 — Identificarse | Usuario inicia sesión; el servidor comprueba cuenta y rol en cada operación | 1; CA-SEC-05/06 |
| CU02 — Mantener catálogo | ADM registra material y unidad base; define productos sin stock físico propio | 2–3; CA-SEC-11, CA-PRO-11 |
| CU03 — Registrar movimiento | ALM/ADM registra entrada o salida con referencia; rechazo si falta stock o cantidad inválida | 2; CA-INV-01/02/03/04 |
| CU04 — Gestionar pedido externo | COM/ADM registra referencia y partidas; ALM/ADM confirma recepciones parciales; COM cancela saldo cuando procede | 2; CA-COM-01/02/05/07 |
| CU05 — Corregir con aprobación | ALM/ADM solicita ajuste o corrección; otro ADM revisa; original se conserva y solo se aplica una vez | 2; CA-INV-06/07/12/13, CA-COM-10/11/13 |
| CU06 — Planificar producción | PRO/ADM crea BOM y plan; ALM consume materiales vinculados; modificar plan en proceso requiere aprobación | 3; CA-PRO-01/02/03/05/06 |
| CU07 — Evaluar IA propia | Entrenamiento con datos simulados, comparación de ambos modelos y baselines, activación solo tras validar | 4–5; CA-IA-01/03/04/05/08/14/15 |
| CU08 — Revisar abastecimiento | Usuario consulta cantidad, fecha, prioridad, fuentes, supuestos y límites; COM/ADM vincula pedido registrado | 6; CA-ABS-07/12/13/14/19/20 |
| CU09 — Atender aviso | ADM/COM recibe reporte agrupado o alerta por faltante; reintentos no duplican entregas | 7; CA-NOT-01/03/04/11/12/13 |
| CU10 — Operar desde ambos clientes | Usuario autorizado opera en Android/escritorio y observa el mismo estado persistido por API | 8–9; integración y permisos por rol |

## Recorrido didáctico de un pedido

1. Stock inicial ficticio de 20 piezas, respaldado por movimiento de apertura cuando se implemente el inventario.
2. COM registra pedido externo de 100: stock sigue en 20; pedido no es recepción.
3. ALM confirma 40: stock 60, pendiente 60. Reintento con misma clave: permanece 60.
4. COM cancela las 60 pendientes: stock sigue en 60, saldo pendiente cero, cierre con saldo cancelado.
5. Una entrega parcial con remanente cancelado no se toma como entrega completa para P80.

## Ejemplo de alerta independiente de saldo cero

Con 10 piezas y demanda 10, toda la demanda se atiende y el saldo queda cero. Si no hay más demanda antes de recepción, no hay alerta crítica. Con demanda 11 aparece faltante de una pieza y se evalúa el incidente. La prioridad de compra conserva su cálculo por fecha límite.

## Qué se comprobará por entrega

Casos normales, límites, permisos, idempotencia, auditoría y concurrencia donde correspondan. Primero pruebas del bloque implementado; en Fase 9 el recorrido completo. No es obligatorio escribir todos los tests ahora ni generar código que copie estas tablas.
