# Simulación y datos ficticios

La Fase 4 generará 24 meses de historia diaria con 6 productos y 30 materiales. El usuario aprobó el catálogo y el período (D24). La semilla técnica inicial es `20261125`. Cada generación registrará su semilla, período y versión para poder repetirla.

## Catálogo ficticio aprobado

Los códigos M01–M30 identifican los materiales de la simulación. Las cantidades de las recetas corresponden a una unidad de producto.

| Grupo | Materiales y unidad base |
|---|---|
| Estructuras | M01 gabinete compacto (pza), M02 gabinete mediano (pza), M03 gabinete industrial (pza), M04 riel DIN (m), M05 canaleta ranurada (m), M06 placa de montaje (pza) |
| Conductores | M07 cable de potencia (m), M08 cable de control (m), M09 cable de tierra (m), M10 barra de cobre (kg), M11 terminal de anillo (pza), M12 puntera para cable (pza) |
| Protección | M13 interruptor unipolar (pza), M14 interruptor tripolar (pza), M15 interruptor diferencial (pza), M16 fusible (pza), M17 portafusible (pza), M18 protector de sobretensión (pza) |
| Control | M19 contactor (pza), M20 relé térmico (pza), M21 fuente de 24 V (pza), M22 relevador auxiliar (pza), M23 pulsador (pza), M24 piloto LED (pza) |
| Ensamble | M25 bornera (pza), M26 bornera de tierra (pza), M27 tornillo M6 (pza), M28 arandela M6 (pza), M29 prensaestopa (pza), M30 etiqueta identificadora (pza) |

| Producto | Patrón principal para la práctica | BOM inicial aprobada |
|---|---|---|
| P01 Tablero de distribución compacto | Estable, con variación normal | M01×1, M04×0.4, M05×0.5, M07×2, M09×0.5, M13×4, M15×1, M25×6, M27×8, M30×4 |
| P02 Tablero de control industrial | Creciente | M03×1, M04×1.2, M05×1.5, M06×1, M08×5, M12×12, M14×1, M21×1, M22×3, M25×10, M27×12 |
| P03 Arrancador de motor | Decreciente | M02×1, M04×0.5, M07×3, M11×6, M14×1, M19×1, M20×1, M23×2, M24×2, M27×8 |
| P04 Caja de protección contra sobretensión | Estacional | M01×1, M04×0.3, M09×1, M10×0.2, M16×3, M17×3, M18×1, M26×2, M28×4, M29×2 |
| P05 Módulo de mando y señalización | Picos aislados | M02×1, M05×0.5, M08×2, M12×8, M21×1, M22×2, M23×3, M24×3, M29×2, M30×6 |
| P06 Caja de conexiones para campo | Demanda intermitente, con días de cero real | M01×1, M04×0.3, M09×0.6, M11×4, M25×8, M26×2, M27×6, M28×6, M29×4, M30×4 |

Como caso de control, P01 tendrá una BOM v2 que cambia M27 de 8 a 10 tornillos a partir del inicio del segundo año. Los planes que ya tenían la v1 conservarán esa versión. M27 y otros materiales se comparten entre varios productos para comprobar que el cálculo acumule correctamente sus necesidades.

## Historial aprobado y escenarios previstos

- Período fijo del 1 de enero de 2024 al 31 de diciembre de 2025, inclusive. Son 731 días, incluido el 29 de febrero de 2024.
- Demanda comercial diaria y planes principalmente entre semana, con al menos un plan explícito en sábado. Los planes y los productos terminados se registran sin crear stock físico de producto terminado.
- Consumo directo separado del consumo vinculado a fabricación, movimientos de apertura y ajustes identificados, pedidos con atrasos y recepciones parciales.
- Casos controlados de demanda positiva bajo agotamiento y días de cero real diferenciados de días con observación ausente. La demanda verdadera que genera el simulador se conserva para comprobar esos casos, con acceso separado de los datos de entrada que verán los modelos.
- Pruebas previstas de reproducibilidad, trazabilidad de BOM, consistencia de saldos y producción, y separación de faltantes, observaciones ausentes y ceros reales.

Se conservarán por separado demanda solicitada, consumo atendido, demanda insatisfecha, ajustes, planes, BOM y entregas. Stock físico solo de materiales. Producción habitual lunes a viernes y planes explícitos posibles en fin de semana; días sin actividad no se confunden con datos ausentes. Los datos y modelos no usarán información futura durante evaluación.

`generated/` queda reservado para resultados regenerables ignorados por Git. El código del generador y muestras pequeñas aprobadas podrán versionarse. Los datos de esta fase serán ficticios y se generarán en un espacio separado del entorno de práctica. Ver [arquitectura de IA](../ARQUITECTURA_IA.md) y [criterios de aceptación](../CRITERIOS_ACEPTACION.md).

## Verificación del catálogo

El [catálogo JSON](catalog.json) guarda las recetas y sus fechas. El [validador Python](catalog.py) comprueba referencias, códigos, unidades, cantidades decimales y fechas de vigencia antes de simular. La v1 de P01 usa ocho tornillos y sigue disponible cuando la v2 de diez tornillos entra en vigor el 1 de enero de 2025.

Desde la carpeta del proyecto en PowerShell:

```powershell
py -3.13 -B -m simulations.catalog
py -3.13 -B -m unittest simulations.test_catalog -v
```

La primera comprobación devolvió **6 productos, 30 materiales y 731 días**. Las **8 pruebas del catálogo** pasaron en Python 3.13.

## Demanda diaria

El [generador de demanda](demand.py) produce dos conjuntos de registros. Uno representa las unidades de producto solicitadas. El otro representa materiales solicitados por mantenimiento u otros usos directos, en su unidad base. Diez materiales tienen un perfil de uso directo en el escenario inicial y el resto tiene demanda directa cero. Todos tienen un registro por cada día. Los parámetros de ruido, perfiles y picos son configuraciones técnicas de la simulación.

La combinación de semilla, versión, serie y fecha determina la variación de cada registro. La demanda generada es la verdad del escenario, previa a cualquier limitación física. El siguiente bloque calculará cuánto se puede atender con el stock disponible. La etiqueta de los picos programados se reserva para evaluar los escenarios.

Desde la carpeta del proyecto en PowerShell:

```powershell
py -3.13 -B -m simulations.demand
py -3.13 -B -m unittest simulations.test_catalog simulations.test_demand -v
```

La ejecución con semilla `20261125` produjo **4 386 registros de productos**, **21 930 de demanda directa** y **4 picos programados**. Pasaron **16 pruebas** en Python 3.13. Cubren reproducibilidad de la demanda, escenarios de tendencia y estacionalidad, demanda intermitente, fines de semana, precisión de unidades y calendario.

## Operaciones e inventario

[El simulador de operaciones](operations.py) reproduce cada día en orden. Atiende primero las solicitudes directas, luego fabrica las unidades que se pueden completar con kits enteros de materiales y al final del día registra las entregas simuladas. La fabricación ocurre principalmente entre semana, con un plan explícito en sábado. El plan del tablero compacto creado el último día de 2024 conserva la BOM v1 para su fecha de fabricación en 2025.

El caso controlado del material M18 empieza sin existencias. El primer pedido tiene retraso y llega en dos entregas. Mientras tanto, la caja de protección puede tener demanda solicitada positiva y producción atendida cero. La demanda sin plan se conserva por separado de la falta de material. El inventario físico se registra solo para materiales y las devoluciones y ajustes se separan del consumo. Los parámetros de pedidos son técnicos para crear el historial ficticio. La cobertura, el plazo y el mínimo del motor de abastecimiento siguen su decisión por material (P04).

```powershell
py -3.13 -B -m simulations.operations
py -3.13 -B -m unittest discover -s simulations -v
```

Con semilla `20261125` se generaron **2 749 planes, 823 pedidos ficticios, 1 028 recepciones y 28 328 movimientos**. Hubo **546 combinaciones de día y producto** con demanda sin atender por falta de material. Pasaron **22 pruebas** en Python 3.13. Verifican que el historial en memoria se reproduce (CA-IA-01), conserva demanda en el agotamiento (CA-IA-02), concilia cada saldo con los movimientos, conserva la BOM de cada plan y vincula recepciones parciales y tardías a su pedido. La exportación regenerable y los controles de calidad quedan para el cierre de Fase 4.

## Exportación y cierre de Fase 4

El paquete exportado contiene `catalog.json` y diez CSV. El manifiesto registra semilla, versiones, período, número de filas y una huella SHA-256 para cada archivo de datos.

- `model_inputs/` conserva solo observaciones históricas y sus indicadores de calidad. Un cero medido queda como `0`. Un dato ausente queda vacío. Si faltó stock, la cantidad atendida se conserva como límite inferior con la marca `censored`.
- `truth/` conserva la demanda verdadera del simulador, las etiquetas de picos y el detalle de la demanda atendida. Se reserva para comprobar los escenarios y evaluar los modelos.
- `operations/` almacena planes, pedidos, recepciones, saldos diarios y movimientos del historial ficticio.

Para el corte de inicio de jornada de la simulación, una observación diaria se vuelve utilizable al día siguiente. El manifiesto fija 16 meses de entrenamiento (enero de 2024 a abril de 2025), 5 de validación (mayo a septiembre de 2025) y 3 de prueba final (octubre a diciembre de 2025). Esto prepara el calendario y la prueba de corte para CA-IA-08. La verificación de variables, normalizaciones y evaluación temporal de los modelos queda para la Fase 5.

```powershell
py -3.13 -B -m simulations.export generate
py -3.13 -B -m simulations.export verify simulations/generated/historial-v1-semilla-20261125
py -3.13 -B -m unittest discover -s simulations -v
```

La carpeta predeterminada ya se generó. Usa `verify` para comprobarla o `generate --output <otra-carpeta>` para una segunda copia. La exportación conserva las carpetas existentes y el resultado predeterminado está excluido de Git. El 25 de noviembre de 2026 se validaron los 11 archivos de datos y pasaron **29 pruebas**. Dos exportaciones con la misma semilla coincidieron byte por byte. El paquete contiene 546 observaciones censuradas de productos, 29 de demanda directa y una observación ausente en cada conjunto.
