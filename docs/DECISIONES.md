# Decisiones ratificadas por el usuario

Fecha de consolidación: **22 de noviembre de 2026**. Fuente: respuestas explícitas 1A–16A en la conversación del proyecto. No son valores inferidos de una plantilla del ZIP. Las decisiones están incorporadas en los documentos normativos; esta tabla conserva su trazabilidad.

## Origen y versiones

Paquete de origen: `Inventario_Inteligente_Codex_Especificacion_Final.zip`, especificación del 19 de noviembre de 2026. SHA-256 observado:

```text
2C9CF58F5EF46822AF9C11D61D786500ABC6C1E8BD016749FB713BFE2CE84249
```

El ZIP en Descargas no fue modificado. Sus seis documentos se incorporaron y revisaron localmente; por eso las copias del repositorio ya no son idénticas al original. El plan del 5 de noviembre queda sustituido como referencia del proyecto: scikit-learn como núcleo predictivo y emisión de pedidos dentro de la app ya no forman parte del alcance. No se copiaron versiones antiguas contradictorias al repositorio.

## Acuerdos y efectos verificables

| ID | Decisión aprobada | Documentación afectada / prueba futura |
|---|---|---|
| D01 | Fase 0: documentación, decisiones, comprobación e instalación guiada de herramientas; API/BD desde Fase 1 | Plan §5, AGENTS, tablero; verificaciones documentales/de entorno |
| D02 | Prioridad por fecha y alerta crítica independientes | RN-ABS-05, RN-NOT-03; CA-ABS-12 |
| D03 | Conciliación de pronóstico y planes por producto y día local | RN-DEM-02; CA-PRO-08/09/12; arquitectura IA |
| D04 | Plazos y cobertura en días naturales | Reglas §1; CA-LEAD-05 |
| D05 | Stock físico solo de materiales; terminados con catálogo, demanda, planes y BOM | RN-PRO-03; CA-PRO-11; plan |
| D06 | Un cambio de stock desde el conteo bloquea aprobación del ajuste y exige revisión | RN-INV-07; CA-INV-12/13; matriz |
| D07 | Toda recepción prevista al final del día, incluso con hora; recepción física confirmada actualiza de inmediato | RN-ABS-02; CA-ABS-02/21 |
| D08 | Solo Administrador mantiene catálogos de materiales y productos | Matriz; CA-SEC-11 |
| D09 | Reportes y alertas para Administrador/Compras; demás roles consultan en app | RN-NOT-02; CA-NOT-01/03/13 |
| D10 | Alerta crítica por demanda no atendible antes de recepción; saldo cero aislado no basta | RN-NOT-03; CA-NOT-12 |
| D11 | Elegible con dinámica calculable y sin mínimo: usar dinámica con advertencia | RN-SS-04; CA-SS-11; arquitectura IA |
| D12 | Cobertura empieza el día siguiente a la recepción y abarca días naturales completos | RN-SS-05, RN-ABS-04; CA-ABS-19 |
| D13 | Sin cobertura configurada: cantidad no calculable, riesgos visibles, sin valor universal de respaldo | RN-SS-05, RN-ABS-04; CA-ABS-20 |
| D14 | Producción habitual lunes a viernes; se permiten planes explícitos en fin de semana | Reglas §1; CA-PRO-13; simulación |
| D15 | Aprobación que falla por condiciones cambiantes: Pendiente con conflicto auditado, sin efectos; puede rechazarse y crearse otra | Reglas §10, matriz; CA-SEC-12 |
| D16 | Demo: dos administradores y una cuenta por cada otro rol | Matriz; CA-SEC-13 |

No se altera la prohibición de stock negativo, doble contabilización, autoaprobación ni compra automática. No se asume demanda comercial cero los fines de semana por el calendario de producción.

## Decisión adicional al iniciar compras externas

**D17 — 22 de noviembre de 2026:** el usuario eligió explícitamente la opción A: Administrador y Compras pueden crear, renombrar, desactivar y reactivar proveedores. Se incorpora a la matriz de permisos y pruebas de F2-03. El proveedor sigue siendo elegido fuera de la aplicación; esta decisión no habilita selección automática, compras ni pagos. La consulta acompaña al acceso de pedidos (ADM/COM/ALM). Materiales y productos continúan bajo mantenimiento exclusivo de ADM.

## Decisión de reapertura previa a una corrección

**D18 — 22 de noviembre de 2026:** el usuario eligió explícitamente la opción A: un administrador realiza la reapertura explícita del pedido cerrado y registra el motivo; después se solicita la corrección y otro administrador la aprueba. Se mantienen separadas la reapertura y la autorización de la corrección, sin autoaprobación. El registro original permanece inmutable y la corrección se aplica mediante compensación, sin stock negativo. Esta decisión define el procedimiento; todavía no está implementado. No define cómo gestionar una devolución física posterior ni una eventual reposición del proveedor: esa parte de P03 sigue pendiente.

## Devoluciones físicas y reposiciones

**D19 — 22 de noviembre de 2026 (respuesta 1A):** Almacén o Administrador registra directamente la devolución física al proveedor, con motivo y referencia a la recepción. Descuenta existencias como movimiento distinto, con auditoría, idempotencia y validación de stock no negativo; no requiere aprobación previa de otro administrador. No modifica la política de doble intervención para ajustes y correcciones.

**D20 — 22 de noviembre de 2026 (respuesta 2A):** la devolución no reabre automáticamente el pedido ni altera la entrega original. Si se acuerda externamente una reposición, Compras o Administrador la registra por separado y vinculada a la devolución. Registrar ese compromiso no aumenta el stock: la entrada ocurre cuando Almacén o Administrador confirma su recepción física. No se genera reposición automática.

Con D18–D20 queda resuelto P03 a nivel de decisiones de negocio. Su implementación y pruebas siguen pendientes en F2-04; la mención anterior de pendientes en D18 describe el momento de aquella decisión.

**D21 — Permisos sobre planes de producción.** Administración y Producción pueden crear y editar planes Planificados, iniciar y completar planes y cancelar directamente un plan Planificado. Cambiar o cancelar un plan En proceso requiere solicitud y aprobación de un administrador distinto del solicitante. Compras y Almacén pueden consultar los planes. Ver RN-PRO-01, RN-PRO-02 y la matriz de permisos.

**D22 — Salidas vinculadas de materiales (respuestas 1 B y 2 A).** Administración y Almacén pueden registrar salidas físicas para planes Planificados o En proceso. Si la cantidad entregada supera lo pendiente, se registra completa con motivo y existencias suficientes. El exceso se muestra por separado y el pendiente se queda en cero. Si cambia la BOM, el consumo histórico se conserva. Ver RN-PRO-07.

**D23 — BOM de la demanda adicional sin plan (respuesta A).** Usar la BOM vigente al generar la proyección, guardar el identificador de esa versión y avisar que los materiales no son calculables si falta una BOM vigente. Aplicar esta regla solo a la porción adicional del pronóstico y conservar la BOM propia de cada plan. Ver RN-DEM-05. Su implementación corresponde a la Fase 6.

**D24 — Catálogo y período de simulación (respuestas 1 A y 2 A).** Usar los seis productos eléctricos, treinta materiales y recetas de la [propuesta de simulación](../simulations/README.md). El historial diario completo abarca del 1 de enero de 2024 al 31 de diciembre de 2025. La semilla `20261125` es un parámetro técnico inicial registrado en el catálogo.

**D25 — Reproyección intradiaria (respuesta A).** Partir del saldo físico al corte. Mantener el pronóstico de hoy y descontar de cada origen solo lo ya atendido que pueda vincularse con ese origen. Los consumos de un plan reducen su pendiente y no se vuelven a descontar de otros orígenes. Si la atribución es incompleta, conservar la advertencia y las necesidades confirmadas.

**D26 — Configuración de demostración (respuesta A).** Configurar únicamente `TORNILLO-M6` con 7 días de cobertura, 3 días de plazo manual y 20 piezas de stock mínimo. La reserva mínima aplica solo al cumplir la elegibilidad de stock de seguridad. Los demás materiales conservan su configuración individual. La práctica aplicará estos valores mediante la API con una cuenta de Administración.

**D27 — Proveedor push para Android (respuesta A).** Usar Firebase Cloud Messaging directamente. El backend conserva las reglas de incidentes, reportes y destinatarios. Firebase actúa como transporte de las notificaciones del teléfono.

## Aclaraciones editoriales

- CA-ABS-16 se refiere a **dos productos terminados** que comparten un material; no a una BOM multinivel entre materiales.
- El árbol de carpetas detallado del plan es futuro, no software existente.
- La `.env.example` se prepara en Fase 1, al definir variables reales del entorno. La Fase 0 no contiene credenciales ni configuración ejecutable de API/BD.
- El inventario recibido físicamente no vuelve a sumarse como recepción futura: el pendiente debe disminuir en la misma operación.

## Compromiso académico y avance

El usuario reiteró que se deben identificar algoritmos candidatos y programarlos directamente. Los dos modelos propios exigidos, detector y baselines deben documentarse, probarse y compararse; no bastan llamadas a bibliotecas ni APIs.

El usuario solicitó porcentaje de avance por fases. La distribución y método propuestos en conversación se aceptaron al indicar «continuemos» y están en [TABLERO.md](TABLERO.md). El 100 % requiere la aplicación funcionando dentro del alcance acordado, aceptación aprobada y ninguna corrección conocida pendiente. Nuevas funcionalidades posteriores son cambios de alcance.
