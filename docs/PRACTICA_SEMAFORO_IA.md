# Consultar el semáforo y la IA

## Consultar sugerencias en Android o Windows

1. Con la API local y la aplicación actualizadas, inicia sesión con cualquiera de las cuentas de inventario.
2. En **Materiales**, pulsa **Abastecimiento**. La situación actual muestra cuántos números de parte tiene cada color.
3. Pulsa un color y selecciona un número de parte. El detalle muestra el saldo físico actual, la cantidad sugerida, la fecha límite, el plazo de entrega y las advertencias disponibles.

En **Abastecimiento → Historial de reportes**, Administración y Compras pueden abrir un reporte anterior. Allí, el semáforo cuenta los materiales del corte registrado y el detalle conserva la recomendación guardada. Las notificaciones de reportes abren ese mismo historial. Los avisos de riesgo se consultan en **Avisos**.

El historial de trabajo aprobado se usa en el puerto **8000** como insumo operativo para siete materiales y un producto. El archivo local se conserva en `dist/historial-abastecimiento/observations.csv`. El semáforo y las alertas consultan los pronósticos publicados a partir de ese historial.

## Ejercicio 1 de 3. Cambia el saldo y observa la fecha límite

Los escenarios de práctica usan un plazo manual de **2 días**, **3 días de cobertura**, cero demanda para el día en curso y **10 piezas diarias** desde mañana. FastAPI proyecta 30 días. La primera falta ocurre cuando hay demanda que atender y el saldo disponible es insuficiente. La fecha límite se calcula restando al día de la falta los dos días de plazo y un día adicional, porque una entrega prevista se incorpora al final del día.

| Semáforo | Existencia inicial | Primera demanda sin atender | Fecha límite de compra | Cantidad sugerida |
|---|---:|---|---|---:|
| 🔴 Alta | 20 pza | En 3 días | Hoy | 30 pza |
| 🟡 Media | 60 pza | En 7 días | En 4 días | 30 pza |
| 🟢 Preventiva | 110 pza | En 12 días | En 9 días | 30 pza |
| ⚪ Sin prioridad de compra | 400 pza | Ninguna en el horizonte | Sin fecha | 0 pza |
| ⚪ Sin prioridad calculable | 400 pza | Sin datos suficientes | Sin fecha | 0 pza con recomendación parcial |

Los tres casos de compra sugieren la misma cantidad porque los tres cubren 3 días de 10 piezas. Lo que cambia con el saldo es **cuándo** se necesita esa compra. En el último caso, el cero se basa en la demanda conocida y la recomendación advierte que faltan datos. El semáforo expresa prioridad de compra. La alerta de desabasto responde a demanda sin atender.

## Ejercicio 2 de 3. Sigue el pronóstico hasta el material

El caso controlado usa **3 tableros pronosticados**, un plan confirmado de **2 tableros** y una BOM con **8 tornillos por tablero**. El día tiene además **5 tornillos de consumo directo**, fuera de la producción. El cálculo es `(2 × 8) + ((3 − 2) × 8) + 5 = 29`. Se respetan las 2 unidades del plan y el pronóstico aporta solo 1 tablero adicional. La prueba verifica los 29 tornillos en la API y confirma que el pronóstico de prueba queda fuera de la consulta operativa.

## Ejercicio 3 de 3. Entrena un modelo propio y publícalo

La prueba genera **370 días de demanda sintética** con variación semanal y crecimiento gradual. Ejecuta el entrenamiento con un reloj de domingo y comprueba que se valide la **regresión propia con descenso del gradiente**. La estrategia recursiva usa sus pronósticos anteriores para calcular los días siguientes. La publicación debe indicar la fecha de entrenamiento, la huella del modelo y **90 cantidades**. Los 3 tableros del ejercicio anterior son una entrada controlada para entender la fórmula.

## Verificación técnica con PowerShell

Desde la raíz del repositorio, con Docker Desktop abierto y la base local arrancada, ejecuta en PowerShell:

~~~powershell
$backendPath = (Resolve-Path 'backend').Path
docker compose run --rm --no-deps -T --volume "${backendPath}:/app:ro" api pytest -q -s -p no:cacheprovider tests/test_demo_semaforo.py tests/test_replenishment_forecasts.py::test_simulation_is_opt_in_and_product_demand_uses_operational_plan tests/test_daily_publication.py::test_publishes_real_model_from_sunday_training
~~~

La primera prueba imprime los cinco casos con las fechas del día de ejecución en Ciudad de México. Las otras dos verifican las cantidades y el entrenamiento. Cada prueba crea su propio esquema temporal. Los materiales ficticios se consultan durante la prueba. El catálogo que muestran las apps sigue consultando la base habitual.
