# Fase 2 — práctica de existencias y movimientos

Este bloque continúa el catálogo que ya comprobaste. No necesitas instalar otra aplicación: utiliza Docker Desktop abierto y [Swagger](http://127.0.0.1:8000/docs). El administrador y los materiales anteriores se conservan.

## 1. Qué cambia

El catálogo responde **qué material es**. Las existencias responden **cuánto hay registrado**. Un movimiento explica **por qué cambió esa cantidad**.

- Una entrada de 100 piezas deja 100 disponibles si el saldo registrado era cero.
- Una salida de 30 piezas deja 70.
- Intentar retirar 80 cuando quedan 70 se rechaza; el saldo sigue en 70.
- Reenviar el mismo movimiento con la misma clave no lo aplica dos veces.

Los saldos iniciales son cero porque todavía no hay movimientos registrados. Eso no equivale a haber realizado un conteo físico. Esta aplicación usa una empresa ficticia; los ejemplos siguientes son una práctica de aprendizaje.

Administrador y Almacén pueden registrar entradas/salidas ordinarias. Los cuatro roles consultan existencias e historial. Un material inactivo conserva su saldo e historial, pero no acepta movimientos nuevos.

## 2. Primera comprobación: consultar existencias

1. Recarga `/docs` con **Ctrl + F5**. Busca la sección **Inventario**.
2. Si necesitas renovar la sesión, ejecuta **POST /auth/login** y pega el nuevo token en **Authorize**.
3. Abre **GET /inventory/balances — Consultar existencias de materiales**.
4. Pulsa **Try it out**, deja los filtros opcionales sin seleccionar y pulsa **Execute**.

Debe responder **200** con tu material. Antes de registrar movimientos, `quantity` es `"0"` y `version` es `0`. Copia su `material_id`: es el identificador del material, el mismo `id` de su ficha del catálogo. `quantity` se devuelve como texto decimal exacto; no es un error que tenga comillas.

Si ya registraste movimientos durante otra práctica, el saldo reflejará esos movimientos; no esperes cero ni intentes reiniciarlo borrando información.

## 3. Registrar una entrada de 100 piezas

Primero genera una clave nueva en PowerShell:

```powershell
[guid]::NewGuid().ToString()
```

El resultado es un UUID: un identificador que puedes copiar. **No es una contraseña ni un token de sesión.** Identifica esta operación y permite reconocer un reintento.

1. Abre **POST /inventory/movements — Registrar entrada o salida (Administrador/Almacén)**.
2. Pulsa **Try it out**.
3. En **Parameters**, pega el UUID generado en el campo **Idempotency-Key**.
4. En **Request body**, pega este JSON sustituyendo `PEGA_AQUI_EL_MATERIAL_ID` por el identificador real del tornillo:

```json
{
  "material_id": "PEGA_AQUI_EL_MATERIAL_ID",
  "kind": "entrada",
  "quantity": "100",
  "unit": "pza",
  "reference": "PRACTICA-ENTRADA-001",
  "reason": "Entrada de material para la practica"
}
```

5. Pulsa **Execute**. Debe responder **201** con un movimiento nuevo. Si comenzaste en cero: `balance_before` será `"0"`, `balance_after` será `"100"` y `stock_version` será `1`.
6. Consulta otra vez **GET /inventory/balances**: debe mostrar las 100 piezas registradas.

`reference` permite identificar el documento o vale relacionado (1–100 caracteres). `reason` explica la operación (3–300 caracteres). La fecha y el responsable los establece el servidor; no se escriben manualmente en esta petición.

## 4. Comprobar que un reintento no duplica stock

En el mismo POST, pulsa otra vez **Execute**, conservando **Idempotency-Key y todo el cuerpo exactamente iguales**.

Debes recibir **200**, el mismo `id` del movimiento y el encabezado `Idempotency-Replayed: true`. El saldo seguirá en 100, no en 200. El sistema registra que hubo un reintento, pero no crea otra entrada.

Para **otra operación real**, genera una clave nueva. Para **reintentar la misma operación** después de una interrupción, conserva la clave anterior. Usar una clave ya aplicada con otra cantidad, referencia, motivo, material o usuario produce **409**.

La respuesta de un reintento describe el movimiento original, incluido su saldo de aquel momento. Para conocer las existencias actuales, consulta `/inventory/balances`.

## 5. Registrar una salida y probar el límite

Genera **otro UUID** en PowerShell y úsalo en **Idempotency-Key**. En el cuerpo del mismo **POST /inventory/movements**, escribe:

```json
{
  "material_id": "PEGA_AQUI_EL_MATERIAL_ID",
  "kind": "salida",
  "quantity": "30",
  "unit": "pza",
  "reference": "PRACTICA-SALIDA-001",
  "reason": "Salida de material para la practica"
}
```

Debes recibir **201**. Si seguías en 100, el saldo será 70. Luego puedes intentar una salida de 80 con **una clave nueva**: debe responder **409**, explicando que las existencias son insuficientes. El saldo debe mantenerse en 70.

Un movimiento rechazado no reserva permanentemente su clave. En cambio, si ya fue confirmado, su clave conserva la asociación con la operación original.

## 6. Cantidades, historial y errores

| Unidad | Ejemplo válido | Ejemplo inválido |
|---|---|---|
| Pieza (`pza`) | `"10"` | `"1.5"` |
| Kilogramo (`kg`) | `"12.375"` | `"12.3751"` |
| Metro (`m`) | `"0.125"` | `"0.0001"` |

Usa cantidades **positivas**, con punto decimal y entre comillas. También se admiten enteros JSON como `10`. No se aceptan números JSON fraccionarios como `0.1` sin comillas, notación científica, NaN, infinito o cantidades con más de tres posiciones decimales. No se redondea una cantidad manual para hacerla válida. La unidad debe coincidir con la ficha del material.

**GET /inventory/movements** muestra el historial, con los más recientes primero. Puedes filtrar por `material_id` y `kind`; `limit` (1–100, por defecto 50) y `offset` permiten paginar. **GET /inventory/movements/{movement_id}** muestra un movimiento específico. El `movement_id` identifica el movimiento; no es el `material_id` ni la clave de idempotencia.

| Código | Significado |
|---|---|
| 200 | Consulta correcta o reintento reconocido |
| 201 | Movimiento nuevo confirmado |
| 401 | Falta una sesión válida |
| 403 | El rol no permite mover existencias |
| 404 | El material o movimiento no existe |
| 409 | Stock insuficiente, material inactivo, clave ya usada para otra operación o saldo fuera de capacidad |
| 422 | Datos o clave inválidos; revisa `detail` |

No hay PATCH ni DELETE de movimientos. Una equivocación se resolverá mediante el flujo de corrección/compensación autorizado del bloque correspondiente; no se debe disfrazar de otra entrada o salida ordinaria para evitar la revisión.

El contador `version` aumenta por cada movimiento nuevo. Si salen cinco piezas y luego entran cinco, el saldo vuelve al valor anterior, pero la versión aumenta dos veces. Esa diferencia permitirá comprobar la vigencia de un conteo cuando implementemos ajustes.

## 7. Arranque y pruebas reproducibles

Si Codex ya dejó la API actualizada, no necesitas repetir la instalación. Para reconstruirla en otra ocasión, desde la carpeta del proyecto:

```powershell
docker compose up --build -d --wait
docker compose exec -T api alembic current
docker compose exec -T api pytest -q --tb=short
```

La revisión de este bloque fue **0004_inventory**; después de añadir compras/recepciones, la revisión actual es **0005_purchasing**. Las pruebas crean sus propios materiales y usuarios en esquemas temporales; no borran tus datos. Evidencia histórica en [VERIFICACION_FASE_2_MOVIMIENTOS.md](VERIFICACION_FASE_2_MOVIMIENTOS.md) y actual en [compras](VERIFICACION_FASE_2_COMPRAS.md).

## 8. Alcance del incremento

Estas rutas registran entradas y salidas ordinarias. Las recepciones ligadas a pedidos externos tienen ahora su propio [flujo de compras](GUIA_FASE_2_COMPRAS.md); no se deben duplicar con otra entrada ordinaria. Devoluciones, ajustes y correcciones siguen pendientes. Tampoco se vinculan salidas a planes de producción; esa relación corresponde a Fase 3. No usar la referencia de texto como sustituto de esas relaciones ni interpretar toda salida como demanda no censurada para entrenar IA.

El límite técnico inicial por cantidad/saldo es **999999999999.999**, con piezas enteras dentro de ese rango. Es capacidad de representación, no mínimo, cobertura ni política de abastecimiento.

El usuario completó esta práctica: saldo final 170, versión 3, tras reintento sin duplicación y salida excesiva rechazada. Continúa con [proveedores, pedidos y recepciones parciales](GUIA_FASE_2_COMPRAS.md), dentro de Fase 2. Fase 3 sigue requiriendo aprobación posterior.
