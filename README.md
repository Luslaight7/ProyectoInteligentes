# Sistema Inteligente de Predicción y Abastecimiento de Inventario

[Guía paso a paso para ejecutar el proyecto en Windows y Android](ejecutar_proyecto.md).

Proyecto académico para una empresa ficticia de componentes y tableros eléctricos. Busca explicar **qué material comprar, cuánto, cuándo y por qué**, mediante IA implementada por el equipo y reglas de abastecimiento verificables.

**Estado al 3 de diciembre de 2026.** Las fases 0 a 9 están verificadas y la V1 fue aceptada. El avance del alcance acordado es del **100 %**. La API local tiene aplicada la migración `0021_android_target` y la app principal de Android recibió y abrió un reporte por Firebase. Consulta el [tablero](docs/TABLERO.md), la [demostración de Fase 9](docs/GUIA_ENTREGA_FASE_9.md) y la [evidencia de aceptación](CRITERIOS_ACEPTACION.md#evidencia-para-la-aceptación-final).

Para usar lo implementado: [guía de Fase 1](docs/GUIA_FASE_1.md), [catálogo](docs/GUIA_FASE_2.md), [movimientos](docs/GUIA_FASE_2_MOVIMIENTOS.md), [compras/recepciones](docs/GUIA_FASE_2_COMPRAS.md) y [aceptación de cierre de Fase 2](docs/GUIA_CIERRE_FASE_2.md). Con Docker Desktop abierto y `.env` ya generado:

```powershell
docker compose up --build -d --wait
docker compose exec -T api pytest -q
```

API local: [health](http://127.0.0.1:8000/health) y [documentación interactiva](http://127.0.0.1:8000/docs). No hay cuenta predeterminada: en una instalación nueva se crea el primer administrador siguiendo la guía. En este equipo ya existe; se conserva al actualizar.

## Alcance acordado

- Una empresa y un almacén; stock físico solo de materiales, nunca negativo.
- Productos terminados con catálogo, demanda, planes básicos y BOM de un nivel versionadas; sin stock físico propio.
- Registro manual de pedidos realizados fuera de la aplicación, recepciones parciales, ajustes autorizados e historial auditable.
- IA propia: regresión múltiple por descenso del gradiente, árbol de regresión y detector de patrones. NumPy/Pandas son apoyo; modelos prehechos y APIs externas no sustituyen los algoritmos.
- Datos simulados reproducibles: 24 meses diarios, 6 productos terminados y 30 materiales.
- Pronósticos hasta 90 días; conciliación de pronóstico y planes por producto/día; recomendaciones explicables con límites visibles.
- Cuatro roles: Administrador, Compras, Almacén y Producción. Demo futura con cinco cuentas, incluidos dos administradores.
- Reportes martes/jueves a las 10:00 y evaluación diaria a las 07:00, hora `America/Mexico_City`; destinatarios ADM/COM.
- Android y escritorio mediante Kotlin/Compose Multiplatform.

Quedan fuera: ERP completo, integración automática con ERP, compras/pagos automáticos, elección o recomendación de proveedores, BOM multinivel, varios almacenes, inventario físico de terminados, chatbot/LLM y clientes web/iOS como requisito.

## Cómo leer el proyecto

1. [Decisiones del usuario](docs/DECISIONES.md): 16 respuestas y cambios sobre el paquete original.
2. [Reglas de negocio](REGLAS_NEGOCIO.md): comportamiento aprobado y casos no calculables.
3. [Permisos](MATRIZ_PERMISOS.md): quién puede hacer cada operación.
4. [Arquitectura de IA](ARQUITECTURA_IA.md): fórmulas y comparación de algoritmos propios.
5. [Criterios de aceptación](CRITERIOS_ACEPTACION.md): pruebas futuras; redactarlas no equivale a ejecutarlas.
6. [Plan maestro](PLAN_MAESTRO_CODEX.md) y [tablero](docs/TABLERO.md): fases, entregables y evidencia.

Para aprender: [glosario](docs/GLOSARIO.md), [casos de uso](docs/CASOS_DE_USO.md) y [guía del entorno](docs/ENTORNO_DESARROLLO.md). Las reglas de colaboración están en [AGENTS.md](AGENTS.md). Las decisiones todavía abiertas están en [pendientes](docs/DECISIONES_PENDIENTES.md).

## Arquitectura prevista

Un **monolito modular** es un solo backend organizado por responsabilidades. Los clientes se comunican con la API; nunca acceden directamente a PostgreSQL. Las reglas empresariales se implementarán en Python, sin duplicarlas en Kotlin.

```mermaid
flowchart TD
    A[Android y escritorio: Kotlin Compose] --> B[FastAPI: autenticación y permisos]
    B --> C[Inventario, pedidos externos, planes y BOM]
    B --> D[IA propia: pronóstico y patrones]
    D --> E[Conciliación diaria y abastecimiento]
    C --> E
    C --> F[(PostgreSQL)]
    D --> F
    E --> F
    E --> G[Reportes y alertas para ADM y Compras]
```

Python/FastAPI, SQLAlchemy/Alembic y PostgreSQL ya forman la base técnica. Docker Compose aloja API y BD. El proveedor push y los componentes pendientes se elegirán en sus fases. Versiones y decisiones de esta base en [ADR 0001](docs/adr/0001-base-y-sesiones.md).

## Estructura actual

```text
ProyectoInteligentes/
├── README.md
├── AGENTS.md
├── PLAN_MAESTRO_CODEX.md
├── REGLAS_NEGOCIO.md
├── ARQUITECTURA_IA.md
├── MATRIZ_PERMISOS.md
├── CRITERIOS_ACEPTACION.md
├── .gitignore
├── .env.example
├── compose.yaml
├── backend/
│   ├── README.md
│   ├── Dockerfile
│   ├── .dockerignore
│   ├── pyproject.toml
│   ├── requirements.in
│   ├── requirements.txt
│   ├── alembic.ini
│   ├── app/                 # identidad, materials/, inventory/ y purchasing/
│   ├── migrations/          # revisiones 0001 a 0009
│   └── tests/               # pruebas sobre PostgreSQL
├── apps/kotlin/README.md
├── simulations/README.md
├── deploy/
│   ├── README.md
│   └── init-local.ps1
└── docs/
    ├── DECISIONES.md
    ├── DECISIONES_PENDIENTES.md
    ├── CASOS_DE_USO.md
    ├── GLOSARIO.md
    ├── TABLERO.md
    ├── ENTORNO_DESARROLLO.md
    ├── VERIFICACION_FASE_0.md
    ├── GUIA_FASE_1.md
    ├── VERIFICACION_FASE_1.md
    ├── GUIA_FASE_2.md
    ├── VERIFICACION_FASE_2.md
    ├── GUIA_FASE_2_MOVIMIENTOS.md
    ├── VERIFICACION_FASE_2_MOVIMIENTOS.md
    ├── GUIA_FASE_2_COMPRAS.md
    ├── VERIFICACION_FASE_2_COMPRAS.md
    └── adr/0001-base-y-sesiones.md
```

## Ejemplo del recorrido de un pedido

Con 20 piezas, Compras registra un pedido externo de 100: stock físico sigue en 20. Almacén confirma recepción de 40: stock pasa a 60 y quedan 60 pendientes. Reintentar la misma recepción no vuelve a sumarla. La proyección incluye únicamente las 60 pendientes en su fecha fiable, al final del día; nunca las suma al stock físico actual. Una corrección requiere solicitud y aprobación por otra persona, conservando el registro original.

## Trabajo por etapas

Primero se explica el cambio, luego se realiza y se verifica. Se revisan diferencias antes de integrar; commits, pushes, despliegues y cambios destructivos requieren autorización explícita. Cada entrega identifica pruebas realmente ejecutadas y pendientes. No se avanza de fase sin aprobación del usuario.

La guía del entorno conserva la preparación Windows. Las guías de las fases 1 a 3 permiten arrancar y comprobar lo implementado. El 100 % exige la aplicación integrada y aceptada, sin correcciones conocidas pendientes dentro del alcance aprobado.
