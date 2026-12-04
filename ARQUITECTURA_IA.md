# Arquitectura de IA propia — reconocimiento de patrones y pronóstico

**Versión:** 1.0 · **Fecha:** 19 de noviembre de 2026  
**Prioridad académica:** **OBLIGATORIA**. La inteligencia artificial se implementará por el equipo mediante algoritmos propios en Python; no se reemplazará por bibliotecas predictivas ya listas ni servicios externos.

**Revisión local:** 22 de noviembre de 2026; [decisiones ratificadas](docs/DECISIONES.md). Identificar y justificar los algoritmos candidatos, comparar los dos modelos propios y baselines con los mismos datos temporales, y conservar evidencia aunque la IA no gane.

## 1. Objetivo y separación de responsabilidades

**El módulo de IA aprende patrones y predice demanda**. El motor de abastecimiento, por separado, utiliza esas predicciones para simular existencias y recomendar compras. La lista de materiales (BOM) traduce demanda de productos en demanda de insumos.

1. Pronosticar demanda **total** de cada uno de los seis productos terminados.
2. Pronosticar consumo **directo** de materiales (mantenimiento/otros) sin contar salidas ligadas a producción.
3. Reconocer tendencias de aumento, disminución, estabilidad, patrones periódicos y anomalías.
4. Producir predicciones diarias hasta **90 días**, con trazabilidad de método y evaluación.
5. Conciliar con producción conocida por producto y **día local**: `max(pronóstico total diario, planes confirmados del mismo producto y día)`; no duplicar planes, BOM ni salidas reales. La parte adicional no cambia de fecha.
6. Utilizar respaldo explícito si el modelo no es válido, faltan datos o falla entrenamiento.

### Esquema

```mermaid
flowchart TD
    A[Datos simulados: demanda real, consumo atendido, planes, BOM] --> B[Control de calidad y series temporales]
    B --> C[Características + detector de patrones propio]
    C --> D[Regresión múltiple propia por gradiente]
    C --> E[Árbol de regresión propio]
    D --> F[Validación temporal y comparación]
    E --> F
    F --> G[Modelo validado y pronóstico diario]
    G --> H[Conciliación producción y BOM]
    H --> I[Motor diario de abastecimiento]
```

## 2. Restricciones tecnológicas

**Permitido:** Python estándar, NumPy para álgebra/matrices, Pandas para ETL, Matplotlib para gráficos, FastAPI para servir resultados y PostgreSQL para persistencia. También herramientas de prueba, empaquetado y calendario.

**Prohibido como sustituto del núcleo:** `sklearn.linear_model`, `sklearn.tree`, `RandomForestRegressor`, estimadores `fit/predict` preprogramados, Prophet, bibliotecas AutoML, modelos descargados/preentrenados y APIs externas de IA. No usar una llamada de librería como implementación de regresión, árbol o detección de patrones. Puede consultarse documentación teórica, pero el algoritmo, ajuste, predicción y evaluación principal deben estar escritos aquí.

**Auditoría:** los módulos tendrán nombres y métodos propios (`fit`, `predict` permitidos **en nuestras clases**), pruebas unitarias, fórmulas, comentarios explicativos y documentación de decisiones. Los métodos estadísticos tradicionales de respaldo también tendrán implementación propia sencilla.

## 3. Datos y prevención de filtración temporal

- **Universo simulado**: 24 meses de datos diarios, 6 productos terminados, 30 insumos, BOM versionadas y planes, pedidos externos, recepciones, atrasos, existencias, demanda atendida/insatisfecha, consumo directo, ajustes y eventos anómalos.
- **Reproducibilidad**: semilla fija y versión del generador. Registrar la demanda verdadera del simulador y los días con stockout; no convertir `salidas=0` durante un stockout en demanda nula.
- Inventario físico simulado solo de materiales. Producción habitual lunes a viernes con planes explícitos permitidos en fin de semana; esto no implica eliminar días del historial ni imponer demanda comercial cero. Plazos y cobertura en días naturales.
- **Calidad**: distinguir cero real, dato ausente, devoluciones, ajuste y demanda censurada. Validar no negativos en cantidades de demanda/consumo, integridad cronológica y referencias a material/producto/versión BOM.
- **Características candidatas**: rezagos de 1/7/14/28 días, medias y desviaciones móviles, día de semana, mes, patrón estacional, tendencias, cantidades **de planes conocidas en la fecha de corte**, indicadores de anomalía. Nunca construir una característica con una observación futura que no existía al pronosticar.
- **Normalización**: estimar medias/desviaciones **solo en entrenamiento**, persistirlas y aplicarlas a validación/test sin recalcular con sus etiquetas.
- **Escisión inicial orientativa**: 16 meses entrenamiento, 5 meses validación temporal, 3 meses prueba final; durante validación, usar ventanas rodantes con fechas de corte crecientes y no mezclar cronología.
- Si un material no tiene datos suficientes, no forzar un modelo; activar respaldo documentado.

## 4. Algoritmo propio 1: regresión múltiple con descenso del gradiente

Para características `X ∈ R^(n×p)` y pesos `w ∈ R^p`, con intercepto `b`:

```text
ŷ = X @ w + b
error = ŷ - y
MSE = mean(error²)
grad_w = (2/n) * X.T @ error
grad_b = (2/n) * sum(error)
w = w - learning_rate * grad_w
b = b - learning_rate * grad_b
```

**Programar directamente:** inicialización reproducible; normalización de entradas; entrenamiento por épocas; gradientes analíticos; verificación opcional por diferencias finitas; historial de pérdida; parada por tolerancia o máximo de épocas; manejo de `NaN`, divergencia, falta de muestras y tasa de aprendizaje configurable. No proyectar demanda negativa: aplicar a la salida una corrección no negativa documentada y comprobar el sesgo que introduce.

**Validaciones:** pérdida disminuye en datos sintéticos lineales; parámetros recuperan aproximadamente una relación conocida; modelo entrenado no modifica pesos al predecir; serialización/recarga produce la misma predicción.

## 5. Algoritmo propio 2: árbol de regresión

**Programar directamente:**

1. Por cada característica, proponer umbrales válidos utilizando valores del conjunto de entrenamiento.
2. Dividir ejemplos izquierda/derecha y medir pérdida conjunta, por ejemplo SSE (`sum((y - mean(y))²)` en cada hoja).
3. Escoger división que más reduzca la pérdida, respetando mínimo de muestras y profundidad máxima.
4. Repetir recursivamente; cada hoja devuelve media (o mediana si se decide y documenta) de sus objetivos de entrenamiento.
5. En predicción, recorrer los nodos construidos para cada registro.

Parámetros iniciales **técnicos** a ajustar con validación: `max_depth`, `min_samples_split`, `min_samples_leaf`, `min_gain`. Evitar divisiones vacías, errores por datos constantes o valores faltantes. Guardar estructura serializable, umbrales, características, cantidades de muestras y pérdidas.

**Limitación conocida**: un árbol con hojas constantes no extrapola automáticamente tendencias crecientes más allá de los valores de entrenamiento. Evaluarlo rigurosamente frente a regresión y métodos tradicionales, especialmente a 60–90 días.

## 6. Reconocimiento de patrones propio

Un componente separado devuelve etiquetas e indicadores **explicables**, no afirmaciones arbitrarias:

- **Tendencia:** pendiente ajustada por mínimos cuadrados programados por el equipo, comparada con escala/ruido reciente; etiquetar creciente, decreciente o aproximadamente estable con umbrales calibrados en simulaciones.
- **Estacionalidad:** comparar autocorrelaciones de rezagos pertinentes (p. ej., 7 días, 28 días, si el historial lo permite) con fórmulas propias; registrar evidencia y no declarar estacionalidad anual concluyente con solo dos ciclos anuales.
- **Anomalía:** desviación robusta respecto de ventana histórica, por ejemplo mediana y desviación absoluta mediana (MAD); cuando MAD=0 usar salida de respaldo explícita. Un pico aislado no implica tendencia permanente.
- **Cambio de régimen:** comparación de medias/pendientes de ventanas anteriores y recientes, evitando utilizar fechas posteriores al corte.
- **Trazabilidad:** guardar indicadores, ventana usada, umbral aplicado, fecha y etiqueta, para explicar al usuario por qué se detectó un patrón.

El detector puede crear variables auxiliares para modelos predictivos, siempre que se calculen sin filtración temporal.

## 7. Horizonte de 90 días y métodos de previsión

Elegir durante implementación una estrategia **propia** de pronóstico multi-paso (recursiva o modelos directos por horizonte), evaluarla frente a la alternativa y documentar la decisión. En pronóstico recursivo, los rezagos futuros deberán provenir de predicciones previas y no de demanda real futura. Producir `forecast_date`, `series_id`, `predicted_qty`, `method`, `model_version`, `training_cutoff`, `quality_status`, `horizon_days` y bandas/errores si están validados.

No extender artificialmente pronósticos más allá de 90 días. Si un material exige cobertura hasta día 105, el motor reportará **15 días sin pronóstico** y cantidad/recomendación **parcial**.

## 8. Métricas de evaluación

En ventanas cronológicas de datos no usados para entrenar:

- `MAE = mean(|ŷ - y|)` en unidad del producto/material.
- `WAPE = sum(|ŷ - y|) / sum(|y|)` si el denominador > 0; si es cero registrar **no definido**, no `0 %` ficticio.
- `sesgo = mean(ŷ - y)`; positivo significa sobreestimación bajo esta convención.
- Comparar con **pronóstico ingenuo** y **promedio móvil** propios, no preconstruidos.
- Evaluar por **horizonte** (7, 30, 60, 90 días), tipo de demanda y escenario (estable, alza, baja, estacional, anomalía, poco historial).
- **Simulación operativa**: días/unidades de demanda sin atender, compras urgentes, inventario excedente; usar mismos escenarios de demanda y entregas para comparar estrategias. Evitar mejoras aparentes debidas a mirar el futuro.

No declarar que IA mejora sistemáticamente sin evidencia: puede elegirse baseline cuando gana o cuando la calidad del modelo es insuficiente. Guardar resultados por serie y fecha.

## 9. Activación, versiones y respaldo

- Programar reentrenamiento **cada domingo** cuando exista nueva información suficiente; la hora **02:00** es sugerencia técnica configurable, no aprobación empresarial formal. Publicar predicción **diaria**; el motor reevalúa al cambiar inventario/planes/pedidos.
- Entrenar una versión nueva fuera del camino de transacciones de inventario. Evaluar; **activar solo si pasa pruebas de integridad y criterios de validación documentados**. No sobrescribir el modelo válido hasta concluir validación.
- Respaldo aprobado: **modelo validado actual → último modelo válido compatible → baseline propio con datos suficientes → estado sin pronóstico confiable**. Si ninguno funciona, conservar demanda confirmada de producción y señalar demanda adicional desconocida.
- Guardar número de versión, fecha de corte, features, hiperparámetros, métricas y hash/artefacto serializado de manera segura. Evitar deserializar artefactos de fuentes no confiables.

## 10. Stock de seguridad y enlace al abastecimiento

Para materiales con >=12 meses válidos y CV mensual <=20 %:

```text
SS_dinamico = 1.28 * sigma_error_diario * sqrt(plazo_entrega_dias)
SS = max(reserva_minima_material, SS_dinamico)
```

El factor `z=1.28` es **confirmado** como valor inicial configurable. Usar errores históricos **fuera de entrenamiento** para `sigma_error_diario`. La fórmula `sqrt(L)` supone errores aproximadamente independientes; comparar su calibración con simulaciones y advertir si el supuesto no se sostiene. Si elegible y no se puede calcular dinámica, usar reserva mínima con aviso; si no elegible, `SS=0`. Si elegible sin ambas fuentes, configuración incompleta.

Si elegible con dinámica calculable pero sin reserva mínima, usar dinámica con advertencia, sin inventar un mínimo. La fórmula del máximo aplica cuando ambas fuentes están disponibles. Si falta plazo, la dinámica dependiente del plazo no es calculable.

La IA no decide comprar ni elegir proveedores. Solo entrega demanda y evidencia; `REGLAS_NEGOCIO.md` define la proyección y el motor de abastecimiento.

## 11. Entregables técnicos verificables

- `ai/models/gradient_regression.py`: código propio, entrenamiento, inferencia, serialización segura.
- `ai/models/regression_tree.py`: código propio de construcción y recorrido.
- `ai/patterns/`: tendencias, estacionalidad, anomalías, pruebas.
- `ai/features/`: ETL y características sin leakage.
- `ai/evaluation/`: backtesting temporal y métricas propias.
- `ai/baselines/`: ingenuo y promedio móvil propios.
- `ai/forecast/`: horizonte diario de 90 días, versiones y fallback.
- `tests/ai/`: pruebas unitarias, sintéticas, regresión, determinismo y fuga temporal.
- Informe comparativo con tablas y errores de escenarios, sin obligar a que ML gane todos los casos.

**Criterio académico de salida:** un revisor puede localizar el código fuente de cada algoritmo, seguir las ecuaciones hasta sus implementaciones, ejecutar sus pruebas y reproducir sus resultados sin internet ni una API de IA.
