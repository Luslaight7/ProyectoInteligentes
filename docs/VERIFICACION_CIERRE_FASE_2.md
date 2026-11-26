# Verificación y cierre de Fase 2

**Fecha:** 24 de noviembre de 2026. **Resultado:** Fase 2 verificada.

## Fase y objetivo

Cerrar la implementación de inventario físico de materiales y registro manual de compras externas, integrando catálogo, movimientos, pedidos, recepciones, ajustes, correcciones, devoluciones y reposiciones con permisos, auditoría e idempotencia.

## Evidencia automática

La suite final se ejecutó realmente contra PostgreSQL 17 en esquemas temporales aislados:

```text
249 passed, 1 warning in 173.55s
```

El aviso corresponde a la deprecación conocida de Starlette TestClient respecto de `httpx`; no es un fallo funcional. La suite cubre cantidades exactas, unidades, stock no negativo, concurrencia, idempotencia, 401/403, doble intervención, inmutabilidad SQL, rollback, migraciones y correspondencia de modelos.

El entorno desplegado quedó en:

```text
0009_returns_replacements (head)
{"status":"ok","database":"ok"}
```

## Evidencia manual integrada

El usuario realizó el recorrido desde Swagger con cuentas separadas. La base terminó con dos ADM, una ALM y una COM activas. Se verificó:

- una solicitud creada inicialmente con el rol equivocado fue rechazada por otro ADM, sin movimiento ni cambio de stock;
- ALM solicitó un ajuste 210→209 y ADM lo aprobó; otro ajuste 209→210 restauró el saldo;
- ADM abrió explícitamente el pedido cerrado; ALM solicitó corregir la recepción 40→39 y otro ADM aprobó;
- una segunda corrección 39→40 restauró la cantidad efectiva, mientras la recepción original permaneció en 40;
- ALM devolvió físicamente 10 piezas; el pedido conservó 40 recibidas, 60 canceladas y 0 pendientes;
- COM registró una reposición de 10 sin aumentar stock;
- COM recibió 403 al intentar confirmar la llegada física, sin efectos;
- ALM confirmó la reposición, creando una sola entrada vinculada.

Estado final comprobado directamente en PostgreSQL:

```text
stock=210,version=10
adjustments_approved=2,adjustments_rejected=1
corrections_approved=2
returns=1
replacements=1
replacement_receipts=1
pedido: received=40,cancelled=60,pending=0
```

Los registros son datos ficticios de aceptación y permanecen como historial auditable. La idempotencia y los reintentos con respuesta 200 están cubiertos por la suite automática; el recorrido manual confirmó una sola aplicación física de devolución y reposición.

## Reglas y criterios cubiertos

- RN-INV-01 a RN-INV-07 y CA-INV-01 a CA-INV-13 dentro del alcance de materiales.
- RN-COM-01 a RN-COM-11, D17–D20 y CA-COM-01 a CA-COM-13/18–23.
- RBAC, auditoría, transacciones, secretos fuera de Git y errores sanitizados según los criterios de seguridad aplicables a Fases 1–2.

Los productos, BOM, planes, IA, abastecimiento, notificaciones y clientes Kotlin pertenecen a fases posteriores y no forman parte del cierre de Fase 2.

## Resultado y siguiente límite

F2-01 a F2-05 quedan verificados. La Fase 2 acredita sus 15 puntos y el avance total alcanza 30 %. Fase 3 permanece pendiente y requiere aprobación explícita del usuario. No se realizaron commits ni pushes.
