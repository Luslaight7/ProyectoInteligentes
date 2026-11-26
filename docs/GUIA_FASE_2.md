# Guía de Fase 2 — primer bloque: catálogo de materiales

La Fase 2 fue autorizada el 22 de noviembre de 2026. Esta guía corresponde al primer incremento: fichas de materiales. El usuario ya confirmó el alta (201) y la consulta (200). Continúa con [movimientos](GUIA_FASE_2_MOVIMIENTOS.md) y después [pedidos/recepciones](GUIA_FASE_2_COMPRAS.md). Ajustes y correcciones siguen pendientes.

## 1. Qué estamos aprendiendo

Un **catálogo** describe qué material existe en el sistema: código, nombre y unidad. Por ejemplo, `TORNILLO-M6` identifica un material que se mide en piezas. Registrarlo no significa haber recibido tornillos ni tener existencias disponibles.

Una **migración** cambia la estructura de la base de datos de forma ordenada. `0003_materials` añade la tabla de materiales, conservando usuarios, sesiones y auditoría anteriores. Una **transacción** guarda el material y su auditoría juntos; si uno falla, se deshacen ambos.

No necesitas descargar otra aplicación para este bloque. Seguimos utilizando Docker Desktop, PowerShell y el navegador. Swagger, en `/docs`, sirve para aprender y probar la API; la interfaz Kotlin se desarrollará en su fase.

## 2. Actualizar y abrir

Si Codex ya dejó la API actualizada y saludable en esta entrega, basta con recargar [la documentación interactiva](http://127.0.0.1:8000/docs). Para arrancar desde una terminal nueva o aplicar los archivos en otra ocasión:

```powershell
Set-Location 'C:\Users\LuSlaight\Documents\ProyectoInteligentes'
docker compose up --build -d --wait
docker compose exec -T api alembic current
```

La revisión del catálogo fue `0003_materials`; movimientos añadió `0004_inventory`; compras/recepciones usa actualmente `0005_purchasing (head)`. Debe seguir respondiendo [health](http://127.0.0.1:8000/health) con `{"status":"ok","database":"ok"}`.

Tu administrador anterior sigue siendo válido. No necesitas repetir `bootstrap-admin`. Si Swagger perdió la sesión o recibes 401, usa `POST /auth/login` con tus credenciales y pega el nuevo `access_token` en **Authorize**, como en la [guía de Fase 1](GUIA_FASE_1.md#5-probar-con-swagger-ui).

## 3. Primera práctica: crear y consultar un material

1. En `/docs`, encuentra la sección **Materiales** y abre **POST /materials — Crear material (Administrador)**.
2. Pulsa **Try it out** y sustituye el cuerpo completo por:

```json
{
  "sku": "TORNILLO-M6",
  "name": "Tornillo galvanizado M6",
  "unit": "pza"
}
```

3. Pulsa **Execute**. Debes obtener **201**, que significa «creado». La respuesta contiene `id`, `is_active: true` y las fechas del registro. Guarda el `id` para la práctica siguiente.
4. Abre **GET /materials — Consultar catálogo de materiales**, pulsa **Try it out** y **Execute**, dejando sin seleccionar los filtros opcionales. Debes obtener **200** con el material dentro de una lista.

`sku` es el código único del material. Es una elección técnica de identificación, distinta del UUID interno `id`. El código admite 1–40 caracteres: letras mayúsculas sin acentos, números, guion y guion bajo; debe empezar con letra o número. El nombre admite 1–120 caracteres, quitando espacios exteriores. Estos límites técnicos iniciales están documentados; no son nuevas reglas de abastecimiento.

Si repites el mismo POST, recibirás **409**: el código ya existe. Eso evita crear dos fichas del mismo código. Consulta el material existente para continuar.

## 4. Unidades y consultas

**GET /materials/units** devuelve las tres unidades disponibles:

| Código | Unidad | Decimales previstos para cantidades |
|---|---|---:|
| `pza` | Pieza | 0 |
| `kg` | Kilogramo | Hasta 3 |
| `m` | Metro | Hasta 3 |

Aquí guardamos la unidad; el [bloque de movimientos](GUIA_FASE_2_MOVIMIENTOS.md) valida cantidades positivas, piezas enteras y decimales exactos. No hay conversiones de cajas o rollos.

**GET /materials/{material_id}** consulta una ficha por el `id` devuelto al crearla. **GET /materials** acepta `is_active` y `unit` como filtros opcionales; omitirlos incluye activos e inactivos y todas las unidades. La lista está ordenada por código. `limit` indica cuántos registros devolver (1–100, por defecto 50); `offset` indica cuántos saltar (por defecto 0).

## 5. Cambiar nombre o desactivar

En **PATCH /materials/{material_id}**, escribe el `id` real de tu material, pulsa **Try it out** y usa, por ejemplo:

```json
{
  "name": "Tornillo galvanizado M6 x 20",
  "reason": "Completar la medida del catálogo"
}
```

Debe devolver **200**. `reason` es el motivo: de 3–300 caracteres después de quitar espacios exteriores. Para desactivar, envía:

```json
{
  "is_active": false,
  "reason": "Material fuera de uso en esta práctica"
}
```

El material conserva su `id`, código e historial. Para reactivarlo, envía `is_active: true` y un motivo. `true` y `false` son valores booleanos, sin comillas. No se acepta `null`, una petición sin cambios solicitados ni campos ajenos al contrato. Repetir un valor que ya tiene devuelve la ficha y no registra una modificación ficticia.

Este incremento permite editar nombre y activación. Código y unidad no se editan mediante este PATCH; no hay endpoint DELETE. Un eventual cambio de unidad necesita un procedimiento que conserve el significado del historial y no convierta cantidades silenciosamente. No se ha implementado ese procedimiento.

## 6. Permisos y códigos de respuesta

| Acción | Administrador | Compras, Almacén, Producción |
|---|---|---|
| Consultar materiales y unidades | Permitido | Permitido |
| Crear, renombrar, desactivar o reactivar | Permitido | 403 |

| Código | Significado en este bloque |
|---|---|
| 200 | Consulta o modificación correcta |
| 201 | Material creado |
| 401 | Falta sesión válida; volver a iniciar sesión si expiró |
| 403 | El rol no tiene permiso para la acción |
| 404 | El identificador no corresponde a un material |
| 409 | Código de material ya registrado, aunque esté inactivo |
| 422 | Datos inválidos o campos no admitidos; revisar `detail` |

El servidor verifica permisos. La auditoría registra quién cambió el material, cuándo, motivo, valores anteriores/nuevos y correlación con la petición. Se guarda en PostgreSQL; todavía no existe una pantalla o endpoint general para explorar auditoría.

## 7. Pruebas automáticas y siguiente bloque

```powershell
docker compose exec -T api pytest -q
```

Las pruebas usan esquemas temporales; no borran tus usuarios ni tus materiales. El informe de resultados está en [VERIFICACION_FASE_2.md](VERIFICACION_FASE_2.md).

Continúa con la [práctica de existencias y movimientos](GUIA_FASE_2_MOVIMIENTOS.md). Los parámetros de abastecimiento y el procedimiento de reapertura/devoluciones siguen pendientes según [P03/P04](DECISIONES_PENDIENTES.md). Fase 3 requiere una aprobación posterior.
