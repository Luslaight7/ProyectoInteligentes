# Guía de aceptación y cierre de Fase 2

**Fecha:** 24 de noviembre de 2026. **Resultado:** recorrido completado. Esta práctica verificó en el entorno local los flujos integrados de inventario y compras.

## Estado inicial comprobado

- Migración: `0009_returns_replacements`.
- Material: `a6287678-5a87-42f1-9cbe-6d12bb8c2e58` (`TORNILLO-M6`, `pza`).
- Pedido: `1e7da3f5-d549-4e94-9f51-ea128689f840`.
- Partida: `437d1832-2c48-4048-8d68-edfac45c1f3f`.
- Recepción original: `f17a3753-fa64-4feb-8a1a-e89542799355`, 40 piezas.
- Pedido cerrado: 40 recibidas, 60 canceladas y 0 pendientes.
- Stock: 210 piezas, versión 4.
- Solo hay una cuenta ADM activa. Las cuentas ALM y COM se crean manualmente, con contraseñas elegidas por el usuario y nunca guardadas en Git.

## Reglas para toda la práctica

Abrir [Swagger](http://127.0.0.1:8000/docs), usar **Try it out** y mirar siempre `Server response`. Cada escritura que muestre `Idempotency-Key` necesita un UUID nuevo:

```powershell
[guid]::NewGuid().ToString()
```

Conservar la clave si se repite exactamente la misma operación. Al cambiar de rol, iniciar sesión en `POST /auth/login` y sustituir el token en **Authorize**. No compartir contraseñas ni tokens en la conversación.

## 1. Crear cuentas para separar funciones

Con la sesión Administrador, ejecutar dos veces `POST /users`. Sustituir `TU_PASSWORD...` por contraseñas personales distintas de 12–128 caracteres:

```json
{
  "username": "almacen_cierre",
  "password": "TU_PASSWORD_DE_ALMACEN",
  "role": "ALM"
}
```

```json
{
  "username": "compras_cierre",
  "password": "TU_PASSWORD_DE_COMPRAS",
  "role": "COM"
}
```

Ambas respuestas deben ser **201**. `GET /users` debe mostrar ADM, ALM y COM activos sin exponer hashes ni contraseñas.

## 2. Ajuste con doble intervención y restauración

1. Como ALM, consultar `GET /inventory/balances/{material_id}`: 210/version 4.
2. Como ALM, `POST /inventory/adjustments` con clave nueva:

```json
{
  "material_id": "a6287678-5a87-42f1-9cbe-6d12bb8c2e58",
  "counted_quantity": "209",
  "observed_version": 4,
  "unit": "pza",
  "reference": "CIERRE-F2-AJUSTE-01",
  "reason": "Conteo ficticio de aceptación de Fase 2"
}
```

Debe responder **201 Pendiente** y el stock debe continuar 210/version 4. Copiar el `id` de la solicitud.

3. Como ADM, `POST /inventory/adjustments/{id}/approve` con clave nueva y `{"reason":"Revisión administrativa de aceptación"}`. Debe quedar **Aprobada** y el stock 209/version 5.
4. Repetir desde ALM con conteo 210, versión observada 5 y referencia `CIERRE-F2-AJUSTE-02`; aprobar desde ADM. Resultado: 210/version 6.

## 3. Corrección inmutable y restauración

1. Como ADM, `POST /purchase-orders/1e7da3f5-d549-4e94-9f51-ea128689f840/reopen-for-correction`, clave nueva y `{"reason":"Reapertura ficticia para aceptación de Fase 2"}`. Debe responder **201** y no cambiar stock.
2. Como ALM, `POST /receipts/f17a3753-fa64-4feb-8a1a-e89542799355/corrections`, clave nueva:

```json
{
  "corrected_quantity": "39",
  "reason": "Corrección ficticia para verificar doble intervención"
}
```

Debe quedar **Pendiente**, sin mover stock. Copiar el `id`.

3. Como ADM, aprobar en `POST /receipt-corrections/{id}/approve`, con otra clave y `{"reason":"Revisión administrativa independiente"}`. Resultado: stock 209/version 7; la recepción original sigue en 40 y el movimiento compensatorio es de salida por 1.
4. Como ALM, solicitar otra corrección de la misma recepción a 40. Como el pedido quedó abierto, no requiere otra reapertura. Aprobar desde ADM. Resultado: stock 210/version 8; pedido nuevamente `Cerrado con saldo cancelado`, recibido 40, cancelado 60.

## 4. Devolución física y reposición separada

1. Como ALM, `POST /receipts/f17a3753-fa64-4feb-8a1a-e89542799355/returns`, clave nueva:

```json
{
  "quantity": "10",
  "unit": "pza",
  "reference": "CIERRE-F2-DEV-01",
  "reason": "Devolución ficticia para aceptación de Fase 2"
}
```

Debe responder **201**. Repetir con la misma clave y cuerpo debe devolver **200** sin segunda salida. Stock esperado: 200/version 9. Copiar el `id` de la devolución.

2. Como COM, `POST /supplier-returns/{return_id}/replacements`, clave nueva:

```json
{
  "quantity": "10",
  "unit": "pza",
  "reference": "CIERRE-F2-REP-01",
  "reason": "Reposición ficticia acordada externamente"
}
```

Debe responder **201**, pendiente 10, recibida 0. El stock sigue 200/version 9. Copiar el `id` de la reposición.

3. Aún como COM, intentar `POST /replacements/{replacement_id}/receipts` por 10 debe responder **403**, sin efectos.
4. Como ALM, repetir esa recepción con una clave nueva:

```json
{
  "quantity": "10",
  "unit": "pza",
  "reference": "CIERRE-F2-REP-ENT-01",
  "reason": "Recepción física ficticia de la reposición"
}
```

Debe responder **201**. Repetir con la misma clave y cuerpo devuelve **200** sin duplicar. Stock final esperado: 210/version 10.

## 5. Comprobaciones finales

- `GET /inventory/balances/{material_id}`: 210/version 10.
- `GET /purchase-orders/{order_id}`: `Cerrado con saldo cancelado`, 40 recibidas, 60 canceladas, 0 pendientes.
- `GET /purchase-orders/{order_id}/receipts`: recepción original de 40 intacta.
- `GET /receipts/{receipt_id}/corrections`: dos correcciones aprobadas, 39 y después 40.
- `GET /receipts/{receipt_id}/returns`: una devolución de 10.
- `GET /supplier-returns/{return_id}/replacements`: reposición acordada de 10, recibida 10 y pendiente 0.
- `GET /inventory/movements`: historial con ajustes, correcciones, devolución y reposición; el stock final coincide con el inicial.

Los registros de aceptación permanecen como historial auditable de la empresa ficticia. No son compras ni comunicaciones reales con un proveedor.

## Criterio de salida

Cumplido: se conservaron los resultados aportados por el usuario, se ejecutó la suite completa, se confirmó salud/migración y se redactó [VERIFICACION_CIERRE_FASE_2.md](VERIFICACION_CIERRE_FASE_2.md). F2-05 y la Fase 2 quedaron verificadas. Avanzar a Fase 3 requiere una autorización posterior y explícita.
