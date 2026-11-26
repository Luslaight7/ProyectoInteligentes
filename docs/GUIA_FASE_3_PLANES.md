# Práctica de planes de producción

Usa la sección **Planes de producción** de Swagger una vez aplicada la migración `0011_production_plans`. Para esta práctica basta tu cuenta de Administración. Para cada operación que cambia un plan, genera un UUID en PowerShell con `[guid]::NewGuid().ToString()` y pégalo en `Idempotency-Key`. Si repites la misma operación porque no sabes si llegó la respuesta, conserva el mismo UUID y el mismo cuerpo.

1. **Prueba 1 de 5 · Crear un plan.** En `POST /production-plans`, registra 20 tableros para el 30 de noviembre. Espera `201`, estado `Planificado`, BOM v2 y 200 tornillos requeridos. Guarda el `id` del plan.

   ```json
   {
     "product_id": "54880786-add3-407e-852a-fe95299a6a42",
     "quantity": 20,
     "planned_on": "2026-11-30",
     "reason": "Plan de fabricación para la práctica"
   }
   ```

2. **Prueba 2 de 5 · Cambiar la receta del plan.** En `PATCH /production-plans/{plan_id}`, envía `{"bom_version_id":"310562d7-0b9d-4f2a-836e-f5cfbc429fd5","reason":"Comparar con la receta anterior"}`. Espera `200`, BOM v1 y 160 tornillos requeridos. El cambio solo afecta a ese plan.
3. **Prueba 3 de 5 · Iniciar.** En `POST /production-plans/{plan_id}/transitions/{action_name}`, selecciona `start` y envía `{"reason":"Iniciar fabricación de práctica"}`. Espera `200` y `En proceso`.
4. **Prueba 4 de 5 · Verificar el bloqueo.** Intenta cambiar la cantidad en `PATCH /production-plans/{plan_id}` con `{"quantity":25,"reason":"Comprobar bloqueo de edición directa"}`. Espera `409`. Los planes en proceso requieren una solicitud de cambio.
5. **Prueba 5 de 5 · Completar.** Selecciona `complete` en la ruta de transiciones y envía `{"reason":"Completar plan de práctica"}`. Espera `200` y `Completado`. La cantidad de materiales que ves sigue siendo el cálculo de la receta. El registro de consumos físicos se incorporará en el siguiente bloque.
