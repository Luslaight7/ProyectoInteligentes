# AGENTS.md — instrucciones obligatorias para Codex

**Proyecto:** Sistema Inteligente de Predicción y Abastecimiento de Inventario (manufactura ficticia de componentes y tableros eléctricos).  
**Idioma de trabajo:** español claro, didáctico, sin omitir la explicación técnica.  
**Estado:** las fases 0 a 5 están implementadas y verificadas. La Fase 6 está pendiente de autorización. Consultar tablero y evidencias para distinguir funcionalidad existente de requisitos futuros.

**Revisión local:** 24 de noviembre de 2026. Las 16 decisiones iniciales y D17–D20 (proveedores, reapertura, devoluciones y reposiciones) están incorporadas y trazadas en [docs/DECISIONES.md](docs/DECISIONES.md). El paquete del 19 de noviembre es el origen, no una aprobación para ejecutar otras fases.

## 1. Lee antes de tocar código

1. `REGLAS_NEGOCIO.md`: fuente de verdad para reglas aprobadas.
2. `ARQUITECTURA_IA.md`: núcleo académico de IA propia.
3. `MATRIZ_PERMISOS.md`: RBAC, autorizaciones y auditoría.
4. `CRITERIOS_ACEPTACION.md`: prueba de salida obligatoria.
5. `PLAN_MAESTRO_CODEX.md`: fases, arquitectura y límites.

Si falta un documento, detente y enumera cuáles. No reemplaces reglas ausentes con suposiciones no declaradas. Si detectas conflicto, reporta archivos, párrafos y solución propuesta **antes** de programarla.

## 2. Reglas innegociables

- **IMPLEMENTAR IA DESDE CERO EN PYTHON.** Dos algoritmos predictivos propios: (1) regresión lineal múltiple entrenada por descenso del gradiente propio; (2) árbol de regresión con selección de cortes y construcción propios; más detector propio de patrones de tendencia, estacionalidad y anomalías. Pruebas de pesos, pérdida, splits, predicción y leakage.
- NumPy y Pandas están permitidos **solo como soporte matemático/ETL**, no como sustituto del algoritmo. **PROHIBIDO** `sklearn` estimadores preprogramados, Prophet, AutoML, descargar modelos preentrenados o llamar a APIs externas para entrenar/predecir. El uso de nombres `fit`/`predict` en clases propias sí está permitido.
- La IA pronostica demanda total de productos terminados y consumo directo de materiales. **No duplicar** IA + planes + BOM + salidas históricas. Los planes/recepciones con datos reales prevalecen para fechas y cantidades confirmadas; no tratar demanda censurada como cero.
- Conciliar por producto y **día**. Inventario físico V1 solo de materiales; productos terminados tienen catálogo, demanda, planes y BOM. Plazos y cobertura en días naturales; producción habitual lunes a viernes, con planes explícitos permitidos en fin de semana.
- Máximo **90 días** de predicción; cuando falte cobertura, recomendación **parcial**, advertencia visible y días no cubiertos.
- **No comprar, pagar ni recomendar proveedor automáticamente**. Las órdenes se realizan externamente y se **registran manualmente**; proveedor elegido fuera de la app, solo trazabilidad.
- **Nunca permitir stock físico negativo**. Validar unidades, cantidades, permisos e idempotencia desde FastAPI y PostgreSQL. No confiar en el cliente Kotlin.
- Todas las recepciones **previstas** se incorporan a la proyección al final del día, incluso con hora registrada. Una recepción física confirmada actualiza stock inmediatamente. Los pedidos atrasados sin nueva fecha fiable no cuentan como entrada segura.
- Stock de seguridad solo para materiales con **12 meses consecutivos válidos y CV mensual ≤20 %**: `SS=max(SS_min, SS_dinamico)`; `z` inicial configurable = **1.28**; fuera de elegibilidad `SS=0`. Si elegible pero no hay errores válidos, usar `SS_min` con advertencia; si también falta, indicar configuración incompleta.
- Si elegible con dinámica calculable y sin mínimo, usar dinámica con advertencia, sin inventar mínimo. Sin cobertura configurada, cantidad no calculable. La cobertura empieza el día siguiente a la recepción prevista.
- Plazo por material: **P80 interpolación lineal + techo a días completos desde 5 entregas completamente recibidas** (estimación provisional con muestra pequeña); de lo contrario plazo manual; sin ambos, plazo desconocido.
- Prioridades **Alta** si fecha límite es hoy/pasada, **Media** entre 1–7 días, **Preventiva** ≥8. Prioridad y alerta son independientes. Push extraordinaria solo por demanda prevista que no podrá atenderse antes de recibir material; saldo exactamente cero sin demanda no atendida no basta.
- Un incidente crítico activo por material; no duplicar push; nueva notificación solo si agotamiento se adelanta ≥1 día o faltante sube ≥25 % de forma material, o tras cierre surge incidente nuevo.
- Agenda hora Ciudad de México `America/Mexico_City`: proyección 07:00 diaria, reporte grupal martes y jueves 10:00, reentrenamiento domingo con hora **configurable** (02:00 solo sugerencia, no ratificada como decisión).
- Modelos de respaldo: validado actual, anterior validado compatible, baseline propio, o aviso **sin pronóstico confiable**. Nunca inventar demanda ni sustituir modelo válido por experimento defectuoso.

## 3. Seguridad y flujos

- Cuatro roles predefinidos: **Administrador, Compras, Almacén, Producción**. Matriz detallada en `MATRIZ_PERMISOS.md`.
- Catálogos de materiales/productos: solo Administrador. Destinatarios de reportes y alertas: Administrador y Compras; otros roles consultan dentro de la aplicación. Demo futura: dos administradores y una cuenta por cada otro rol, sin credenciales en Git.
- Proveedores (D17): Administrador y Compras mantienen sus fichas, conservando trazabilidad; la elección del proveedor permanece fuera de la aplicación.
- Compras registra/modifica fechas/cantidades **no recibidas**, cancela saldos de pedidos externos directamente, con auditoría; no puede confirmar entradas físicas.
- Almacén confirma entradas y salidas y **solicita** ajustes/correcciones de recepción. **Administrador distinto del solicitante** aprueba/rechaza; movimientos originales inmutables, correcciones mediante compensación, aplicación única.
- Producción crea planes y versiones de BOM; cambiar un plan **en proceso** requiere autorización administrativa; las BOM históricas son inmutables y un plan conserva su versión.
- Las solicitudes de autorización tienen estados Pendiente/Aprobada/Rechazada, sin autoaprobación. No asignar al cliente móvil privilegios por ocultar o mostrar botones; verificar cada endpoint.
- Si cambia el stock desde el conteo, bloquear aprobación del ajuste y pedir revisión, incluso si el saldo vuelve al mismo valor. Ante conflicto, la solicitud sigue Pendiente, sin efectos, con motivo auditado; puede rechazarse y reemplazarse por una nueva.
- Pedidos con partidas y recepciones parciales; estados de `REGLAS_NEGOCIO.md`, incluido `Cerrado con saldo cancelado`, no son libres de editar. Las correcciones de recepción sobre pedidos cerrados requieren revisión/reapertura explícita.
- Auditoría de quién, qué, antes/después, cuándo, por qué y correlación en cada mutación importante. Contraseñas con hash robusto; secretos en ambiente, no en Git.

## 4. Organización del trabajo

**Trabaja por fases 0 a 9** de `PLAN_MAESTRO_CODEX.md`. No diseñes toda la aplicación de golpe; entrega incrementos pequeños con pruebas. Dentro de cada fase:

Estado: **fases 0 a 5 completadas y verificadas**. Consultar [cierre de Fase 5](backend/app/ai/README.md#versiones-respaldo-y-cierre-de-fase-5). Fase 6 pendiente de autorización. No avanzar de fase sin aprobación del usuario. No hacer commits, pushes, despliegues ni cambios destructivos sin autorización explícita. Explicar el avance según [docs/TABLERO.md](docs/TABLERO.md). El 100 % exige integración y aceptación.

1. Explica **en español sencillo** qué vas a implementar y su relación con las reglas.
2. Identifica módulos/archivos de cambio. Mantén monolito modular FastAPI y PostgreSQL + Kotlin Compose Multiplatform Android/desktop.
3. Escribe código legible, comentando cálculos matemáticos difíciles y restricciones de dominio.
4. Crea migraciones Alembic y pruebas deterministas (pytest u otra herramienta apropiada); usa transacciones y claves idempotentes en operaciones que muevan stock o estados.
5. Ejecuta pruebas realmente; si no es posible, explica exactamente qué faltó y **no declares éxito**.
6. Resume cambios, comandos, resultados, reglas cubiertas, limitaciones y siguiente bloque.
7. No agregues nuevas funcionalidades, librerías de ML o integraciones externas sin autorización expresa.

## 5. Pruebas mínimas por bloque

- **Inventario:** concurrencia, negativos, unidades, idempotencia, aprobaciones de doble intervención.
- **Compras:** pedido no aumenta stock; recepción parcial sí; cancelación de saldo; orden atrasada; corrección compensa sin editar original.
- **Producción:** BOM v1/v2, snapshot por plan, cambio de plan en proceso aprobado, consumos vinculados, sin doble demanda.
- **ML propio:** descenso del gradiente implementado realmente; árbol de splits SSE propio; detector de tendencias/estacionalidad/anomalías; evaluación temporal sin ver futuro; baseline; reproducibilidad.
- **Abastecimiento:** 90 días, fin de día para toda recepción prevista, P80, SS híbrido elegible, faltantes proyectados por separado, prioridades y recomendación parcial >90.
- **Alertas:** martes/jueves agrupados, crítica solo ante agotamiento, anti-duplicados y reenvío medido.
- **RBAC:** 401/403, no autoaprobaciones, auditoría y transacciones completas.

## 6. Tratamiento de parámetros y dudas

- Distingue **(a) aprobado por negocio** de **(b) parámetro técnico inicial**. Ejemplos de (b): hora exacta del entrenamiento dominical, `ddof` usado en CV, hiperparámetros de árbol/gradiente, pruebas de compatibilidad de modelos y umbral numérico adicional de materialidad si llegase a necesitarse.
- No cambies el 90 días, 12 meses, CV 20 %, factor `z=1.28`, P80/5 entregas, siete días de prioridad media, políticas de autorización o el núcleo de IA propio sin nueva aprobación.
- Si una característica no puede calcularse con datos, informa «no calculable» y razón; evita ceros falsos, fechas inventadas o garantías de abastecimiento.
- Mantén diferencias claras entre **hechos** (entradas físicas y planes confirmados), **pronósticos**, **supuestos técnicos** y **simulaciones**.

## 7. Plantilla de respuesta de cada entrega

```text
Fase y objetivo:
Reglas y pruebas involucradas:
Archivos creados/modificados:
Explicación para estudiante (cómo y por qué funciona):
Comandos ejecutados:
Resultados reales de pruebas:
Casos pendientes / riesgos:
Próximo incremento sugerido:
```

## 8. Primer encargo al iniciar el repositorio

> «Lee los seis documentos del proyecto. Empieza exclusivamente por la **Fase 0**. Verifica si ya hay código; no sobrescribas trabajo existente sin inspeccionarlo. Propón estructura del repositorio, entorno Python/FastAPI/PostgreSQL/Docker, Kotlin Android/desktop y estrategia de pruebas. No implementes aún modelos con bibliotecas externas. Presenta el primer incremento, comandos y pruebas para aprobación.»

**Recordatorio final:** la calidad académica exige que cualquier persona pueda leer las ecuaciones, encontrar el código que las implementa y reproducir una predicción sin acceso a APIs externas de inteligencia artificial.
