# RaceFinder

Encuentra tus fotos de una carrera por el número de dorsal. Todo se procesa en tu equipo.

[![RaceFinder checks](https://github.com/AVL05/RaceFinder/actions/workflows/ci.yml/badge.svg)](https://github.com/AVL05/RaceFinder/actions/workflows/ci.yml)
[![Licencia MIT](https://img.shields.io/badge/licencia-MIT-green.svg)](LICENSE)

![Resultados del dorsal 184 con la lectura recortada sobre la miniatura](docs/images/busqueda-dorsal.webp)

*Captura de RaceFinder con la foto ilustrativa del proyecto.*

## Qué problema resuelve

Después de una carrera hay cientos o miles de fotos y solo unas pocas son tuyas. RaceFinder lee los dorsales de todas, reúne las del tuyo y te deja guardar los originales, sin subir las fotos a ningún servicio.

## Características

- Lectura de dorsales con OCR, búsqueda exacta y de números parecidos.
- Revisión manual: confirmar, descartar o añadir un dorsal.
- Álbumes por carrera, con rango de dorsales propio.
- Búsqueda por cara **opcional**, con consentimiento y borrado de datos.
- Importación de carpetas en segundo plano, que continúa tras reiniciar.
- Exportación de originales, ZIP y catálogo CSV.
- CPU por defecto; NVIDIA CUDA o DirectML opcionales.

| Primer arranque | Visor y revisión |
| --- | --- |
| ![Biblioteca vacía con las opciones para importar](docs/images/pantalla-inicial.webp) | ![Visor con la caja del dorsal 184 y sus controles de revisión](docs/images/visor-dorsal.webp) |

## Arquitectura y tecnologías

```mermaid
flowchart LR
    UI["React + Vite"] -->|HTTP /api| API["FastAPI"]
    API --> DB[("SQLite · WAL")]
    API --> FS["Biblioteca en disco"]
    API --> W["Trabajadores"]
    W --> ONNX["RapidOCR · ONNX Runtime"]
    W --> FACE["YuNet + SFace (opcional)"]
```

Python 3.12, FastAPI, SQLite, ONNX Runtime y OpenCV en el backend. React, Vite y Tailwind CSS en la interfaz. pytest y Playwright para las pruebas. [Arquitectura](docs/ARCHITECTURE.md) · [Decisiones técnicas](docs/TECHNICAL_DECISIONS.md)

## Requisitos

| Componente | Versión |
| --- | --- |
| Windows | 10 u 11, 64 bits |
| Node.js | 24 |
| pnpm | 12.16.1 |
| Python | **3.12** (RapidOCR 1.4.4 no admite 3.13 ni posteriores) |
| RAM | 8 GB recomendados |

La primera vez necesitas conexión para descargar dependencias. La búsqueda por cara descarga además sus modelos (unos 40 MB) al activarla.

## Instalación

```powershell
winget install Python.Python.3.12 --scope user
# Instala Node.js 24 desde https://nodejs.org y abre una terminal nueva
npm install -g pnpm@12.16.1
git clone https://github.com/AVL05/RaceFinder.git
cd RaceFinder
.\RaceFinder.cmd
```

`RaceFinder.cmd` (o doble clic sobre él) comprueba los requisitos, prepara el entorno dentro del proyecto, compila la interfaz y la abre. Equivale a `pnpm start`. Ciérralo con `Ctrl+C`.

## Configuración

Se configura con variables de entorno. Las más usadas:

| Variable | Efecto |
| --- | --- |
| `RACEFINDER_DATA` | Carpeta de la biblioteca (por defecto `data/`). |
| `RACEFINDER_DEVICE` | `auto`, `cpu`, `cuda` o `dml`. |
| `RACEFINDER_GPU` | `0` no instala nada de GPU; `1` acepta la descarga sin preguntar. |
| `RACEFINDER_PERFORMANCE_V2` | `1` activa el perfil de rendimiento opcional. |

[Todas las opciones, copias de seguridad y resolución de problemas](docs/OPERATIONS.md)

## Uso

1. Crea un álbum para la carrera (opcional) y pulsa **Carpeta** o **Añadir fotos**.
2. Escribe tu dorsal y pulsa **Enter**. Los resultados aparecen mientras se analiza.
3. Selecciona las fotos y guárdalas en una carpeta o descárgalas en ZIP.

[Guía de uso](docs/USER_GUIDE.md)

## CPU y GPU

| Modo | Estado en 1.0.0 |
| --- | --- |
| CPU | Predeterminado. Probado en CI (Windows) y en local. |
| NVIDIA CUDA 13 (driver 580+) | Probado en RTX 3050 Laptop. |
| DirectML (DirectX 12) | Probado en RTX 3050 Laptop. Las inferencias van de una en una. |
| AMD, Intel y otras NVIDIA | Sin probar. |
| Linux y macOS | Sin probar. |

Si el iniciador detecta una NVIDIA, **pregunta antes** de descargar el soporte de GPU (varios GB). Si la GPU falla al cargar, se usa la CPU.

## Performance V2 (opcional)

```powershell
$env:RACEFINDER_PERFORMANCE_V2 = '1'   # activar, y reiniciar RaceFinder
Remove-Item Env:RACEFINDER_PERFORMANCE_V2   # volver al perfil predeterminado
```

Ajusta las sesiones de ONNX Runtime, reparte la memoria de la GPU y evita copias de imagen. Medición histórica en un i7-12650H con RTX 3050 Laptop, 220 fotos reales, dos pasadas:

| Métrica | Predeterminado de referencia | Performance V2 |
| --- | ---: | ---: |
| Fotos por segundo | 1,884 | 2,632 (+39,7 %) |
| Latencia p95 | 3,589 s | 2,294 s (−36,1 %) |
| RAM máxima | 2.140 MiB | 1.783 MiB (−16,7 %) |
| VRAM máxima | 1.908 MiB | 1.889 MiB (−1,0 %) |

Las salidas coincidieron en las 220 fotos. Son cifras de **un equipo**, con variación notable entre pasadas: no están garantizadas en otro. En la prueba de la 1.0.0 con 100 fotos **sintéticas** en ese portátil, el perfil rindió casi igual que el predeterminado (3,40 frente a 3,54 fotos/s), con menos VRAM (1,6 frente a 3,7 GiB) y menos RAM (1,5 frente a 2,0 GiB). [Metodología, limitaciones y cómo reproducirlo](docs/PERFORMANCE-V2.md)

## Privacidad y reconocimiento facial

- Las fotos, lecturas y vectores faciales se quedan en la biblioteca local. No se envían a ningún servicio ni se usan para entrenar modelos.
- La búsqueda por cara está **desactivada** y exige consentimiento explícito. **Borrar todos los datos faciales** elimina vectores y recortes.
- La biblioteca no se cifra y la aplicación no tiene contraseña. Con `--network`, cualquiera en tu red puede ver y borrar la biblioteca.
- Los datos biométricos tienen un tratamiento especial en el RGPD y en otras normativas. Si procesas fotos de otras personas, **eres responsable** de tener base legal, informarles y atender sus derechos. RaceFinder no garantiza por sí solo ese cumplimiento.

[Modelo de amenazas y cómo avisar de una vulnerabilidad](SECURITY.md)

## Pruebas

```powershell
pnpm test                                      # backend (pytest)
pnpm --dir frontend exec playwright test       # navegador, de extremo a extremo
```

[Resultados de la versión 1.0.0](docs/VALIDATION_REPORT.md)

## Limitaciones conocidas

- **No hay cifras de precisión sobre fotos reales.** Falta un conjunto etiquetado; el [procedimiento para medirla](docs/EVALUATION.md) está preparado.
- Los dorsales tapados, doblados, muy lejanos o desenfocados pueden no leerse, y relojes o carteles pueden leerse como dorsales.
- La similitud facial no es una probabilidad y su umbral no está calibrado con datos propios.
- Sin autenticación ni uso multiusuario: no está pensado para publicarse en internet.

## Documentación

| Para… | Consulta |
| --- | --- |
| Usar la aplicación | [Guía de uso](docs/USER_GUIDE.md) |
| Configurar, copiar, actualizar y resolver problemas | [Operación](docs/OPERATIONS.md) |
| Entender el código y la API | [Arquitectura](docs/ARCHITECTURE.md), [API](docs/API.md), [decisiones](docs/TECHNICAL_DECISIONS.md) |
| Medir precisión y rendimiento | [Evaluación](docs/EVALUATION.md), [Performance V2](docs/PERFORMANCE-V2.md), [validación](docs/VALIDATION_REPORT.md) |
| Ver cambios y planes | [Changelog](CHANGELOG.md), [hoja de ruta](docs/ROADMAP.md) |

## Contribuir

Lee la [guía de contribución](CONTRIBUTING.md). Usa material sintético o que tengas permiso para compartir.

## Licencia

MIT. Los modelos y dependencias conservan sus licencias. [LICENSE](LICENSE) · [Avisos de terceros](THIRD_PARTY_NOTICES.md)
