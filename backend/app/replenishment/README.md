# Abastecimiento

## Conciliación de demanda

[`demand.py`](demand.py) recibe un horizonte de 1 a 90 días, los planes confirmados y las estimaciones de productos y de uso directo de materiales. Para cada producto y día calcula `total = max(pronóstico, planes confirmados)`. Solo la diferencia positiva sobre lo confirmado usa la BOM vigente al corte. Cada plan conserva su BOM y aporta exclusivamente el material que le queda por consumir.

Las aportaciones guardan su origen, identificador de plan y versión de BOM cuando corresponden. Las cantidades se manejan como decimales. Se conserva la precisión de los pronósticos y el redondeo de compras queda para el cálculo de recomendaciones. Un pronóstico ausente se distingue de un cero. Si falta una BOM para demanda adicional, se conservan las unidades de producto y los materiales se marcan incompletos porque el consumo adicional no se puede atribuir.

Desde `backend` en PowerShell:

```powershell
py -3.13 -B -m unittest discover -s tests/replenishment -v
```

El 27 de noviembre de 2026 pasaron **8 pruebas** de CA-PRO-08/09/10/12, CA-ABS-15/16 y RN-DEM-05. Incluyen BOM histórica y vigente, consumo ya registrado, materiales compartidos, pronóstico ausente y datos de entrada incompatibles. La conciliación es una función de dominio. La integración con el corte de inventario, la proyección de saldos y las rutas de la API corresponden a los siguientes incrementos.

## Corte intradiario y proyección de saldos

D25 y [`demand.py`](demand.py) distinguen lo ya atendido de los pendientes por origen. En un corte intradiario, la porción ya atendida y atribuida se descuenta del pronóstico directo o del adicional de hoy según corresponda. Una parte sin atribuir se marca como incierta. El pendiente de cada plan conserva la deducción de sus propios consumos.

[`projection.py`](projection.py) empieza con el saldo físico al corte. Atiende la demanda con el stock disponible, registra el faltante por separado y agrega las recepciones previstas fiables al final del día. Las partidas atrasadas sin nueva fecha confiable aparecen como excluidas. El primer saldo cero y el primer día con un faltante positivo se reportan por separado. Si un día tiene demanda incompleta, los saldos posteriores también quedan marcados como incompletos.

Pasaron **17 pruebas** mediante el mismo comando de la sección anterior. Entre ellas, con 25 piezas, demanda diaria de 10 y una recepción de 30 al final del día 3, la simulación detectó 5 piezas sin surtir ese día y un saldo de cierre de 30. Se verificó el núcleo de CA-ABS-02/03/06/21 y de D25. El enlace con partidas y movimientos reales, el stock de seguridad, las recomendaciones y las notificaciones quedan para sus bloques respectivos.

## Plazo de entrega y stock de seguridad

[`policy.py`](policy.py) calcula el plazo con la fecha en que se completó cada partida recibida. Desde cinco partidas completas usa el percentil 80 lineal y redondea a días naturales completos hacia arriba. Con menos de cinco, usa el plazo manual del material si existe. La marca provisional para muestras de cinco a nueve entregas es un parámetro técnico. Las partidas parciales, las canceladas y las recepciones posteriores al corte quedan fuera del historial usado por P80.

El stock de seguridad requiere los últimos 12 meses cerrados y consecutivos con consumo válido y CV poblacional de hasta 20 %. Si el material no reúne esa condición, la reserva es cero. Si la reúne, se calcula la reserva dinámica con `1.28 × sigma × raíz(plazo)` y se toma el mayor valor entre la reserva dinámica y el mínimo configurado. Si falta uno de los componentes, se usa el disponible con aviso. Si faltan ambos, la reserva queda sin calcular. El resultado se redondea hacia arriba a la unidad del material.

La desviación de los errores utiliza al menos dos días distintos fuera de muestra, en la unidad del mismo material. La función de cálculo prioriza la emisión válida más reciente para cada día evaluado. El historial recibe evaluaciones de demanda total tras la expansión de BOM y la conciliación. Las fechas y cantidades sin evidencia suficiente conservan la limitación.

Pasaron **26 pruebas** de abastecimiento por el comando de la primera sección. Entre ellas, las cinco entregas de 8, 9, 10, 11 y 12 días dieron P80 de 11.2 y plazo de 12 días. Con un mínimo de 20 y una reserva dinámica de 35, el resultado fue 35. También se verificaron el límite exacto de CV, meses ausentes, respaldo manual y redondeo por unidad. La cobertura adicional, el plazo manual y el mínimo se reciben por material. Los valores que se aplicarán al catálogo local quedan pendientes de configuración.

## Recomendaciones, cobertura y prioridad

[`recommendations.py`](recommendations.py) usa el primer día en que faltaría material o se cruzaría la reserva como fecha de necesidad. La entrega debe llegar al cierre del día anterior. Al retroceder el plazo en días naturales desde ese cierre se obtiene la fecha límite de compra. Para una fecha límite vencida, la simulación considera la llegada viable si se pidiera hoy y reporta los faltantes que ocurrirían antes de disponer de esa entrega, incluidos los del día de llegada.

Para cada día de cobertura, compara el saldo al comienzo de la cobertura, la demanda acumulada y las recepciones que ya estarían disponibles. El mayor déficit frente a la reserva determina la cantidad adicional mínima, redondeada a la unidad del material. Esta comparación evita restar por adelantado una entrega que llega después del consumo. Una cobertura explícita de cero días deja el análisis de riesgos visible y no estima una compra para días adicionales.

La respuesta distingue el riesgo por faltante de la prioridad de compra. Si faltan el plazo, la cobertura o la reserva calculable, conserva los riesgos observables y marca la limitación. Reporta los días concretos de cobertura que quedaron fuera de la proyección. Con los 90 días futuros a partir de mañana y cobertura hasta el día 105, quedan sin respaldo los días 91 a 105. Si la proyección incluye hoy, termina una fecha antes y el conteo usa las fechas realmente disponibles.

Pasaron **35 pruebas** de dominio. Los casos nuevos incluyen cobertura al día siguiente, déficit anterior a la entrega, fecha límite vencida, recepciones intermedias, cantidad mínima, prioridades, horizonte parcial y configuración insuficiente. Quedan las rutas, el registro de revisiones, las asociaciones con pedidos y la aceptación en el entorno local.

## Corte de PostgreSQL y configuración en Swagger

La migración `0014_replenishment_settings` agrega configuración por material. La lectura está disponible para los cuatro roles autenticados. Los cambios de configuración requieren Administración y quedan auditados. Omitir un campo conserva su valor y enviar `null` retira esa configuración. La ficha original del material conserva su unidad. Para D26 se usará la siguiente solicitud en `PATCH /replenishment/materials/{material_id}/settings` sobre `TORNILLO-M6`:

```json
{
  "coverage_days": 7,
  "manual_lead_days": 3,
  "minimum_stock": "20",
  "reason": "Configuración de práctica aprobada para tornillos M6"
}
```

Las consultas `GET /replenishment/demand`, `GET /replenishment/projections/{material_id}` y `GET /replenishment/recommendations` leen un corte consistente en PostgreSQL. Utilizan saldos físicos, consumos de planes, pedidos activados e historial de partidas completamente recibidas. Los planes vencidos se señalan por separado sin cambiarles la fecha. Las reposiciones sin fecha quedan visibles como excluidas. Los resultados muestran los hechos disponibles y señalan demanda incompleta.

El comando `docker compose run --rm --build api pytest -q tests/test_replenishment_api.py tests/test_foundation.py tests/replenishment` obtuvo **46 pruebas y 14 subpruebas aprobadas** en esquemas de prueba de PostgreSQL. Se verificó la migración, los permisos y un corte en el que una recepción parcial de 40 y una salida de 6 producen 34 de stock. El saldo pendiente de la compra es de 60 y se agrega al cierre de su fecha prevista.

La migración `0014_replenishment_settings` quedó aplicada con autorización del usuario. `/health` confirmó el estado correcto de la API y PostgreSQL. Swagger respondió con HTTP 200 y OpenAPI mostró las cuatro rutas.

### Práctica local completada

1. Se guardó D26 para `TORNILLO-M6` con 7 días de cobertura, 3 días de plazo manual y 20 piezas de mínimo configurado. El factor efectivo quedó en 1.28.
2. Con corte local del 29 de noviembre de 2026, la proyección partió de 198 piezas. El plan del día 30 aportó 8 piezas de demanda pendiente y el saldo proyectado quedó en 190. El indicador `complete` se mantuvo en `false`.
3. La consulta de recomendaciones respondió con HTTP 200 tras renovar la autorización de Swagger. Devolvió `status: partial`, `quantity: "0"` y `lead.days: 3`. La cantidad corresponde a los datos disponibles en ese corte. Queda pendiente incorporar el pronóstico al catálogo local y completar la gestión de recomendaciones.

## Publicación de pronósticos

La migración `0015_forecast_publications` conserva publicaciones inmutables por producto o material. Administración publica mediante `POST /replenishment/forecasts`. El identificador debe ser nuevo para cada publicación. Repetir los mismos datos e identificador devuelve la publicación existente. El [adaptador](forecasts.py) puede preparar el cuerpo directamente desde los resultados diarios del pronosticador Python. La serie se asocia explícitamente con el UUID de catálogo que le corresponde.

Las cantidades comienzan en `cutoff_on` y avanzan un día por elemento. Un valor `null` representa un día sin pronóstico. La publicación más reciente para cada serie sustituye el tramo previo y sus días sin estimación permanecen explícitos. La proyección devuelve las publicaciones empleadas, el método y los cortes de entrenamiento y pronóstico cuando corresponda.

La consulta predeterminada usa el origen `operational`. En la práctica se usará `forecast_source=simulation`. Ese parámetro combina el escenario ficticio con los planes y saldos del corte elegido para mostrar un resultado hipotético. El cuerpo manual de la práctica debe usar `source: "simulation"`, `quality: "simulated"` y `method: "scenario"`. El historial ficticio de entrenamiento termina en 2025 y su pronóstico exportado no cubre el corte local de noviembre de 2026. Ambas fechas se conservan al consultar o publicar.

La suite dirigida a IA, migraciones y abastecimiento en PostgreSQL obtuvo **92 pruebas y 32 subpruebas aprobadas**. Con una BOM de 8 piezas, el plan para 2 productos y el pronóstico para 3 produjeron una necesidad de 24 piezas. Al sumar 5 de pronóstico directo se obtuvieron 29. La consulta operativa del mismo corte mostró 16 por el plan y ausencia de pronóstico operativo.

Con autorización del usuario se aplicó `0015_forecast_publications`. Alembic la reportó como revisión activa, `/health` confirmó la API y PostgreSQL y Swagger mostró la publicación y el selector de origen.

El usuario completó las cuatro pruebas locales. Publicó un escenario para tres tableros y cinco tornillos de uso directo el 30 de noviembre de 2026. La proyección operativa de ese día mostró ocho tornillos pendientes del plan. Con `forecast_source=simulation`, se confirmó un saldo de apertura de 198 y una demanda de 23 piezas. La demanda simulada incluye 8 pendientes del plan, 10 del tablero adicional y 5 de uso directo.

## Seguimiento de recomendaciones y compras

La migración `0016_replenishment_tracking` agrega casos de seguimiento, eventos inmutables y vínculos a partidas de pedidos externos. El caso se conserva por material y horizonte. La primera revisión requiere una cantidad operativa positiva. Revisiones posteriores guardan el resultado del corte y los identificadores de las publicaciones empleadas, incluso si cambió la necesidad. Los escenarios de simulación se consultan en la proyección y quedan fuera de este flujo operativo.

Administración y Compras pueden registrar revisiones, vincular partidas y posponer, descartar o retomar un caso. Las tres operaciones requieren motivo y un UUID en `Idempotency-Key`; repetir la misma solicitud y clave devuelve el evento original. Los cuatro roles autenticados pueden consultar el caso y su historial. Las rutas figuran en Swagger bajo **Seguimiento de abastecimiento**.

Cada partida vinculada debe ser de un pedido activado y del mismo material. Puede vincularse una vez, por la cantidad vigente que se quiera atribuir a ese caso. El detalle muestra la cantidad vinculada originalmente, la cantidad gestionada que sigue vigente y la cantidad recibida. `Gestionada` indica que hay compra vinculada vigente y que el corte operativo actual determinó que no hace falta comprar más. Un cero parcial mantiene visible la incertidumbre. Solo la confirmación física actualiza las existencias.

Ejemplo de la prueba automatizada. Para una necesidad de 100 piezas, al registrar y vincular 40 que llegan a tiempo quedan 60 recomendadas. Un segundo pedido por 60 completa la gestión y el stock sigue en 0. Al recibir físicamente 10, el stock sube a 10 y las otras 90 siguen previstas. Si se cancelan las 60 del segundo pedido, vuelven a recomendarse 60. La proyección ya incluye los pedidos pendientes con fecha fiable y el stock físico, por lo que el seguimiento muestra su cantidad calculada sin descontar de nuevo los vínculos.

Las pruebas dirigidas en contenedores y esquemas temporales de PostgreSQL obtuvieron **94 pruebas y 32 subpruebas aprobadas**. La suite completa con `docker compose run --rm api pytest -q` obtuvo **373 pruebas y 32 subpruebas aprobadas**, con un aviso de deprecación de Starlette TestClient.

Con autorización del usuario se aplicó `0016_replenishment_tracking` al reiniciar la API local. Alembic confirmó la revisión activa, `/health` devolvió `{"status":"ok","database":"ok"}` y Swagger respondió con HTTP 200. OpenAPI incluyó las seis rutas de seguimiento.

En la práctica local, la consulta autenticada de casos devolvió HTTP 200. La recomendación operativa de `TORNILLO-M6` con horizonte de 30 días devolvió `status: partial` y `quantity: "0"`. El corte conserva la advertencia por datos incompletos y queda sin una cantidad positiva para iniciar un caso. El flujo completo con una necesidad positiva y pedidos vinculados se verificó en la suite automatizada.

## Historial para el stock de seguridad

La migración `0017_material_history` habilita la publicación de historial revisado mediante `POST /replenishment/materials/{material_id}/history`. Administración registra un mes cerrado con una referencia a la fuente y un dato por día natural. Un día observado puede tener un total igual a cero. Un día faltante o censurado se marca como tal y deja el mes incompleto. Las salidas físicas aisladas no bastan para certificar que se atendió toda la demanda. Los datos de simulación de la práctica no alimentan el historial operativo.

Si hay evaluación, la publicación incluye una referencia al resultado fuera de muestra. Cada estimación identifica fecha de emisión y último día de entrenamiento. Debe representar la demanda total del material tras conciliar planes y pronósticos y expandir las BOM pertinentes, en la misma unidad de lo observado. La API valida la coherencia del calendario y las unidades. La fuente revisada debe acreditar la composición y el entrenamiento temporal de la estimación. Las correcciones se publican con un identificador nuevo y conservan la versión anterior, enlazada en auditoría.

El corte usa los 12 meses cerrados más recientes para el coeficiente de variación y los errores evaluados de ese mismo periodo. Con dos errores válidos, el ejemplo de prueba obtiene una desviación de 30 piezas. Con plazo de 4 días, el término dinámico es `1.28 × 30 × √4 = 76.8`; al aplicar el máximo frente al mínimo de 20 y redondear, la reserva es de 77 piezas. La raíz del plazo aproxima errores diarios independientes y puede subestimar o sobreestimar la reserva si los errores consecutivos están correlacionados. Este ejemplo verifica el cálculo. La calibración requiere observaciones y evaluaciones suficientes.

La suite dirigida a historial, API, migraciones, abastecimiento e IA en Docker obtuvo **96 pruebas y 32 subpruebas aprobadas** en esquemas de prueba de PostgreSQL. La prueba de integración verificó la reserva de 0 piezas con 11 meses, 20 con 12 meses sin errores evaluables, 77 con dos errores válidos y 0 al corregir uno de los días a censurado.

Con autorización se aplicó la migración `0017_material_history` en el entorno local. Alembic confirmó la revisión activa, `/health` devolvió `{"status":"ok","database":"ok"}` y OpenAPI mostró la nueva ruta de publicación.

En Swagger, con fecha local del 29 de noviembre de 2026, el usuario confirmó que `TORNILLO-M6` reporta `eligible: false`, `eligibility_reason: "incomplete_months"`, `monthly_cv: null`, reserva de 0 piezas y mínimo configurado de 20. La recomendación se conserva como parcial y avisa `incomplete_demand`. Durante esta comprobación solo se consultaron los datos del entorno local.

En una simulación de errores de ocho días, se calculó la desviación poblacional de las sumas por bloques de dos días. Las tres secuencias tienen una desviación diaria de 10 piezas, por lo que la fórmula aproxima 14.14 piezas en dos días. La desviación simulada fue 14.14 para `[10,-10,-10,-10,10,10,-10,10]`, 20 para `[10,10,-10,-10,10,10,-10,-10]` y 0 para `[10,-10,10,-10,10,-10,10,-10]`. El contraste muestra cómo cambia el error acumulado con la relación entre días. La calibración del nivel de servicio requiere un historial representativo.

## Aceptación integrada de Fase 6

| Criterios de salida | Evidencia |
|---|---|
| Conciliación diaria y trazabilidad de BOM | [Pruebas de demanda](../../tests/replenishment/test_demand.py) y [publicaciones](../../tests/test_replenishment_forecasts.py). La práctica separó 8 piezas de demanda confirmada de las 23 del escenario. |
| Recepciones al cierre, suministro tardío y faltante separado | [Pruebas de proyección](../../tests/replenishment/test_projection.py) y [corte de PostgreSQL](../../tests/test_replenishment_api.py). Una recepción de fin de día aporta al saldo después del consumo y del faltante de ese día. |
| Plazo, reserva y publicación de evidencia histórica | [Pruebas de política](../../tests/replenishment/test_policy.py), [historial por material](../../tests/test_replenishment_history.py) y consulta de reserva en Swagger local. |
| Horizonte de 90 días, cobertura parcial y prioridades | [Pruebas de recomendaciones](../../tests/replenishment/test_recommendations.py). Una necesidad de 105 días reporta 15 fuera de cobertura. Las prioridades usan el límite de compra y el indicador de riesgo se calcula por separado. |
| Seguimiento y recepción física | [Pruebas de seguimiento](../../tests/test_replenishment_tracking.py). El pedido vinculado reduce la compra pendiente, la recepción actualiza el stock y la cancelación reabre la necesidad. |

El corte local de demostración todavía carece de pronóstico operativo e historial suficiente para calcular una reserva positiva. Los escenarios de compra y de reserva positiva se comprobaron en esquemas de prueba. La entrega de avisos y la gestión de incidentes corresponden a la Fase 7.

Resultado de cierre con `docker compose run --rm api pytest -q`: **375 pruebas y 32 subpruebas aprobadas**. La suite mostró un aviso de deprecación de Starlette TestClient. La aceptación local se verificó con la migración `0017_material_history` activa.
