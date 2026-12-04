# Glosario para desarrollar y revisar el proyecto

| Concepto | Significado en este proyecto |
|---|---|
| SKU | Identificador de un artículo; permite distinguir materiales/productos sin depender de su nombre |
| Stock físico | Material realmente disponible; aumenta o disminuye por movimientos confirmados, nunca por una predicción |
| Proyección | Simulación del stock futuro con demanda y entregas previstas; no modifica existencias físicas |
| Faltante | Demanda que no pudo atenderse; se guarda separada del saldo, que nunca es negativo |
| BOM | Lista de materiales necesarios por unidad de un producto; en V1 tiene un nivel y versiones históricas inmutables |
| Plan de producción | Producto, cantidad, fecha y versión de BOM para trabajo previsto; crearlo no consume stock |
| Conciliación de demanda | Por producto y día, tomar el máximo entre pronóstico total y planes confirmados; no sumar ambos íntegramente |
| Tiempo de entrega | Días naturales desde pedido externo hasta completar una partida; para pedidos existentes cuenta su fecha prevista fiable |
| P80 | Percentil 80 del historial; se calcula con interpolación lineal y redondeo hacia arriba desde cinco entregas completas válidas |
| Cobertura | Días completos que se quiere abastecer después de la recepción; configurable por material |
| Stock de seguridad (SS) | Reserva para materiales elegibles; protege frente a variación, pero no garantiza evitar faltantes |
| CV | Coeficiente de variación: desviación estándar dividida entre promedio; el promedio cero no permite un CV válido |
| Regresión múltiple | Modelo que combina características con pesos e intercepto; aprenderemos sus pesos mediante gradientes propios |
| Descenso del gradiente | Actualización iterativa de pesos para reducir una función de error, implementada directamente |
| Árbol de regresión | Divisiones sucesivas de ejemplos según características; cada hoja produce una predicción numérica |
| Baseline | Método sencillo propio usado como referencia, por ejemplo último valor o promedio móvil |
| Fallback | Método de respaldo explícito cuando no existe un modelo válido; puede terminar en «sin pronóstico confiable» |
| Leakage / fuga temporal | Usar información futura que no estaba disponible al predecir; invalida la evaluación |
| MAE / WAPE / sesgo | Medidas de error absoluto, error agregado relativo y tendencia a sobre/subestimar; WAPE no está definido con denominador cero |
| Idempotencia | Repetir la misma operación identificada no duplica sus efectos |
| Transacción | Grupo de cambios que se confirma completo o se revierte completo; evita una recepción con stock actualizado pero saldo incorrecto |
| Auditoría | Registro de quién cambió qué, cuándo, por qué y con qué valores anteriores/nuevos |
| RBAC | Permisos según rol; se comprueban en el servidor, no solo ocultando botones |
| API | Interfaz por la que clientes solicitan operaciones al backend |
| Migración | Cambio versionado del esquema de la base de datos, aplicable de manera controlada |
| Monorepo | Un repositorio para backend, clientes, simulación y documentación |
| Contenedor | Entorno aislado para ejecutar un proceso y sus dependencias; Docker lo administra |
| WSL 2 | Entorno Linux sobre Windows que puede servir como base para Docker Desktop |
| Criterio de aceptación | Resultado observable que debe cumplirse para aceptar una funcionalidad; no equivale a una prueba ya ejecutada |
| Hash de contraseña | Resultado unidireccional que permite comprobar una contraseña sin almacenarla en texto legible; usamos Argon2id |
| JWT | Token firmado con identidad y caducidad; la firma no cifra su contenido y no debe contener secretos |
| Sesión revocable | Registro del servidor que permite invalidar acceso antes de vencer el token, por ejemplo al cerrar sesión |
| HTTP 401 / 403 | 401: autenticación ausente/inválida; 403: identidad conocida sin permiso para esa operación |
| Digest de imagen | Identificador del contenido de una imagen de contenedor, para fijar exactamente la base probada |

Ejemplo de idempotencia: recepción de 40 piezas enviada dos veces con la misma clave suma 40, no 80. Ejemplo de conciliación: pronóstico diario 150 y plan diario 100 dan 150 totales, de los cuales 50 son adicionales estimados.
