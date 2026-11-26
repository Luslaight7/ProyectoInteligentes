# Fase 2 — proveedores, pedidos externos y recepciones parciales

> Esta guía conserva la práctica base realizada el 22–23 de noviembre. Ajustes, correcciones, devoluciones y reposiciones ya están implementados; el recorrido vigente de aceptación está en [GUIA_CIERRE_FASE_2.md](GUIA_CIERRE_FASE_2.md).

Este bloque continúa la práctica de inventario que terminó con **170 piezas y versión 3**. No necesitas descargar aplicaciones nuevas. Los ejemplos son de una empresa ficticia; registra la práctica tú mismo para observar cada efecto.

## 1. Idea principal y permisos

Un **proveedor** identifica a quién se eligió fuera del sistema. Un **pedido externo** registra qué se pidió y qué se espera recibir. Una **recepción** confirma lo que físicamente llegó. La aplicación no elige proveedor, compra, paga ni envía órdenes a otras empresas.

| Acción | Administrador | Compras | Almacén | Producción |
|---|---|---|---|---|
| Consultar proveedores y pedidos | Sí | Sí | Sí | No |
| Mantener proveedores (decisión D17) | Sí | Sí | No | No |
| Registrar/confirmar pedido, modificar pendientes o cancelar saldo | Sí | Sí | No | No |
| Confirmar recepción física | Sí | No | Sí | No |

Cada escritura pide **Idempotency-Key**. Genera una clave por operación con:

```powershell
[guid]::NewGuid().ToString()
```

Conserva la misma clave y datos para reintentar esa operación; usa otra para una operación distinta. Todas las rutas de esta guía están en la sección **Compras externas** de [Swagger](http://127.0.0.1:8000/docs). Si expiró tu sesión, vuelve a iniciar sesión y usa **Authorize**.

## 2. Primera práctica: registrar proveedor

Recarga `/docs` con **Ctrl + F5**. Abre **POST /suppliers**, pulsa **Try it out**, introduce una clave nueva en **Idempotency-Key** y este cuerpo:

```json
{
  "code": "PROV-001",
  "name": "Suministros Electricos Demo"
}
```

Pulsa **Execute**. Debes obtener **201** y una ficha con `id`. Copia ese identificador para el pedido. Consulta **GET /suppliers** para comprobar que quedó guardado. Mira siempre **Server response → Code / Response body**; **Example Value** es solo un ejemplo automático, no el resultado de la ejecución.

El código es único: 1–40 caracteres en mayúsculas ASCII, números, guion o guion bajo, empezando por letra o número. El nombre tiene 1–120 caracteres. Renombrar o desactivar/reactivar utiliza **PATCH /suppliers/{supplier_id}** con un motivo y otra clave. No hay eliminación por API. Un proveedor inactivo no admite pedidos nuevos, pero conserva los pedidos previos y sus recepciones. Cada pedido conserva el nombre del proveedor al registrarse.

## 3. Registrar un pedido sin cambiar stock

En **POST /purchase-orders**, introduce una clave nueva. Sustituye los dos identificadores del ejemplo por los valores reales obtenidos en GET `/suppliers` y GET `/materials`:

```json
{
  "external_reference": "PEDIDO-DEMO-001",
  "supplier_id": "PEGA_AQUI_EL_ID_DEL_PROVEEDOR",
  "ordered_on": "2026-11-22",
  "lines": [
    {
      "material_id": "PEGA_AQUI_EL_ID_DEL_MATERIAL",
      "unit": "pza",
      "ordered_quantity": "100",
      "expected_on": "2026-11-25"
    }
  ],
  "reason": "Registro de pedido ficticio para la practica"
}
```

Las fechas anteriores son ejemplos de esta sesión; si haces la práctica después, usa la fecha del pedido ficticio y una fecha prevista coherente. `ordered_on` no puede ser futura; `expected_on` no puede ser anterior al pedido. La fecha prevista puede ser `null` si no se conoce: el sistema no inventa una fecha fiable.

Debes obtener **201**, estado **Registrado** y una partida con solicitado 100, recibido 0, cancelado 0 y pendiente 100. Copia el `id` del pedido y el `id` que aparece **dentro de `lines`**. El identificador de partida es diferente del material.

Consulta **GET /inventory/balances**: si no hiciste otros movimientos, tus existencias seguirán en **170**, versión **3**. Crear el pedido no significa haber recibido material.

`external_reference` conserva la referencia del pedido realizado fuera del sistema (1–100 caracteres, única y sensible a mayúsculas). Un pedido acepta 1–100 partidas. Puede haber varios materiales/unidades y varias partidas del mismo material con fechas distintas. No se suman kilogramos con piezas para calcular un estado.

## 4. Pasar de Registrado a Pendiente

Abre **POST /purchase-orders/{order_id}/activate**, introduce el `id` del pedido, una clave nueva y:

```json
{
  "reason": "Datos del pedido externo confirmados para seguimiento"
}
```

Debes obtener **200** y estado **Pendiente**. Este paso confirma el registro para seguimiento; no envía una compra al proveedor ni cambia stock. Es el paso explícito entre los estados aprobados Registrado y Pendiente. Los pedidos registrados todavía no admiten recepciones.

## 5. Recibir físicamente 40 de las 100 piezas

Como Administrador o Almacén, abre **POST /purchase-orders/{order_id}/receipts**. Introduce el pedido, otra clave y el identificador de la partida:

```json
{
  "line_id": "PEGA_AQUI_EL_ID_DE_LA_PARTIDA",
  "quantity": "40",
  "unit": "pza",
  "reference": "ENTREGA-DEMO-001",
  "reason": "Recepcion fisica parcial para la practica"
}
```

Resultado esperado: **201**, un objeto `receipt` con `movement_id` y un objeto `order` con estado **Parcialmente recibido**. La partida mostrará recibido 40 y pendiente 60. El stock anterior 170 pasará a **210**, versión **4**, si no hubo otros movimientos.

La recepción crea su entrada de inventario automáticamente. **No registres otra entrada ordinaria por el mismo material recibido**, porque estarías declarando una segunda llegada física. Se conserva el enlace entre pedido, partida, recepción y movimiento.

Pulsa Execute otra vez sin cambiar clave ni cuerpo: debe responder **200** y devolver la recepción original. El saldo permanece en 210. Consulta las recepciones mediante **GET /purchase-orders/{order_id}/receipts** y el movimiento en **GET /inventory/movements**.

Una recepción mayor que el saldo pendiente se rechaza con **409**, sin cambiar stock ni la partida. La API recibe una partida por operación; una entrega de varios materiales se confirma por sus partidas. Las cantidades usan texto decimal exacto, piezas enteras y hasta tres decimales en kg/m.

## 6. Modificar pendientes o cancelar un saldo

Compras/Administración puede usar **PATCH /purchase-orders/{order_id}/lines/{line_id}** con clave nueva:

```json
{
  "ordered_quantity": "80",
  "expected_on": "2026-11-26",
  "reason": "Cambio confirmado fuera de la aplicacion"
}
```

`ordered_quantity` es el **nuevo total vigente de la partida**, no la cantidad adicional. Si ya se recibieron 40 y no se canceló nada, el pendiente pasa de 60 a 40. El stock físico no cambia. Puedes enviar solo cantidad o solo fecha; `expected_on: null` retira una fecha que dejó de ser fiable. Deben respetarse cantidades recibidas **más las canceladas previamente**; el sistema no borra una cancelación al reducir el total.

Para cancelar esas 40 pendientes, usa **POST /purchase-orders/{order_id}/lines/{line_id}/cancellations**, con otra clave:

```json
{
  "quantity": "40",
  "reason": "Cancelacion del saldo confirmada externamente"
}
```

El resultado será **Cerrado con saldo cancelado**, recibido 40, cancelado 40, pendiente 0 y stock aún 210. No debes recibir después ese saldo cancelado. Alternativamente, si no modificas ni cancelas y recibes las 60 restantes del pedido original, terminará **Recibido** y el stock será 270. Son recorridos distintos; no ejecutes ambos sobre la misma partida cerrada.

## 7. Estados y fechas

| Estado | Significado |
|---|---|
| Registrado | Datos capturados; falta confirmar seguimiento |
| Pendiente | Confirmado, con saldo pendiente y ninguna recepción |
| Parcialmente recibido | Hay recepción y todavía queda saldo en alguna partida |
| Recibido | Todas las cantidades vigentes se recibieron, sin saldo cancelado |
| Cancelado | Se canceló todo el pendiente sin haber recibido |
| Cerrado con saldo cancelado | Hubo recepción y el resto terminó cancelado |

Los estados se calculan a partir de las partidas; no se escriben libremente. Las partidas cerradas no pueden reabrirse con un PATCH. El procedimiento de revisión/reapertura corresponde al próximo bloque de autorizaciones.

`is_overdue` indica atraso cuando una partida pendiente confirmada tiene una fecha prevista anterior al día actual de Ciudad de México. **Atrasado no es otro estado**. `reliable_expected_on` será `null` si la fecha está vencida, falta o ya no queda saldo. No se presupone que llegará mañana. Una fecha prevista no mueve stock; una recepción física sí lo actualiza inmediatamente.

`completed_delivery_at` solo aparece cuando la cantidad vigente de la partida quedó completamente recibida, sin cancelaciones; usa la última recepción. Esto prepara el historial para calcular plazos en Fase 6, pero todavía no calcula P80 ni recomendaciones.

## 8. Ejecución y alcance

Si la API ya está actualizada, basta con recargar Swagger. Para reconstruir en otra ocasión:

```powershell
docker compose up --build -d --wait
docker compose exec -T api alembic current
docker compose exec -T api pytest -q --tb=short
```

Revisión histórica de este bloque: **0005_purchasing**; revisión actual del entorno: **0009_returns_replacements**. Los listados aceptan `limit` (1–100, por defecto 50) y `offset`. Las respuestas de reintentos describen el resultado original; consulta GET del pedido para conocer su estado actual.

No se pueden editar/eliminar recepciones ni su movimiento. Una recepción equivocada utiliza la corrección autorizada de F2-04; no se compensa manualmente para evitar la revisión. Ajustes, reaperturas, devoluciones y reposiciones están implementados y se verifican en la [guía de cierre](GUIA_CIERRE_FASE_2.md). IA, abastecimiento e interfaz corresponden a fases posteriores. [Evidencia y límites del bloque base](VERIFICACION_FASE_2_COMPRAS.md).
