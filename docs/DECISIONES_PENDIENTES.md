# Decisiones pendientes y parámetros técnicos

Las 16 decisiones de negocio de [DECISIONES.md](DECISIONES.md) ya están ratificadas. Esta lista no las reabre. Se resolverá cada punto antes del código afectado, con propuesta, consecuencias y pruebas; no bloquear toda la preparación por elecciones de fases posteriores.

Durante F2-03 se resolvió además D17: mantenimiento de proveedores por Administrador y Compras. D18 resuelve la reapertura administrativa previa y separada de la corrección. D19 y D20 completan P03: devolución directa por ALM/ADM y reposición separada registrada por COM/ADM. P04 sigue pendiente; el bloque de pedidos no implementa reaperturas, devoluciones ni parámetros de abastecimiento.

| ID | Punto por definir | Momento | Tratamiento |
|---|---|---|---|
| P01 | Versiones y empaquetado | Resuelto en Fase 1 | Python 3.13, FastAPI 0.165.0, SQLAlchemy 2.0.58, PostgreSQL 17.12; dependencias fijadas y probadas |
| P02 | Sesiones, expiración, revocación y alta inicial | Resuelto en Fase 1 | JWT firmado, 30 minutos configurables, sesión persistida, Argon2id y bootstrap interactivo; [ADR](adr/0001-base-y-sesiones.md) |
| P03 | Procedimiento detallado para reapertura de pedidos cerrados y devoluciones físicas | Resuelto por D18–D20 e implementado/verificado en F2-04 | Reapertura explícita por ADM con motivo, seguida de solicitud de corrección y aprobación por otro ADM, sin autoaprobación. Devolución directa por ALM/ADM con motivo y referencia; reposición acordada registrada por COM/ADM por separado y vinculada a la devolución, sin reabrir automáticamente el pedido. Conservar stock no negativo y diferencia entre corrección y devolución |
| P04 | Valores iniciales por material: cobertura, plazo manual y mínimo; validaciones de cero/límites | API verificada en Fase 6. Demostración decidida mediante D26 | Solo `TORNILLO-M6` recibe valores de práctica. Se admite cero explícito y se distingue de ausencia. Los demás valores se capturan por material |
| P05 | BOM para demanda adicional sin plan y tratamiento de consumos que excedan una necesidad modificada | Decidido en Fase 3 | D22 conserva los consumos históricos y muestra el exceso con pendiente cero. D23 usa la BOM vigente al generar la proyección para estimar materiales de la demanda adicional sin plan y advierte si falta. D23 se implementará en Fase 6 |
| P06 | Nombres/composición de los 6 productos y 30 materiales, fechas del historial, semilla y escenarios | Catálogo y período aprobados en Fase 4 (D24) | Catálogo, demanda e historial de operaciones verificados para 731 días. Escenarios de desabasto, atraso y entregas parciales reproducidos |
| P07 | Calidad mínima de datos, escala por serie/global, estrategia recursiva/directa y selección validada | Verificado en Fase 5 | Evaluación y ajuste por serie con umbrales técnicos de 60 filas y 7 observaciones recientes. Se eligió por MAE de validación entre ambas estrategias y las referencias. La selección quedó registrada y se probó el respaldo |
| P08 | Hiperparámetros, umbrales de patrones, `ddof`, tolerancias y compatibilidad de modelos | IA verificada en Fase 5 | Parámetros iniciales y compatibilidad de modelos documentados. La implementación del CV para stock de seguridad corresponde a Fase 6 |
| P09 | Hora dominical del entrenamiento y ejecución única de tareas programadas | Fases 5/7 | Domingo aprobado; 02:00 es propuesta configurable, no decisión ratificada |
| P10 | Corte intradiario al recalcular después de movimientos y consumo pendiente del día | D25 verificada en el núcleo de Fase 6 | Saldo físico al corte, descuento por origen del consumo identificable y aviso de atribución incompleta. La lectura del corte real queda para la integración |
| P11 | Fuente de errores de pronóstico por material tras expansión BOM | Núcleo validado en Fase 6 | Se aceptan errores fuera de muestra del mismo material y unidad tras expansión y conciliación. Se usa una emisión válida por día y se requieren al menos dos días distintos. Falta conectar la fuente en la integración |
| P12 | Proveedor push Android, identidad de dispositivos y ciclo de entrega | Verificado en Android de prueba | D27 eligió Firebase Cloud Messaging directo. El vínculo y la cola están probados en PostgreSQL. Un Pixel API 36.1 recibió el aviso mediante token de compatibilidad. La migración de compatibilidad quedó aplicada en local. |
| P13 | Versiones Kotlin/Gradle/Compose, JDK compatible, SDK y empaquetado Windows | Antes de implementar Fase 8 | Java incluido con Android Studio no equivale a toolchain compatible comprobado |

## Riesgos a seguir

- Datos simulados no prueban rendimiento real en una empresa; distinguir evidencia académica de garantías operativas.
- Mezclar demanda, producción y salidas provoca doble conteo; conservar referencias y corte temporal.
- Modelos pueden perder frente al baseline; registrar resultados reales y mantener respaldo válido.
- Retrasos, recepciones parciales y horizonte de 90 días limitan la cobertura; mostrar faltantes y recomendaciones parciales.
- Recepción prevista al final del día es una simplificación aprobada; no altera el hecho físico confirmado.
- Concurrencia y reintentos deben tener un solo efecto; revisión de conteos requiere detectar movimientos intermedios.
- Preparación básica del entorno resuelta: WSL, Docker, Compose y contenedor de ejemplo con evidencia del usuario. Compatibilidad de dependencias, servicios y rendimiento real se verificarán en sus fases; ver [guía](ENTORNO_DESARROLLO.md).
