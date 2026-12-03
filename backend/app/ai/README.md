# IA propia y preparación de series

## Series y métodos de referencia

[`series.py`](series.py) lee el catálogo temporal del manifiesto y los dos CSV de observaciones. Verifica las huellas, las unidades y que las particiones sean contiguas. El código de entrenamiento parte de las observaciones disponibles al inicio del día de corte. El valor medido de cero es válido. Los registros ausentes o limitados por desabasto quedan fuera de estos primeros cálculos.

[`features.py`](features.py) calcula rezagos de 1, 7, 14 y 28 días y promedios de los últimos 7 y 28 días. Un rezago ausente queda vacío. El promedio se acompaña del número de observaciones válidas.

[`baselines.py`](baselines.py) implementa dos referencias. El método ingenuo repite la última observación válida. El promedio móvil repite la media de las observaciones válidas recientes. La ventana técnica inicial es de 28 días calendario para ambos métodos y el promedio requiere 7 observaciones. Cuando faltan datos suficientes, la respuesta indica que no hay pronóstico confiable. Se admiten de 1 a 90 días y el primer día pronosticado es el día de corte.

Desde `backend`, con el historial de Fase 4 ya generado:

```powershell
py -3.13 -B -m unittest discover -s tests/ai -v
py -3.13 -B -m app.ai.baselines ../simulations/generated/historial-v1-semilla-20261125 --code P01 --horizon 7
```

Pasaron **7 pruebas** de carga, disponibilidad, horizonte y métodos de referencia. Cambiar los datos del mismo día, futuros o publicados tarde no cambia el pronóstico ni sus variables calculadas al corte. Para P01, al 1 de mayo de 2025, la referencia ingenua dio 14 piezas/día y el promedio móvil dio 11.154 piezas/día con 26 observaciones. Estas cifras son pronósticos de referencia. Su error se comparará en la evaluación temporal.

El bloque cubre los controles iniciales de CA-IA-08 y los casos de referencia disponible o insuficiente de CA-IA-12/13. La evaluación de modelos, normalización por entrenamiento y publicación del respaldo corresponden a los siguientes incrementos.

## Regresión lineal múltiple propia

[`gradient_regression.py`](models/gradient_regression.py) calcula directamente la predicción lineal, el error cuadrático medio (MSE) y las derivadas de ese error con respecto a los pesos y al intercepto. En cada iteración resta la tasa de aprendizaje multiplicada por cada derivada. Calcula medias y desviaciones solo con las filas de ajuste y las conserva para inferencia. Una columna constante usa escala 1. La salida de demanda se limita inferiormente a cero y la predicción lineal cruda queda disponible para evaluar el efecto de ese límite.

Los parámetros técnicos iniciales son tasa de 0.05, hasta 1 200 actualizaciones y tolerancia de gradiente de `1e-7`. El resultado informa si alcanzó la tolerancia y conserva el historial de pérdida. El modelo se puede guardar y volver a cargar como datos JSON versionados.

La suite `py -3.13 -B -m unittest discover -s tests/ai -v` obtuvo **14 pruebas aprobadas**. La regresión recuperó la ecuación sintética `y = 20 + 2×x₁ − 3×x₂`. Los gradientes analíticos coincidieron con aproximaciones por diferencias finitas. También se verificaron la recarga del modelo, el manejo de columnas constantes y el rechazo ante una tasa que aumenta la pérdida. Con P01 y 316 filas completas anteriores al 1 de mayo de 2025, el MSE de entrenamiento bajó de 123.579114 a 2.014541. El ajuste llegó al límite de 1 200 actualizaciones sin alcanzar la tolerancia. La comparación fuera de muestra queda para la evaluación temporal.

## Árbol de regresión propio

[`regression_tree.py`](models/regression_tree.py) ordena las muestras por cada variable y prueba cortes entre valores distintos. Compara la suma de cuadrados respecto de la media de cada rama (SSE) y elige el corte válido con la menor pérdida conjunta. Se usan sumas acumuladas desde ambos extremos para calcular la pérdida sin volver a recorrer las dos ramas por cada corte. Las hojas predicen el promedio de sus muestras. En una predicción se recorre una sola rama por nodo.

La configuración técnica inicial usa profundidad 5, al menos 16 muestras para considerar un corte, 8 muestras por hoja y una ganancia mínima de `1e-9`. Es un árbol de hojas constantes. Su capacidad para proyectar tendencias largas debe medirse durante la evaluación temporal.

La suite de `tests/ai` obtuvo **21 pruebas aprobadas**. El caso CA-IA-05 comprobó que el árbol separó grupos de demanda 3 y 12 y dio la predicción esperada en cada rama. Las demás pruebas compararon los cortes con un cálculo directo del SSE, verificaron límites de crecimiento, repeticiones, valores adyacentes y relectura en JSON. Con las mismas 316 filas de entrenamiento de P01, el primer corte separó lunes a viernes del fin de semana. El MSE de entrenamiento fue 1.522708, frente a 6.103699 con una sola hoja. La comparación entre modelos y referencias se hará con datos fuera de muestra.

## Detección propia de patrones

[`patterns.py`](patterns.py) analiza las observaciones completas disponibles al corte y registra ventanas, umbrales y tamaño de muestra. Los parámetros son técnicos e iniciales.

- **Tendencia.** Ajusta una recta por mínimos cuadrados a medianas semanales de los últimos 168 días. Las medianas reducen el peso de picos aislados. El cambio relativo estimado debe superar el 15 % para marcar subida o bajada.
- **Estacionalidad.** Calcula correlación de Pearson por pares de días a 7 y 28 días, con al menos 28 pares y umbral 0.60. Si ambos pasan, devuelve el menor período. Con este análisis pueden detectarse ciclos semanales y de 28 días. Su alcance no incluye una conclusión sobre estacionalidad anual.
- **Anomalía.** Compara la última observación diaria con hasta ocho observaciones previas del mismo día de la semana. Usa mediana y desviación absoluta mediana (MAD), con umbral 3.5. Si MAD es cero, usa una diferencia absoluta mayor que el 20 % del nivel típico y que dos incrementos de la unidad.
- **Cambio de nivel.** Compara las medianas de dos ventanas consecutivas de 28 días. Etiqueta un posible cambio si su magnitud supera el umbral relativo inicial del 30 %, la dispersión robusta y un mínimo por unidad.

La suite `py -3.13 -B -m unittest discover -s tests/ai -v` obtuvo **28 pruebas aprobadas**. Se verificaron CA-IA-06/07, la exclusión de datos futuros y censurados y la respuesta ante historial insuficiente. En el historial simulado, al 1 de mayo de 2025, P01 resultó estable, P02 creciente y P03 decreciente. El detector marcó los cuatro picos programados de P05. En los tres casos con historial suficiente, la tendencia permaneció estable. Estas comprobaciones describen escenarios simulados. La tasa de falsas alarmas y el valor predictivo se evaluarán aparte si se usan estas señales en los pronósticos.

## Evaluación cronológica

[`forecasting.py`](forecasting.py) ajusta ambos modelos por serie. El pronóstico recursivo alimenta cada día futuro con las predicciones anteriores. El directo ajusta un modelo que recibe el horizonte como variable y conserva fijo el historial del corte. Usa anclas cada tres días y etiquetas de los horizontes 1, 7, 14, 30, 60 y 90 durante entrenamiento. Ambos enfoques producen hasta 90 días y usan solo etiquetas conocidas en el momento del ajuste.

Los parámetros iniciales exigen 60 filas de ajuste y al menos 7 observaciones válidas en los 28 días de historia de cada fila de entrada. Un rezago ausente se estima con el promedio válido de esa ventana. La regresión en esta comparación usa tasa 0.04 y hasta 160 actualizaciones por corte. Son parámetros técnicos para este ensayo.

[`evaluation.py`](evaluation.py) comparó las dos referencias y las dos estrategias de cada modelo en **36 series**. Mayo, junio y julio de 2025 fueron cortes de validación. Para cada serie se eligió el menor MAE promedio de los horizontes 7, 30, 60 y 90 con cobertura completa de esos cortes. En empate exacto se prefiere una referencia más simple. Se usó el 1 de octubre para la prueba final. La verdad simulada se usa exclusivamente para puntuar. WAPE queda indefinido cuando la suma real es cero.

| Producto | Método elegido en validación | Error absoluto día 7 | Día 30 | Día 60 | Día 90 |
|---|---|---:|---:|---:|---:|
| P01 | Árbol directo | 1.920 | 1.036 | 1.781 | 3.222 |
| P02 | Árbol directo | 0.383 | 2.383 | 2.958 | 3.383 |
| P03 | Regresión directa | 2.769 | 1.694 | 1.983 | 0.581 |
| P04 | Árbol recursivo | 3.071 | 5.562 | 4.263 | 6.071 |
| P05 | Árbol recursivo | 2.271 | 1.857 | 0.286 | 0.729 |
| P06 | Último valor | 0 | 0 | 0 | 0 |

Cada celda de prueba final representa una sola fecha pronosticada por horizonte y se expresa en piezas. El resultado cero de P06 se refiere a esas cuatro fechas y no caracteriza toda la demanda intermitente. En validación fueron elegidas 25 referencias y 11 combinaciones de modelo propio y estrategia. Veinte materiales se simularon sin demanda directa durante todo el período. Se puntúan por separado de los productos y el informe conserva sus unidades y sus WAPE indefinidos.

Desde `backend`, la suite `py -3.13 -B -m unittest discover -s tests/ai -v` obtuvo **34 pruebas aprobadas**. Para reproducir el informe, elige un nombre de salida nuevo:

```powershell
py -3.13 -B -m app.ai.evaluation ../simulations/generated/historial-v1-semilla-20261125 --output ../simulations/generated/evaluacion-fase5-copia.json
```

Se guardó el [informe local completo](../../../simulations/generated/evaluacion-fase5-v2.json), incluyendo MAE, WAPE y sesgo de cada método. La versión 2 agrega huellas del historial y versión de las variables. Los archivos generados están excluidos de Git.

## Versiones, respaldo y cierre de Fase 5

[`registry.py`](registry.py) verifica la relación del informe con el historial, comprueba la selección por MAE en validación y guarda versiones JSON con huella, método, variables, período de ajuste y métricas. Después de la evaluación final, los modelos publicables se reajustaron con los datos disponibles al 1 de enero de 2026 para la demostración local. Los resultados de prueba de octubre conservan su corte histórico. Se guardaron 11 modelos propios y 25 elecciones de referencia. Al repetir la publicación, los 36 registros conservaron sus huellas.

Al solicitar un pronóstico intenta primero la versión validada más reciente que ya existía al corte, luego una anterior compatible, luego una referencia disponible. Si no hay datos útiles devuelve `unavailable` y deja la cantidad vacía. Las pruebas simulan una versión dañada, una incompatible y una futura. La capa de pronóstico devuelve fecha, horizonte, unidad, corte y estado de calidad. Este registro se opera localmente por consola. La programación semanal del trabajo y su hora quedan para la integración de los trabajos programados.

[`operational.py`](operational.py) probó siete estrategias con el mismo stock inicial y las mismas entregas ficticias del 1 al 30 de octubre de 2025. La comparación aísla el pronóstico de demanda total y su traducción por BOM, más la demanda directa. Cada estrategia genera una sola entrega hipotética al final del día 7 a partir del pronóstico y el saldo al corte. El ensayo mantiene disponible el resultado de las entregas históricas únicamente cuando ocurre su fecha y mide faltantes, días con faltantes y stock sobrante al cierre. La conciliación con planes confirmados, plazos por material y recomendaciones corresponde a la Fase 6.

| Estrategia | Materiales con faltante | Faltante M18 (pza) | Saldo al cierre M27 (pza) |
|---|---:|---:|---:|
| Último valor | 3 | 0 | 14 921 |
| Promedio móvil | 3 | 0 | 13 158 |
| Árbol directo para todas las series | 5 | 61 | 13 274 |
| Método elegido para cada serie | 3 | 0 | 12 997 |

Los valores corresponden a un escenario controlado. El método elegido por serie dejó menos tornillos M6 al cierre que las referencias, con los mismos tres materiales afectados por faltantes. El árbol directo aplicado a todas las series dejó 61 protectores M18 sin atender en cinco días. El [informe de ensayo](../../../simulations/generated/ensayo-inventario-fase5-v1.json) conserva resultados por material y unidad para los siete métodos.

**Pruebas de cierre.** Pasaron 43 pruebas de IA en Python 3.13. La comprobación de consola produjo 90 días de pronóstico validado para P01 y el respaldo por promedio móvil para el consumo directo de M27. La Fase 5 se verificó con las pruebas del núcleo, la evaluación cronológica de 36 series y el ensayo de inventario. La suite de integración de las rutas de la API corresponde a la última ejecución de Fase 3. Los módulos de este cierre se ejecutan fuera de las rutas de la API.

Desde `backend`, estos comandos reproducen la comprobación sobre el registro generado:

```powershell
py -3.13 -B -m unittest discover -s tests/ai
py -3.13 -B -m app.ai.registry forecast ../simulations/generated/historial-v1-semilla-20261125 ../simulations/generated/modelos-fase5 --series product/P01 --cutoff 2026-01-01 --horizon 90
```

## Reentrenamiento dominical

El servicio opcional de [compose.ai.yaml](../../../compose.ai.yaml) ejecuta el entrenamiento en un proceso independiente. `AI_SUNDAY_TIME` usa el formato `HH:MM` en `America/Mexico_City`, con **02:00** como valor técnico inicial. Un servicio iniciado después de esa hora puede procesar el domingo en curso. Los otros días espera al siguiente domingo.

El directorio indicado por `AI_REVIEWED_HISTORY_DIR` contiene `observations.csv` y se monta en solo lectura. Un responsable debe revisar la procedencia de los datos antes de colocar el archivo en ese directorio. `product` registra demanda observada de productos. `direct` registra demanda directa de materiales, separada de la atribuida a fabricación por BOM. Las cantidades `observed` pueden ser cero. Las filas `missing` o `censored` dejan la cantidad vacía. `available_on` indica cuándo se conoció el dato y debe ser posterior al día observado. Usa el calendario y los códigos de serie del historial revisado. Conserva el inicio de cada serie para que el registro pueda reconocer sus versiones anteriores.

```csv
kind,series_code,unit,day,available_on,quality,observed_quantity
product,TAB-01,pza,2026-11-30,2026-12-01,observed,15
direct,CABLE-01,m,2026-11-30,2026-12-01,censored,
```

Se comparan los modelos propios y las referencias en dos cortes históricos para elegir un candidato. Un tercer corte posterior lo evalúa en los horizontes 7, 30, 60 y 90. Para activar un modelo nuevo, su error absoluto medio debe mejorar el de las referencias disponibles en ese tercer corte y su ajuste final debe poder emitir cantidades finitas y no negativas. Las series con evidencia insuficiente, sin observaciones nuevas desde su última versión válida o con un candidato fallido conservan el registro previo. En caso de interrupción, una ejecución posterior reconoce los archivos del corte ya escritos. PostgreSQL impide que dos trabajadores hagan el mismo trabajo a la vez y el volumen `ai_registry` conserva las versiones y el registro del domingo.

Desde la raíz del repositorio, compila la imagen de la API antes de iniciar el servicio. Si usas la configuración de Firebase para los otros servicios, conserva también ese archivo de Compose en tus comandos habituales.

```powershell
$env:AI_REVIEWED_HISTORY_DIR = 'C:\ruta\al\historial-revisado'
$env:AI_SUNDAY_TIME = '02:00'
docker compose build api
docker compose -f compose.yaml -f compose.ai.yaml up -d --no-deps ai-training
docker compose -f compose.yaml -f compose.ai.yaml logs ai-training
```

El entrenamiento y el almacenamiento de versiones se verificaron en Docker. Una ejecución aislada con 370 observaciones sintéticas entrenó una regresión propia y cargó su artefacto para generar 90 días de pronóstico.

## Publicación diaria

El mismo trabajador puede generar y publicar un corte operativo de hasta 90 días. `AI_DAILY_TIME` usa hora de Ciudad de México y su valor técnico inicial es **06:00**, antes de la evaluación de abastecimiento de las 07:00. Para habilitar este trabajo se requiere `AI_PUBLISHER_USERNAME`, el nombre de una cuenta de Administración activa que se designa como responsable. La auditoría distingue la publicación automática mediante `replenishment.forecast.scheduled`.

El trabajador lee las observaciones revisadas disponibles al corte y verifica que cada código, tipo de serie y unidad corresponda al catálogo activo. Conserva la publicación operativa existente para el mismo día y serie. Si la serie está incluida en el archivo y carece de datos utilizables, publica el estado **sin pronóstico confiable** con cantidades vacías. Una serie omitida en el archivo conserva su publicación anterior hasta que venza. Un archivo ausente deja el trabajo a la espera. Los datos de prácticas y simulación se mantienen fuera del directorio operativo.

Cada ejecución guarda el corte en una transacción de PostgreSQL, junto con la auditoría. La publicación activa la cola existente de reevaluación de abastecimiento. Para habilitarla, establece estas variables antes de iniciar el servicio descrito en la sección anterior.

```powershell
$env:AI_DAILY_TIME = '06:00'
$env:AI_PUBLISHER_USERNAME = 'cuenta_administradora_designada'
```

Se verificaron **64 pruebas y 18 subpruebas** en Docker con el código del repositorio en solo lectura. Las pruebas confirmaron el ciclo de entrenamiento y publicación de un modelo con huella, el cálculo de demanda por BOM más consumo directo en FastAPI, la separación de simulación, el reintento sin duplicados y la reversión del corte al fallar una serie. Los datos sintéticos se procesaron en esquemas temporales. El servicio local queda pendiente de configuración con un historial revisado y una cuenta responsable.

### Ensayo integrado de Fase 9

El 2 de diciembre de 2026 se levantó un proyecto de Compose independiente con API, PostgreSQL, registro de modelos y cuenta administrativa de prueba propios. Se montó un CSV sintético de 746 observaciones en solo lectura. El producto ficticio tenía demanda variable y su BOM consumía 8 tornillos por unidad. La serie directa del material tenía 5 piezas por día.

| Comprobación | Resultado |
|---|---|
| Domingo 29 de noviembre a las 02:00, con reloj controlado | Se validó la regresión propia recursiva del producto. Antes de la hora no entrenó y un segundo intento devolvió `ya_ejecutado`. Para el material constante conservó la referencia. |
| Publicación diaria del 2 de diciembre, con el reloj real de PostgreSQL | El servicio de Compose publicó dos series de 90 días y quedaron dos eventos de auditoría. El segundo intento devolvió `ya_publicado` para ambas series. |
| Consulta autenticada de abastecimiento | En el primer día, FastAPI proyectó aproximadamente 294.27 tornillos de demanda: 36.16 tableros pronosticados multiplicados por 8, más 5 tornillos de consumo directo. La consulta de simulación no devolvió esas publicaciones. |

Para reproducir las comprobaciones de agenda, publicación, trazabilidad y prioridades desde la raíz, con la imagen local de la API actualizada, usa:

~~~powershell
docker compose run --rm --no-deps api pytest -q -p no:cacheprovider tests/test_weekly_training.py tests/test_daily_publication.py tests/replenishment/test_recommendations.py
~~~

Pasaron 18 pruebas y 3 subpruebas. Pytest informó dos avisos, uno del cliente HTTP de pruebas de Starlette y otro de la caché deshabilitada. En la base local habitual siguieron registradas únicamente las dos publicaciones de simulación previas. El proyecto de ensayo se detuvo al terminar. Para usar el trabajador con inventario real se requiere el historial operativo revisado y una cuenta responsable designada.
