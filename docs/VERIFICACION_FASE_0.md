# Verificación de Fase 0

Fecha: **22 de noviembre de 2026**. Entrega: incorporación del paquete, 16 decisiones y estructura documental. Esta evidencia no acredita funcionalidad de una aplicación.

Informe histórico del cierre de Fase 0. Las cantidades de archivos y autorizaciones indicadas abajo corresponden a ese momento; para el estado posterior consultar el tablero y la evidencia de Fase 1.

## Estado inicial y cambios

La carpeta solo contenía `.git`; Git registraba un README vacío eliminado localmente. Se creó un README con contenido autorizado, sin restaurar archivos ajenos ni modificar commits. Se incorporaron los seis documentos del ZIP y se ajustaron según los acuerdos. Se añadieron documentos en `docs/`, README de responsabilidades y `.gitignore`. ZIP original conservado; hash en [decisiones](DECISIONES.md).

## Comprobaciones realizadas

| Comprobación | Resultado |
|---|---|
| Inspección `git status --short --branch`, `git ls-files`, listado de archivos | Repositorio existente; sin código previo en carpeta de trabajo |
| Lectura de los seis documentos y comparación con acuerdos | Revisión incorporada; restricciones de IA propia y alcance conservadas |
| `git --version` | 2.56.0.windows.4 |
| `py -3.13 --version` | Python 3.13.4 tras comprobación autorizada fuera del entorno restringido |
| Consulta de sistema operativo | Windows 11 Home 64 bits, 10.0.26200 |
| Consulta inicial `wsl --status`, `wsl --list --verbose` | Antes de la instalación del usuario, WSL informó no instalado |
| Captura posterior del usuario: `wsl --version`, `wsl --status` | WSL 3.0.5.0, kernel 6.18.58.1-1, versión predeterminada 2. Aviso referido a WSL 1 |
| Salida del usuario: `docker version` | Cliente y Engine 29.9.3; Docker Desktop 4.99.0 (245822); desktop-linux; servidor linux/amd64 |
| Salida del usuario: `docker compose version` | Docker Compose v5.7.0 |
| Salida del usuario: `docker run --rm hello-world` | Imagen descargada y contenedor ejecutado: «Hello from Docker!»; mensaje inicial de imagen no encontrada localmente seguido de descarga exitosa |
| Lectura UTF-8 estricta y bloques Markdown | 18 documentos válidos, sin caracteres de sustitución ni bloques de código sin cerrar |
| Enlaces Markdown locales comprobados con PowerShell y `Test-Path` | 46 referencias locales válidas en la revisión final |
| IDs extraídos de tablas/reglas con expresiones regulares | 122 criterios CA únicos, 50 reglas RN únicas y 16 decisiones D registradas |
| `git check-ignore --no-index -q` con ejemplos sin crear archivos | 6 rutas sensibles/generadas ignoradas y 4 rutas versionables permitidas |
| `rg --files --hidden -g '!.git'` | 19 archivos: 18 Markdown y `.gitignore`; sin código ejecutable de aplicación |
| `git diff --check` | Sin errores; aviso informativo de conversión LF/CRLF por configuración existente de Git |

Se revisaron referencias antiguas a períodos no definidos, recepciones previstas sin hora como único caso de fin de día, inventario de terminados y prioridad forzada por alerta. Se actualizaron los pasajes afectados. Esto es revisión documental, no prueba matemática ni funcional de los 122 escenarios.

Resultado: **F0-01 a F0-05 verificados; Fase 0 completada**. Avance **5 % del proyecto / 100 % de Fase 0**, según [tablero](TABLERO.md). Fase 1 sin autorización de inicio.

Las consultas iniciales de Python y CIM devolvieron acceso denegado por las restricciones del entorno. Se repitió la consulta necesaria con autorización; la versión de Python y Windows se obtuvo correctamente. El asistente no instaló herramientas ni reinició el equipo. Posteriormente, el usuario instaló WSL/Docker y compartió la captura y las salidas registradas arriba; no se atribuyen esas ejecuciones al asistente. El digest comunicado para hello-world fue `sha256:1e4c05b897a751332ce85c7e9449da2d93514ea2dea6dbb0e2753c9e949b2bfa`.

## Cómo reproducir la revisión básica

Desde PowerShell en la carpeta del proyecto:

```powershell
git status --short
git diff --check
git check-ignore --no-index .env deploy/.env backend/.venv/example.txt apps/kotlin/local.properties
git check-ignore --no-index deploy/.env.example simulations/README.md apps/kotlin/gradle/wrapper/gradle-wrapper.jar
```

La primera comprobación de exclusiones debe listar los cuatro archivos de ejemplo (no es necesario crearlos). La segunda no debe listar ninguno y su código de salida 1 significa que no se ignoran. `git diff --check` solo cubre cambios rastreados; también se revisarán los nuevos documentos mediante lectura y validación de enlaces.

Abrir [README](../README.md), [decisiones](DECISIONES.md) y [criterios](../CRITERIOS_ACEPTACION.md); comprobar que cada acuerdo tiene regla y escenario asociados. Enlaces externos de instalación contrastados con documentación oficial; los restantes enlaces locales se comprobaron contra archivos existentes.

## Pendiente y no ejecutado

- No se inventarió explícitamente la RAM ni se midió capacidad para la carga futura; esto no impide cerrar la preparación básica, cuya prueba real ya pasó. Las pruebas de servicios e integración corresponden a fases posteriores, según [la guía](ENTORNO_DESARROLLO.md).
- No existen ni se ejecutaron tests de API, PostgreSQL, inventario, IA o Kotlin. Los casos CA son especificaciones futuras.
- No se crearon usuarios reales, datos simulados, credenciales, modelos ni servicios.
- No se hicieron commits, pushes ni despliegues. Fase 1 sin iniciar.
