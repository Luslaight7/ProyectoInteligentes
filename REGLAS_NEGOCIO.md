# Reglas de negocio — Sistema Inteligente de Predicción y Abastecimiento de Inventario

**Versión:** 1.0 de especificación funcional · **Fecha:** 19 de noviembre de 2026  
**Estado:** consolidado a partir de las decisiones aprobadas.  
**Audiencia:** Codex, desarrolladores, QA, responsables de Compras, Almacén, Producción y Administración.

**Revisión local:** 22 de noviembre de 2026; incorpora [las 16 decisiones del usuario](docs/DECISIONES.md). Mantener estables los IDs RN para vincular pruebas.

> **Jerarquía:** ante conflictos entre código y estas reglas aprobadas, detener el cambio, registrar la discrepancia y solicitar decisión. No convertir una suposición técnica en regla de negocio. Los detalles identificados como *parámetro técnico configurable* pueden elegirse inicialmente y ajustarse con pruebas sin cambiar la política aprobada.

## 1. Propósito y límites

La empresa **ficticia** fabrica componentes y tableros eléctricos. El sistema apoya las compras mediante pronósticos de IA propia, proyección de inventario y recomendaciones explicables; **no emite compras, no integra todavía un ERP y no elige ni recomienda proveedores**. La compra se hace fuera de la aplicación y Compras la registra manualmente. La V1 usa datos simulados reproducibles: 24 meses de historial diario, seis productos terminados y 30 materiales.

Inventario físico V1 **solo de materiales**. Los productos terminados tienen catálogo, demanda, planes y BOM, sin saldo físico ni movimientos de entrada/salida propios. Una empresa y un almacén. Plazos y cobertura en días naturales. La producción habitual es lunes a viernes; se admiten planes explícitos en fin de semana. Administrador mantiene ambos catálogos. La demo tendrá dos administradores y una cuenta por cada otro rol.

## 2. Inventario y movimientos

- **RN-INV-01.** Nunca se permite stock físico negativo. Validar en una transacción de base de datos, no solo en la UI. Dos movimientos simultáneos no pueden consumir más de lo existente.
- **RN-INV-02.** Entradas, salidas, devoluciones y ajustes son tipos distintos de movimiento, con usuario, fecha, material, cantidad, unidad, referencia y motivo cuando corresponda. Los movimientos históricos no se borran ni sobrescriben.
- **RN-INV-03.** Cantidades mayores que cero en operaciones ordinarias; piezas enteras, metros y kilogramos con hasta tres decimales. Para ajustes se registra dirección y magnitud positiva. Usar tipos decimales exactos, nunca `float` binario para existencias o saldos contables.
- **RN-INV-04.** Cada material tiene una unidad base; V1 no requiere conversiones complejas de cajas/rollos. Los insumos inactivos no se eliminan si tienen historial.
- **RN-INV-05.** Almacén solicita ajustes de inventario con motivo; un **administrador distinto del solicitante** los aprueba o rechaza. El stock cambia únicamente al aprobar; el sistema revalida el stock y ejecuta una vez, atómicamente. Ajustes administrativos **no se computan como consumo real** para entrenar IA.
- **RN-INV-06.** Un registro de movimiento repetido accidentalmente (misma clave de idempotencia) no duplica sus efectos. Se auditan reversiones/correcciones y la entidad de origen.
- **RN-INV-07.** Si el stock del material cambió desde el conteo asociado a un ajuste, bloquear aprobación y solicitar revisión del conteo. Detectar movimientos intermedios aunque el saldo vuelva a coincidir. Conservar solicitud Pendiente y motivo auditado, sin aplicar diferencia automáticamente; puede rechazarse y sustituirse por una nueva solicitud.

## 3. Producción y BOM

- **RN-PRO-01.** V1 registra planes básicos con producto, cantidad, fecha y estado: **Planificado → En proceso → Completado**. Administración y Producción pueden iniciar y completar planes, y cancelar directamente un plan **Planificado**. Para cancelar un plan **En proceso** se aplica RN-PRO-02.
- **RN-PRO-02.** Producción y Administración pueden editar un plan **Planificado**. Cambiar cantidad, fecha o composición de un plan **En proceso**, o cancelarlo, requiere una solicitud de Producción o Administración y aprobación de un administrador distinto del solicitante. No editar directamente planes completados o cancelados; cualquier regularización sigue una ruta auditada.
- **RN-PRO-03.** Crear un plan **no mueve stock**. Las salidas físicas de materiales se registran por Almacén, vinculadas al plan, y entonces sí reducen existencias. Terminar un plan no crea stock ni movimientos de producto terminado: su inventario físico está fuera de V1.
- **RN-PRO-04.** Cada producto dispone de **BOM de un nivel**, con materiales, cantidades positivas y unidades compatibles. Una única versión puede estar vigente por producto. Las versiones históricas son **inmutables**.
- **RN-PRO-05.** Cada plan referencia una versión específica de BOM. Los planes **no iniciados** pueden adoptar otra versión mediante modificación explícita y auditada; los planes en proceso requieren autorización. Cambiar la versión vigente no modifica planes ni salidas históricas.
- **RN-PRO-06.** Ante cambio aprobado de cantidad/fecha/composición, recalcular la **necesidad pendiente** con base en la BOM del plan y descontar material ya consumido, sin devolverlo o consumirlo dos veces. Cancelar un plan no repone automáticamente material físico; la devolución es un movimiento de Almacén.
- **RN-PRO-07 (D22).** Almacén o Administración registra salidas de materiales de la BOM asociada al plan mientras esté **Planificado** o **En proceso**. Con existencias suficientes se registra la cantidad física completa y su motivo, incluso si supera lo requerido. El pendiente mínimo es cero y la diferencia se muestra como exceso. Los consumos históricos se conservan al cambiar la BOM del plan.

### Conciliación de demanda sin duplicados

- **RN-DEM-01.** La IA propia estima (a) demanda **total** de productos terminados y (b) consumo **directo** de materiales fuera de producción. Los planes confirmados y sus BOM son demanda conocida; las salidas reales vinculadas a planes son hechos históricos, no otra demanda adicional futura.
- **RN-DEM-02.** Conciliar **por producto y día local**: `demanda_total_producto_dia = max(pronostico_producto_dia, unidades_confirmadas_dia)`; `demanda_adicional_estimada_dia = max(0, pronostico_producto_dia - unidades_confirmadas_dia)`. La demanda confirmada conserva sus fechas; la parte adicional permanece en ese mismo día, sin volver a sumarla a los planes. Si falta pronóstico confiable, mantener íntegra la demanda planificada y marcar la parte desconocida, **no tratarla como cero demostrado**.
- **RN-DEM-03.** Expandir la demanda de productos a insumos mediante la versión de BOM correcta para cada plan, y agregar por material; sumar por separado el consumo directo previsto, evitando solapamientos de orígenes. Registrar fuentes/correlaciones para explicar cada cantidad.
- **RN-DEM-04.** Diferenciar en datos históricos demanda solicitada de consumo atendido. Un día sin salidas por agotamiento puede haber tenido demanda **insatisfecha**; nunca inferir demanda nula automáticamente. Faltantes proyectados tampoco pueden convertirse en stock físico negativo.
- **RN-DEM-05 (D23).** Para estimar materiales de la demanda adicional de producto sin plan, usar la BOM vigente al generar la proyección y conservar el identificador de esa versión. Si falta una BOM vigente, conservar la demanda adicional en unidades de producto y avisar que sus materiales no son calculables. Los planes confirmados conservan su propia BOM.

## 4. Pedidos externos y recepciones

- **RN-COM-01.** Las compras se hacen en **sistemas externos**. Compras registra manualmente referencia única, proveedor elegido externamente (solo trazabilidad), fechas y una o más partidas con materiales/cantidades. La aplicación **no decide proveedor** ni emite órdenes.
- **RN-COM-08 (D17, 22 de noviembre de 2026).** Administrador y Compras mantienen las fichas de proveedores: alta, cambio de nombre y activación/desactivación. Conservar la trazabilidad histórica; no elegir ni recomendar automáticamente proveedores. Esta autorización no cambia la exclusividad de Administración para materiales/productos.
- **RN-COM-02.** Compras, sin autorización adicional, puede cambiar **fechas** y **cantidades aún no recibidas**, o **cancelar saldos pendientes**, siempre con historial de quién, cuándo, valores y motivo. Nunca reducir una cantidad por debajo de lo ya recibido; no editar recepciones confirmadas.
- **RN-COM-03.** Una orden registrada no aumenta stock. Almacén o Administrador confirma recepción real, completa o parcial; cada recepción crea entrada atómica por cantidad efectivamente recibida. Rechazar cantidades mayores al saldo pendiente y duplicados de recepción.
- **RN-COM-04.** Gestionar **partidas** individualmente. Saldo de cada partida = cantidad vigente solicitada − cantidad neta recibida − saldo explícitamente cancelado; registrar en eventos separados enmiendas, recepciones y cancelaciones para no descontar dos veces. Nunca dejar saldo negativo. El estado global deriva de las partidas.
- **RN-COM-05.** Estados aprobados: **Registrado, Pendiente, Parcialmente recibido, Recibido, Cancelado, Cerrado con saldo cancelado**. Transiciones ordinarias: Registrado→Pendiente/Cancelado; Pendiente→Parcialmente recibido/Recibido/Cancelado; Parcialmente recibido→Recibido/Cerrado con saldo cancelado. Estados finales no se editan libremente. Pedido con materiales heterogéneos se consolida a partir de las partidas. **Atrasado es condición derivada**, no estado independiente.
- **RN-COM-06.** Una recepción equivocada conserva su registro original. **Almacén solicita corrección; Administrador diferente del solicitante aprueba o rechaza**. Aplicar movimiento compensatorio trazable y, en la misma transacción, corregir saldo derivado y proyecciones. Nunca stock negativo ni doble aplicación. Si ello implicara reabrir una orden cerrada, someter la reapertura a revisión administrativa explícita; no hacerlo silenciosamente.
- **RN-COM-07.** Diferenciar corrección de recepción (dato equivocado) de devolución física posterior al proveedor (movimiento real). La corrección puede cambiar qué entregas se consideran completas para el P80. El pedido atrasado sin fecha confiable **no se presume disponible mañana**: Compras debe actualizar fecha y se recalcula riesgo.

- **RN-COM-09 (D18).** Para corregir una recepción de un pedido cerrado, un administrador realiza primero la reapertura explícita con motivo; después se solicita la corrección y otro administrador la aprueba. Mantener separadas ambas operaciones y prohibir autoaprobación; reapertura por sí sola no modifica stock ni sobrescribe recepciones.
- **RN-COM-10 (D19).** Almacén o Administrador registra directamente una devolución física al proveedor, vinculada a la recepción y con motivo. Crear movimiento distinto que descuente stock inmediatamente, con auditoría, idempotencia y validación de existencias. No requiere segundo aprobador y no sustituye el procedimiento de corrección de datos.
- **RN-COM-11 (D20).** La devolución no reabre el pedido original ni convierte automáticamente las piezas devueltas en saldo pendiente de aquel pedido. La cantidad recibida para RN-COM-04 conserva la entrega original y sus correcciones aprobadas; las devoluciones físicas se contabilizan aparte. Compras o Administrador puede registrar por separado una reposición acordada externamente, vinculada a la devolución. El registro no mueve stock; su recepción física por ALM/ADM sí, una sola vez. No inventar compromiso ni fecha de reposición.

## 5. Tiempo de entrega

- **RN-LEAD-01.** Planificación mixta **por material**, sin recomendar proveedores: con **menos de cinco entregas completas válidas**, usar plazo manual configurable. Desde **cinco**, usar **percentil 80 lineal (P80)** de los días históricos y `ceil` al siguiente número entero de días; identificar la estimación como **provisional** con muestra pequeña.
- **RN-LEAD-02.** El dato histórico corresponde al período desde la fecha de pedido externo hasta la fecha de la **última recepción que completó la partida**; no contar como entrega completa las órdenes todavía parciales o cerradas con saldo cancelado. Validar fechas y corregir el historial derivado si se aprueba una corrección de recepción.
- **RN-LEAD-03.** Si faltan cinco entregas y **también falta plazo manual**, marcar `PLAZO_DESCONOCIDO`: no inventar fecha límite ni presentar una compra como llegada segura. Mostrar déficits proyectados conocidos e indicar la configuración pendiente.
- **RN-LEAD-04.** Para una compra **ya registrada** usar su propia fecha esperada confiable, no sustituirla por P80. Si está vencida sin actualización, no darla por recibida ni contarla como suministro de fecha cierta.

## 6. Stock de seguridad

- **RN-SS-01.** Elegibilidad **solo** si el material tiene **al menos 12 meses consecutivos válidos** de historial y el **coeficiente de variación mensual ≤ 20 %**. Historial faltante ≠ consumo real cero; el promedio mensual cero no da un CV válido. Recalcular elegibilidad con nueva información.
- **RN-SS-02.** Para material **no elegible**: `SS=0`, aunque continúa pronóstico y alerta crítica por agotamiento.
- **RN-SS-03.** Para elegible: `SS = max(SS_min_configurado, SS_dinamico)`; **nunca sumar** ambos componentes. Factor inicial configurable `z=1.28` y cálculo inicial `SS_dinamico = z * sigma_error_diario * sqrt(L_dias)`. Estimar `sigma_error_diario` con **errores fuera de muestra** de pronósticos temporales; documentar supuestos de independencia/autocorrelación y contrastar en simulaciones. Esta aproximación estadística no garantiza un nivel real de servicio.
- **RN-SS-04.** Si elegible pero faltan errores válidos para dinámica: usar únicamente `SS_min` **con advertencia**. Si falta además `SS_min`, declarar configuración incompleta y no inventar reserva. Redondear hacia arriba a la precisión de la unidad correspondiente.
- Si elegible con dinámica calculable pero sin mínimo configurado, usar `SS_dinamico` con advertencia de configuración incompleta; no inventar mínimo. Con ambas fuentes calculables, aplicar el máximo, no la suma. Sin plazo calculable tampoco es calculable la dinámica dependiente de ese plazo: aplicar las mismas reglas de disponibilidad de fuentes, sin inventar días.
- **RN-SS-05.** La **cobertura adicional después de entrega** es **configurable por material**, distinta de SS; no fijar una cobertura universal. Cuenta días naturales completos a partir del día siguiente a la recepción prevista. Si falta configurar cobertura, mostrar riesgos observables y declarar cantidad de compra no calculable; no usar cobertura general implícita.

## 7. Motor de abastecimiento y prioridades

- **RN-ABS-01.** Proyectar **cada día hasta 90 días** usando inventario físico actual, demanda conciliada, recepciones fiables por fecha, tiempo de entrega P80/manual, cobertura individual y SS elegible.
- **RN-ABS-02.** Dentro de cada día proyectado: partir del stock inicial; **atender/descontar demanda**; medir faltante; **al final del día** añadir todas las recepciones esperadas, incluso si tienen hora registrada. Una hora prevista no adelanta disponibilidad en este modelo diario. En cambio, una recepción física confirmada actualiza stock en ese momento y se retira del saldo pendiente proyectado. Stock proyectado disponible se limita a cero y la parte no cubierta se guarda por separado, sin deuda retrospectiva implícita. Saldo cero y demanda no atendida son indicadores distintos.
- **RN-ABS-09 (D25).** Al recalcular durante el día, usar el saldo físico al corte. Del pronóstico pendiente de hoy se descuenta solo lo atendido que haya quedado vinculado a su origen. Conservar el pendiente confirmado de planes, evitando restar sus consumos también del pronóstico directo o del adicional. Marcar la atribución incompleta y mantener los efectos físicos ya contabilizados en el saldo.
- **RN-ABS-03.** Identificar primer día en que se amenaza la reserva (si aplica) y primer día con **demanda no atendida**. Registrar saldo cero por separado: no basta para activar riesgo crítico. Calcular última fecha recomendada de compra restando plazo entero a la fecha de necesidad bajo la convención de recepción al final del día; comprobar viabilidad de esa fecha y no prometer resolver faltantes anteriores a la recepción. Si la fecha ya pasó, marcar alta.
- **RN-ABS-04.** Calcular la **cantidad mínima adicional** necesaria para alcanzar la cobertura requerida en los días completos desde `fecha_recepcion + 1` hasta `fecha_recepcion + cobertura_adicional`, ambos incluidos, preservando SS dentro de ese tramo y contabilizando las otras entradas fechadas una vez. No reutilizar una sola fórmula agregada si hay recepciones intermedias. Cantidad nunca negativa; redondear **hacia arriba** a unidad válida. Separar faltantes anteriores a la disponibilidad, incluido consumo del día de llegada, que la compra normal al final del día no puede solucionar. Sin cobertura configurada, cantidad no calculable.
- **RN-ABS-05.** Prioridad **Alta** si fecha límite ≤ hoy; **Media** si faltan de 1 a 7 días; **Preventiva** si faltan ≥8 días. Si plazo desconocido, no inventar una prioridad basada en fecha; marcar configuración pendiente y priorizar revisión manual, mostrando riesgos observables.
- La prioridad por fecha y la alerta crítica son independientes: una alerta no fuerza prioridad Alta ni una fecha vencida fuerza una alerta.
- **RN-ABS-06.** Si plazo + cobertura o la fecha necesaria excede el **horizonte de 90 días**, mostrar recomendación **parcial** calculada solo dentro del horizonte respaldado e indicar los días sin cobertura; jamás afirmar suficiencia total.
- **RN-ABS-07.** Mantener recomendación activa coherente por material/necesidad/horizonte, vinculada a pedidos registrados y con historial de revisiones; evitar comprar dos veces lo ya gestionado. Estados: **Pendiente, Gestionada parcialmente, Gestionada, Pospuesta, Descartada**. `Gestionada` significa pedido registrado, **no recepción**. Una cancelación/cambio externo puede volver a generar necesidad; no borrar decisiones históricas.
- **RN-ABS-08.** No recomendar proveedor ni generar compra automática. Explicar cantidad, fecha, prioridad, demanda, entregas, reserva, cobertura, razones, nivel de confiabilidad y estado de gestión.

## 8. Alertas y horarios

- **RN-NOT-01.** Evaluación general diaria **07:00**; también después de movimientos, modificaciones de producción/BOM, cambios de pedidos/recepciones y datos relevantes. Zona `America/Mexico_City`.
- **RN-NOT-02.** Reporte **agrupado** de recomendaciones martes y jueves **10:00**. Administrador y Compras reciben reportes y alertas; Almacén y Producción consultan dentro de la app, sin recibir estos avisos. Push Android y avisos dentro de la aplicación; escritorio con avisos dentro de la aplicación. No enviar push por cada actualización normal.
- Los faltantes que se notifican en una misma evaluación se reúnen en un solo aviso por destinatario y en un solo push por instalación vinculada. Cada material conserva su incidente y su regla de reenvío. En la bandeja, el aviso agrupado muestra los materiales por su prioridad actual y abre el detalle de cada faltante.
- **RN-NOT-03.** **Solo** generar alerta extraordinaria cuando se prevé demanda que **no podrá atenderse antes de recibir material**. Llegar exactamente a cero sin demanda no atendida no basta. Tampoco basta romper stock de seguridad o tener fecha de compra vencida. La fecha del riesgo crítico es el primer día con faltante positivo, para comparar adelantos de RN-NOT-04.
- **RN-NOT-04.** **Un incidente crítico activo por material**, sin push duplicada ante ausencia de cambio. Reenviar si la fecha prevista de agotamiento se **adelanta ≥1 día** o el faltante estimado **aumenta ≥25 %** con cambio material medible; registrar base de comparación respecto de la última notificación. Tras cierre de incidente, nuevo riesgo puede activar otro aviso. Si la base previa de faltante es cero, no dividir entre cero: tratar transición a faltante positivo como agravamiento nuevo, documentado. Reportes ordinarios pueden listar incidentes activos sin reenviar push extraordinaria.

## 9. IA y datos (resumen normativo)

- **RN-IA-01.** Implementar **en código propio Python** (no usar modelos prehechos ni API externa): **regresión lineal múltiple entrenada con descenso del gradiente**, **árbol de regresión construido desde cero** y módulo propio de detección de patrones/tendencias/estacionalidad/anomalías. NumPy/Pandas solo como apoyo matemático y ETL; no usar `scikit-learn` estimadores `fit/predict`, Prophet ni servicios LLM como núcleo predictivo.
- **RN-IA-02.** Pronosticar demanda **total de productos terminados** y **consumo directo de materiales** por separado; construir pronóstico diario hasta 90 días con no-negatividad; no confundir consumos censurados por desabasto con demanda real.
- **RN-IA-03.** Datos simulados reproducibles (semilla fija), **24 meses diarios**, **6 productos** y **30 materiales**, con escenarios estables, crecientes, decrecientes, estacionales, picos, faltantes, retrasos y entregas parciales; registrar verdad de demanda y disponibilidad por separado.
- **RN-IA-04.** Entrenar semanalmente **domingo** si procede, pronosticar **diariamente** y volver a calcular abastecimiento tras eventos; validar temporalmente (nunca datos futuros en entrenamiento) con MAE, WAPE, sesgo, comparación con baselines y métricas operativas de desabasto/sobreinventario. La hora exacta del domingo es un parámetro técnico (valor sugerido 02:00, **no decisión empresarial ratificada**).
- **RN-IA-05.** Respaldo en orden: modelo actual validado → último modelo validado compatible → método tradicional propio con historial útil → **sin pronóstico confiable**. No inventar demanda, ni presentar método estadístico simple como modelo de IA.

## 10. Autorizaciones, estados y auditoría

- Cuatro roles RBAC aprobados: **Administrador, Compras, Almacén, Producción**. Ver tabla detallada en `MATRIZ_PERMISOS.md`.
- Estados de solicitud: **Pendiente → Aprobada o Rechazada**, terminales; una sola aplicación por solicitud. No autoaprobación de operaciones sujetas a doble intervención. Validar RBAC en API.
- Si una aprobación falla por cambio de condiciones, mantener solicitud **Pendiente**, sin efectos parciales, con conflicto auditado. Puede rechazarse y crearse otra; no modificar silenciosamente lo solicitado. Para ajustes con conteo desactualizado aplicar RN-INV-07.
- Transiciones y cambios relevantes son eventos de auditoría con actor, rol, marca temporal, correlación, entidad, valores anteriores/nuevos y motivo. Las transacciones de inventario, aprobación, recepción y pedidos garantizan atomicidad e idempotencia.
- Nunca interpretar una operación autorizada en la app como modificación automática del ERP/proveedor externo.

## 11. Parámetros técnicos de arranque — NO confundir con nuevas decisiones empresariales

- Para CV de 12 meses, implementación inicial sugerida: desviación estándar poblacional (`ddof=0`) sobre 12 meses completos y promedio >0; parametrizar/documentar si se valida otra definición.
- Para impacto *material* de alerta por +25 %: respetar granularidad de unidad y diferencia positiva; no agregar otro umbral porcentual sin aprobación.
- Para prioridad si no hay plazo, usar estado **fecha no calculable** y revisión manual, sin inventar la fecha.
- Para domingo, zona `America/Mexico_City`; hora 02:00 sugerida y configurable, no aprobada explícitamente.

## 12. Reglas de prueba

Ver `CRITERIOS_ACEPTACION.md`. Ninguna fase se acepta sin pruebas del caso normal, caso límite, concurrencia, permiso y auditoría aplicables.
