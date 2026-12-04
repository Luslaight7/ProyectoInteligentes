# Práctica de solicitudes de cambio en producción

Realiza esta práctica en Swagger después de aplicar `0013_plan_change_requests`. Usa el plan de la práctica de consumos `3b12f603-d08e-482c-a925-c364bd7c23a9`. Debe estar Planificado, con cantidad 1, BOM v2 y 12 tornillos consumidos. Para cada solicitud de escritura nueva usa un UUID distinto en `Idempotency-Key`.

1. **Prueba 1 de 5 · Iniciar el plan.** Con tu cuenta de administrador, en `POST /production-plans/{plan_id}/transitions/{action_name}` usa `start` y envía `{"reason":"Iniciar plan para práctica de autorizaciones"}`. Espera estado En proceso.
2. **Prueba 2 de 5 · Solicitar un cambio.** En `POST /production-plans/{plan_id}/change-requests` envía `{"action":"modify","changes":{"quantity":2},"reason":"Fabricar dos tableros en el plan de práctica"}`. Espera `201` y estado Pendiente. Guarda el identificador de la solicitud.
3. **Prueba 3 de 5 · Comprobar el bloqueo de autoaprobación.** Con la misma cuenta, abre `POST /production-plans/{plan_id}/change-requests/{change_id}/{decision}`, elige `approve` y envía `{"reason":"Comprobar independencia de la revisión"}`. Espera `403`.
4. **Prueba 4 de 5 · Aprobar con otro administrador.** Cambia de sesión a la otra cuenta de Administración. En la misma ruta, usa otra clave y envía `{"reason":"Aprobar cambio de cantidad para la práctica"}`. Espera `200` y estado Aprobada.
5. **Prueba 5 de 5 · Verificar el resultado.** Consulta `GET /production-plans/{plan_id}`. Espera cantidad 2, BOM v2, 20 tornillos requeridos, 12 consumidos, 8 pendientes y 0 de exceso. El saldo físico se puede consultar en Inventario y conserva las 198 piezas si no hubo otros movimientos.
