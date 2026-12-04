# Verificación de Fase 2 — proveedores, pedidos y recepciones

**Fecha:** 22 de noviembre de 2026. **Hito:** F2-03, autorizado después de la práctica de movimientos. D17 aprobada explícitamente durante el bloque: Administrador y Compras mantienen proveedores. Fase 2 continúa abierta.

## Fase y objetivo

Registrar manualmente proveedores y pedidos externos, separar cantidades solicitadas/recibidas/canceladas por partida, modificar pendientes y confirmar recepciones físicas parciales con un solo efecto. No ejecutar compras, pagos ni selección de proveedor.

**Resultado final: 175 pruebas aprobadas, 1 aviso, en 74.29 s.** Incluye 143 casos anteriores y 32 nuevos parametrizados. PostgreSQL real, esquemas temporales; no se borraron ni se usaron como fixtures los datos de la práctica personal.

## Reglas y pruebas involucradas

Los nombres de pruebas siguientes están en `backend/tests/test_purchasing.py`. Todos pasaron en la ejecución final.

| Criterio/regla | Prueba | Qué se verificó |
|---|---|---|
| RN-COM-01; CA-COM-01/02/03 | `test_order_does_not_increase_stock_and_partial_receipt_does` | Registrar/activar no cambia stock; recibir 200 de 500 suma 200 y deja 300; recibir 301 después se rechaza |
| RN-COM-02/04; CA-COM-04/05/06 | `test_amend_then_cancel_pending_without_double_subtraction`, `test_cancelled_quantity_not_erased_by_amendment` | Cambiar 500→350 después de recibir 200 deja 150; cancelar ese saldo conserva stock y cierra; no borrar cantidades recibidas/canceladas |
| CA-COM-07; RN-INV-06 | `test_receipt_retries_and_immutable_history`, `test_concurrent_receipts_cannot_duplicate_or_over_receive` | Misma clave secuencial/concurrente produce una recepción y un movimiento; datos incompatibles dan 409 |
| CA-COM-08 | `test_heterogeneous_lines_do_not_mix_units_or_finish_early`, `test_multiple_lines_and_unknown_or_overdue_date` | Estado agregado de partidas distintas sin sumar unidades incompatibles; mismo material puede ocupar varias partidas |
| CA-COM-09; parte de CA-COM-14 | `test_multiple_lines_and_unknown_or_overdue_date` | Atraso derivado por fecha local; fecha vencida/desconocida no fiable; cambio de fecha conserva stock. Proyección pendiente de Fase 6 |
| CA-COM-15 | `test_cancelled_order_cannot_reactivate`, `test_full_delivery_uses_last_receipt_and_closed_order_stays_closed` | Pedido/partida final no admite recepción extra ni reapertura ordinaria |
| Base de CA-COM-16/17 | `test_amend_then_cancel_pending_without_double_subtraction`, `test_full_delivery_uses_last_receipt_and_closed_order_stays_closed` | Fecha de entrega completa solo si todo se recibió sin cancelación; usa última recepción. P80 no calculado todavía |
| CA-SEC-01/02/14 y D17 | `test_roles_for_supplier_order_and_receipt` | Proveedores/pedidos ADM/COM; recepción ADM/ALM; COM no recibe, ALM no cancela; PRO no consulta compras |
| Sesión/contexto | `test_unauthenticated_and_cross_order_line_rejected` | 401 sin sesión, partida inexistente 404 sin stock |
| CA-SEC-08/09 | `test_order_does_not_increase_stock_and_partial_receipt_does`, `test_receipt_audit_failure_rolls_back_all_and_allows_retry` | Auditoría correlacionada; fallo después del trigger y auditoría de inventario revierte recepción, stock, partida y evento; reintento puede ejecutar |
| Concurrencia de recepción/cancelación | `test_receipt_races_cancellation_without_partial_effect` | Una sola operación consume el pendiente; la otra recibe conflicto, sin efectos parciales |
| Trazabilidad de proveedor | `test_supplier_history_and_inactivation` | Cambio de nombre conserva instantánea en pedido; inactivo bloquea pedidos nuevos, conserva recepciones previas; no DELETE por API |
| Integridad/captura | `test_invalid_order_has_no_effect`, `test_invalid_line_rolls_back_order_header`, `test_sql_cannot_receive_more_than_pending_or_wrong_role` | Fecha de pedido futura, cantidades/unidades/fecha prevista inválidas y sobre-recepción rechazadas; rollback de cabecera; validación SQL de recepción |
| Idempotencia de otras acciones | `test_order_unique_idempotent_and_patch_distinguishes_null`, `test_cancellation_retry_only_cancels_once`, `test_receipt_cannot_reuse_an_ordinary_movement_key` | Referencia única; claves ligadas a operación/actor/cuerpo; PATCH distingue omitir fecha de enviar null; cancelación no se duplica; clave de movimiento anterior no acredita otra entrada |
| Migración | `test_migration_preserves_existing_stock` y `test_foundation.py` | Upgrade/downgrade temporal preserva saldo 170 e historial anterior; metadatos/migraciones sin diferencias |

## Archivos creados/modificados

- `backend/app/purchasing/{__init__,models,schemas,service,routes}.py`: módulo nuevo, contratos HTTP explícitos, estados derivados, acciones transaccionales y consultas paginadas.
- `backend/migrations/versions/0005_purchasing.py`: cinco tablas nuevas (`suppliers`, `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `purchase_events`), restricciones, protección de historia y trigger de recepción.
- `backend/app/main.py`, `backend/migrations/env.py`: registro de rutas y entidades.
- `backend/tests/test_purchasing.py`: 32 casos nuevos; `test_foundation.py`: revisión/tablas esperadas; `test_inventory.py`: prueba de TRUNCATE adaptada al nuevo vínculo FK.
- `MATRIZ_PERMISOS.md`, `REGLAS_NEGOCIO.md`, `docs/DECISIONES.md`, `CRITERIOS_ACEPTACION.md`: D17 y trazabilidad de permisos.
- Guías, tablero, README raíz/backend, plan y AGENTS: estado, explicación, límites y continuación.

No se modificaron las migraciones 0001–0004 ya aplicadas ni las dependencias. No se añadieron IA, clientes, servicios externos, compra automática ni reapertura de pedidos.

## Explicación para estudiante

El pedido expresa una obligación pendiente. El inventario expresa material ya recibido. Por eso se guardan en tablas distintas: cambiar el pedido no crea una entrada física.

En cada partida se cumple `pendiente = solicitado_vigente − recibido − cancelado`. Las enmiendas, cancelaciones y recepciones tienen eventos separados, con antes/después y motivo. El estado del pedido se obtiene de sus partidas; no existe un campo libre que permita escribir «Recibido» sin recepciones.

Registrar deja el pedido en Registrado; confirmar seguimiento lo pasa a Pendiente. Esto no envía nada al proveedor. La recepción bloquea el pedido y la partida, valida lo que queda por recibir y crea una entrada ligada a esa recepción. PostgreSQL actualiza juntos movimiento, stock y cantidad recibida; la API añade auditoría y evento idempotente antes de confirmar. Si falla cualquier parte, no se conserva un resultado parcial.

La clave UUID y los datos de la acción permiten reconocer reintentos. Un reintento autorizado devuelve el resultado original y queda auditado sin repetir efectos. Para ver el estado actual después de otras acciones, se usa GET del pedido. La recepción y su movimiento son inmutables: corregirlos requerirá la autorización del próximo bloque.

## Comandos ejecutados y resultados locales

Equivalentes desde PowerShell en la raíz; el asistente usó el ejecutable completo de Docker Desktop y agregó su carpeta al PATH del proceso:

```powershell
docker compose --progress plain build api
docker compose run --rm --no-deps api pytest -q --tb=short
docker compose --progress plain up --build -d --wait
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/openapi.json
```

Se consultaron por `docker compose exec -T db psql` únicamente conteos, revisión y saldo del material de práctica:

| Dato | Antes | Después |
|---|---|---|
| Usuarios | 1 | 1 |
| Material `TORNILLO-M6` | 170 piezas, versión 3 | 170 piezas, versión 3 |
| Movimientos existentes | 3 | 3 |
| Migración | 0004_inventory | 0005_purchasing |
| Proveedores / pedidos / recepciones de compras | Tablas no existentes | 0 / 0 / 0 |

No se crearon registros comerciales en la base del usuario. Compose dejó **api y db healthy**; health devolvió `{"status":"ok","database":"ok"}`. OpenAPI publicó proveedores, pedidos, activación, partidas, cancelaciones y recepciones. GET `/purchase-orders` sin sesión respondió **401**. Los flujos autenticados fueron probados con cuentas temporales.

## Resultados reales de pruebas

Primera ejecución: **165 aprobadas, 1 fallida**. La prueba anterior de `TRUNCATE stock_movements` esperaba el rechazo del trigger de inmutabilidad; la FK nueva de recepciones lo rechazó antes, con otro tipo de excepción. Se cambió el intento de prueba a `TRUNCATE stock_movements CASCADE`, exclusivamente en un esquema temporal, para comprobar que aun incluyendo tablas dependientes el trigger impide borrar la historia. No se ejecutó TRUNCATE sobre datos personales.

Se añadieron pruebas de unidades heterogéneas, rollback de cabeceras, cancelaciones repetidas, colisión de claves y conservación de saldo previo. Se incorporaron contratos de respuesta explícitos. La suite completa final pasó: **175 passed, 1 warning in 74.29s**.

El único aviso sigue siendo la deprecación de `httpx` en Starlette TestClient a favor de `httpx2`. No falló ninguna prueba funcional. La práctica personal de compras todavía no se declara realizada.

## Parámetros técnicos y límites

- Proveedor: código único de 1–40 caracteres y nombre de 1–120; no se capturan credenciales, pagos ni recomendaciones. Código inmutable por API; nombre histórico conservado en cada pedido.
- Referencia externa única, sensible a mayúsculas, 1–100 caracteres; pedido con 1–100 partidas, permitiendo repetir material con distintas fechas. No se editan proveedor, referencia ni fecha original de un pedido registrado en este incremento.
- Cantidades positivas y exactas con el mismo límite técnico de inventario; piezas enteras y escala máxima 3 para kg/m. No se reduce la cantidad vigente por debajo de recibido + cancelado.
- Pedido no futuro, fecha prevista no anterior al pedido; `null` representa fecha desconocida. Fecha real de recepción: instante del servidor, con zona horaria; no hay captura retroactiva de recepción en esta ruta.
- `is_overdue` se deriva con fecha de `America/Mexico_City`; fecha vencida/desconocida produce `reliable_expected_on: null`. No se calcula aún proyección ni se acredita material previsto.
- `completed_delivery_at` es evidencia de entrega completa, no cálculo de P80. Una partida con remanente cancelado no lo produce.
- Recepción por partida y petición. No se implementa una captura masiva de varias partidas en una misma recepción.
- Claves UUID únicas dentro de acciones de compras, ligadas a actor/operación/datos y sin caducidad en este incremento. Las recepciones también comparten su clave con el libro de movimientos, cuya unicidad impide reutilizar la de una entrada ordinaria. Claves fallidas no quedan reservadas.
- Orden de bloqueos de recepción: usuario, clave, pedido, partida, material y saldo. Las validaciones de SQL son adicionales a permisos y comprobaciones de API.
- La auditoría integral y eventos están persistidos; no hay aún una pantalla ni un endpoint general de auditoría. Proveedores/pedidos/recepciones sí tienen consultas paginadas (50 por defecto, máximo 100).

## Casos pendientes / riesgos

F2-04 debe implementar solicitudes de ajuste/corrección, aprobación por persona distinta, compensaciones, conteo vigente, devoluciones y reapertura explícita. P03 requiere definir el procedimiento antes de ese código. No están superados CA-COM-10 a CA-COM-13. CA-COM-14 queda parcial porque la proyección se implementará en Fase 6; CA-COM-16/17 preparan los datos, pero el P80 todavía no existe. P04 sigue pendiente para configuración de abastecimiento.

El simulador, IA propia, motor de abastecimiento, notificaciones e interfaz conservan sus fases. No se hicieron commits, pushes, eliminación de volumen ni despliegue remoto. El entorno actualizado es local.

## Próximo incremento sugerido y avance

Primera práctica: registrar proveedor y consultar su ficha. Luego pedido ficticio sin variar stock, activación y recepción parcial. [Guía](GUIA_FASE_2_COMPRAS.md).

F2-03 aporta **4 puntos**; Fase 2 acumula **11/15 = 73.3 %**. **Avance total: 26 %**. Siguiente bloque: F2-04, previa resolución de P03. Fase 3 sigue pendiente de aprobación posterior.
