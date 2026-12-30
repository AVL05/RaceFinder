# Informe de validación · 1.0.0

Equipo local: Windows 11, i7-12650H, 16 GB, RTX 3050 Laptop (4 GB, driver 621.47). Python 3.12.10, Node.js 24.

## Resultados

| Prueba | Resultado | Cómo |
| --- | --- | --- |
| Backend, perfil predeterminado (CUDA) | PASS, 152 de 152 | `pytest -q backend/tests` |
| Backend con Performance V2 | PASS, 152 de 152 | Con `RACEFINDER_PERFORMANCE_V2=1` |
| Backend en CPU, entorno nuevo | PASS, 144; 8 omitidas | Las omitidas necesitan los fixtures que descarga el E2E |
| Backend en DirectML, con y sin V2 | PASS, 144; 8 omitidas | `onnxruntime-directml` 1.24.4 en un entorno desechable |
| Navegador de extremo a extremo | PASS, 10 de 10 | Playwright con Edge; la CI usa Chromium |
| Compilación de la interfaz | PASS | `pnpm run build` |
| Lint de Python | PASS | `ruff check backend` |
| Dependencias | PASS con una excepción | `pnpm audit` y `pip-audit`; ver abajo |
| Modo red y desarrollo | PASS | Peticiones desde la IP de la LAN del propio equipo |
| Instalación desde un clon limpio | PASS | `RaceFinder.cmd`; mismo equipo, con cachés de pip y pnpm |
| Instalación en un Windows recién instalado | BLOCKED | No hay máquina limpia |
| GPU AMD o Intel, RTX serie 50 en esta versión | BLOCKED | Sin hardware |
| Precisión sobre fotos reales | BLOCKED | No hay conjunto etiquetado |

## Biblioteca sintética

`backend/tools/library_bench.py`: importa por carpeta, mata el servidor tras analizar un tercio, lo reabre y termina. En todas las ejecuciones se completaron todas las fotos, sin quedar ninguna en `processing`.

| Dispositivo | Fotos | Importación | Análisis (fotos/s) | RAM máx. (MiB) | VRAM máx. del dispositivo (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: |
| CPU | 60 | 0,7 s | 0,63 | 1.533 | — |
| CUDA | 100 | 1,0 s | 3,54 | 1.999 | 3.816 |
| CUDA + V2 | 100 | 1,3 s | 3,40 | 1.496 | 1.630 |
| DirectML | 60 | 0,7 s | 2,93 | 929 | 1.169 |

Las filas no son comparables entre sí salvo las dos de CUDA: cambian el número de fotos y el entorno. El equipo tenía otras cargas y poca memoria libre.

Con 50.000 fotos sintéticas en el catálogo (sin archivos), mediana de 10 peticiones: catálogo 9 ms (37 ms con filtro), búsqueda exacta 5 ms, números parecidos 420 ms, índice de dorsales 321 ms y estadísticas 132 ms.

## OCR en material sintético

30 imágenes de `synth.py`: precisión 0,821, exhaustividad 0,970 y F1 0,889 por dorsal, idénticos en CPU, CUDA y CUDA con V2; 3 falsas alarmas en 6 fotos sin dorsal. **Sirve para detectar regresiones, no describe la precisión en carreras reales.**

## Excepción de dependencias

`GHSA-rr9w-vmjp-9cg9` afecta a `ImageMath` de Pillow 13.0.0 y no tenía versión corregida. RaceFinder no usa `ImageMath` ni admite TIFF.

## Validación anterior

El autor confirmó en una revisión previa, de forma manual y cualitativa, que la búsqueda por dorsal y por cara funcionaba con fotos propias. La revisión del 16 de noviembre de 2026 (modelos, consentimiento y borrado biométrico) está en el [historial de este archivo](https://github.com/AVL05/RaceFinder/blob/4e24b1b/docs/VALIDATION_REPORT.md).

## Observaciones abiertas

- YuNet detecta a un máximo de 2560 px de lado largo y descarta caras de menos de 22 px: en fotos grandes pueden perderse corredores lejanos.
- Los umbrales de cara (0,363) y de lectura dudosa (0,85) no están calibrados con datos propios.
