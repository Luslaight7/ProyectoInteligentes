# Práctica de salidas de fabricación

En Swagger, autoriza una sesión de Administración o Almacén para las salidas. Crea el plan con Administración. Para cada operación nueva genera un UUID con `[guid]::NewGuid().ToString()` en PowerShell. Para el reintento de la prueba 4 conserva la clave y el cuerpo de la prueba 3. Esta práctica usa 12 tornillos de tu inventario de demostración.

1. **Prueba 1 de 6 · Consultar existencias.** En `GET /inventory/balances/{material_id}` usa `a6287678-5a87-42f1-9cbe-6d12bb8c2e58`. Anota el saldo. Necesitarás al menos 12 piezas.
2. **Prueba 2 de 6 · Crear un plan.** En `POST /production-plans` crea un plan de 1 unidad para el tablero `54880786-add3-407e-852a-fe95299a6a42`. Usa `planned_on` con una fecha del ejercicio en formato AAAA-MM-DD y un motivo. Guarda el `id` del plan. Espera BOM v2, estado Planificado y 10 piezas pendientes.
3. **Prueba 3 de 6 · Entregar 4 piezas.** Abre `POST /production-plans/{plan_id}/consumptions` y usa el siguiente cuerpo. Espera `201` y verifica que el saldo bajó en 4.

   ```json
   {
     "material_id": "a6287678-5a87-42f1-9cbe-6d12bb8c2e58",
     "quantity": "4",
     "unit": "pza",
     "reference": "PRACTICA-FAB-001",
     "reason": "Entregar tornillos de práctica antes de iniciar"
   }
   ```

4. **Prueba 4 de 6 · Reintentar.** Envía la misma solicitud con la misma clave. Espera `200` y el mismo identificador de movimiento.
5. **Prueba 5 de 6 · Consultar el plan.** Abre `GET /production-plans/{plan_id}`. En `requirements` espera 4 piezas consumidas, 6 pendientes y 0 de exceso.
6. **Prueba 6 de 6 · Entregar más de lo pendiente.** Envía otra salida con clave nueva, cantidad `"8"`, referencia `"PRACTICA-FAB-002"` y motivo `"Comprobar registro de una entrega superior al pendiente"`. Consulta el plan de nuevo. Espera 12 consumidas, 0 pendientes y 2 de exceso. El saldo físico debe haber bajado 12 piezas respecto de la prueba 1.
