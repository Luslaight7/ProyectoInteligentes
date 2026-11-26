# Plan maestro para Codex — Inventario Inteligente

**Versión:** 1.0 de cierre funcional · **Fecha:** 19 de noviembre de 2026  
**Proyecto académico:** Sistema Inteligente de Predicción y Abastecimiento de Inventario para una empresa ficticia que fabrica componentes y tableros eléctricos.  
**Estado:** decisiones de negocio consolidadas; el software y las pruebas todavía **no** están desarrollados por este paquete de especificaciones.

**Revisión local:** 22 de noviembre de 2026. [Decisiones ratificadas, incluida D17](docs/DECISIONES.md), [tablero y porcentaje](docs/TABLERO.md), [entorno](docs/ENTORNO_DESARROLLO.md). **Fases 0 y 1 completadas; Fase 2 autorizada y en curso**, con catálogo, inventario, proveedores, pedidos externos y recepciones parciales. Evidencias de [Fase 1](docs/VERIFICACION_FASE_1.md), [catálogo](docs/VERIFICACION_FASE_2.md), [movimientos](docs/VERIFICACION_FASE_2_MOVIMIENTOS.md) y [compras](docs/VERIFICACION_FASE_2_COMPRAS.md).

## 0. Cómo usar este paquete

Leer **en este orden**: `AGENTS.md` → `REGLAS_NEGOCIO.md` → `ARQUITECTURA_IA.md` → `MATRIZ_PERMISOS.md` → `CRITERIOS_ACEPTACION.md` → este plan. Si se detecta incompatibilidad, no inventar una regla: documentar la duda. Trabajar **una fase pequeña y verificable cada vez**; mostrar al estudiante qué se modificó, cómo se ejecuta, qué se aprendió y qué pruebas corrieron.

## 1. Objetivo

Anticipar necesidades de compra mediante predicción propia de patrones de demanda, pronósticos diarios hasta 90 días y proyección de inventario; presentar **qué comprar, cuánto, cuándo y por qué**, con semáforo de prioridad. **No comprar automáticamente**, ni recomendar proveedores, ni desarrollar un ERP completo. Comprar se hace fuera y se registra manualmente.

### Alcance V1 aprobado

- Inventario físico de **materiales**: existencias, entradas, salidas, ajustes, devoluciones y auditoría, sin negativos. Productos terminados: catálogo, demanda, planes y BOM, sin stock físico en V1. Una empresa y un almacén.
- Producción: **planes básicos** y BOM de **un nivel**, versionadas e inmutables; salidas físicas vinculadas, sin duplicar demanda de IA.
- Compras: registro manual de pedidos externos de múltiples partidas, fechas, modificaciones por Compras, recepciones parciales y completas, cancelaciones, atraso y correcciones autorizadas.
- IA **escrita por el equipo**: regresión múltiple con descenso de gradiente; árbol de regresión; detector de patrones. Dos modelos + baselines propios y evaluación temporal.
- Datos **simulados reproducibles**: 24 meses, 6 productos terminados, 30 materiales, historia diaria de demanda, producción, entradas/salidas, pedidos y entregas, anomalías y faltantes.
- Abastecimiento: 90 días diarios, stock seguridad híbrido elegible (>=12 meses válidos, CV<=20 %, `z=1.28`), tiempo de entrega P80 (desde 5 entregas) o plazo manual, cobertura individual, cantidad y fecha, prioridad alta/media/preventiva, avisos de riesgo de agotamiento.
- Usuarios: **Administrador, Compras, Almacén, Producción**, matriz RBAC aprobada y autorizaciones separadas.
- Notificaciones: informes agrupados martes/jueves 10:00 y alertas extraordinarias por agotamiento, sin duplicación; Android push, desktop avisos dentro de app.
- Destinatarios: Administrador y Compras; demás roles consultan en la app. Alerta por demanda no atendible antes de recepción, no por saldo cero aislado; prioridad por fecha independiente.
- Catálogos mantenidos por Administrador. Demo futura: dos administradores y una cuenta de cada otro rol. Producción habitual lunes a viernes, con planes de fin de semana permitidos; plazos y cobertura en días naturales.

### Fuera de alcance V1

- ERP e integraciones automáticas, transacciones o pagos a proveedores, selección/ranking de proveedores, compras automáticas.
- BOM multinivel, gestión exhaustiva de planta/maquinaria/operarios/calidad, conversiones complejas de empaques.
- Inventario físico de productos terminados, varios almacenes y calendario de festivos para plazos.
- Modelos ML prehechos de scikit-learn, Prophet, AutoML o APIs de IA como núcleo de pronóstico.
- Reemplazar datos simulados por datos empresariales reales sin autorización y política específica.

## 2. Arquitectura objetivo

**Monolito modular**, con un único servicio backend FastAPI y un módulo Python de IA **propia** dentro del backend, PostgreSQL y aplicaciones Kotlin con Compose Multiplatform para Android y escritorio. Docker Compose para desarrollo, Git para versiones y pruebas automatizadas.

```mermaid
flowchart TB
  A[Android — Kotlin Compose] --> API[FastAPI REST — auth/RBAC]
  D[Escritorio — Kotlin Compose] --> API
  API --> INV[Inventario + pedidos + planes/BOM]
  API --> ABS[Proyección diaria + recomendaciones]
  API --> ML[IA propia en Python + evaluación]
  INV --> DB[(PostgreSQL)]
  ABS --> DB
  ML --> DB
  SCHED[Trabajo programado local] --> ML
  SCHED --> ABS
  SCHED --> NOT[Reportes e incidentes]
  NOT --> API
  NOT --> PUSH[Push Android mediante proveedor autorizado]
```

**Servicios y responsabilidades:** API protege accesos y valida transacciones; PostgreSQL conserva historial y garantías; IA predice demanda, no compra; reconciliador aplica planes+BOM evitando doble conteo; motor proyecta días y recomienda; notificadores son idempotentes. V1 no necesita un microservicio independiente de IA.

### Organización sugerida del repositorio

```text
inventario-inteligente/
├── AGENTS.md
├── PLAN_MAESTRO_CODEX.md
├── REGLAS_NEGOCIO.md
├── ARQUITECTURA_IA.md
├── MATRIZ_PERMISOS.md
├── CRITERIOS_ACEPTACION.md
├── backend/
│   ├── app/
│   │   ├── api/                  # FastAPI: rutas, DTO, dependencias RBAC
│   │   ├── auth/                 # credenciales, sesiones, roles
│   │   ├── inventory/            # stock, movimientos, ajustes
│   │   ├── purchasing/           # pedidos externos, recepciones
│   │   ├── production/           # planes y BOM versionadas
│   │   ├── ai/                   # MODELOS Y DETECTORES PROPIOS
│   │   │   ├── models/
│   │   │   ├── patterns/
│   │   │   ├── features/
│   │   │   ├── baselines/
│   │   │   └── evaluation/
│   │   ├── replenishment/        # proyección y decisiones
│   │   ├── notifications/        # reportes, incidentes, push
│   │   └── persistence/          # SQLAlchemy, repositorios
│   ├── migrations/               # Alembic
│   └── tests/                    # pytest: unitarias/integración/concurrencia
├── apps/
│   └── kotlin/                   # proyecto compartido Android + desktop
├── simulations/                  # generador de 24 meses
├── deploy/                       # docker compose, env.example
└── docs/                         # bitácora de decisiones y resultados
```

Las carpetas son sugerencias técnicas iniciales; se pueden ajustar sin alterar la separación de responsabilidades.

El árbol anterior es objetivo **futuro**, no estado actual. En Fase 0 solo hay documentos en `backend/`, `apps/kotlin/`, `simulations/`, `deploy/` y `docs/`. La estructura real se describe en [README.md](README.md); no crear módulos de código por anticipación.

## 3. Modelo de datos: entidades mínimas

- `users`, `roles` (asignación de uno de 4), `audit_events`, `idempotency_keys`.
- `materials` con unidad base, reserva mínima, cobertura, plazo manual, activación; `finished_products`.
- `stock_balances` y **libro mayor inmutable** `stock_movements`; `adjustment_requests` y decisiones.
- `bom_versions` y `bom_lines`; única versión activa por producto; `production_plans`, `production_plan_change_requests`, salidas vinculadas.
- `purchase_orders` (referencia externa), `purchase_order_lines`, `purchase_order_amendments`, `purchase_line_cancellations`, `goods_receipts`, `receipt_correction_requests` y compensaciones; distinguir saldo acordado actual, recibido neto y cancelado.
- `demand_observations`, `direct_material_usage`, `unfulfilled_demand`, `data_quality_flags`, `forecast_records`, `model_versions`, `pattern_events`, `evaluation_results`.
- `replenishment_runs`, `projection_days`, `recommendations`, `recommendation_revisions`, `recommendation_order_links`, `risk_incidents`, `notification_deliveries`.

**Restricciones:** FK, unidades, decimales, unicidad de referencias dentro de empresa/alcance, no duplicación de idempotency keys, estado de aprobación único, no saldo negativo y permisos evaluados en backend. Alembic migra esquemas, no editar DB a mano como sustituto.

## 4. Contratos API orientativos

- `/auth/login`, `/auth/me`, `/users`
- `/materials`, `/inventory/balances`, `/inventory/movements`, `/inventory/adjustments`
- `/purchase-orders`, `/purchase-orders/{id}/amendments`, `/purchase-orders/{id}/receipts`, `/receipts/{id}/corrections`
- `/products`, `/products/{id}/bom-versions`, `/production-plans`, `/production-plans/{id}/change-requests`
- `/ai/models`, `/ai/patterns`, `/ai/forecasts`, `/ai/evaluations`
- `/replenishment/recommendations`, `/replenishment/projections`, `/risk-incidents`, `/notifications`

No programar todos los endpoints antes de tener pruebas del dominio. Los endpoints son propuesta técnica, no obligación de ruta literal. Paginar consultas y ocultar campos no autorizados.

## 5. Plan por fases con puertas de aceptación

| Fase | Objetivo | Entregable mínimo | Prueba de salida |
|---|---|---|---|
| **0. Planificación** | Estructura, reglas y preparación de herramientas | Repositorio documentado, decisiones, diagrama, guía y verificación del entorno | Documentación coherente y herramientas verificadas; sin API/BD ni pruebas funcionales todavía |
| **1. Backend y BD** | FastAPI, PostgreSQL, autenticación/RBAC | API, migraciones iniciales, Docker Compose y `.env.example` con variables ya definidas | 401/403, migración y conexión DB |
| **2. Inventario y compras externas** | Movimiento, transacciones, pedidos, recepciones y ajustes | Entidades, API y auditoría | Stock no negativo, cambios y recepciones parciales, concurrentes |
| **3. Producción y BOM** | Planes básicos y BOM versionadas | Versiones inmutables, solicitudes de cambio, salidas vinculadas | Sin doble consumo, plan sin entrada automática |
| **4. Simulación y datos** | 24 meses reproducibles, 6 productos y 30 materiales | Generador/validadores y datos semilla | Semilla reproduce registros, stockouts diferenciados |
| **5. IA propia** | Regresión, árbol, patrones y evaluación desde cero | Código Python, modelos versionados, informe comparativo | Pruebas matemáticas, temporales, sin librerías ML prehechas |
| **6. Abastecimiento** | Simulación diaria, P80, SS híbrido, recomendaciones | Motor explicable, estados y fechas | Pruebas de 90 días, end-of-day, prioridades, suministro tardío |
| **7. Notificaciones** | Reportes, incidentes y anti-duplicación | Programador, bandeja in-app, adaptador push Android | Martes/jueves 10, alerta crítica única, reenvío medido |
| **8. App Kotlin** | Android + escritorio compartido | Login, tablas, detalle, captura de pedidos/planes/recepciones | Flujos por rol y validaciones backend |
| **9. Integración y cierre** | Calidad, documentación y demostración | Suite completa, casos de prueba, resultados IA | Ejecución de criterios, evidencia y presentación |

**Regla de ejecución:** no abrir simultáneamente todas las fases. Implementar un bloque pequeño, mostrar archivos creados/modificados, comandos ejecutados, evidencia real de tests y siguiente paso.

No hacer commits, pushes, despliegues ni cambios destructivos sin autorización explícita. Revisión de diferencias, pruebas aplicables y explicación antes de fusionar. Mantener documentación, reglas y criterios sincronizados. El avance se calcula por hitos verificables en el tablero; 100 % exige aplicación integrada funcionando, aceptación ejecutada y ninguna corrección conocida pendiente dentro del alcance aprobado.

## 6. Motor diario — especificación de alto nivel

1. Al corte diario 07:00 (hora CDMX) y tras eventos relevantes, obtener instantánea consistente del stock físico.
2. Obtener consumo futuro por producto/fecha y consumo directo, conciliar pronóstico vs planes confirmados **por producto/día local**, expandir BOM correcta.
3. Incorporar recepciones **solo** cuando tengan fecha confiable y saldo pendiente no cancelado. Todas las recepciones previstas van **después** del consumo del día, incluso con hora registrada. Recepciones físicas confirmadas actualizan stock inmediatamente y reducen el pendiente.
4. Simular hasta 90 días: `atendido=min(disponible,demanda)`, `faltante=max(0,demanda-disponible)`, `stock_post_consumo=max(0,disponible-demanda)`, y añadir recepción al final. Nunca crear existencias negativas; faltante aparte.
5. Obtener SS solo para elegibles (>=12 meses válidos y CV<=20 %, `max(min, 1.28*sigma_error*sqrt(L))`); cobertura por material.
6. Calcular tiempo de entrega P80 lineal redondeado hacia arriba desde cinco entregas completas o plazo manual; sin ambas fuentes, **fecha desconocida**.
7. Buscar fecha límite de compra y calcular cantidad para los días completos desde el día siguiente a la llegada viable hasta llegada + cobertura, **sin contar un pedido entrante antes de fecha**. Mostrar faltante inevitable antes de nueva recepción. Sin cobertura configurada, cantidad no calculable; si excede horizonte, **parcial con advertencia**.
8. Prioridad alta (≤0 días), media (1–7), preventiva (≥8); incidente crítico independiente por **demanda prevista no atendible antes de recepción**. No emitir push por mero saldo cero, incumplimiento de SS o fecha de compra vencida.
9. Guardar versión de proyección/recomendación y razón; evitar duplicados y asociar pedidos externos registrados. Actualizar avisos de incidentes idempotentemente.

**Nota de exactitud:** esta secuencia es contrato conceptual; el algoritmo detallado y tests en `REGLAS_NEGOCIO.md`/`CRITERIOS_ACEPTACION.md` tienen prioridad sobre una implementación simplista que reste cantidades agregadas sin fechas. Si hay contradicción en casos de borde, reportarla antes de elegir comportamiento.

## 7. Datos, seguridad y observabilidad

- Datos simulados sin datos sensibles reales; generador determinista con casos de agotamiento, pico, aumento/baja, estacionalidad y retrasos.
- Contraseñas con hash moderno; tokens con caducidad; RBAC en FastAPI; HTTPS para despliegue; secretos fuera de Git; auditoría persistente.
- Tareas diarias 07:00; informes martes/jueves 10:00 `America/Mexico_City`; entrenar domingo (hora **configurable**, 02:00 solo propuesta técnica).
- Aislar fallas de entrenamiento: última versión aprobada, baselines propios o ausencia explícita de pronóstico; no bloquear operaciones críticas de inventario por un problema de IA.
- Logs sin secretos, métricas, trazabilidad de operaciones y claves de idempotencia. Ante fallo parcial de BD, revertir transacción.

## 8. Política de documentación para el estudiante

Cada entrega de Codex debe incluir: objetivo, conceptos nuevos explicados en español sencillo, archivos y fragmentos relevantes, por qué se implementó así, comandos de ejecución y pruebas, resultado observado, dudas justificadas y siguiente bloque. Preferir código sencillo y comentado a abstracciones excesivas. Nunca declarar «funciona» sin mostrar pruebas ejecutadas.

## 9. Condiciones para cierre de V1

- Todos los casos **críticos** de `CRITERIOS_ACEPTACION.md` implementados y ejecutados; fallas documentadas y corregidas.
- Dos modelos predictivos y módulo de reconocimiento de patrones **propios**, sin dependencias que hagan el aprendizaje en su lugar; entrenamiento reproducible y métrica por horizonte.
- Demostración integral con un pedido externo parcial/atrasado, plan/BOM, ajustes, recomendación, alerta y corrección autorizada.
- Android y escritorio pueden ver las mismas decisiones persistidas por FastAPI; RBAC impide acciones indebidas.
- Documentar parámetros técnicos todavía configurables y límites de validez de pronósticos, P80 provisional y horizonte 90 días.

**No supone que el proyecto ya esté programado.** Este documento organiza y restringe el desarrollo futuro de Codex.
