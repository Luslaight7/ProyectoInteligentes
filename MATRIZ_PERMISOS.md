# Matriz definitiva de roles, autorizaciones y auditoría

**Versión:** 1.0 · **Estado:** roles y matriz aprobados.  
**Sistema:** Inventario Inteligente · **Fecha:** 19 de noviembre de 2026.

**Revisión local:** 22 de noviembre de 2026; [decisiones ratificadas](docs/DECISIONES.md).

## 1. Principios

Cuatro roles predefinidos: **Administrador (ADM)**, **Compras (COM)**, **Almacén (ALM)** y **Producción (PRO)**. No se requiere un diseñador de roles arbitrarios en V1. Autenticación personal; autorización **en cada endpoint FastAPI**, con denegación por defecto. Mostrar u ocultar botones en Kotlin es conveniencia, **nunca control suficiente de seguridad**.

**Leyenda:** `C` consultar; `E` ejecutar/crear/modificar operación ordinaria; `S` solicitar autorización; `A` aprobar/rechazar solicitudes; `—` no autorizado. Si una celda tiene varios permisos, aplican todos. **Nadie podrá aprobar su propia solicitud de operación controlada.**

## 2. Matriz aprobada

| Operación | ADM | COM | ALM | PRO |
|---|:---:|:---:|:---:|:---:|
| Consultar inventario y existencias | C | C | C | C |
| Mantener catálogo de materiales y productos | E | — | — | — |
| Mantener fichas de proveedores (D17) | E | E | — | — |
| Consultar proveedores registrados | C | C | C | — |
| Registrar entradas y salidas físicas ordinarias | E | — | E | — |
| Solicitar ajuste de inventario | S | — | S | — |
| Aprobar/rechazar ajuste | A | — | — | — |
| Registrar pedido externo | E | E | — | — |
| Consultar pedidos externos | C | C | C | — |
| Modificar fechas y cantidades aún no recibidas | E | E | — | — |
| Cancelar saldo pendiente | E | E | — | — |
| Confirmar recepción física | E | — | E | — |
| Registrar devolución física al proveedor (D19) | E | — | E | — |
| Registrar reposición acordada externamente (D20) | E | E | — | — |
| Reabrir explícitamente pedido para corrección (D18) | E | — | — | — |
| Solicitar corrección de recepción | S | — | S | — |
| Aprobar/rechazar corrección de recepción | A | — | — | — |
| Consultar predicciones y recomendaciones | C | C | C | C |
| Gestionar estados de recomendaciones | E | E | — | — |
| Crear planes de producción | E | — | — | E |
| Consultar planes de producción | C | C | C | C |
| Registrar salidas físicas vinculadas a un plan Planificado o En proceso | E | — | E | — |
| Editar planes planificados | E | — | — | E |
| Iniciar y completar planes, o cancelar un plan Planificado | E | — | — | E |
| Solicitar cambio/cancelación de plan en proceso | S | — | — | S |
| Aprobar/rechazar cambio de plan en proceso | A | — | — | — |
| Crear y activar versiones de BOM | E | — | — | E |
| Consultar versiones de BOM | C | C | C | C |
| Consultar auditoría integral | C | — | — | — |
| Gestionar usuarios y roles asignados | E | — | — | — |
| Configurar IA, plazos, cobertura y notificaciones | E | — | — | — |

Reportes y alertas se entregan a ADM y COM. ALM y PRO pueden consultar recomendaciones dentro de la aplicación, sin recibir estas notificaciones. La demo usará cinco cuentas: dos ADM, una COM, una ALM y una PRO; sin contraseñas versionadas. Solo materiales tienen stock físico en V1.

**Aclaraciones:** el Administrador también puede ejecutar operaciones ordinarias, pero las autorizaciones dobles requieren **un usuario aprobador diferente** al solicitante, aunque ambos tengan rol ADM. Si solo existe un administrador y él creó una solicitud, el sistema no puede autorizar autoaprobación: la solicitud espera a otro administrador habilitado o debe ser cancelada/reiniciada por un solicitante diferente según procedimiento auditado.

## 3. Flujos de autorización

### Ajuste de inventario

1. ALM (o ADM como solicitante) crea solicitud: material, conteo real, diferencia, referencia, motivo.
2. No cambia stock hasta resolución.
3. ADM diferente del solicitante aprueba o rechaza. Si hubo cambios de stock desde el conteo, bloquear aprobación y solicitar revisión, aunque el saldo vuelva al mismo valor. Si hay conflicto o se produciría negativo, no ejecutar: conservar solicitud **Pendiente**, registrar motivo y permitir rechazo seguido de nueva solicitud. No recalcular ni aplicar silenciosamente la diferencia original.
4. Al aprobar: evento de auditoría, movimiento compensatorio, stock y estado de solicitud **en una transacción**.

### Corrección de recepción

1. ALM/ADM solicita corrección referenciando recepción inmutable: cantidad equivocada, cantidad real, motivo.
2. ADM distinto del solicitante revisa. No se editan recepciones originales.
3. Al aprobar: movimiento compensatorio + saldo de partida + proyección + historial derivado en transacción; impedir stock negativo y doble aprobación.
4. Para un pedido cerrado, ADM realiza primero la reapertura explícita con motivo; después se solicita la corrección y otro ADM la aprueba, sin autoaprobación (D18). La reapertura no mueve stock por sí misma.
5. Una **devolución física** al proveedor no es una corrección: usar movimiento distinto.

### Devolución física y reposición (D19–D20)

1. ALM/ADM registra directamente la devolución con motivo y referencia a la recepción, sin segundo aprobador. Descontar stock una sola vez, sin negativos, y auditar en la misma transacción.
2. Conservar la entrega original y el estado del pedido; no reabrirlo automáticamente ni generar pendiente por la devolución.
3. Si existe acuerdo externo de reposición, COM/ADM lo registra por separado, vinculado a la devolución. Registrar no mueve stock ni crea un acuerdo con el proveedor.
4. ALM/ADM confirma la recepción física de la reposición para incrementar existencias; COM no puede confirmar esa entrada.

### Modificación de plan en proceso

1. PRO/ADM solicita cambio de cantidad, fecha o composición con motivo.
2. ADM distinto del solicitante revisa. Mientras esté pendiente, plan y proyección confirmada permanecen en versión vigente.
3. Al aprobar: aplicar cambio una sola vez; mantener historial, BOM asociada/versionada, salidas consumidas y recalcular **solo lo pendiente**.
4. Al rechazar: plan anterior sin cambio.

En cualquier aprobación con conflicto por condiciones cambiantes, conservar Pendiente, sin efectos parciales y con motivo auditado. No es un cuarto estado: el conflicto es información de la solicitud. Una nueva aprobación exige resolver la causa; un conteo desactualizado no se corrige editando silenciosamente la solicitud.

## 4. Compras externas: autorización ordinaria sin segundo aprobador

- COM/ADM puede registrar la referencia externa y las partidas, modificar fechas, ajustar cantidades todavía no recibidas o cancelar saldos **directamente con auditoría**.
- Cambiar un pedido en la aplicación **no modifica** nada en el sistema externo. Corresponde al usuario registrar un cambio ya realizado o confirmado allí.
- No puede editar una recepción física confirmada ni reducir la cantidad vigente solicitada por debajo de lo recibido. Solo ALM/ADM confirma entrada física.
- Pedidos atrasados y partidas canceladas causan nuevo cálculo de abastecimiento; no acreditan inventario ficticio.

## 5. Seguridad básica

- Hash de contraseñas con algoritmo robusto recomendado (p. ej. Argon2id) y verificación segura; nunca guardar contraseñas en texto plano o logs.
- Sesiones/token de acceso con caducidad y firma segura; revocación/cierre de sesión según diseño. Tokens/secretos en configuración del servidor, jamás embebidos en app Kotlin, código fuente o repositorio.
- HTTPS al desplegar; desarrollo local segregado. Validar permisos, propiedad/contexto, estados, unidades e idempotencia también en backend.
- Auditar usuario e identificador, rol, instante UTC con representación local `America/Mexico_City`, operación, entidad, valores anteriores y nuevos, motivo, decisión y clave de correlación/idempotencia. No filtrar contraseñas ni tokens en auditoría.
- Transacciones PostgreSQL, restricciones y/o bloqueos por fila para existencias, saldo de pedido, recepciones y aprobaciones. Repetir petición no debe volver a descontar/acreditar stock.
- Negar acciones de cuentas deshabilitadas. No permitir escalamiento de rol mediante campos manipulables en el cliente.

## 6. Pruebas de seguridad obligatorias

- COM intenta confirmar recepción → **403**.
- ALM intenta cambiar importe/cantidad de pedido externo → **403**.
- PRO intenta aprobar su propio cambio → **403**.
- ADM solicitante intenta aprobar su propia solicitud → **403**.
- COM intenta modificar BOM → **403**.
- Petición sin sesión a endpoint protegido → **401**.
- Dos ADM intentan aprobar la misma solicitud simultáneamente → **un solo efecto**.
- Dos ALM intentan consumir más material que el stock disponible → nunca inventario negativo.
- Token expirado o credenciales inválidas → denegación sin revelar datos internos.

## 7. Trazabilidad

Los identificadores de reglas de negocio y pruebas están en `REGLAS_NEGOCIO.md` y `CRITERIOS_ACEPTACION.md`. Actualizar matriz y pruebas simultáneamente si se cambia una autorización con aprobación del responsable de negocio.
